// Image part of Mistral 5 Nano (pixtral tower + merger) without the text model: an image file in,
// BF16-ready float rows of the text model's width out. Compiled as one unit with mtmd.cpp, whose
// context keeps the "[IMG_END]" text private; quartz writes that token itself.
#include "mtmd.cpp"
#include "mtmd-helper.h"

#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstring>

namespace {
struct bild {
    mtmd_context * ctx = nullptr;
    std::vector<float> rows;
    int max_tokens = 0, max_pixels = 0;   // as opened
    int area = 1;                         // 1: the vendor's filter, 0: the projector header's (bicubic)
};

// cv2.resize(float32 pixels 0..255, INTER_AREA) as mistral-common does since 2026-12-16 (#571), then /255 and the
// header's mean and std. Both axes smaller: the mean over each pixel's area. Otherwise OpenCV falls back to
// two linear weights per axis, placed by area.
struct weight { int first; std::vector<float> w; };
std::vector<weight> weights(int in, int out, bool shrink) {
    std::vector<weight> v(out);
    const double s = double(in) / out;
    for (int i = 0; i < out; ++i) {
        if (shrink) {
            const double a = i * s, b = std::min((i + 1) * s, double(in));
            const int lo = std::min(int(a), in - 1), hi = std::min(int(std::ceil(b)), in);
            double sum = 0;
            std::vector<double> w;
            for (int j = lo; j < std::max(hi, lo + 1); ++j) {
                w.push_back(std::max(0.0, std::min(b, j + 1.0) - std::max(a, double(j))));
                sum += w.back();
            }
            v[i].first = lo;
            for (double x : w) v[i].w.push_back(float(x / sum));
        } else {
            const int k = int(std::floor(i * s));
            double f = (i + 1) - (k + 1) / s;
            f = f <= 0 ? 0 : f - std::floor(f);
            v[i].first = std::min(k, in - 1);
            if (k + 1 < in) v[i].w = {float(1 - f), float(f)};
            else v[i].w = {1.0f};
        }
    }
    return v;
}
// the decoded picture at nx * ny, RGBRGB..., into the buffer the projector's own filter filled
bool vendor_pixels(const bild * b, const mtmd_bitmap * bm, int nx, int ny, std::vector<float> & out) {
    const int w = (int) mtmd_bitmap_get_nx(bm), h = (int) mtmd_bitmap_get_ny(bm);
    const unsigned char * px = mtmd_bitmap_get_data(bm);
    if (!px || out.size() != (size_t) nx * ny * 3 || mtmd_bitmap_get_n_bytes(bm) != (size_t) w * h * 3) return false;
    const bool shrink = w >= nx && h >= ny;
    const auto cols = weights(w, nx, shrink), rows = weights(h, ny, shrink);
    const auto & hp = b->ctx->ctx_v->model.hparams;
    std::vector<float> mid((size_t) h * nx * 3);
#pragma omp parallel for num_threads(4)
    for (int y = 0; y < h; ++y)
        for (int x = 0; x < nx; ++x)
            for (int c = 0; c < 3; ++c) {
                float v = 0;
                for (size_t k = 0; k < cols[x].w.size(); ++k) v += cols[x].w[k] * px[((size_t) y * w + cols[x].first + k) * 3 + c];
                mid[((size_t) y * nx + x) * 3 + c] = v;
            }
#pragma omp parallel for num_threads(4)
    for (int y = 0; y < ny; ++y)
        for (int x = 0; x < nx; ++x)
            for (int c = 0; c < 3; ++c) {
                float v = 0;
                for (size_t k = 0; k < rows[y].w.size(); ++k) v += rows[y].w[k] * mid[((size_t) (rows[y].first + k) * nx + x) * 3 + c];
                out[((size_t) y * nx + x) * 3 + c] = (v / 255.0f - hp.image_mean[c]) / hp.image_std[c];
            }
    return true;
}
void leise(ggml_log_level level, const char * text, void *) {
    if (level >= GGML_LOG_LEVEL_WARN && level != GGML_LOG_LEVEL_CONT) fputs(text, stderr);
}
}

