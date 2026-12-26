#!/usr/bin/env bash
# Builds quartz for Mistral 5 Nano on two or four MI50, from pinned sources. Needs ROCm (clang, lld, rocBLAS), git, cmake, g++, binutils.
# Usage: scripts/build.sh [target folder]      default: ./build, has to be empty or from an earlier run of this script
#   CARDS=2 builds only for two cards, CARDS=4 only for four. PICTURES=0 leaves the picture reader out.
# No card is touched. Nothing is installed outside the target folder.
set -euo pipefail
here=$(cd "$(dirname "$0")/.." && pwd)
out=${1:-$here/build}
cards=${CARDS:-both}; case $cards in 2|4|both) ;; *) echo "CARDS must be 2, 4 or both." >&2; exit 2 ;; esac
mkdir -p "$out"; out=$(cd "$out" && pwd -P)
if [[ ! -f $out/.mistral-mi50-build && -n $(ls -A "$out") ]]; then
    echo "$out is not empty and was not made by this script. Choose an empty folder." >&2; exit 2
fi
touch "$out/.mistral-mi50-build"
exec 9>"$out/.lock"; flock -n 9 || { echo "Another build is running in $out." >&2; exit 2; }
rm -f "$out"/{BUILD.sha256,BUILD.new,libquartz-nano.so,nemochonk-tp2,nemochonk-tp4,libnano-image.so}      # a build that stops half-way cannot be started
rocm=${ROCM_PATH:-/opt/rocm}; if [[ -z ${ROCM_PATH:-} && -f $here/build-rocm/rocm/.complete ]]; then rocm=$here/build-rocm/rocm; fi     # from get-rocm.sh
if [[ ! -d $rocm ]]; then echo "No ROCm in $rocm. Run scripts/get-rocm.sh, or set ROCM_PATH." >&2; exit 2; fi
rocm=$(cd "$rocm" && pwd -P)
pictures=(); if [[ ${PICTURES:-1} == 1 && $cards != 4 ]]; then pictures=(cmake g++); fi
for tool in git awk flock python3 make c++filt "${pictures[@]}" "$rocm/llvm/bin/lld" "$rocm/llvm/bin/llvm-objdump" "$rocm/llvm/bin/clang-offload-bundler"; do
    command -v "$tool" > /dev/null || { echo "missing: $tool" >&2; exit 2; }
done
jobs=${JOBS:-4}
quartz_url=https://github.com/iacopPBK/gfx906-quartz
quartz_rev=ab957c04b17c76fac5acfe50646206a1f965eac7        # part of pull request 48
llama_url=https://github.com/ggml-org/llama.cpp
llama_rev=a537382b2dbc91d3b8bb15c33c0b0b813299b0e0         # only its picture reader (tools/mtmd), CPU code

fetch() {   # url commit folder: exactly this commit, nothing else
    if [[ ! -d $3/.git ]]; then git init -q "$3"; git -C "$3" remote add origin "$1"; fi
    git -C "$3" cat-file -e "$2^{commit}" 2>/dev/null || git -C "$3" fetch -q --depth 1 origin "$2"
    git -C "$3" -c advice.detachedHead=false checkout -q -f "$2"
    git -C "$3" clean -q -f -d -x
}
fetch "$quartz_url" "$quartz_rev" "$out/quartz-src"
git -C "$out/quartz-src" apply --whitespace=error "$here/patches/quartz-mi50.patch"
git -C "$out/quartz-src" apply --whitespace=error "$here/patches/fast-sampling.patch"      # with randomness: the 64 candidates in one pass
git -C "$out/quartz-src" apply "$here/patches/conversations-in-ram.patch"      # chat server: other conversations stay in system RAM

