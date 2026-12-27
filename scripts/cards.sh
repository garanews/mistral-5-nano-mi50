# Shared by start.sh, tools/measure.sh and tools/link-check.sh. Source it, do not run it.

# Only a complete, unchanged build may start, with the ROCm libraries it was built with, and it has to contain what the caller needs.
check_build() {     # folder, needed files...
    local file
    (cd "$1" && sha256sum -c --quiet BUILD.sha256) || { echo "No complete build in $1, or it or ROCm has changed since. Run scripts/build.sh." >&2; exit 2; }
    for file in "${@:2}"; do
        [[ -f $1/$file ]] && awk -v f="$file" '$2 == f {found = 1} END {exit !found}' "$1/BUILD.sha256" || { echo "$1/$file is missing or was not checked. Run scripts/build.sh without CARDS to build everything." >&2; exit 2; }
    done
    for file in amdhip64 hsa-runtime64 rocblas; do      # builds from before 27 December do not say which ROCm they belong to
        grep -q "/lib$file\.so$" "$1/BUILD.sha256" || { echo "The build in $1 does not say which ROCm libraries it was made with. Run scripts/build.sh again." >&2; exit 2; }
    done
}

# Finds the MI50s that can carry the model and picks the engine: four free cards run the four-card engine, two or
# three the two-card engine. An explicit number ("2" or "4") always wins. Sets CARDS and ROCR_VISIBLE_DEVICES.
# MODE=safe exchanges through system RAM, so the cards do not have to show all their memory over PCIe.
# Usage: pick_cards auto|2|4 [the four-card program, if the caller can use one]
pick_cards() {
    local want=$1 four_program=${2:-} limit=${POWER_LIMIT:-150} sys=${SYSFS:-/sys} d id total used free need why cap watt state
    local need2=${NEED_TWO:-30500} need4=${NEED_FOUR:-17000}        # free MiB per card
    local -a two=() four=() seen=()
    case $want in auto|2|4) ;; *) echo "The number of cards must be auto, 2 or 4." >&2; return 2 ;; esac
    if [[ ! $limit =~ ^[1-9][0-9]{1,2}$ ]] || ((limit > 300)); then echo "POWER_LIMIT must be a whole number of watts from 10 to 300." >&2; return 2; fi
    if [[ -n ${ROCR_VISIBLE_DEVICES:-} && $ROCR_VISIBLE_DEVICES != GPU-* ]]; then
        echo "ROCR_VISIBLE_DEVICES holds numbers. Use the ids from rocminfo (GPU-...), or unset it and let the script choose." >&2; return 2
    fi
    for d in "$sys"/class/drm/card*/device; do
        [[ -r $d/device && -r $d/unique_id && -r $d/mem_info_vram_total ]] || continue
        [[ -r $d/vendor && $(< "$d/vendor") == 0x1002 ]] || continue
        case $(< "$d/device") in 0x66a0|0x66a1) ;; *) continue ;; esac
        id=GPU-$(< "$d/unique_id"); total=$(< "$d/mem_info_vram_total"); used=$(< "$d/mem_info_vram_used")
        # Respect a choice made outside. Only the listed ids count.
        if [[ -n ${ROCR_VISIBLE_DEVICES:-} && ,$ROCR_VISIBLE_DEVICES, != *,$id,* ]]; then continue; fi
        free=$(((total - used) / 1048576)); state="$free MiB free"
        if ((total <= 32000000000)); then state="not a 32 GB card"
        elif [[ ${MODE:-safe} != safe && $(< "$d/mem_info_vis_vram_total") != "$total" ]]; then state="only part of the memory is visible (BAR too small for mode full, see docs/FULL-BAR.md)"
        else
            watt=
            for cap in "$d"/hwmon/hwmon*/power1_cap; do if [[ -r $cap ]]; then watt=$(< "$cap"); fi; done
            if [[ ! $watt =~ ^[1-9][0-9]*$ ]]; then echo "$id: cannot read the power limit (power1_cap). Without it nothing starts." >&2; return 2; fi
            if ((watt > limit * 1000000)); then
                echo "$id: power limit is $(((watt + 999999) / 1000000)) W, more than $limit W. Lower it on the host (docs/GUIDE.md, step 5). POWER_LIMIT only changes this check, not the card." >&2; return 2
            fi
            if ((free >= need4)); then four+=("$id"); fi
            if ((free >= need2)); then two+=("$id"); fi
        fi
        seen+=("$id: $state")
    done
    if [[ $want == auto ]]; then
        if ((${#four[@]} >= 4)) && [[ -x $four_program ]]; then CARDS=4; why="four free cards"
        elif ((${#four[@]} >= 4)); then CARDS=2; why="four free cards, but this program runs on two"
        else CARDS=2; why="${#two[@]} cards with enough free memory"; fi
    else
        CARDS=$want; why="you asked for it"
        if [[ $want == 4 && ! -x $four_program ]]; then echo "This program does not run on four cards yet." >&2; return 2; fi
    fi
    if [[ $CARDS == 4 ]]; then need=$need4; else need=$need2; four=("${two[@]}"); fi
    if ((${#four[@]} < CARDS)); then
        echo "The $CARDS-card engine needs $CARDS MI50 with $need MiB free each, found ${#four[@]}." >&2
        if ((${#seen[@]})); then printf '  %s\n' "${seen[@]}" >&2; else echo "  No MI50 found." >&2; fi
        return 2
    fi
    if [[ -n ${ROCR_VISIBLE_DEVICES:-} ]]; then      # keep the order of whoever chose the cards
        local -a sorted=()
        for id in ${ROCR_VISIBLE_DEVICES//,/ }; do
            if [[ " ${four[*]} " == *" $id "* && " ${sorted[*]} " != *" $id "* ]]; then sorted+=("$id"); fi
        done
        four=("${sorted[@]}")
    fi
    four=("${four[@]:0:CARDS}")
    ROCR_VISIBLE_DEVICES=$(IFS=,; echo "${four[*]}"); export ROCR_VISIBLE_DEVICES CARDS
    echo "Using $CARDS of ${#seen[@]} MI50 ($why): $ROCR_VISIBLE_DEVICES" >&2
}

# Nothing inherited from the shell may change the engine or how the cards exchange data.
clean_settings() {
    local name
    for name in $(compgen -e); do case $name in QZ_API_KEY_FILE) ;;
        QZ_*|HSA_*|HIP_*|ROC_*|GPU_*|AMD_*|ROCBLAS_*|DEBUG_*|GGML_*|CUDA_VISIBLE_DEVICES|LD_LIBRARY_PATH|LD_PRELOAD) unset "$name" ;; esac; done
}

# The settings both programs need.
engine_settings() {
    clean_settings
    # Both modes run the same kernels. In "full" each card writes into the other one and never reads from it.
    # In "safe" the mailboxes lie in system RAM, and no card gets an address in the other one.
    # HSA_REV_COPY_DIR has to stay unset: it would let the receiving card fetch the data, and that is a read.
    case ${MODE:-safe} in
        full) export HSA_FORCE_FINE_GRAIN_PCIE=1 ;;
        safe) export QZ_TP2_RAM=1 ;;
        *) echo "MODE must be safe or full" >&2; return 2 ;;
    esac
    export QZ_NC_PUSH=1 QZ_NC_PUSH_BF16=0 QZ_LINK=host
    export QZ_TP=2 QZ_VIRT=1 QZ_DEVICES=0,1 GPU_MAX_HW_QUEUES=4 ROCBLAS_DEVICE_MEMORY_SIZE=0
    # Everything but the experts in 8 bit, 16-bit originals freed, word table in system RAM.
    export QZ_NC_Q8_TRUNK=1 QZ_TP2_FREE_F16=1 QZ_EMB_VRAM=0 QZ_LOAD_THREADS=${THREADS:-7} QZ_NC_WALK=1
    # Writing: compute while the cards exchange, a kernel sends its result itself, the expert part in fewer starts.
    export QZ_TP2_NEBENHER=1 QZ_TP2_POST=1 QZ_TP2_KURZ=1 QZ_TP2_KETTE=23
    # Writing with one token guessed ahead: a smaller vocabulary for the guess, each of the two rows in its own groups.
    export QZ_TP2_DHEAD=1 QZ_TP2_POST2=1 QZ_TP2_ZEILEN=1 QZ_TP2_PRUEF8=1 QZ_LOAD_WIDE=1
    # The guess itself: one bit per weight finds the best rows, only those are computed in full.
    export QZ_TP2_SIEVE=1
    # A processor core that waits for a card sleeps 5 microseconds between two looks (18 W less at the wall here, at most 0.25 % slower).
    export QZ_PAUSE=5
    # Reading: 4,096 rows in two halves, one computes while the copy engine of the source card sends the other.
    export QZ_TP2_HAELFTEN=1 QZ_TP2_STUECK=4096 QZ_TP2_SDMA=1 QZ_TP2_PAKET=16 ROC_P2P_SDMA_SIZE=0
    ulimit -l unlimited 2>/dev/null || echo "note: could not lift the limit for locked memory (ulimit -l)" >&2
}
