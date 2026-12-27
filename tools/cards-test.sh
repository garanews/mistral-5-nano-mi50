#!/usr/bin/env bash
# Checks the card selection against made-up card folders. Needs no card.
set -euo pipefail
export LC_ALL=C   # awk reads "4.75" as 4 under some language settings, German for example
here=$(cd "$(dirname "$0")/.." && pwd); tmp=$(mktemp -d); trap 'rm -rf -- "$tmp"' EXIT; fails=0; n=0
unset MODE POWER_LIMIT NEED_TWO NEED_FOUR ROCR_VISIBLE_DEVICES QZ_API_KEY_FILE      # nothing from the shell may change the result
. "$here/scripts/cards.sh"
card() {    # tree number device-id free-MiB [watts] [visible bytes]
    local d=$tmp/$1/class/drm/card$2/device total=34342961152; mkdir -p "$d/hwmon/hwmon1"
    echo "${VENDOR:-0x1002}" > "$d/vendor"; echo "$3" > "$d/device"; printf '%016x\n' "$((0xabc0 + $2))" > "$d/unique_id"; echo $total > "$d/mem_info_vram_total"; echo "${6:-$total}" > "$d/mem_info_vis_vram_total"
    echo $((total - $4 * 1048576)) > "$d/mem_info_vram_used"; echo $((${5:-150} * 1000000)) > "$d/hwmon/hwmon1/power1_cap"
}
expect() {  # name, tree, wish, build, expected "cards ids" or the start of the error, [visible]
    local got; n=$((n + 1)); mkdir -p "$tmp/$2"
    got=$(unset ROCR_VISIBLE_DEVICES; if [[ -n ${6:-} ]]; then ROCR_VISIBLE_DEVICES=$6; fi
          SYSFS=$tmp/$2; if pick_cards "$3" "$tmp/$4" 2> "$tmp/err"; then echo "$CARDS $(echo "$ROCR_VISIBLE_DEVICES" | sed 's/GPU-0*abc//g')"; else head -n 1 "$tmp/err"; fi)
    if [[ $got != "$5"* ]]; then echo "FAIL $1: got '$got', expected '$5'"; fails=$((fails + 1)); fi
}
: > "$tmp/new"; chmod +x "$tmp/new"       # "old" does not exist
for i in 0 1 2 3; do card quad $i 0x66a1 32700; card busy $i 0x66a1 $((i == 1 ? 900 : 32700)); card half $i 0x66a1 $((i < 2 ? 32700 : 20000)); done
for i in 0 1; do card pair $i 0x66a1 32700; card hot $i 0x66a1 32700 225; card bar $i 0x66a1 32700 150 268435456; done; card pair 2 0x1c03 32700
for i in 0 1; do VENDOR=0x10de card maker $i 0x66a1 32700; done; card one 0 0x66a1 32700; card both 0 0x66a1 900; card both 1 0x66a1 900
expect "four free cards"          quad auto new "4 0,1,2,3"
expect "four cards, no program"    quad auto old "2 0,1"
expect "switch beats detection"   quad 2    new "2 0,1"
expect "one of four is busy"      busy auto new "2 0,2"
expect "enough for four, not two" half auto new "4 0,1,2,3"
expect "two and a foreign card"   pair auto new "2 0,1"
expect "asked for four, has two"  pair 4    new "The 4-card engine needs 4 MI50"
expect "asked for four, no program" quad 4    old "This program does not run on four cards yet"
expect "one card"                 one  auto new "The 2-card engine needs 2 MI50"
expect "both cards busy"          both auto new "The 2-card engine needs 2 MI50"
expect "same number, other maker"  maker auto new "The 2-card engine needs 2 MI50"
expect "no card"                  none auto new "The 2-card engine needs 2 MI50"
expect "power limit too high"     hot  auto new "GPU-000000000000abc0: power limit is 225 W"
for wrong in 150.9 0150 abc 9999 "150 + 100" -1; do POWER_LIMIT=$wrong expect "limit $wrong" hot auto new "POWER_LIMIT must be"; done
POWER_LIMIT=225 expect "higher limit on purpose" hot auto new "2 0,1"
MODE=full expect "small BAR, mode full" bar auto new "The 2-card engine needs 2 MI50"
expect "small BAR"                bar  auto new "2 0,1"
expect "chosen outside"           quad auto new "2 2,3" GPU-000000000000abc2,GPU-000000000000abc3
expect "chosen order is kept"     quad auto new "2 3,1" GPU-000000000000abc3,GPU-000000000000abc1
expect "chosen twice counts once" quad auto new "The 2-card engine needs 2 MI50" GPU-000000000000abc3,GPU-000000000000abc3
expect "numbers from outside"     quad auto new "ROCR_VISIBLE_DEVICES holds numbers" 0,1
expect "bad number"               quad 3    new "The number of cards must be"
left=$(export QZ_X=1 HSA_REV_COPY_DIR=1 HSA_ENABLE_PEER_SDMA=0 HIP_VISIBLE_DEVICES=0 CUDA_VISIBLE_DEVICES=0 GPU_DEVICE_ORDINAL=0 QZ_API_KEY_FILE=k ROCR_VISIBLE_DEVICES=GPU-1
       engine_settings 2> /dev/null; echo "${QZ_X-}${HSA_REV_COPY_DIR-}${HSA_ENABLE_PEER_SDMA-}${HIP_VISIBLE_DEVICES-}${CUDA_VISIBLE_DEVICES-}${GPU_DEVICE_ORDINAL-} $QZ_API_KEY_FILE $ROCR_VISIBLE_DEVICES ${HSA_FORCE_FINE_GRAIN_PCIE-} $QZ_TP2_RAM")
