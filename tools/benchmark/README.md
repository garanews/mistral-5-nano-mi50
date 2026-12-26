# Repeat the benchmark

The scripts behind [the benchmark page](../../docs/BENCHMARK.md), and the answers it is based on. You can score our answers without any MI50.

```bash
tools/benchmark/setup.sh ~/benchmark                                  # tasks and official scoring code, about 1.5 GB, no root
tools/benchmark/score.py ~/benchmark tools/benchmark/answers/low-10?.jsonl.gz
tools/benchmark/score.py ~/benchmark tools/benchmark/answers/gpqa-high-20?.jsonl.gz      # results only, see below
```

**HumanEval+ runs programs that a model wrote.** `score.py` runs them in a sandbox without network and without your files. It needs bubblewrap (`sudo apt install bubblewrap python3-venv git curl`) and stops if that is missing.

Expected, the same numbers as on the page:

```
HumanEval+               153 / 154 / 153 of 164   average 93.5 %   95 % range 89.6 to 96.7
IFBench                  224 / 228 / 216 of 300   average 74.2 %   95 % range 70.0 to 78.4
LongBench v2, 60 texts   36 / 36 / 38 of 60   average 61.1 %   95 % range 50.0 to 72.2
1572 answers, 0 empty, 0 cut off
2,846,674 tokens written at 180.9 per second

GPQA Diamond             180 / 180 / 180 / 181 of 198   average 91.0 %   95 % range 87.5 to 94.2
792 answers, 0 empty, 0 cut off
4,925,738 tokens written at 165.3 per second
```

## Ask your own server

With the chat server running, one pass per seed, about 100 minutes each:

```bash
for seed in 101 102 103; do tools/benchmark/ask.py ~/benchmark pass-$seed.jsonl --seed $seed; done
tools/benchmark/score.py ~/benchmark pass-101.jsonl pass-102.jsonl pass-103.jsonl
```

GPQA Diamond as we ran it, about two hours per seed:

```bash
for seed in 201 202 203 204; do tools/benchmark/ask.py ~/benchmark gpqa-$seed.jsonl --seed $seed --tests gpqa --effort high --thinking 61440 --limit 65536; done
```

Our server keeps a quarter of `--limit` for the part after the thinking, so with these numbers the thinking ended at 49,152 tokens at the latest, not at 61,440. For the full 61,440 use `--limit 81920`.

If it stops in between, start it again with the same file and it continues. `--first 5` tries only five tasks of each test. **Watch the temperatures,** as in [the guide](../../docs/GUIDE.md): this is hours of full load.

Your answers will not be the same words as ours: they are drawn at random, and a different build can round differently. Compare the scores, not the texts.

`ask.py` works with any server that speaks the OpenAI chat format and accepts `min_p`, `reasoning_effort` and `reasoning_budget_tokens`. A server that ignores the last one has no limit for thinking.

## What is in the folder

| File | What it does |
|---|---|
| `setup.sh` | fetches the tasks and the scoring code in fixed versions and checks their SHA-256 |
| `ask.py` | sends the tasks, one at a time, and saves every answer |
| `score.py` | scores with [EvalPlus](https://github.com/evalplus/evalplus) and the official [IFBench](https://github.com/allenai/IFBench) code, and calculates average and 95 % range |
| `answers/low-…` | our three passes, 1,572 answers: text, token counts, times, and whether the limit for thinking took effect. For 15 of them only the result, see below |
| `answers/gpqa-high-…` | our four passes over GPQA Diamond, 792 answers: only solved or not, token counts and times |

**How the 95 % range is calculated:** for each task we take how often it was solved in the passes. Then we draw as many tasks as the test has, with repetition, 5,000 times. The range covers the middle 95 % of these averages. Several passes of one task do not count as several independent tasks.

**What is missing on purpose:** the texts of the tasks (`setup.sh` fetches them from their owners) and what the model thought before each answer. The answers can repeat parts of a task.

**We left out the text of 15 answers:** IFBench tasks 3, 78, 92, 150 and 160, in all three passes. Some IFBench tasks come from real chats. These could contain details about real people or companies, or are not something we want to spread. For them the files only say whether the task was solved (`solved`), and `score.py` uses that.

We ran the tests with an earlier version of these scripts. The published version asks the same 524 questions, word for word, and gives the same scores for our answers.

**GPQA Diamond: no questions and no answers here.** Its authors ask people not to put the questions on the web in plain text, so that they do not end up in training data. Answers repeat parts of the questions, so we only publish which task was solved. This means you can check our calculation, but not our scoring. **Please do not publish answers to it either.**

The tasks belong to their authors: [HumanEval+](https://github.com/evalplus/evalplus) (Apache 2.0, HumanEval itself MIT), [IFBench](https://github.com/allenai/IFBench) (code Apache 2.0, data ODC-BY 1.0), [LongBench v2](https://huggingface.co/datasets/zai-org/LongBench-v2) (Apache 2.0), [GPQA](https://github.com/idavidrein/gpqa) (data CC BY 4.0, `setup.sh` fetches the copy of OpenAI's [simple-evals](https://github.com/openai/simple-evals)).