bin=$rocm/llvm/bin
cc=$bin/clang++
if [[ ! -x $cc ]]; then cc=$(ls "$bin"/clang-[0-9]* | head -n 1); fi
# The set of kernels we measured. docs/TUNING.md says what each one does.
kernels=(-DQZ_TP2_{AB_TEST,ZUGLEICH,FEST,UP32,WAHL,DPP,DOWN5,SLOT32}=1 -DQZ_LOAD_Q8=1 -DQZ_TP2_VORWEG=7 -DQZ_TP2_MARKE=1 -DQZ_PF_SKALAR=64)
flags=(-x hip "--rocm-path=$rocm" "--hip-path=$rocm" --offload-arch=gfx906
       -std=c++17 -fPIC -fno-strict-aliasing -ffunction-sections -pthread -DQZ_NC=2 "${kernels[@]}" -Iquartz -Ithird_party -Ithird_party/llama-unicode -I"$rocm/include")
header=$rocm/include/hip/hip_version.h      # some ROCm packages lack the version file the compiler looks for
if [[ -f $header ]]; then
    version=$(awk '/^#define HIP_VERSION_MAJOR /{a=$3} /^#define HIP_VERSION_MINOR /{b=$3} /^#define HIP_VERSION_PATCH /{c=$3}
                   END{if(a && b!="" && c!="") print a"."b"."c}' "$header")
    if [[ -n $version ]]; then flags+=("--hip-version=$version"); fi
fi
export HIP_PLATFORM=amd
obj=$out/obj
rm -rf "$obj"; mkdir -p "$obj"
cd "$out/quartz-src"

# Some kernels get an address in the memory of another card. They may only store there: reading can hang an MI50.
# We checked that in the compiler's output (scripts/only-stores.py). Here their complete machine code in the finished
# program is compared with the version we checked; a compiler that produces anything else stops the build.
check_writes() {    # program list
    python3 -I "$here/scripts/peer-kernels.py" "$bin/llvm-objdump" check "$1" "$here/patches/$2" || { rm -f "$1"; exit 1; }
}
device() {  # kernels to assembly, assembly to a code object, then the host part around it
    # The order file puts the kernels one after another in the order of a token. Where a kernel lies in memory changes its speed by about 1 %.
    local file=$1 name dst opt=-O2 order=("--symbol-ordering-file=$here/patches/kernel-order-2.txt" --no-warn-symbol-ordering)
    name=$(basename "$file" .cpp); dst=$obj/$name
    if [[ $name == nc_push ]]; then opt=-O3 order=(); fi
    "$cc" "${flags[@]}" "$opt" --offload-device-only -S "$file" -o "$dst.s"
    "$cc" -target amdgcn-amd-amdhsa -mcpu=gfx906 -x assembler -c "$dst.s" -o "$dst.o"
    "$bin/lld" -flavor gnu -m elf64_amdgpu --threads=2 -shared --no-undefined "${order[@]}" "$dst.o" -o "$dst.hsaco"
    "$bin/clang-offload-bundler" -type=o -bundle-align=4096 \
        -targets=host-x86_64-unknown-linux-gnu,hipv4-amdgcn-amd-amdhsa--gfx906 \
        -input=/dev/null -input="$dst.hsaco" -output="$dst.hipfb"
    "$cc" "${flags[@]}" "$opt" --offload-host-only -Xclang -fcuda-include-gpubinary -Xclang "$dst.hipfb" -c "$file" -o "$dst-host.o"
}
if [[ $cards != 4 ]]; then
work=()
for file in quartz/arch/nemochonk/nc_model.cpp quartz/arch/nemochonk/nc_push.cpp tests/nemochonk-tp2.cpp; do
    device "$file" & work+=($!)
done
for job in "${work[@]}"; do wait "$job"; done

host=(); work=()
for file in quartz/{loader,capi,tokapi}.cpp quartz/arch/nemochonk/nano_only.cpp third_party/llama-unicode/unicode{,-data}.cpp; do
    o=$obj/$(basename "$file" .cpp)-host.o; host+=("$o")
    "$cc" "${flags[@]}" -O2 --offload-host-only -c "$file" -o "$o" & work+=($!)
done
o=$obj/pixtral_stream-host.o; host+=("$o")      # the picture encoder has its own kernels and never sees the other card
"$cc" "${flags[@]}" -O2 -c quartz/arch/nemochonk/pixtral_stream.cpp -o "$o" & work+=($!)
for job in "${work[@]}"; do wait "$job"; done

libs=(-L"$rocm/lib" -Wl,-rpath,"$rocm/lib" -lamdhip64 -lhsa-runtime64 -lrocblas)
"$cc" --driver-mode=g++ -pthread -shared "$obj"/{nc_model,nc_push}-host.o "${host[@]}" -Wl,--no-undefined "${libs[@]}" -o "$out/libquartz-nano.so"
"$cc" --driver-mode=g++ -pthread "$obj"/{nemochonk-tp2,nc_push,loader}-host.o "${libs[@]}" -o "$out/nemochonk-tp2"
check_writes "$out/libquartz-nano.so" peer-kernels-2.txt
check_writes "$out/nemochonk-tp2" peer-kernels-2.txt
fi

if [[ $cards != 2 ]]; then       # the four-card engine is one program, for measuring so far
    make -j"$jobs" ROCM_PATH="$rocm" tp4 QZ_TP4_PUSH=1 QZ_TP4_ZUGLEICH=1 QZ_TP4_DPP=1 QZ_TP4_FEST=3 QZ_TP4_MIX=1 QZ_TP4_DOT23=1 \
         QZ_LOAD_Q8=2 QZ_TP4_VOR=1 QZ_TP4_POSTBF=1 QZ_TP4_RELAIS=1 QZ_TP4_WAHL=1 QZ_TP4_VORWEG=7 QZ_TP4_MARKE=1 QZ_TP4_ROCBLAS=1 \
         > "$obj/tp4.log" 2>&1 \
        || { tail -n 20 "$obj/tp4.log" >&2; exit 1; }
    cp build/tp4/nano "$out/nemochonk-tp4"
    check_writes "$out/nemochonk-tp4" peer-kernels-4.txt
fi

rm -rf "$out/server"; cp -a quartz/server "$out/server"

if ((${#pictures[@]})); then      # PICTURES=0 saves the llama.cpp download
    fetch "$llama_url" "$llama_rev" "$out/llama-src"
    cmake -S "$out/llama-src" -B "$out/llama-build" -DCMAKE_BUILD_TYPE=Release -DBUILD_SHARED_LIBS=OFF -DCMAKE_POSITION_INDEPENDENT_CODE=ON \
          -DLLAMA_BUILD_TESTS=OFF -DLLAMA_BUILD_EXAMPLES=OFF -DLLAMA_BUILD_SERVER=OFF > "$obj/cmake.log"
    cmake --build "$out/llama-build" --target mtmd -j "$jobs" >> "$obj/cmake.log"
    l=$out/llama-src
    mapfile -t archives < <(find "$out/llama-build" -name '*.a')
    g++ -O2 -std=c++17 -fPIC -fvisibility=hidden -shared -D_USE_MATH_DEFINES -I"$l/tools/mtmd" -I"$l/include" -I"$l/ggml/include" -I"$l/common" -I"$l/vendor" -I"$l/src" \
        "$here/image/nano-image.cpp" -o "$out/libnano-image.so" -Wl,--exclude-libs,ALL -Wl,--no-undefined \
        -Wl,--start-group "${archives[@]}" -Wl,--end-group -fopenmp -lpthread -ldl -lm
fi
cd "$out"
files=(); for file in libquartz-nano.so nemochonk-tp2 nemochonk-tp4 libnano-image.so; do if [[ -f $file ]]; then files+=("$file"); fi; done
sha256sum "${files[@]}" server/*.py | tee BUILD.new      # under its final name only when it is complete
mv BUILD.new BUILD.sha256
echo "Build finished in $out"
