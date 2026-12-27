# Card test

**Nice to know if you use old cards:** an MI50 can give a wrong number now and then, without an error message and without a crash. One of the four cards in Oktay's machine does. This page says how we found it and what it means for our results. The guide links to it in [step 13](GUIDE.md#13-test-each-card-for-wrong-results).

## How the test works

llama.cpp runs on one card alone, for two hours. It answers the same four fixed prompts again and again, without randomness: two short ones and two with about 3,200 tokens. Every answer is compared with the first one, both the words and the probabilities behind them. Apart from the one card below, all cards we tested gave exactly the same numbers every time.

We used llama.cpp b13154 with [Qwen4-35B-A3B, UD-Q4_K_XL](https://huggingface.co/unsloth/Qwen4-35B-A3B-GGUF/tree/main/UD-Q4_K_XL), 128 tokens per answer and a limit of 150 W. The cards reached 77 to 84 °C, so a watchdog has to run next to it. In the runs of the table below all four cards had the VBIOS 113-D1631700-111.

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
- **The error moves with the card.** On 24 December Oktay swapped card A with another one. In its new slot card A failed again after 8 minutes, while the other card ran clean for two hours in the old slot of card A (1,689 comparisons).
- **The voltage seems to play a part.** Perhaps it is slightly too low for this one card at full clock. In the last series card A failed in all three runs at the stock voltage, after 6, 18 and 37 minutes. With 25 mV more it ran clean in all three runs: one hour and twice two hours, 4,682 comparisons, two separate boots. 12.5 mV more was not enough. With its original VBIOS (113-D1631711-100) it also ran clean twice for two hours (3,232 comparisons, two boots), but 4 to 9 % slower, and we do not know why it is clean there.
- **This is one card and one test,** so the cause is still open. The runs from the swap on are not in the table.
- **Our results:** we repeated 18 long answers on four cards, with every card in another role. All came out word for word the same, so we found no effect on our results. We compared the words, not every number behind them. A rare single error is still possible. Felix's two cards have not run this two-hour test yet.

## What you can do

- Run the [quick check from the guide](GUIDE.md#13-test-each-card-for-wrong-results). It shows whether your cards repeat the same words. It runs both together, so it does not tell you which one is wrong.
- If a card gives different results, do not use it for anything that matters. Test a second card in the same machine too: if both differ, the cause may be somewhere else.
- **Do not raise the voltage or flash another VBIOS to repair such a card.** What we describe above were experiments on one card. Nothing shows that you can trust it afterwards.
- Two clean hours are a good sign, not a proof. The test compares a card only with itself and leaves about 9 GiB of its memory untested.
