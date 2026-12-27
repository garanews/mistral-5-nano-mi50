#!/usr/bin/env bash
# Repeats our speed test and compares the words with ours. Two cards.
# Usage: MODELS=/path/to/models [MODE=full] tools/measure.sh [more .ids files]      default: MODE=safe
# Stop the chat server first: both programs need all the memory of the cards. Takes about five minutes.
set -euo pipefail
export LC_ALL=C   # awk reads "4.75" as 4 under some language settings, German for example
here=$(cd "$(dirname "$0")/.." && pwd)
build=${BUILD:-$here/build}
: "${MODELS:?set MODELS to the folder with the .gguf files}"
out=${OUT:-$PWD/measure-$(date +%Y%m%d-%H%M%S)}

. "$here/scripts/cards.sh"
check_build "$build" nemochonk-tp2
pick_cards 2
engine_settings

# The same set of kernels as in the server, see "standard" in nc_host.h.
kernels=+pf8+packed+woq8+wyscan+fp4fast+argmax64+rmsslice+uppair+vup+vdown+vgemv+vdec+actq8+gselect+hcq8+vup2+vdownlds+topkpos+ends+rbf16+pfmat+wyinv
sets=
for i in 1 2 3; do sets+=,no-guessing-$i:111111111000001110$kernels,guessing-$i:111111111111011110$kernels+dhead+sieve; done
export QZ_TP2_VARIANTS=${sets#,}

"$build/nemochonk-tp2" "$MODELS/NemoChonk-Nano-95B-A7B-Preview-MXFP4.gguf" "$here"/tools/prompts/*.ids "$@" 256 > "$out.jsonl" 2> "$out.log" \
    || { echo "The program stopped. The end of $out.log:" >&2; tail -n 5 "$out.log" >&2; exit 1; }
python3 -I "$here/tools/table.py" "$out.jsonl" "$here/tools/prompts/expected.txt"
