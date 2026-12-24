#!/usr/bin/env bash
# Checks the card selection against made-up card folders. Needs no card.
set -euo pipefail
here=$(cd "$(dirname "$0")/.." && pwd); tmp=$(mktemp -d); trap 'rm -rf -- "$tmp"' EXIT; fails=0; n=0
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
mkdir "$tmp/build"; echo a > "$tmp/build/a.so"; echo b > "$tmp/build/b.so"; (cd "$tmp/build"; sha256sum a.so b.so > BUILD.sha256)
builds() {  # name, expected status, needed files...
    local rc=0; n=$((n + 1)); (check_build "$tmp/build" "${@:3}") > /dev/null 2>&1 || rc=$?
    if [[ $rc != "$2" ]]; then echo "FAIL $1: status $rc, expected $2"; fails=$((fails + 1)); fi
}
builds "complete build" 0 a.so b.so
echo c > "$tmp/build/c.so"; builds "file without a checksum" 2 a.so c.so
echo x >> "$tmp/build/b.so"; builds "changed file" 2 a.so
sed -i /b.so/d "$tmp/build/BUILD.sha256"; builds "shortened list" 2 a.so b.so; builds "file that is not needed" 0 a.so
if ((fails)); then exit 1; fi; echo "OK $n card selections and build checks, settings from outside are dropped"
