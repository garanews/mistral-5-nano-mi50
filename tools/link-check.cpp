// Protocol and send kernel from gfx906-quartz, push2.h. Setup adapted from push4-check.
// Copyright (c) 2026 gfx906-quartz contributors. MIT license in THIRD-PARTY.md.
#include <hip/hip_runtime.h>
#include <hsa/hsa_ext_amd.h>
#include <algorithm>
#include <chrono>
#include <csignal>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <sys/wait.h>
#include <unistd.h>
#if defined(__HIP_DEVICE_COMPILE__) && !defined(__gfx906__)
#error push2 requires gfx906
#endif
namespace push2 {
using U = unsigned;
using Ticks = unsigned long long;
static_assert(sizeof(U) == 4 && sizeof(float) == 4);
constexpr U threads = 256, rows = 1024, cols = 3072;
struct alignas(256) Inbox { U flags[2][rows], data[2][rows * cols]; };
struct Status { U failed, want, seen, row, layer; Ticks elapsed; };
struct Step {
    const U* base; U offset, width, bf16, layer;
    __device__ U seq() const { return (base ? *base : 0u) + offset; }
};

__device__ inline U bf(float f) {
    U v = __float_as_uint(f);
    return (v + 0x7fffu + ((v >> 16) & 1u)) >> 16;
}
__device__ inline U encode(const float* src, U w, U bf16) {
    if (!bf16) return __float_as_uint(src[w]);
    return bf(src[2*w]) | (bf(src[2*w+1]) << 16);
}
__device__ inline U local_load(const U* local) {
    U v;
    asm volatile("global_load_dword %0, %1, off glc slc\n\ts_waitcnt vmcnt(0)"
                 : "=v"(v) : "v"(local) : "memory");
    return v;
}
__device__ inline Ticks now() {
    Ticks v;
    asm volatile("s_memrealtime %0\n\ts_waitcnt lgkmcnt(0)"
                 : "=s"(v) :: "memory");
    return v;
}

// The only kernel that gets an address on the other card, and it only stores to it.
static __global__ void send(Inbox* peer_box, const float* input, const Status* st,
                            Step step, bool omit_first = false) {
    // Within one stream failed cannot change while send runs.
    if (local_load(&st->failed)) return;
    const U r = blockIdx.x, seq = step.seq(), slot = seq & 1;
    const U words = step.width >> step.bf16;
    for (U j = threadIdx.x; j < words; j += blockDim.x) {
        U w = r * words + j;
        *static_cast<volatile U*>(&peer_box->data[slot][w]) = encode(input, w, step.bf16);
    }
    __threadfence_system();
    __syncthreads();
    if (threadIdx.x == 0 && !(omit_first && r == 0)) {
        *static_cast<volatile U*>(&peer_box->flags[slot][r]) = seq;
        __threadfence_system();
    }
}

__device__ inline bool ready(const U* flag, U seq, U layer, Status* st, Ticks limit) {
    const Ticks start = now();
    for (;;) {
        U seen = local_load(flag);
        Ticks elapsed = now() - start;
        if (elapsed >= limit) {
            if (atomicCAS(&st->failed, 0u, 1u) == 0) {
                st->want = seq;
                st->seen = seen;
                st->row = blockIdx.x;
                st->layer = layer;
                st->elapsed = elapsed;
            }
            return false;
        }
        if (seen == seq) return true;
        if (local_load(&st->failed)) return false;
        __builtin_amdgcn_s_sleep(1);
    }
}

// Take a bit-exact local snapshot after the same wait as push2::receive.
static __global__ void receive(const Inbox* local, U* output, Status* st, Step step, Ticks limit) {
    const U r = blockIdx.x, seq = step.seq(), slot = seq & 1;
    __shared__ int ok;
    if (threadIdx.x == 0) {
        ok = !local_load(&st->failed) && ready(&local->flags[slot][r], seq, step.layer, st, limit);
        __threadfence_system();
    }
    __syncthreads();
    if (!ok) return;
    for (U w = r * step.width + threadIdx.x; w < (r+1) * step.width; w += blockDim.x)
        output[w] = local_load(&local->data[slot][w]);
}
} // namespace push2

