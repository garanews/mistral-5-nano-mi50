#!/usr/bin/env bash
# Build a private copy and run it once. Never start an unchecked binary.
set -euo pipefail
export LC_ALL=C   # awk reads "4.75" as 4 under some language settings, German for example
tmp=
reason="Use tools/link-check.sh [--self-test]"
code=2
finish() {
    if [[ -n $tmp ]]; then rm -rf -- "$tmp" || true; fi
    if [[ -n $reason ]]; then echo "FAIL $reason"; exit "$code"; fi
}
trap finish EXIT
if (( $# > 1 )) || [[ $# == 1 && $1 != --self-test ]]; then exit 2; fi
here=$(cd "$(dirname "$0")" && pwd -P)
reason="Check card count, power limits and full BAR access."
source "$here/../scripts/cards.sh"
MODE=full   # this tests the direct way
pick_cards auto "${BASH_SOURCE[0]}"     # four cards if four are free, else two
echo "Power and BAR checks OK"

reason="Check ROCM_PATH and install the gfx906 build tools."
rocm=${ROCM_PATH:-/opt/rocm}
if [[ -z ${ROCM_PATH:-} && -f $here/../build-rocm/rocm/.complete ]]; then rocm=$here/../build-rocm/rocm; fi     # from get-rocm.sh
rocm=$(cd "$rocm" && pwd -P)
bin=$rocm/llvm/bin
cc=$bin/clang++
if [[ ! -x $cc ]]; then
    for cc in "$bin"/clang-[0-9]*; do [[ -x $cc ]] && break; done
fi
for tool in "$cc" "$bin/llvm-objdump" "$bin/lld" "$bin/clang-offload-bundler" awk python3; do
    command -v "$tool" >/dev/null || { echo "Missing ${tool##*/}"; exit 2; }
done
tmp=$(mktemp -d)
src=$here/link-check.cpp
out=$tmp/link-check
flags=(-x hip "--rocm-path=$rocm" "--hip-path=$rocm" --offload-arch=gfx906
       -std=c++17 -O3 -fPIC -fno-strict-aliasing -pthread -I"$rocm/include")
header=$rocm/include/hip/hip_version.h
if [[ -f $header ]]; then
    version=$(awk '/^#define HIP_VERSION_MAJOR /{a=$3} /^#define HIP_VERSION_MINOR /{b=$3} /^#define HIP_VERSION_PATCH /{c=$3}
                   END{if(a && b!="" && c!="") print a"."b"."c}' "$header")
    if [[ -n $version ]]; then flags+=("--hip-version=$version"); fi
fi
"$cc" "${flags[@]}" --offload-device-only -S "$src" -o "$out.s"
"$cc" -target amdgcn-amd-amdhsa -mcpu=gfx906 -x assembler -c "$out.s" -o "$out.o"
"$bin/lld" -flavor gnu -m elf64_amdgpu --threads=2 -shared --no-undefined "$out.o" -o "$out.hsaco"

# This check has two small kernels of its own, one sends, one receives. Only their reviewed machine code may run: all
# instructions with the padding behind them, where each kernel starts and how many registers it gets.
reason="The test kernels changed. Check their machine code before using this build."
code=1
kernels() { python3 -I - "$here/../scripts/peer-kernels.py" "$@" <<'PY'
import importlib.util, sys
sys.dont_write_bytecode = True
spec = importlib.util.spec_from_file_location("kernels", sys.argv[1]); kernels = importlib.util.module_from_spec(spec); spec.loader.exec_module(kernels)
what, *files = sys.argv[2:]
if what == "code":
    total = kernels.inventory(*files)[0].split()[-1]
    print("test kernels", total)
    sys.exit(total != "3f124e8f67010f9ef99f57f0b2ca544efc004bf9ad0b6390c320bae90eb3b334")
sys.exit(kernels.objects(files[0]) != [open(files[1], "rb").read()])      # the program holds this set of kernels and no other
PY
}
kernels code "$bin/llvm-objdump" "$out.hsaco"

reason="Check the ROCm compiler and HIP libraries."
code=2
"$bin/clang-offload-bundler" -type=o -bundle-align=4096 \
    -targets=host-x86_64-unknown-linux-gnu,hipv4-amdgcn-amd-amdhsa--gfx906 \
    -input=/dev/null -input="$out.hsaco" -output="$out.hipfb"
"$cc" "${flags[@]}" --offload-host-only -Xclang -fcuda-include-gpubinary -Xclang "$out.hipfb" -c "$src" -o "$out-host.o"
"$cc" --driver-mode=g++ -pthread "$out-host.o" -L"$rocm/lib" -Wl,-rpath,"$rocm/lib" -lamdhip64 -lhsa-runtime64 -o "$out"
reason="Check how the GPU code was bundled. Do not use this build."
code=1
kernels whole "$out" "$out.hsaco"
echo "gfx906 build and kernel check OK"
reason=
clean_settings
HSA_FORCE_FINE_GRAIN_PCIE=1 "$out" "$@" || {
    rc=$?
    case $rc in
        1|2|124) exit "$rc" ;;
        126|127) code=2; reason="Check the HIP runtime and permission to run the binary." ;;
        *) reason="Check the kernel log for a process failure." ;;
    esac
}
