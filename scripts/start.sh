#!/usr/bin/env bash
# Starts the chat server (OpenAI-compatible). Usage: MODELS=/path/to/models scripts/start.sh [--cards 2] [safe|full]
#   safe  the cards exchange their results through system RAM. Runs without flashing and without a special kernel.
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
keep=${KEEP_MODEL_IN_RAM:-0}
if [[ ! $keep =~ ^[01]$ ]]; then echo "KEEP_MODEL_IN_RAM must be 0 or 1." >&2; exit 2; fi
if [[ $host != 127.0.0.1 && -z ${QZ_API_KEY_FILE:-} ]]; then echo "Set QZ_API_KEY_FILE before you open the server to a network." >&2; exit 2; fi

. "$here/scripts/cards.sh"
check_build "$build" libquartz-nano.so server/{quartz_server,dialects,quartz_trace}.py
python=${PYTHON:-python3}
if ! "$python" -c 'import sys; sys.exit(sys.version_info < (3, 8))'; then echo "$python does not run or is too old. Set PYTHON to a Python 3.8 or newer." >&2; exit 2; fi
if ! "$python" -c 'import jinja2' 2>/dev/null; then echo "$python has no jinja2, which the chat server needs. Install it, or set PYTHON to a Python that has it." >&2; exit 2; fi
pick_cards "$cards"      # the chat server runs on two cards; the four-card engine is a program for measuring so far
engine_settings
# No restart after a card error: a hung card needs a person, not a second try.
export QZ_START_RETRIES=0 QZ_RUN_RESTARTS=0
# QZ_TP2_STAND: the accepted set of kernels, BF16 packets between the cards, one token guessed ahead.
export QZ_TP2_STAND=1111111111110111 QZ_TP2_TRIAL=$kernels QZ_TP2_EXTRA_ROWS=16384
# Conversations the cards no longer hold stay in system RAM, up to this many GiB: by default a quarter of what is free now, at most 10.
memory=${CHAT_MEMORY:-$(awk '/^MemAvailable:/{g=int($2/1048576/4); print (g>10 ? 10 : g)}' /proc/meminfo)}
if [[ ! $memory =~ ^(0|[1-9][0-9]*)$ ]]; then echo "CHAT_MEMORY must be a whole number of GiB, 0 for one request after the other." >&2; exit 2; fi
if ((memory)); then export QZ_PARK_GB=$memory QZ_TP2_PAIR=1; echo "Two chats at a time, $memory GiB for waiting ones" >&2; else echo "One request after the other" >&2; fi
# For a slow disk and a lot of RAM: leave the model file in the page cache, so that the next start need not read it again.
if ((keep)); then export QZ_KEEP_PAGECACHE=1; fi
# Thinking stops after this many tokens and the answer begins. A request can set its own limit with reasoning_budget_tokens.
export QZ_THINK_BUDGET=$limit
# How long an answer may get, thinking included, when a request does not say it (max_tokens).
export QZ_MAX_TOKENS=${ANSWER_LIMIT:-16384}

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