using namespace push2;
using namespace std::chrono;
constexpr U blocks = 64, words = blocks * cols;
U host[words];
struct Lane {
    int dev; U tag; Lane* peer;
    Ticks limit;
    hipStream_t stream;
    hipEvent_t start, stop;
    Inbox* box; Status* status;
    float* input; U* output;
} lanes[8][8], *links[56];
int count, errorCode = 2;
enum Test { normal, omit, flip };

// Never run HIP cleanup while a peer might still be writing.
#define STOP(code, ...) do { printf(__VA_ARGS__); putchar('\n'); _exit(code); } while (0)
#define CHECK(call) do { if (int err_ = int(call)) STOP(errorCode, "%s returned %d", #call, err_); } while (0)

hsa_agent_t allocate(Lane& l, const hipDeviceProp_t& p) {
    CHECK(hipStreamCreateWithFlags(&l.stream, hipStreamNonBlocking));
    CHECK(hipEventCreate(&l.start)); CHECK(hipEventCreate(&l.stop));
    CHECK(hipMalloc(&l.input, sizeof(host))); CHECK(hipMalloc(&l.output, sizeof(host)));
    CHECK(hipMalloc(&l.status, sizeof(Status)));
    CHECK(hipExtMallocWithFlags((void**)&l.box, sizeof(Inbox), hipDeviceMallocFinegrained));
    hipPointerAttribute_t ptr{};
    CHECK(hipPointerGetAttributes(&ptr, l.box));
    hsa_amd_pointer_info_t info{}; info.size = sizeof(info);
    CHECK(hsa_amd_pointer_info(l.box, &info, nullptr, nullptr, nullptr));
    if (ptr.device != l.dev || ptr.devicePointer != l.box || ptr.type != hipMemoryTypeDevice ||
        ptr.isManaged || uintptr_t(l.box) % alignof(Inbox) ||
        (ptr.allocationFlags && ptr.allocationFlags != hipDeviceMallocFinegrained) ||
        info.type != HSA_EXT_POINTER_TYPE_HSA || info.agentBaseAddress != l.box ||
        info.sizeInBytes < sizeof(Inbox) || !(info.global_flags & HSA_AMD_MEMORY_POOL_GLOBAL_FLAG_FINE_GRAINED) ||
        (info.global_flags & HSA_AMD_MEMORY_POOL_GLOBAL_FLAG_COARSE_GRAINED)) STOP(2, "Unsafe inbox mapping");
    auto owner = info.agentOwner;
    U domain, bdf; hsa_device_type_t type;
    CHECK(hsa_agent_get_info(owner, HSA_AGENT_INFO_DEVICE, &type));
    CHECK(hsa_agent_get_info(owner, hsa_agent_info_t(HSA_AMD_AGENT_INFO_DOMAIN), &domain));
    CHECK(hsa_agent_get_info(owner, hsa_agent_info_t(HSA_AMD_AGENT_INFO_BDFID), &bdf));
    if (type != HSA_DEVICE_TYPE_GPU || int(domain) != p.pciDomainID ||
        int(bdf >> 8 & 255) != p.pciBusID || int(bdf >> 3 & 31) != p.pciDeviceID) STOP(2, "Wrong inbox owner");
    CHECK(hipMemset(l.status, 0, sizeof(Status)));
    CHECK(hipMemset(l.box, 0, sizeof(Inbox)));
    return owner;
}

