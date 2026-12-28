# Other projects

All of these run Mistral 5 Nano on MI50 cards. **Our numbers are measured by us, the others are what the projects report themselves.** Prompts, lengths and power limits differ. Differences of a few percent mean nothing here, a factor of four does.

## Two cards

| Project | Cards | Experts | Rest | Guesses ahead | Power limit | Writing | Reading |
|---|---|---|---|---|---|---:|---:|
| this build | 2× 32 GB | MXFP4 | nearly all Q8_0 | 1 token | 150 W | 194–235 (without guessing 160–173) | 2,369–2,411 (6,099 and 14,023 tokens) |
| [quartz](https://github.com/iacopPBK/gfx906-quartz#readme), main branch of 24 December, its own Mistral code | 2× 32 GB | MXFP4 | Q8_0 | 1 token | 178 W | 160–189 (one coding session, contexts up to 450,000 tokens) | 2,141–2,889 (the same session) |
| the same, other test | 2× 32 GB | MXFP4 | Q8_0 | – | 110 W | – | 2,190–2,277 (2,048 to 16,384 tokens) |
| llama.cpp, Vulkan, [PR 35517](https://github.com/ggml-org/llama.cpp/pull/35517) | 2× 32 GB | MXFP4 | Q8_0 | no | 150 W | 33.5 | 436–462 (synthetic prompt) |

On our own two cards llama.cpp wrote about 38 tokens per second, without guessing and with most of the rest in BF16. **Without guessing this build writes about four times as fast,** with it about five times.

**quartz now has its own code for this model on two cards.** It was written anew since 19 December, this build still stands on [pull request 48](https://github.com/iacopPBK/gfx906-quartz/pull/48). From what its authors report, it reads 5 to 7 % faster than we do: 2,277 and 2,226 tokens per second for texts of 4,096 and 16,384 tokens at 110 W, where [we measured 2,165 and 2,084](MEASUREMENTS.md#which-power-limit-saves-most). Both send directly from card to card, but the computers are different. It also keeps much longer texts, about 800,000 tokens instead of our 196,000. What this build adds is two chats in one step, which quartz lists as "not yet" for this model. On our own cards we have not run both with the same questions.

**garanews has run both** on two unmodified MI50 at 130 W per card, on 28 December 2026: the same questions, randomness and answer length, one token guessed ahead, tokens per second:

| Tokens in the context | Writing, this build | Writing, quartz | Reading, this build | Reading, quartz |
|---:|---:|---:|---:|---:|
| 947 | 195 | 171 | 1,788 | 1,188 |
| 20,558 | 182 | 159 | 2,127 | 1,287 |
| 62,635 | 177 | 156 | 1,976 | 1,266 |
| 102,956 | 171 | 158 | 1,864 | 1,244 |
| 163,218 | 163 | 155 | 1,723 | 1,165 |
| 246,575 | 156 | 149 | 1,557 | 1,092 |
| 326,056 | – | 148 | – | 1,081 |
| 410,046 | – | 148 | – | 1,040 |

This build writes 14 % faster after a short text and 4 % faster after 247,000 tokens. quartz loses less speed with length and goes on to 410,000 tokens, where this build has ended. **This may not be the best quartz can do:** both exchanged their results through system RAM here (`QZ_LINK=host` in quartz, `safe` in this build). The direct way was not tested on these cards. The reading speeds that the authors of quartz report with it are much higher. quartz was the main branch at `0fd8484`, 24 December. This build was `bfa2089` with [the faster index](https://github.com/mi50-lab/mistral-5-nano-mi50/pull/3). How it was measured is in [MEASUREMENTS](MEASUREMENTS.md#unmodified-cards-at-130-w), texts of more than 164,000 tokens repeat themselves.

## Four cards

Ours and quartz PR 48 ran on the same machine, one after the other: four MI50 at 150 W, same prompts, 512 tokens, no randomness. For quartz the table shows the slowest and the fastest of two runs per prompt, for this build the average of three. GCNStrata reports its own numbers.

| Project | Cards | Experts | Rest | Guesses ahead | Power limit | Writing | Reading |
|---|---|---|---|---|---|---:|---:|
| this build, 24 December ¹ | 4× 32 GB | MXFP4 | Q8_0 | no | 150 W | 199–211 | 3,072 |
| the same | 4× 32 GB | MXFP4 | Q8_0 | 1 token | 150 W | 235–264 | 3,030 ² |
| quartz PR 48, commit `0d1a988` | 4× 32 GB | MXFP4 | Q8_0 | no | 150 W | 162–187 | 3,656–3,933 |
| the same | 4× 32 GB | MXFP4 | Q8_0 | yes | 150 W | 205–232 | 3,656–3,933 |
| the same | 4× 32 GB | MXFP4 | partly Q4_0 | no | 150 W | 182–213 | 3,656–3,933 |
| the same | 4× 32 GB | MXFP4 | partly Q4_0 | yes | 150 W | 198–235 | 3,656–3,933 |
| the same, as its author reports it, [PR 48](https://github.com/iacopPBK/gfx906-quartz/pull/48) | 4× 32 GB | MXFP4 | Q8_0, partly Q4_0 for writing | up to 3 | not stated | 234–278 | 3,217–3,530 |
| [GCNStrata](https://github.com/0FL01/GCNStrata/blob/fc05eeadc467/README.md), as of 20 December | 4× 16 GB | MXFP4 | Q8_0 | yes | not stated | 162–177 | 1,969–1,980 |

¹ Preliminary. MEASUREMENTS has [the values of 27 December](MEASUREMENTS.md#four-cards), they differ by about 1 %.
² Measured on 27 December with the newer build.

- **Who is faster?** With the same 8-bit weights this build writes 13 to 23 % faster, depending on the text. quartz reads 19 to 28 % faster. With 4-bit weights and without guessing it writes a short text as fast as we do. In our other tests it was slower with 4 bit too. We keep 8 bit, because on our two cards 4 bit changed the answers noticeably.
- **quartz rounds more coarsely in a few places,** for example in the packets between the cards. That is part of its speed. Whether one notices it in the answers, we have not finished testing.
- **quartz** splits every layer across four cards, as we do.
- **GCNStrata** gives each card its own layers. The cards work on three tokens at once, and a wrong guess empties that pipeline. It uses a different model file (55.2 GB).

As of 27 December 2026. All of these projects are moving fast.
