#!/usr/bin/env python3
"""Prints the results of measure.sh as a table. Usage: table.py FILE.jsonl [expected.txt]

The last column compares the words with ours: a checksum over the token numbers. Without randomness they should be the same.
With expected.txt it also ends with an error if a pass is missing."""
import hashlib
import json
import sys
from pathlib import Path

runs = [json.loads(line) for line in open(sys.argv[1]) if line.startswith("{")]
if not runs:
    sys.exit("no results in " + sys.argv[1])
expected = dict(line.split()[:2] for line in open(sys.argv[2]) if line.strip() and line[0] != "#") if len(sys.argv) > 2 else {}

groups = {}
for run in runs:
    groups.setdefault((Path(run["file"]).stem, run["variant"].rstrip("0123456789").rstrip("-")), []).append(run)
print(f"{'prompt':<12}{'tokens':>8}  {'mode':<14}{'passes':>7}{'reading t/s':>13}{'writing t/s':>13}  words")
different = 0
order = list(dict.fromkeys(text for text, _ in groups))
for (text, mode), passes in sorted(groups.items(), key=lambda item: order.index(item[0][0])):
    size = passes[0]["prompt_tokens"]
    reading = sum(size / run["prefill_ms"] * 1000 for run in passes) / len(passes)
    writing = sum(run["decode_steps"] / run["decode_ms"] * 1000 for run in passes) / len(passes)
    sums = {hashlib.sha256(",".join(map(str, run["token_ids"])).encode()).hexdigest()[:16] for run in passes}
    if len(sums) > 1:
        words = "DIFFERENT from pass to pass"
    elif text not in expected:
        words = next(iter(sums))
    else:
        words = "as expected" if sums == {expected[text]} else "DIFFERENT from ours"
    different += words.startswith("DIFFERENT")
    # Reading speed says nothing for a prompt of a few dozen tokens.
    print(f"{text:<12}{size:>8}  {mode:<14}{len(passes):>7}{f'{reading:.0f}' if size >= 1000 else '-':>13}{writing:>13.1f}  {words}")
if expected:        # our own test: every text, both modes, three passes each
    for text in expected:
        for mode in ("no-guessing", "guessing"):
            found = sorted(run["variant"] for run in groups.get((text, mode), []))
            if found != [f"{mode}-{i}" for i in (1, 2, 3)]:
                different += 1
                print(f"MISSING: {text}, {mode}: needs passes 1, 2 and 3, found {', '.join(found) or 'none'}")
sys.exit(different > 0)