extern "C" {

__attribute__((visibility("default"))) void * mb_open(const char * mmproj, int threads, int max_tokens, int gpu) {
    mtmd_log_set(leise, nullptr);
    mtmd_helper_log_set(leise, nullptr);
    auto p = mtmd_context_params_default();
    p.use_gpu = gpu != 0;
    p.print_timings = false;
    p.n_threads = threads;
    p.warmup = false;
    p.image_max_tokens = max_tokens;
    auto * ctx = mtmd_init_from_file(mmproj, nullptr, p);
    if (!ctx) return nullptr;
    if (!mtmd_support_vision(ctx)) { mtmd_free(ctx); return nullptr; }
    ctx->img_beg.clear();
    ctx->img_end.clear();
    auto * b = new bild;
    b->ctx = ctx;
    b->max_tokens = max_tokens;
    b->max_pixels = ctx->ctx_v->model.hparams.image_max_pixels;
    return b;
}

// The size limit of the pictures that follow, in image tokens, at most the one of mb_open. 0: that one again.
// Returns the limit that now holds, -1 if this projector has none to change.
__attribute__((visibility("default"))) int mb_limit(void * h, int max_tokens) {
    auto * b = (bild *) h;
    if (b->max_tokens < 1 || b->max_pixels < b->max_tokens || b->max_pixels % b->max_tokens) return -1;
    const int t = max_tokens < 1 || max_tokens > b->max_tokens ? b->max_tokens : max_tokens;
    const_cast<mtmd_hparams &>(b->ctx->ctx_v->model.hparams).image_max_pixels = b->max_pixels / b->max_tokens * t;
    return t;
}

// The filter of the pictures that follow: 1 the vendor's (area), 0 the one named in the projector's header.
__attribute__((visibility("default"))) int mb_filter(void * h, int area) {
    ((bild *) h)->area = area != 0;
    return area != 0;
}

// The preprocessed picture (RGBRGB..., f32, normalized) for an encoder elsewhere, valid until the next call.
// Returns the rows the encoder will produce.
__attribute__((visibility("default"))) int mb_pixels(void * h, const unsigned char * data, size_t n,
                                                     const float ** out, int * nx, int * ny) {
    auto * b = (bild *) h;
    try {
        auto w = mtmd_helper_bitmap_init_from_buf(b->ctx, data, n, false, mtmd_helper_init_opt_default());
        if (w.video_ctx) mtmd_helper_video_free(w.video_ctx);
        if (!w.bitmap) return -1;
        std::unique_ptr<mtmd_bitmap, void (*)(mtmd_bitmap *)> bm(w.bitmap, mtmd_bitmap_free);
        if (mtmd_bitmap_is_audio(w.bitmap)) return -1;
        mtmd_input_part part{nullptr, w.bitmap};
        const mtmd_input_part * parts[] = {&part};
        std::unique_ptr<mtmd_input_chunks, void (*)(mtmd_input_chunks *)> chunks(mtmd_input_chunks_init(), mtmd_input_chunks_free);
        if (mtmd_tokenize_from_parts(b->ctx, chunks.get(), parts, 1, false) != 0) return -2;
        if (mtmd_input_chunks_size(chunks.get()) != 1) return -2;
        const auto * c = mtmd_input_chunks_get(chunks.get(), 0);
        if (mtmd_input_chunk_get_type(c) != MTMD_INPUT_CHUNK_TYPE_IMAGE) return -2;
        const auto & e = c->tokens_image->batch_f32.entries;
        if (e.size() != 1) return -2;
        const auto & px = e[0].get_ro_buf();
        b->rows.assign(px.begin(), px.end());
        *nx = e[0].nx();
        *ny = e[0].ny();
        if (b->area && !vendor_pixels(b, w.bitmap, *nx, *ny, b->rows)) return -2;
        *out = b->rows.data();
        return (int) mtmd_input_chunk_get_n_tokens(c);
    } catch (const std::exception & e) {
        fprintf(stderr, "bild: %s\n", e.what());
        return -3;
    }
}

// rows of `dim` floats in *out, valid until the next call; nx, ny the decoded picture.
// -1: not a picture, -2: preprocessing, -3: encoding
__attribute__((visibility("default"))) int mb_encode(void * h, const unsigned char * data, size_t n,
                                                     const float ** out, int * dim, int * nx, int * ny) {
    auto * b = (bild *) h;
    try {
        auto w = mtmd_helper_bitmap_init_from_buf(b->ctx, data, n, false, mtmd_helper_init_opt_default());
        if (w.video_ctx) mtmd_helper_video_free(w.video_ctx);
        if (!w.bitmap) return -1;
        std::unique_ptr<mtmd_bitmap, void (*)(mtmd_bitmap *)> bm(w.bitmap, mtmd_bitmap_free);
        if (mtmd_bitmap_is_audio(w.bitmap)) return -1;
        *nx = (int) mtmd_bitmap_get_nx(w.bitmap);
        *ny = (int) mtmd_bitmap_get_ny(w.bitmap);
        mtmd_input_part part{nullptr, w.bitmap};
        const mtmd_input_part * parts[] = {&part};
        std::unique_ptr<mtmd_input_chunks, void (*)(mtmd_input_chunks *)> chunks(mtmd_input_chunks_init(), mtmd_input_chunks_free);
        if (mtmd_tokenize_from_parts(b->ctx, chunks.get(), parts, 1, false) != 0) return -2;
        *dim = b->ctx->ctx_v->model.n_mmproj_embd();
        b->rows.clear();
        for (size_t i = 0; i < mtmd_input_chunks_size(chunks.get()); ++i) {
            const auto * c = mtmd_input_chunks_get(chunks.get(), i);
            if (mtmd_input_chunk_get_type(c) != MTMD_INPUT_CHUNK_TYPE_IMAGE) return -2;
            if (b->area)
                for (auto & e : c->tokens_image->batch_f32.entries)
                    if (!vendor_pixels(b, w.bitmap, e.nx(), e.ny(), const_cast<std::vector<float> &>(e.get_ro_buf()))) return -2;
            if (mtmd_encode_chunk(b->ctx, c) != 0) return -3;
            const float * e = mtmd_get_output_embd(b->ctx);
            b->rows.insert(b->rows.end(), e, e + mtmd_input_chunk_get_n_tokens(c) * (size_t) *dim);
        }
        *out = b->rows.data();
        return (int) (b->rows.size() / (size_t) *dim);
    } catch (const std::exception & e) {
        fprintf(stderr, "bild: %s\n", e.what());
        return -3;
    }
}

__attribute__((visibility("default"))) void mb_close(void * h) {
    auto * b = (bild *) h;
    if (b) { mtmd_free(b->ctx); delete b; }
}
}