void setup() {
    const char* fine = getenv("HSA_FORCE_FINE_GRAIN_PCIE");
    if (!fine || strcmp(fine, "1")) STOP(2, "Use tools/link-check.sh to enable fine-grained memory");
    int total = 0, n = 0, id[8]; hsa_agent_t owner[8]{};
    hipDeviceProp_t p[9]{}; // One spare for filtering.
    if (auto rc = hipGetDeviceCount(&total); rc != hipErrorNoDevice) CHECK(rc);
    for (int d = 0; d < total; ++d) {
        auto& prop = p[n];
        CHECK(hipGetDeviceProperties(&prop, d));
        const char* arch = prop.gcnArchName;
        if (prop.totalGlobalMem <= 32000000000ULL || prop.totalGlobalMem > (32ULL << 30) ||
            strncmp(arch, "gfx906", 6) || (arch[6] && arch[6] != ':')) {
            printf("Skipping card %d (%s, %.1f GiB)\n", d, arch, prop.totalGlobalMem / 1073741824.);
            continue;
        }
        if (n == 8) STOP(2, "Select at most eight 32 GB cards");
        id[n++] = d;
    }
    if (n < 2) STOP(2, "Need at least two visible 32 GB gfx906 cards");
    for (int a = 0; a < n; ++a) {
        CHECK(hipSetDevice(id[a]));
        int khz = 0;
        CHECK(hipDeviceGetAttribute(&khz, hipDeviceAttributeWallClockRate, id[a]));
        if (khz <= 0) STOP(2, "No GPU timer");
        for (int b = 0; b < n; ++b) if (a != b) {
            Lane& l = lanes[a][b];
            l.dev = id[a]; l.tag = U(a * 8 + b) << 26;
            l.peer = &lanes[b][a]; l.limit = Ticks(khz) * 1000;
            auto gpu = allocate(l, p[a]);
            if (owner[a].handle && owner[a].handle != gpu.handle) STOP(2, "Inconsistent GPU owner");
            owner[a] = gpu;
            links[count++] = &l;
        }
        CHECK(hipDeviceSynchronize());
    }
    for (int a = 0; a < n; ++a) for (int b = 0; b < n; ++b) if (a != b) {
        int can = 0;
        CHECK(hipDeviceCanAccessPeer(&can, id[a], id[b]));
        if (!can || owner[a].handle == owner[b].handle) STOP(2, "No peer access from %d to %d", id[a], id[b]);
        CHECK(hipSetDevice(id[b]));
        hsa_agent_t pair[] = {owner[b], owner[a]};
        CHECK(hsa_amd_agents_allow_access(2, pair, nullptr, lanes[b][a].box));
        U type = 0, hops = 0; const char* link = "unknown";
        if (hipExtGetLinkTypeAndHopCount(id[a], id[b], &type, &hops) != hipSuccess) (void)hipGetLastError();
        else if (type == HSA_AMD_LINK_INFO_TYPE_PCIE) link = "PCIe";
        else if (type == HSA_AMD_LINK_INFO_TYPE_XGMI) link = "xGMI";
        printf("Peer %d -> %d OK (link %s)\n", id[a], id[b], link);
    }
    errorCode = 1;
}

// The high six bits name the endpoints. At each position every sequence gives a different word.
U pattern(U seq, U i) { return (seq ^ (seq >> 16)) * 0x9e3779b9u ^ i * 0x85ebca6bu; }
void drain(Lane& l) { CHECK(hipSetDevice(l.dev)); CHECK(hipStreamSynchronize(l.stream)); }