if [[ $left != " k GPU-1  1" ]]; then echo "FAIL settings from outside: '$left'"; fails=$((fails + 1)); fi
rocm=("$tmp"/rocm/lib{amdhip64,hsa-runtime64,rocblas}.so); mkdir "$tmp/rocm"; for file in "${rocm[@]}"; do echo r > "$file"; done
mkdir "$tmp/build"; echo a > "$tmp/build/a.so"; echo b > "$tmp/build/b.so"; (cd "$tmp/build"; sha256sum a.so b.so "${rocm[@]}" > BUILD.sha256)
builds() {  # name, expected status, needed files...
    local rc=0; n=$((n + 1)); (check_build "$tmp/build" "${@:3}") > /dev/null 2>&1 || rc=$?
    if [[ $rc != "$2" ]]; then echo "FAIL $1: status $rc, expected $2"; fails=$((fails + 1)); fi
}
builds "complete build" 0 a.so b.so
echo c > "$tmp/build/c.so"; builds "file without a checksum" 2 a.so c.so
echo x >> "$tmp/build/b.so"; builds "changed file" 2 a.so
sed -i /b.so/d "$tmp/build/BUILD.sha256"; builds "shortened list" 2 a.so b.so; builds "file that is not needed" 0 a.so
echo x >> "${rocm[2]}"; builds "another ROCm" 2 a.so
sed -i /rocblas/d "$tmp/build/BUILD.sha256"; builds "a build that does not name its ROCm" 2 a.so
echo r > "${rocm[2]}"
# measure-four.sh with a made-up program: the right settings per mode, a program that stops, words that change, output that is damaged.
mkdir "$tmp/four"; cat > "$tmp/four/nemochonk-tp4" <<'PROGRAM'
#!/usr/bin/env bash
if [[ -n ${FAKE_STOP:-} ]]; then echo "nano: made-up error" >&2; exit 1; fi
env | grep -E '^(QZ_|HSA_|ROC_|GPU_)' | sort > "$(mktemp "$FAKE_ENV/${QZ_TP4_MTP:+guessing-}run-XXXXXX")"
echo "TEMPO read n=$(wc -w < "$3") median=1 mean=${FAKE_TIME:-0.5} ms/token" >&2; echo "TEMPO write n=511 median=1 mean=5 ms/token" >&2
if [[ -n ${FAKE_TWICE:-} ]]; then echo "TEMPO write n=511 median=1 mean=6 ms/token" >&2; fi
echo "OK${FAKE_GAP:- }Tokens $(seq -s ' ' "${FAKE_COUNT:-511}") $((FAKE_WORDS ? RANDOM : ${FAKE_LAST:-7}))"
PROGRAM
chmod +x "$tmp/four/nemochonk-tp4"; (cd "$tmp/four"; sha256sum nemochonk-tp4 "${rocm[@]}" > BUILD.sha256); export FAKE_ENV=$tmp/env
# Exactly these settings and no others, so that a lost or changed one is noticed.
both="Q8 VDEC ACTQ8 HCQ8 FP4FAST GSELECT RMSSLICE BF16 KETTE FADEN VERBUND TEILEN GRAPH KERNE VORLADEN KOPF4 NEBENHER BEIDE VORLADEN1 ROUTER16 RUECKGABE PFMAT GRUPPEN RELU_SQR_A F16 PACKED ROUTERK WY SDMA HAELFTEN INDEX4 KURZ PAARUP POST LESEN VORQ HCEINS KACHEL8 REST16 WYINV DICHT32"
guessing="MTP PAAR DHEAD DHEAD4 SIEVE ZEILEN TIEFE POST2 KURZ2 PAARUP2 POST40"
settings() {    # name, kind of run, lines that differ between the modes... All six runs of this kind have to have them.
    local want file runs=("$tmp/env/$2"-??????); n=$((n + 1))
    want=$(printf 'QZ_TP4_%s=1\n' $both; printf '%s\n' ROC_P2P_SDMA_SIZE=0 GPU_FORCE_BLIT_COPY_SIZE=0 QZ_TP4_MAP=0,1,2,3 QZ_TP4_GEMM=2 QZ_TP4_STUECK=2048 QZ_TP4_PAKET=16 "${@:3}")
    if ((${#runs[@]} != 6)); then echo "FAIL settings, $1: ${#runs[@]} runs instead of 6"; fails=$((fails + 1)); fi
    for file in "${runs[@]}"; do
        if ! diff <(sort <<< "$want") <(sort "$file") > "$tmp/diff"; then echo "FAIL settings, $1:"; cat "$tmp/diff"; fails=$((fails + 1)); break; fi
    done
}
four() {    # name, expected status, text in the output, tree, settings...
    local rc=0 got; n=$((n + 1)); rm -rf "${tmp:?}/env"; mkdir "$tmp/env"
    got=$(env -u ROCR_VISIBLE_DEVICES "${@:5}" SYSFS="$tmp/$4" MODELS="$tmp" BUILD="$tmp/four" OUT="$tmp/out$n" "$here/tools/measure-four.sh" 2>&1) || rc=$?
    if [[ $rc != "$2" || $got != *"$3"* ]]; then echo "FAIL $1: status $rc, expected $2: $got"; fails=$((fails + 1)); fi
}
four "four cards, direct" 0 "Same words" quad MODE=full HSA_REV_COPY_DIR=1 QZ_TP4_FRUEH=1
settings "direct" run HSA_FORCE_FINE_GRAIN_PCIE=1 QZ_TP4_EINGANG=1
settings "direct, guessing" guessing-run HSA_FORCE_FINE_GRAIN_PCIE=1 QZ_TP4_EINGANG=3 $(printf 'QZ_TP4_%s=1 ' $guessing)
four "four cards, through RAM, the default" 0 "Same words" quad
settings "through RAM" run QZ_TP4_RAM=1 QZ_TP4_EINGANG=1
settings "through RAM, guessing" guessing-run QZ_TP4_RAM=1 QZ_TP4_EINGANG=3 $(printf 'QZ_TP4_%s=1 ' $guessing)
four "only two cards"      2 "needs 4 MI50" pair
four "the program stops"   1 "made-up error" quad FAKE_STOP=1
four "words change"        1 "DIFFERENT words" quad FAKE_WORDS=1
four "words are missing"   1 "Not a complete result" quad FAKE_COUNT=510
four "a word that does not exist" 1 "Not a complete result" quad FAKE_LAST=262144
four "two spaces, same words" 0 "Same words" quad FAKE_GAP="  "
four "two spaces, words change" 1 "DIFFERENT words" quad FAKE_GAP="  " FAKE_WORDS=1
four "two times for writing" 1 "more than one run" quad FAKE_TWICE=1
four "no time"             1 "No times in" quad FAKE_TIME=-
four "a time of zero"      1 "No times in" quad FAKE_TIME=0.00000
if ((fails)); then exit 1; fi; echo "OK $n card selections, build checks and dry runs, settings from outside are dropped"
