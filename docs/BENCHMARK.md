# Public benchmark

Does the speed cost quality? We ran 524 public tasks three times on two MI50, on 24 and 25 December 2026. **On the one test we can compare, we see no loss larger than the uncertainty of the test, a few points.** All 1,572 answers were complete.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="images/quality-dark.svg">
  <img src="images/quality-light.svg" width="760" alt="Bar charts. HumanEval+: this build 93.5, original Mistral 5 Nano 93.9, DeepSeek V4.1 Flash 92.7 percent. IFBench: this build 74.2, between Grok 4.3 with 83.3 and Qwen3.5 35B with 72.5 percent.">
</picture>

| Test | Tasks | Solved, three passes | Average | 95 % range ¹ |
|---|---:|---:|---:|---:|
| HumanEval+ (programming) | 164 | 153 / 154 / 153 | **93.5 %** | 90 to 97 |
| IFBench (following instructions exactly) | 300 | 224 / 228 / 216 | **74.2 %** | 70 to 78 |
| LongBench v2, our selection (long texts) ² | 60 | 36 / 36 / 38 | **61.1 %** | 50 to 72 |

¹ How far the average could move with other tasks of the same kind, [how we calculate it](../tools/benchmark/README.md#what-is-in-the-folder).<br>² 60 of the shorter texts, 10,421 to 60,181 tokens long. **Not comparable with the published LongBench v2 scores,** which use all texts.

## What the comparison says

**HumanEval+.** [ModelDNA](https://modeldna.ai/blog/nemochonk-nano-pound-for-pound) measured the original model at 93.9 %, with high thinking and the same randomness. We get 93.5 % with low thinking. The value for DeepSeek V4.1 Flash comes from the same page. The test has become easy for good models: it would show serious damage, but not a small loss.

**IFBench.** We found no published score for Mistral 5 Nano. The other values come from [Artificial Analysis](https://artificialanalysis.ai/methodology/intelligence-benchmarking), read on 25 December 2026 in the [BenchLeader table](https://www.benchleader.com/benchmarks/aa_ifbench). They are a selection, the highest value in that table is 83.3. The rules are close to ours: the official IFBench code, loose mode, a prompt only counts if every instruction in it is met. They use 294 prompts and five passes, we use 300 and three. Most entries in the chart are marked with a higher thinking level than ours.

**What it does not say.** We did not run the original model ourselves, so these are different test runs, not a direct comparison. A gap within the uncertainty does not prove that two models are equal. We only tested low thinking.

## What is different from the original

Mistral's model card lists the precision of this model as 4 bit (MXFP4). The experts, 95 % of the values, are in this format in our model file, and this build uses them as they are. About 5 % of the values are converted from 16 to 8 bit while loading ([details](MEASUREMENTS.md#what-is-in-which-format)).

## Speed during the benchmark

With randomness the build wrote **181 tokens per second** on average over 2.8 million tokens: 190 on programming, 181 on IFBench and 158 after the long texts. That is less than the 209 of our everyday questions without randomness, among other things because the fast search for the most likely token is then off. The tasks are also different ones. Reading the long texts ran at 2,201 tokens per second.

## Repeat it

The scripts, the answers and the calculation of the 95 % range are in [`tools/benchmark`](../tools/benchmark/README.md). You can score our answers without any MI50, or ask your own server.

## How we ran it

- Two MI50 at 150 W each, mode `safe`, through the chat server, one request at a time.
- **Without a coding tool such as [Mistral Vibe](https://github.com/mistralai/mistral-vibe).** One question, one answer: the model could not run its own code, see the error and try again. That is on purpose. We wanted to test the model on this build, not a tool around it, and HumanEval+ and IFBench are usually run this way, so the values can be compared. With such a tool the programming score would probably be higher.
- Thinking level `low`, temperature 1.0, top-p 1.0, min-p 0.005, as Mistral recommends. The engine only keeps the 64 most likely tokens to choose from (top-k 64). Seeds 101, 102 and 103.
- At most 16,384 tokens of thinking and 24,576 per answer. The limit for thinking took effect in 15 of 1,572 answers.
- HumanEval+: the prompt "Please provide a self-contained Python script that solves the following problem in a markdown code block:", scored with EvalPlus. A task counts if it passes the original and the additional tests.
- IFBench: the 300 single-turn prompts, scored with the official code, loose mode.
- LongBench v2: 60 tasks marked "short" with at most 200,000 characters, drawn at random with seed 22, official zero-shot prompt.

Without randomness, an earlier build ended 24 of the 524 tasks without an answer, more than half of them in an endless loop. With the settings above every task got one, and a search for repeating text found no loop in any of the 1,572 answers.
