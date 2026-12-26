#!/usr/bin/env bash
# Starts the chat server (OpenAI-compatible). Usage: MODELS=/path/to/models scripts/start.sh [--cards 2] [safe|full]
#   safe  the cards exchange their results through system RAM. Made to run without flashing and without a special kernel (not yet run on unmodified cards).
#   full  each card writes directly into the other one. Needs other firmware and another kernel (docs/FULL-BAR.md), brings about 1 % with two cards.
# It finds the free MI50s by itself and says which ones it takes. To choose them: ROCR_VISIBLE_DEVICES=GPU-<id>,GPU-<id>
set -euo pipefail
here=$(cd "$(dirname "$0")/.." && pwd)
build=${BUILD:-$here/build}; cards=auto; MODE=safe
while (($#)); do case $1 in --cards) cards=${2:-}; shift; shift || true ;; --cards=*) cards=${1#*=}; shift ;; *) MODE=$1; shift ;; esac; done
: "${MODELS:?set MODELS to the folder with the .gguf files}"
model=$MODELS/NemoChonk-Nano-95B-A7B-Preview-MXFP4.gguf
if [[ ! -f $model ]]; then echo "The model is missing: $model" >&2; exit 2; fi
case $MODE in safe|full) ;; *) echo "The mode must be safe or full." >&2; exit 2 ;; esac
echo "Mode $MODE" >&2
kernels=${KERNELS:-standard}      # KERNELS=plain: the original kernels, only slower
case $kernels in standard|plain) ;; *) echo "KERNELS must be standard or plain." >&2; exit 2 ;; esac
host=${LISTEN:-127.0.0.1}
limit=${THINK_LIMIT:-8192}
if [[ ! $limit =~ ^(-1|[0-9]+)$ ]]; then echo "THINK_LIMIT must be a number of tokens, or -1 for no limit." >&2; exit 2; fi
if [[ $host != 127.0.0.1 && -z ${QZ_API_KEY_FILE:-} ]]; then echo "Set QZ_API_KEY_FILE before you open the server to a network." >&2; exit 2; fi

. "$here/scripts/cards.sh"
check_build "$build" libquartz-nano.so server/{quartz_server,dialects,quartz_trace}.py
python=${PYTHON:-python3}
if ! "$python" -c 'import jinja2' 2>/dev/null; then echo "$python has no jinja2, which the chat server needs. Install it, or set PYTHON to a Python that has it." >&2; exit 2; fi
pick_cards "$cards"      # the chat server runs on two cards; the four-card engine is a program for measuring so far
engine_settings
# RAM_MIB: system RAM for the conversations that are not on the cards (for example 32768). 0 switches it off.
if [[ ! ${RAM_MIB:-0} =~ ^[0-9]+$ ]]; then echo "RAM_MIB must be a number of MiB." >&2; exit 2; fi
if ((${RAM_MIB:-0} > 0)); then export QZ_NANO_RAM_MIB=$RAM_MIB; fi
if [[ ${KEEP_MODEL_IN_RAM:-0} == 1 ]]; then export QZ_KEEP_PAGECACHE=1; fi      # faster restart from a slow disk, needs 60 GB of free RAM
if [[ -n ${MODEL_ID:-} ]]; then export QZ_MODEL_ID=$MODEL_ID; fi      # the name that /v1/models shows
# No restart after a card error: a hung card needs a person, not a second try.
export QZ_START_RETRIES=0 QZ_RUN_RESTARTS=0
# QZ_TP2_STAND: the accepted set of kernels, BF16 packets between the cards, one token guessed ahead.
export QZ_TP2_STAND=1111111111110111 QZ_TP2_TRIAL=$kernels QZ_TP2_EXTRA_ROWS=16384
# Thinking stops after this many tokens and the answer begins. A request can set its own limit with reasoning_budget_tokens.
export QZ_THINK_BUDGET=$limit

pictures=(); projector=$MODELS/mmproj-NemoChonk-Nano-95B-A7B-Preview-BF16.gguf
if [[ -f $build/libnano-image.so && -f $projector ]]; then
    check_build "$build" libnano-image.so
    pictures=(--mmproj "$projector")
    export QZ_IMAGE_LIB=$build/libnano-image.so QZ_IMAGE_GPU=1 QZ_IMAGE_HOME=1 QZ_IMAGE_SPLIT=2 QZ_IMAGE_WAY=1 QZ_IMAGE_STRIP=256
    export QZ_IMAGE_TOKENS=1024 QZ_IMAGE_TOKENS_HIGH=1800 QZ_IMAGE_THREADS=${THREADS:-7} QZ_IMAGE_THINK_BUDGET=1000
fi
exec "$python" "$build/server/quartz_server.py" --lib "$build/libquartz-nano.so" \
    --model "$model" "${pictures[@]}" \
    --host "$host" --port "${PORT:-8096}" --max-ctx "${CONTEXT:-196608}" \
    --temp "${TEMPERATURE:-1.0}" --top-k 64 --top-p 1.0 --min-p 0.005
