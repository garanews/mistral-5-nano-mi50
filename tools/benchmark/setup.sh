#!/bin/bash
# Fetches the public tasks and the official scoring code into one folder (about 1.5 GB). No root needed.
# Usage: tools/benchmark/setup.sh FOLDER
set -euo pipefail
DIR=${1:?usage: setup.sh FOLDER}
mkdir -p "$DIR/data" && cd "$DIR"
get() {  # sha256 file url
    [ -f "$2" ] && echo "$1  $2" | sha256sum -c --quiet 2>/dev/null && return
    curl -fL --retry 3 -o "$2.part" "$3"
    echo "$1  $2.part" | sha256sum -c --quiet || { echo "$2: not the file we used, stopping" >&2; exit 1; }
    mv "$2.part" "$2"
}
get 272720b90ac375502c8ed23cd791c2a93dfb22a911641a494da74a426c09f101 data/HumanEvalPlus.jsonl.gz https://github.com/evalplus/humanevalplus_release/releases/download/v0.1.10/HumanEvalPlus.jsonl.gz
get af43697e8791c4c149bdfd6b489d8b5412507551ac20e28a439f650b8225db63 data/MbppPlus.jsonl.gz https://github.com/evalplus/mbppplus_release/releases/download/v0.2.0/MbppPlus.jsonl.gz
get 15d61c22d92c96900b3c4948b6aeea218d3214b676a65df48e7b8555604c7fe2 data/longbench-v2.json https://huggingface.co/datasets/zai-org/LongBench-v2/resolve/2b48e494f2c7a2f0af81aae178e05c7e1dde0fe9/data.json
get 68a162252bc9ff71d5d7abca3d69bb31aac3c35f832d657a2866f2018b8a6950 data/0shot.txt https://raw.githubusercontent.com/THUDM/LongBench/2e00731f8d0bff23dc4325161044d0ed8af94c1e/prompts/0shot.txt
get 41d1213cd7a4998605a26c2798500652572007161b3a92817ba46b35befcd305 data/gpqa_diamond.csv https://openaipublic.blob.core.windows.net/simple-evals/gpqa_diamond.csv
COMMIT=36e538d6c7fd293a810c662db36f2e359f87855d
[ -d IFBench ] || git clone -q https://github.com/allenai/IFBench.git
git -C IFBench checkout -q "$COMMIT"
[ -d venv ] || python3 -m venv venv
venv/bin/pip install -q evalplus==0.3.1 absl-py==2.5.1 langdetect==1.0.9 nltk==3.10.4 immutabledict==4.3.1 emoji==2.16.0 syllapy==0.8.0
mkdir -p nltk
NLTK_DATA="$PWD/nltk" venv/bin/python -m nltk.downloader -q -d "$PWD/nltk" punkt punkt_tab stopwords averaged_perceptron_tagger_eng
echo "ready: $PWD"
