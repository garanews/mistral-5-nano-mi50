#!/usr/bin/env bash
# Repeats our speed test on four cards. It only measures: there is no chat server for four cards yet.
# Usage: MODELS=/path/to/models [MODE=full] tools/measure-four.sh [more .ids files]
#   safe = the cards exchange through system RAM. This is the default.
#   full = they write directly into each other's memory. Needs docs/FULL-BAR.md and docs/KERNEL-P2P.md.
set -euo pipefail
export LC_ALL=C   # awk reads "4.75" as 4 under some language settings, German for example
here=$(cd "$(dirname "$0")/.." && pwd)
build=${BUILD:-$here/build}
: "${MODELS:?set MODELS to the folder with the .gguf files}"
out=${OUT:-$PWD/measure-four-$(date +%Y%m%d-%H%M%S)}
MODE=${MODE:-safe}

. "$here/scripts/cards.sh"
check_build "$build" nemochonk-tp4
pick_cards 4 "$build/nemochonk-tp4"
clean_settings
case $MODE in
    full) export HSA_FORCE_FINE_GRAIN_PCIE=1 ;;
    safe) export QZ_TP4_RAM=1 ;;
    *) echo "MODE must be safe or full" >&2; exit 2 ;;
esac
# Copies between cards: only the copy engine of the sending card, never a kernel that reads from the other one.
# HSA_REV_COPY_DIR has to stay unset, see scripts/cards.sh.
export ROC_P2P_SDMA_SIZE=0 GPU_FORCE_BLIT_COPY_SIZE=0 QZ_TP4_MAP=0,1,2,3

set_all() { local name; for name in "$@"; do export "QZ_TP4_$name=1"; done; }
# 8-bit weights and sums, 16-bit exchange
set_all Q8 VDEC ACTQ8 HCQ8 FP4FAST GSELECT RMSSLICE BF16
# writing: fewer starts, compute while the cards exchange, a kernel sends its result itself
set_all KETTE FADEN VERBUND TEILEN GRAPH KERNE VORLADEN VORLADEN1 KOPF4 NEBENHER BEIDE ROUTER16 RUECKGABE KURZ PAARUP POST
# reading
set_all PFMAT GRUPPEN RELU_SQR_A F16 PACKED ROUTERK WY SDMA HAELFTEN INDEX4 LESEN VORQ HCEINS KACHEL8 REST16 WYINV DICHT32
export QZ_TP4_GEMM=2 QZ_TP4_STUECK=2048 QZ_TP4_PAKET=16
guessing="MTP PAAR DHEAD DHEAD4 SIEVE ZEILEN TIEFE POST2 KURZ2 PAARUP2 POST40"
ulimit -l unlimited 2>/dev/null || echo "note: could not lift the limit for locked memory (ulimit -l)" >&2

count=512
mkdir "$out"
short_name() { local name; name=$(basename "$1" .ids); echo "${name//[[:space:]]/_}"; }
measure() {     # text, mode, pass
    local name; name=$(short_name "$1")
    local log=$out/$name-$2-$3 tokens context words
    tokens=$(wc -w < "$1"); context=$(((tokens + count + 8191) / 8192 * 8192))
    (
        if [[ $2 == guessing ]]; then set_all $guessing; export QZ_TP4_EINGANG=3; else export QZ_TP4_EINGANG=1; fi
        exec "$build/nemochonk-tp4" "$MODELS/NemoChonk-Nano-95B-A7B-Preview-MXFP4.gguf" --tempo "$1" $count $context
    ) > "$log.txt" 2> "$log.log" || { echo "The program stopped. The end of $log.log:" >&2; tail -n 5 "$log.log" >&2; exit 1; }
    # A result counts only if it is complete: all the words, and the times of all steps (the first word comes from reading).
    words=$(awk -v count=$count '$1 == "OK" && $2 == "Tokens" {lines++; good = NF == count + 2; for (i = 3; i <= NF; i++) {if ($i !~ /^[0-9]+$/ || $i >= 262144) good = 0; list = list (i > 3 ? "," : "") $i}}
        END {if (lines != 1 || !good) exit 1; print list}' "$log.txt") || { echo "Not a complete result of $count words in $log.txt" >&2; exit 1; }
    awk -v text="$name" -v tokens="$tokens" -v count=$count -v mode="$2" -v sum="$(printf %s "$words" | sha256sum | cut -c1-16)" '
        $1 == "TEMPO" && ($2 == "read" || $2 == "write") {if (seen[$2]++) twice = 1; if ($5 !~ /^mean=[0-9]+([.][0-9]+)?$/ || $3 != "n=" ($2 == "read" ? tokens : count - 1)) exit 1
             split($5, part, "="); if (part[2] <= 0) exit 1; speed[$2] = 1000 / part[2]}
        END {if (twice || !speed["read"] || !speed["write"]) exit 1
             reading = "-"; if (tokens >= 1000) reading = sprintf("%.0f", speed["read"])
             printf("%-12s%8d  %-12s%13s%13.1f  %s\n", text, tokens, mode, reading, speed["write"], sum)}' "$log.log" \
        || { echo "No times in $log.log, or more than one run" >&2; exit 1; }
}
names=$(for text in "$here"/tools/prompts/{short1,log6k}.ids "$@"; do short_name "$text"; done | sort | uniq -d)
if [[ -n $names ]]; then echo "Two texts have the same name: $names" >&2; exit 2; fi
printf '%-12s%8s  %-12s%13s%13s  %s\n' prompt tokens mode 'reading t/s' 'writing t/s' words
for pass in 1 2 3; do
    for text in "$here"/tools/prompts/{short1,log6k}.ids "$@"; do
        measure "$text" no-guessing $pass; measure "$text" guessing $pass
    done
done | tee "$out/table.txt"
# Without randomness every pass has to write the same words, with and without guessing. This finds errors that come and go.
# It does not find a card or a build that is wrong in the same way every time.
awk '{key = $1; if (key in sum && sum[key] != $NF) {bad = 1; print "DIFFERENT words: " key} sum[key] = $NF} END {exit bad}' "$out/table.txt"
echo "Same words in every pass, compared with each other, not with ours. Logs in $out"
