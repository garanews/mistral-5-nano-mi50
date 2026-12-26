# Measurements

**Two cards (Felix's machine): 2× MI50 32 GB, 150 W limit per card, PCIe 3.0 x8, i7-7700, 64 GB RAM. Experts in MXFP4, nearly everything else in Q8_0. Mode `safe`, 24 December 2026.**

## What is in which format

Counted from the header of the model file, 98.5 billion values:

| Part | Values | In the file | On the cards |
|---|---:|---|---|
| Experts | 94.85 % | MXFP4, 4.25 bit | the same |
| Projections, shared experts, output | 5.11 % | BF16 | Q8_0, converted while loading (404 matrices) ¹ |
| Norms, router, small tables | 0.05 % | FP32 | FP32, the router also in BF16 without loss ² |

¹ The word table stays in BF16, in system RAM. One projection is also kept in FP32 for reading.<br>² Every router value in this file fits into BF16 exactly. Writing uses that copy, reading a turned FP32 copy and, for short remainders, FP16.

## Speed on two cards

**Through the server,** 30 everyday questions one after the other, reading included, no randomness, low thinking level: 47,473 tokens in 227 seconds, **209 tokens per second**, twice in a row with the same answers. Question by question the median is 207. All 30 answers ended on their own. The questions are in [`tools/everyday/questions.jsonl`](../tools/everyday/questions.jsonl): household, operations, writing, knowledge, reasoning, four programming tasks and two longer texts. We wrote them for this measurement. To repeat it, start the server and run `tools/everyday.py`.

An older set of ours, which we cannot publish because it is about our own homes, gave 184. Four of its questions are programming tasks with 88 automatic tests, and this version passes all of them.

**In the check program,** 256 tokens each, no randomness, average of three passes in one session:

| Prompt | Reading t/s | Writing t/s, plain | Writing t/s, one token guessed ahead |
|---|---:|---:|---:|
| short 1, 40 tokens, German | – | 172 | 202 |
| short 2, 47 tokens, German | – | 172 | 230 |
| short 3, 36 tokens, English | – | 172 | 189 |
| short 4, 36 tokens, English | – | 172 | 207 |
| operating log, 6,099 tokens | 2,319 | 164 | 225 |
| operating log, 14,023 tokens | 2,312 | 160 | 220 |

With guessing switched on, reading is about 1 % slower (2,287 and 2,281), because the guessing part has to read the text too. The three passes of a line differed by less than 0.7 %.

**Long texts through the server:** 180,447 tokens read at 1,791 tokens per second, then written at 152. The whole request took 104 seconds. A new question about a 14,000-token text it already knows starts after 0.9 instead of 6.2 seconds, with the same answer as without that memory.

## With randomness

The server draws its words with the randomness Mistral recommends (temperature 1.0, min-p 0.005) unless you change it. For that it needs the 64 most likely tokens of every step. Until 26 December this took a slower search than the one without randomness. Then [garanews](https://github.com/mi50-lab/mistral-5-nano-mi50/pull/2) sent a better way: the fast search already finds the largest value in each of 256 parts, and the 64th largest of these is a safe lower limit. One more pass over the row then finds all candidates.

We measured it on our cards the same evening, mode `safe`, 150 W, both ways in the same program, tokens per second:

| Written after | Plain, before | Plain, now | Guessing, before | Guessing, now |
|---|---:|---:|---:|---:|
| short question, 40 tokens | 157 | 170 | 164 | **188** |
| operating log, 6,099 tokens | 150 | 162 | 186 | **212** |
| program code, 6,128 tokens | 151 | 161 | 173 | **195** |
| long text, 28,000 tokens | 140 | 150 | 162 | **179** |

1,024 tokens each, 512 after the long text. "Guessing" means one token guessed ahead, as the server does. **Through the server,** the 30 everyday questions with randomness went from 176 to **200 tokens per second**, reading included (42,150 tokens, one run each). We stopped the answers at 4,096 tokens there, which cut two of them off. `tools/everyday.py --seed 101` asks the same way with a higher limit.

**The words stay the same** for the same seed, in every one of these runs and in all 30 answers. We also compared 6,900 rows of candidates from the new way with an exact sort: no difference. If too many candidates fall into one group, the step uses the former kernel. After a short question that is rare. After the 28,000 tokens it happened in about one of five steps per card, which is probably why the gain is smaller there. We forced this way out as well, with the same words.

## Two ways between the cards

The cards can exchange their results through system RAM (`safe`), or write them directly into each other's memory (`full`), which needs [other firmware](FULL-BAR.md) and [another kernel](KERNEL-P2P.md). The same build, the same cards, one after the other in the same night:

| Tokens per second | `safe` | `full` |
|---|---:|---:|
| 30 everyday questions through the server | 209 | 211 |
| four short prompts, plain | 172 | 173 |
| four short prompts, one token guessed ahead | 207 | 209 |
| 6,099 tokens, reading | 2,319 | 2,346 |
| 6,099 tokens, writing with one token guessed ahead | 225 | 227 |
| 14,023 tokens, reading | 2,312 | 2,340 |
| 14,023 tokens, writing with one token guessed ahead | 220 | 221 |

**The largest difference is 1.2 %,** and both write the same words. Two things made that possible: the kernels fetch everything else before they wait for the other card, and while reading, the copy engine fetches the other card's half from RAM while the compute units keep working. Before that, `safe` was up to 10 % slower.

**On unmodified cards expect a little less.** Our cards show all 32 GB over PCIe, with the original firmware it is only 16 GB. As far as we can tell from its source, ROCm then keeps the start data of our kernels in system RAM instead of on the card. We imitated this on our cards with `ROC_ENABLE_LARGE_BAR=0`, on 25 December, three prompts, two runs each: the same words, reading unchanged, **writing 3.5 % slower, and 2.7 % slower with guessing.** We have not run this build with the original firmware ourselves.

Both runs used our cards with the new firmware. `safe` needs nothing of what that firmware or the kernel change: [the first independent rebuild](https://github.com/mi50-lab/mistral-5-nano-mi50/issues/1) ran on unmodified cards with a stock kernel.

## Energy

Measured on 24 December 2026 with a smart plug that feeds the whole computer: two MI50 at a 150 W limit, i7-7700, and a third, small card that watches cameras and keeps running. One value every 5 seconds, two to four minutes per line.

| | Tokens/s | At the wall | Per 1,000 tokens ¹ | Tokens per kWh ¹ |
|---|---:|---:|---:|---:|
| writing, plain | 172 | 473 W | 0.78 Wh | 1.3 million |
| writing, one token guessed ahead | 196 | 478 W | 0.69 Wh | 1.4 million |
| reading, 14,023 tokens | 2,311 | 477 W | 0.06 Wh | 17 million |
| model loaded, nothing to do | – | 115 W | – | – |

¹ Counted over the whole measuring time, with reading the question and the short pauses between the runs. So it is a little more than watts divided by speed.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="images/energy-dark.svg">
  <img src="images/energy-light.svg" width="620" alt="Bar chart, watt hours at the wall for 1,000 tokens: writing with one token guessed ahead 0.69, plain writing 0.78, reading 0.06.">
</picture>

The cards' own sensors showed 148 to 153 W each. Writing: one short prompt, 1,800 tokens each time, 10 and 12 passes. Reading: the same text 38 times, twice in each of 19 passes, measured from the second time on. With guessing, the value depends on the text like the speed does: a text that is easier to guess needs less.

### 150 or 110 W per card

While the cards answered the [GPQA questions](BENCHMARK.md), we lowered the limit for the last passes. All passes in this table are complete, with the same 198 questions, high thinking, randomness and one token guessed ahead, on 25 and 26 December 2026:

| Limit per card | Passes | Tokens/s | At the wall | Per 1,000 tokens | Correct |
|---:|---:|---:|---:|---:|---:|
| 150 W | 2 | 172 | 438 W | 0.71 Wh | 180 and 180 of 198 |
| 110 W | 1 | 157 | 335 W | 0.59 Wh | 181 of 198 |

**110 W costs 9 % of the speed and saves 16 % of the energy per token.** Do not compare these values with the table above: these are long answers with randomness, and the third card had nothing to do in these runs. We have not measured reading at 110 W with this model.

## Four cards

**Preliminary.** Four MI50 32 GB in Oktay's machine, 150 W limit per card, PCIe 3.0 x8, no randomness, 512 tokens, average of three runs in one session, 24 December 2026:

| Prompt | Reading t/s | Writing t/s, plain | Writing t/s, one token guessed ahead |
|---|---:|---:|---:|
| short, 40 tokens | – | 210.5 | 235.4 |
| 6,099 tokens, operating log | 3,072 | 199.1 | 264.4 |
| 6,128 tokens, code | 3,072 | 199.6 | 252.6 |

The code prompt is not in this repository. With guessing, reading was about 1 % slower in the version of the day before. In an earlier, slower version the cards drew 99 to 119 W while writing. We have not measured this again with this build.

The program for four cards comes out of the build, but the script that sets its switches is not in this repository yet. We will add it when we repeat these runs.

**Why preliminary:** one of the four cards gives a wrong number now and then ([card test](CARD-TEST.md)). We repeated 18 long answers of an earlier version with every card in another role, and all of them came out word for word the same. So we found no effect on our results, but a rare single error is still possible. We will repeat the runs in this table once all four slots have passed the test. The four-card engine is a program for measuring so far, not a chat server.

## How exact is it

Several kernels add up the same numbers in another order or with other rounding than the plain ones. So "the same bits" is no longer a useful measure. We compared with the most exact path we have instead: four cards, all fast reading kernels off, sums in FP32.

We let that path answer 19 prompts, 15,201 tokens in total, and then asked the two-card engine at every one of these positions which token it would have chosen:

| | Other choice than the exact path | Mean loss |
|---|---:|---:|
| our kernels until 23 December | 274 of 15,201 | 0.20029 |
| this build | **223** of 15,201 | 0.19911 |

It was closer on 13 texts, further away on 3 and equal on 3 (sign test, p = 0.02). We have not looked at each of the differences. The exact path ran on the four-card machine described above, so this comparison will be repeated as well.

**The same words every time:** without randomness the six texts of `tools/measure.sh` gave the same tokens in every run, with and without guessing. The script compares yours with ours. This holds as long as the prompt is read in the same pieces: another piece size rounds differently and can change words.

**Exception:** follow-up questions in a running chat. The server remembers intermediate states and continues reading in other pieces, which rounds differently. The answer can then differ in single words.

## An earlier blind test

On 22 December two AI models, GPT-6.3 Astra and Claude Opus 5.5, compared answers of the slower and the faster reading kernels, 90 pairs from 30 tasks, without knowing which was which. Points: 210 to 212 and 224 to 228 of 270. **No consistent preference, and that is all it says.** 90 pairs cannot rule out a small difference, and it was an earlier build than this one.

## Public benchmark

GPQA Diamond 91.0 % with high thinking, average of four passes. HumanEval+ 93.5 % and IFBench 74.2 % with low thinking, averages of three passes. All numbers: [BENCHMARK.md](BENCHMARK.md).
