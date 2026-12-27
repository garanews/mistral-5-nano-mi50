# Public benchmark

Does the speed cost quality? Between 24 and 26 December 2026 we ran 722 public tasks on two MI50, three or four times each. **On the two tests we can compare, we see no loss larger than the uncertainty of the tests, a few points.** All 2,364 answers were complete.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="images/quality-dark.svg">
  <img src="images/quality-light.svg" width="760" alt="Bar charts. GPQA Diamond: this build 91.0, original Mistral 5 Nano 90.4, DeepSeek V4.1 Flash 91.9 percent. HumanEval+: this build 93.5, original Mistral 5 Nano 93.9, DeepSeek V4.1 Flash 92.7 percent. IFBench: this build 74.2, between Grok 4.3 with 83.3 and Qwen3.5 35B with 72.5 percent.">
</picture>

| Test | Thinking | Tasks | Solved, each pass | Average | 95 % range ¹ |
|---|---|---:|---:|---:|---:|
| GPQA Diamond (hard science questions) | high | 198 | 180 / 180 / 180 / 181 | **91.0 %** | 88 to 94 |
| HumanEval+ (programming) | low | 164 | 153 / 154 / 153 | **93.5 %** | 90 to 97 |
| IFBench (following instructions exactly) | low | 300 | 224 / 228 / 216 | **74.2 %** | 70 to 78 |
| LongBench v2, our selection (long texts) ² | low | 60 | 36 / 36 / 38 | **61.1 %** | 50 to 72 |

¹ How far the average could move with other tasks of the same kind, [how we calculate it](../tools/benchmark/README.md#what-is-in-the-folder).<br>² 60 of the shorter texts, 10,421 to 60,181 tokens long. **Not comparable with the published LongBench v2 scores,** which use all texts.

## What the comparison says

**GPQA Diamond.** The closest comparison we have: [ModelDNA](https://modeldna.ai/blog/nemochonk-nano-pound-for-pound) measured the original model at 90.4 %, also with high thinking and the randomness Mistral recommends. We get 91.0 %. **That is not better: the gap is smaller than the uncertainty.** ModelDNA does not say how many passes the value comes from, and the wording of the question can differ from ours. The value for DeepSeek V4.1 Flash comes from the same page.

In 25 of our 792 answers the server ended the thinking after 49,152 tokens. 8 of them were right, 17 wrong. With more room the result could be higher, but not above 93.2 %. (Corrected on 26 December: this page first said that the limit was never reached.)

**HumanEval+.** ModelDNA measured the original model at 93.9 %, with high thinking and the same randomness. We get 93.5 % with low thinking. DeepSeek V4.1 Flash is from there too. The test has become easy for good models: it would show serious damage, but not a small loss.

**IFBench.** We found no published score for Mistral 5 Nano. The other values come from [Artificial Analysis](https://artificialanalysis.ai/methodology/intelligence-benchmarking), read on 25 December 2026 in the [BenchLeader table](https://www.benchleader.com/benchmarks/aa_ifbench). They are a selection, the highest value in that table is 83.3. The rules are close to ours: the official IFBench code, loose mode, a prompt only counts if every instruction in it is met. They use 294 prompts and five passes, we use 300 and three. Most entries in the chart are marked with a higher thinking level than ours.

**What it does not say.** We did not run the original model ourselves, so these are different test runs, not a direct comparison. A gap within the uncertainty does not prove that two models are equal. GPQA ran with high thinking only, the other three with low thinking only.

## What is different from the original

Mistral's model card lists the precision of this model as 4 bit (MXFP4). The experts, 95 % of the values, are in this format in our model file, and this build uses them as they are. About 5 % of the values are converted from 16 to 8 bit while loading ([details](MEASUREMENTS.md#what-is-in-which-format)).

## Speed during the benchmark

With randomness the build wrote **181 tokens per second** on average over the 2.8 million tokens of the three tests with low thinking: 190 on programming, 181 on IFBench and 158 after the long texts. That is less than the 209 the same build reached on our everyday questions without randomness, among other things because the fast search for the most likely token was off with randomness. [That has changed since](MEASUREMENTS.md#with-randomness), so expect more speed now. The tasks are also different ones. Reading the long texts ran at 2,201 tokens per second.

GPQA: 174 tokens per second in the first two passes, 2.4 million tokens, counting only the time for writing. Its answers are longer, up to 49,453 tokens, and the longer the answer, the slower the writing. Nearly all of the other two passes ran at a limit of 110 W per card instead of 150, for less heat and power at night. The last pass, all of it at 110 W, wrote 157 tokens per second.

## Repeat it

The scripts, the answers (for GPQA only the results) and the calculation of the 95 % range are in [`tools/benchmark`](../tools/benchmark/README.md). You can score our answers without any MI50, or ask your own server.

## How we ran it

- Two MI50 at 150 W each (GPQA: 110 W from question 17 of the third pass on), mode `safe`, through the chat server, one request at a time.
- **Without a coding tool such as [Mistral Vibe](https://github.com/mistralai/mistral-vibe).** One question, one answer: the model could not run its own code, see the error and try again. That is on purpose. We wanted to test the model on this build, not a tool around it, and HumanEval+ and IFBench are usually run this way, so the values can be compared. With such a tool the programming score would probably be higher.
- Thinking level `low`, for GPQA `high`. Temperature 1.0, top-p 1.0, min-p 0.005, as Mistral recommends. The engine only keeps the 64 most likely tokens to choose from (top-k 64). Seeds 101, 102 and 103, for GPQA 201 to 204.
- At most 16,384 tokens of thinking and 24,576 per answer. The limit for thinking took effect in 15 of 1,572 answers. For GPQA we asked for 61,440 and 65,536, but the server lets the thinking use at most three quarters of the whole. So the real limit for thinking was 49,152. It took effect in 25 of 792 answers, on 8 of the 198 questions.
- GPQA Diamond: all 198 questions, the prompt of OpenAI's simple-evals, the order of the four choices drawn anew for each pass. The last "Answer: X" counts.
- HumanEval+: the prompt "Please provide a self-contained Python script that solves the following problem in a markdown code block:", scored with EvalPlus. A task counts if it passes the original and the additional tests.
- IFBench: the 300 single-turn prompts, scored with the official code, loose mode.
- LongBench v2: 60 tasks marked "short" with at most 200,000 characters, drawn at random with seed 22, official zero-shot prompt.

Without randomness, an earlier build ended 24 of the 524 tasks without an answer, more than half of them in an endless loop. With the settings above every task got one, and a search for repeating text found no loop in any of the 1,572 answers with low thinking.
