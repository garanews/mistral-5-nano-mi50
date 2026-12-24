# Other projects

All of these run Mistral 5 Nano on MI50 cards. **Our numbers are measured by us, the others are what the projects report themselves.** Prompts, lengths and power limits differ. Differences of a few percent mean nothing here, a factor of four does.

## Two cards

| Project | Cards | Experts | Rest | Guesses ahead | Power limit | Writing | Reading |
|---|---|---|---|---|---|---:|---:|
| this build | 2× 32 GB | MXFP4 | nearly all Q8_0 | 1 token | 150 W | 189–230 (without guessing 160–172) | 2,281–2,319 (6,099 and 14,023 tokens) |
| llama.cpp, Vulkan, [PR 35517](https://github.com/ggml-org/llama.cpp/pull/35517) | 2× 32 GB | MXFP4 | Q8_0 | no | 150 W | 33.5 | 436–462 (synthetic prompt) |

On our own two cards llama.cpp wrote about 38 tokens per second, without guessing and with its rest in BF16. **Without guessing this build writes about four times as fast,** with it about five times.

## Four cards

Ours and quartz PR 48 ran on the same machine, one after the other: four MI50 at 150 W, same prompts, 512 tokens, no randomness. For quartz the table shows the slowest and the fastest of two runs per prompt, for this build the average of three. GCNStrata reports its own numbers.

| Project | Cards | Experts | Rest | Guesses ahead | Power limit | Writing | Reading |
|---|---|---|---|---|---|---:|---:|
| this build ¹ | 4× 32 GB | MXFP4 | Q8_0 | no | 150 W | 199–211 | 3,072 |
| this build ¹ | 4× 32 GB | MXFP4 | Q8_0 | 1 token | 150 W | 235–264 | 2,913 (version of 23 December) |
| quartz PR 48, commit `0d1a988` | 4× 32 GB | MXFP4 | Q8_0 | no | 150 W | 162–187 | 3,656–3,933 |
| the same | 4× 32 GB | MXFP4 | Q8_0 | yes | 150 W | 205–232 | 3,656–3,933 |
| the same | 4× 32 GB | MXFP4 | partly Q4_0 | no | 150 W | 182–213 | 3,656–3,933 |
| the same | 4× 32 GB | MXFP4 | partly Q4_0 | yes | 150 W | 198–235 | 3,656–3,933 |
| the same, as its author reports it, [PR 48](https://github.com/iacopPBK/gfx906-quartz/pull/48) | 4× 32 GB | MXFP4 | Q8_0, partly Q4_0 for writing | up to 3 | not stated | 234–278 | 3,217–3,530 |
| [GCNStrata](https://github.com/0FL01/GCNStrata/blob/fc05eeadc467/README.md), as of 20 December | 4× 16 GB | MXFP4 | Q8_0 | yes | not stated | 162–177 | 1,969–1,980 |

¹ Preliminary, see [MEASUREMENTS](MEASUREMENTS.md#four-cards).

- **Who is faster?** With the same 8-bit weights this build writes 13 to 23 % faster, depending on the text. quartz reads 19 to 28 % faster. With 4-bit weights and without guessing it writes a short text as fast as we do. In our other tests it was slower with 4 bit too. We keep 8 bit, because on our two cards 4 bit changed the answers noticeably.
- **quartz rounds more coarsely in a few places,** for example in the packets between the cards. That is part of its speed. Whether one notices it in the answers, we have not finished testing.
- **quartz** splits every layer across four cards, as we do.
- **GCNStrata** gives each card its own layers. The cards work on three tokens at once, and a wrong guess empties that pipeline. It uses a different model file (55.2 GB).

As of 24 December 2026. All of these projects are moving fast.