void exchange(U round, int first = 0, int end = count, Test test = normal, float* ms = nullptr) {
    auto each = [&](auto fn) {
        for (int k = first; k < end; ++k)
            fn(*links[k], *links[k]->peer, Step{nullptr, links[k]->tag | round, cols, 0, round});
    };
    each([&](Lane& a, Lane&, Step s) {
        for (U i = 0; i < words; ++i) host[i] = pattern(s.offset, i);
        if (test == flip) host[words-1] ^= 1;
        CHECK(hipSetDevice(a.dev));
        CHECK(hipMemcpy(a.input, host, sizeof(host), hipMemcpyHostToDevice));
    });
    each([&](Lane& a, Lane& b, Step s) {
        CHECK(hipSetDevice(a.dev));
        if (ms) CHECK(hipEventRecord(a.start, a.stream));
        push2::send<<<blocks, threads, 0, a.stream>>>(b.box, a.input, a.status, s, test == omit);
        CHECK(hipGetLastError());
        if (ms) CHECK(hipEventRecord(a.stop, a.stream));
    });
    each([](Lane&, Lane& b, Step s) {
        CHECK(hipSetDevice(b.dev));
        receive<<<blocks, threads, 0, b.stream>>>(b.box, b.output, b.status, s, b.limit);
        CHECK(hipGetLastError());
    });
    if (end == first + 1) drain(*links[first]);
    each([&](Lane& a, Lane& b, Step s) {
        drain(b);
        Status st{};
        CHECK(hipMemcpy(&st, b.status, sizeof(st), hipMemcpyDeviceToHost));
        if (st.failed) {
            if (test == omit && st.failed == 1 && !st.row && !st.seen && st.want == s.offset &&
                st.layer == round && st.elapsed >= b.limit && st.elapsed < 2*b.limit)
                STOP(0, "Missing flag detected on row 0");
            STOP(124, "Timeout %d -> %d row %u expected %u saw %u", a.dev, b.dev, st.row, st.want, st.seen);
        }
        memset(host, 0, sizeof(host));
        CHECK(hipMemcpy(host, b.output, sizeof(host), hipMemcpyDeviceToHost));
        for (U i = 0; i < words; ++i) {
            U want = pattern(s.offset, i);
            if (host[i] == want) continue;
            if (test == flip && i == words-1 && host[i] == (want ^ 1)) STOP(0, "Changed word detected");
            STOP(1, "Mismatch %d -> %d round %u word %u expected %08x got %08x",
                 a.dev, b.dev, round, i, want, host[i]);
        }
        if (ms) {
            CHECK(hipSetDevice(a.dev));
            CHECK(hipEventElapsedTime(ms, a.start, a.stop));
            if (!(*ms > 0)) STOP(1, "No kernel timing");
        }
    });
    if (test != normal) STOP(1, "Missed the injected error");
}

void worker(Test test) {
    setup();
    if (test != normal) exchange(1, 0, 1, test);
    // The first launch also loads the kernel, so report the median.
    constexpr U tries = 9;
    for (int k = 0; k < count; ++k) {
        float ms[tries]{};
        for (U i = 0; i < tries; ++i) exchange(i+1, k, k+1, normal, ms+i);
        std::sort(ms, ms+tries);
        printf("Write %d -> %d OK (kernel, %zu bytes, median of %u: %.2f GB/s)\n",
               links[k]->dev, links[k]->peer->dev, sizeof(host), tries, sizeof(host)/(ms[tries/2]*1e6));
    }
    exchange(tries+1);
    printf("All %d directions together OK\n", count);
    std::signal(SIGALRM, SIG_DFL); alarm(20);
    U round = tries+1; auto until = steady_clock::now() + 12s;
    do { exchange(++round); } while (steady_clock::now() < until && round < (1u << 26)-1);
    STOP(0, "Repeated writes OK (%u rounds)", round-tries-1);
}

// Keep the watchdog outside HIP, even if a driver call blocks.
int run(Test test) {
    auto deadline = steady_clock::now() + (test == normal ? 50s : 20s);
    int status; pid_t pid = fork();
    if (pid < 0) return 2;
    if (!pid) worker(test);
    while (waitpid(pid, &status, WNOHANG) != pid) {
        if (steady_clock::now() >= deadline) { kill(pid, SIGKILL); return 124; }
        usleep(10000);
    }
    if (WIFEXITED(status)) return WEXITSTATUS(status);
    return WTERMSIG(status) == SIGALRM ? 124 : 1;
}

int main(int argc, char** argv) {
    setvbuf(stdout, nullptr, _IONBF, 0);
    std::signal(SIGCHLD, SIG_DFL);
    bool self = argc == 2 && !strcmp(argv[1], "--self-test");
    if (argc != 1 && !self) STOP(2, "FAIL Run tools/link-check.sh [--self-test]");
    int rc = run(self ? omit : normal);
    if (!rc && self) rc = run(flip);
    if (rc == 124) puts("FAIL Time limit reached. Stop and check the kernel log.");
    else if (rc == 2) puts("FAIL Check the cards and ROCm setup.");
    else if (rc) puts("FAIL Stop and check the kernel log before using the cards.");
    else if (self) puts("PASS Both errors detected. Run the normal check next.");
    else puts("PASS Short write check complete. Try loading the model with cooling monitored.");
    return rc;
}
