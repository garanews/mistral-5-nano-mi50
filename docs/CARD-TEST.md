# Card test

**Nice to know if you use old cards:** an MI50 can give a wrong number now and then, without an error message and without a crash. One of the four cards in Oktay's machine does. This page says how we found it and what it means for our results. The guide links to it in [step 13](GUIDE.md#13-test-each-card-for-wrong-results).

## How the test works

llama.cpp runs on one card alone, for two hours. It answers the same four fixed prompts again and again, without randomness: two short ones and two with about 3,200 tokens. Every answer is compared with the first one, both the words and the probabilities behind them. Apart from the one card below, all cards we tested gave exactly the same numbers every time.

We used llama.cpp b13154 with [Qwen4-35B-A3B, UD-Q4_K_XL](https://huggingface.co/unsloth/Qwen4-35B-A3B-GGUF/tree/main/UD-Q4_K_XL), 128 tokens per answer and a limit of 150 W. The cards reached 77 to 84 °C, so a watchdog has to run next to it. All four cards had the VBIOS 113-D1631700-111; we have not run the test on a card with its original firmware.

**The test program is not in this repository yet.** Ours has fixed paths and private texts in it. A version for other machines is being tested and will follow.

## What we found

| Card in Oktay's machine | Comparisons | Mismatches |
|---|---:|---:|
| A | 1,784 | 14 |
| B | 3,360 | 0 |
| C | 1,676 | 0 |
| D | 1,685 | 0 |

- **You may not notice it.** Often the words stay the same and only the numbers behind them differ. The memory error counters did not move.
- **It is rare and irregular.** Once 47 minutes passed between two mismatches. Later card A ran for about three hours without one, but after a restart the errors were back. So a short clean run proves nothing.
- **No setting we tried has fixed it so far.** We are now swapping card A with another one, to see whether the error moves with the card or stays with the slot. The later runs are not in the table.
- **Our results:** we repeated 18 long answers on four cards, with every card in another role. All came out word for word the same, so we found no effect on our results. A rare single error is still possible. Felix's two cards have not run this two-hour test yet.

## What you can do

- Run the [quick check from the guide](GUIDE.md#13-test-each-card-for-wrong-results). It shows whether your cards repeat the same words.
- If a card gives different results, do not use it for anything that matters. Test a second card in the same machine too: if both differ, the cause may be somewhere else.
- Two clean hours are a good sign, not a proof. The test compares a card only with itself and leaves about 9 GiB of its memory untested.
