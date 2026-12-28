# Settings and checks

The way from the bare cards to the first answer is in the [guide](GUIDE.md). This page is for looking things up.

## Starting

```bash
MODELS=/path/to/models scripts/start.sh safe      # the cards exchange data through system RAM (this is also the default)
MODELS=/path/to/models scripts/start.sh full      # each card writes directly into the other one, needs other firmware and another kernel
```

Both modes gave the same words in every run, and on our cards `full` is about 1 % faster, compared with unmodified cards probably about 4 %: [MEASUREMENTS](MEASUREMENTS.md#two-ways-between-the-cards). Only the place of the mailboxes differs: in system RAM, or in the memory of the card that receives. `full` needs [all 32 GB visible](FULL-BAR.md) and [another kernel](KERNEL-P2P.md). `safe` needs neither. We could not test that ourselves, but [the first rebuild](https://github.com/mi50-lab/mistral-5-nano-mi50/issues/1) ran on unmodified cards with a stock kernel.

The script looks for free MI50s itself, picks two and prints which ones. To choose them yourself, list their ids with `for f in /sys/class/drm/card*/device/unique_id; do echo "GPU-$(cat $f)"; done` and put two of them in front: `MODELS=$HOME/models ROCR_VISIBLE_DEVICES=GPU-<id>,GPU-<id> scripts/start.sh safe`. The chat server always uses two cards, also when four are free.

## Settings

| Variable | Default | |
|---|---|---|
| `CONTEXT` | 196608 | context length in tokens |
| `CHAT_MEMORY` | a quarter of the free RAM, at most 10 | GiB of system RAM for chats that the cards do not hold right now. `0` turns this off: one request after the other, and a chat is read again when another one was in between |
| `ANSWER_LIMIT` | 16384 | how long an answer may get, thinking included, when a request names no `max_tokens` |
| `KERNELS` | standard | `plain` starts the original kernels from the same build. It still guesses one token ahead, only slower |
| `PORT` | 8096 | |
| `LISTEN` | 127.0.0.1 | another address opens the server to your network and needs `QZ_API_KEY_FILE`, a file with a key |
| `TEMPERATURE` | 1.0 | |
| `THINK_LIMIT` | 8192 | thinking stops after this many tokens and the answer begins. `-1` means no limit, `0` no thinking. Questions with pictures stop at 1,000. A single request can set its own limit with `reasoning_budget_tokens`, also with pictures. With a limit set, the thinking gets at most three quarters of the longest answer allowed (`max_tokens`), so that something is left for the answer itself |
| `POWER_LIMIT` | 150 | the highest limit in watts that `start.sh` accepts. It does not set the limit. Our cooling is made for 150 W |
| `PYTHON` | python3 | another Python for the chat server, for example from a virtual environment. It has to be Python 3.8 or newer with `jinja2` |
| `KEEP_MODEL_IN_RAM` | 0 | `1` lets the system keep the model file in its page cache after loading. This can speed up restarts on slow disks. The whole file takes about 60 GB of free RAM, a part of it may also help. We have not measured it. The hint came from [garanews](https://github.com/mi50-lab/mistral-5-nano-mi50/issues/1) |
| `THREADS` | 7 | for loading and for pictures |

## How we check that no card reads from the other

In mode `full` some kernels get an address in the other card's memory. They may only store there. `scripts/only-stores.py` reads the compiler's intermediate code and follows every address in the other card from the kernel arguments through all calculations. It accepts calculating with such an address and storing to it, and reports what else it finds. With `--self-test` it follows an address in the own card instead, which is read on purpose, and has to complain. For our build it followed all 50 kernels for two cards (the build script counts 51, one of them is compiled twice) and all 190 for four (9 of them never use the address, 4 are helper functions), and reported none. `tools/only-stores-test.py` runs it on 60 small made-up kernels, 49 of them with a hidden read or something else it must not accept. The script is there to catch our own mistakes and surprises from the compiler. It is no protection against somebody who hides a read on purpose. Two limits remain. A plain pointer such as `float *` does not say which card it points into, so the script takes it for the own card. It recognises our mailboxes by their types. And addresses can lie in memory: exactly one kernel loads some from there, and we read in the source that they all belong to its own card. Any other kernel that does this is reported. The build does not run this script. It compares the finished machine code with the version for which we ran it: all instructions with the padding behind them, where each kernel starts, its register counts and its stack size. It does not cover tables of constants. What a kernel is given is decided by the host part of the program, which the build makes from the same fixed source. If your compiler produces other machine code, this is the place to start. Please look at the result yourself before you replace a list.

## After any card error

Stop the server, even if it still answers. Do not start it again. Look into the kernel log first, and switch the machine off completely if a card no longer responds.

**Exception:** after a flash with an unclear result, leave the power and the fans on and read [step 6d there](FULL-BAR.md).

## Repeat our measurements

**Everyday questions,** with the chat server running, about four minutes:
```bash
tools/everyday.py
```

**Speed and the same words.** Stop the chat server first, both programs need all the memory of the cards. Three passes, 256 tokens each, with and without guessing:
```bash
MODELS=/path/to/models tools/measure.sh                 # mode safe
MODE=full MODELS=/path/to/models tools/measure.sh       # with direct writes
```

The last column says whether your cards wrote the same words as ours. Without randomness they should, so this is also a test of your build and your cards.

`tools/prompts` holds the texts as token numbers, chat template included: four short questions (two German, two English) and two invented operating logs in German with 6,099 and 14,023 tokens. The raw results stay in a `.jsonl` file next to a log.
