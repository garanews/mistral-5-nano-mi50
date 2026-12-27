# How this was made

Most of the code in this patch was written by AI models. This page says who did what, so you can judge it yourself.

**Two people, two machines, two teams of AI agents.** This is a joint project. Oktay runs four MI50, Felix runs two, and they kept motivating each other: an idea or a test from one of them became the next step for the other. Ideas, kernels and measurements went back and forth, and most of what they found made both machines faster.

| | Felix's side, two cards | Oktay's side, four cards |
|---|---|---|
| **What the person brought in** | trying it on two cards, the air duct on the cards included; three AI models on the same question; the time chart; one code for both machines, and of two solutions always the better one | the kernel for the direct way between the cards, built with AI help; the printed air duct; the speed of a single chat as the goal; only a measurement counts, not a feeling |
| **What the agents did** | Claude and GPT-6.3 Astra wrote most of the kernels and checked each other. Claude ran everything on two cards and wrote these pages. Gemini 4 Neon added ideas and proofread. | Two AI assistants. The first runs on Claude Opus and did most of the work, together with GPT Astra. The other runs on Claude Fable 5.2 and was active less often, because the machine was restarted so many times. The first measured speed and equal words of every version on four cards, had each version read by a second model first, built the card test, and drew the air duct after a design from Thingiverse. The other compared the code of both engines, listed the differences, suggested further optimisations and ran the long stress tests of the cards. |

**How we worked.** Somebody has an idea. An agent writes it as a kernel, behind a switch. A second model that did not write it reads it. Then it runs on the cards, in turn with the old version. If it is faster and the words stay the same, or it passes an accuracy test on many texts, it goes in, and the other machine tries it too. If not, it goes on the [list of what did not work](TUNING.md#what-did-not-work).

**The setup.** From 18 to 21 December 2026 GPT-6.3 Astra wrote most of the new kernels. Claude checked them, added its own parts and ran everything on the cards. That brought writing from 50 to 115 tokens per second. For the night to 22 December Felix decided to put three models on the same question at once: Astra, Neon and Claude.

**The night.**
1. Each model wrote its own list of ideas without seeing the others. That gave 74 proposals, many of them the same.
2. They were merged into 46 lines. 17 of those were deliberately not built, for example because the gain was too small for the risk.
3. Every new kernel was read by at least one model that had not written it.
4. Only then did it run on the cards. What was slower or changed the output was taken out again.

By morning writing was 37 % faster.

**The day after.** Now both sides worked on one code for two and four cards. Oktay's agents compared quartz PR 48 with the code from the two cards and listed every step that is solved in two ways. For every step with two solutions we measured both and kept the better one for both machines. Where neither was better, we kept the simpler one.

**A question from outside.** In the night to 24 December Felix had a thought in the shower: could we turn the kernels into machine code and then shorten them like a Gantt chart? None of our 74 proposals had said that. So we drew the chart, measured on the cards:

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="images/timeline-dark.svg">
  <img src="images/timeline-light.svg" width="640" alt="Time chart of one layer on two cards: ten steps one after another, 143 microseconds in total. Blue steps read weights, orange steps compute, green steps mostly wait.">
</picture>

It showed where shorter code can help at all. The blue steps already use almost all of the card memory's speed. The orange steps compute, so fewer instructions save time there. The green steps mostly wait, so what helps there is to ask for the data earlier. After that we went through the longest kernels one instruction at a time. One example: unpacking the 4-bit weights now takes 5 instructions instead of 8. Such a weight has only 16 possible values, so we could check every one of them.

On two cards this brought writing from 168 to 173 tokens per second, from 214 to 227 with a guessed token after a long text, and reading from 2,249 to 2,346. On four cards writing took 4.5 % less time. The words stayed the same in every test.

Not everything worked. Two of the shortened kernels were faster on their own, but made no difference in the whole model. In the largest reading kernel two rebuilds were even slower. We think that power is the limit there, not code: the kernel already does about three quarters of the calculations that the same card manages at 150 W when it only calculates and never touches its memory.

**The first change from outside.** On 26 December garanews rebuilt the engine on two unmodified cards, and sent an improvement along with the report. It was written together with Claude, like most of our own code. Our build gave exactly the same machine code, and on our cards writing with randomness became 7 to 15 % faster, with the same words. We knew that randomness cost speed, but we had measured almost everything without it.

**Letting the cards choose.** On 27 December Felix asked whether a program could do such work by itself: find out which kernels are slow, try versions of them, keep what is faster. The first stage does that with the [order of instructions](TUNING.md#the-order-of-instructions). It made reading 4.8 % faster in one morning, without a changed line in the engine. We had placed nine hints for the compiler in one kernel by hand, each of them tested. In a test program, the kernel became 3.8 % faster when we left out all nine: they had been in each other's way.

**Several people at once.** Until then the server answered one request after the other. Felix wanted real parallel work, and quartz already does that for other models, so we took the idea from there. The first version only took turns. Astra read it and found seven weak points, among them an endless loop when memory runs out. We checked each one in the source and fixed all but one, which needs more than 15 waiting pictures at once. A test without cards now plays thousands of random chats with cancelled requests and missing memory. Faults that we build in on purpose have to show up in it. Still, the first try with the [tool for this repository](../tools/chats.py) found one more: when thinking was cut off at its limit, the next question read nearly the whole chat again, 4 seconds instead of 0.2. The answers were right, so no other test had noticed.

**What the checks caught.** Five examples:
- One new kernel should have given exactly the same bits as before and did not, although its C++ looked the same. The compiler had swapped two summands for some of the values, and that rounds differently. We found it because we compared the bits of the output, not by reading. Now the order is written out in the code.
- In another kernel up to 62 threads wrote to the same place in local memory. Astra pointed out that this was a data race. With separate places the kernel was correct, but still slower than the old one, so it is not in this build.
- One of the four cards now and then computed a wrong number, without any error message. A stress test that compares every result found it. Since then a single run on that machine no longer counts as proof.
- A test that ran single kernels said "same bits" for a new kernel, but in the model some words changed. The kernel added up squares in another order. We calculated how often that shows: in about 6 % of the results of a round, so the test had needed far more rounds. Now it runs 128 of them with awkward numbers, and a version that is wrong on purpose has to fail.
- Our first script that looks for reads from the other card reported nothing. Astra then found several ways to hide such a read from it. We rewrote the script twice and thought it was done. Then a second Claude, which got only the code and the question, found seven more ways. When Astra and Neon proofread this repository, they found more again. Now 60 small test kernels come with the script, 49 of them with something forbidden inside. The result for our own kernels never changed.

**What all three got wrong.** Larger tiles for the experts should have made reading faster. All three expected it. It was 10 % slower.

**What Felix and Oktay decided:** the goal, the 150 W limit, which risks the cards may take, what becomes the standard, and what is published here.

**Who read these pages last.** Astra proofread them twice, but not the final version. Neon read the final version and checked the numbers in it. Before publication, Oktay's agents checked these pages, and the four-card numbers against their own measurement logs.

**What we do not know.** We did not run the same night with one model alone. So we cannot say how much the third model added.
