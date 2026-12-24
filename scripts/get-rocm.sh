#!/usr/bin/env bash
# Downloads one of AMD's nightly TheRock builds that still contains gfx906 (the MI50), checks it and unpacks it. Needs wget and tar.
# Usage: scripts/get-rocm.sh [target folder]      default: ./build-rocm. scripts/build.sh finds it there by itself.
# Nothing is installed outside the target folder.
set -euo pipefail
here=$(cd "$(dirname "$0")/.." && pwd); out=${1:-$here/build-rocm}
file=therock-dist-linux-gfx906-10.2.0a20261022.tar.gz
sum=9f2c38d6fc46b6eff6b8bfce789a1c2d58b2478b2d805ee4ab22402cce530262
mkdir -p "$out"; cd "$out"
if [[ -f rocm/.complete ]]; then echo "Already there: $out/rocm"; exit 0; fi
if [[ -e rocm ]]; then echo "$out/rocm is there but incomplete. Delete it and run this again." >&2; exit 2; fi
wget -nv -c "https://nightly.repo.amd.com/rocm/core/tarball/$file"      # -c continues an interrupted download
echo "$sum  $file" | sha256sum -c - || { echo "Wrong checksum. Delete $out/$file and run this again." >&2; exit 1; }
mkdir rocm; tar -xzf "$file" -C rocm; touch rocm/.complete; rm -f "$file"
echo "ROCm is ready in $out/rocm"
