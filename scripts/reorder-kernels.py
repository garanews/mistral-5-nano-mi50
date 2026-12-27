#!/usr/bin/env python3
"""Puts a faster order of instructions into some kernels. The source of a kernel stays as it is, and so does its result.

reorder-kernels.py LLVM_BIN KERNELS.ll KERNELS.s LIST OUT.s [JOBS]
  KERNELS.ll and KERNELS.s: the same file as LLVM IR and as assembly, both from the compiler (scripts/build.sh makes them).
  LIST: one kernel per line, three columns with tabs between them: its name, options for the compiler's last stage, a hint.
        A hint is "kind:line": an empty barrier in that line of the kernel's own IR, which only limits what may be moved across it.

How we found the list: many orders of each kernel, picked at random at every launch while the real engine was writing, each
launch timed, the winner confirmed in a second run (docs/TUNING.md). The hints belong to the IR of the compiler we used
(scripts/get-rocm.sh). With another one a hint may land somewhere else or be refused, and we have not checked the results.
"""
import concurrent.futures
import re
import subprocess
import sys
import tempfile
from pathlib import Path

COMPILE = ['-target', 'amdgcn-amd-amdhsa', '-mcpu=gfx906', '-O2', '-Xclang', '-disable-llvm-passes', '-Wno-override-module',
           '-nogpulib', '-ffunction-sections', '-S']
DECLARE = ('declare void @llvm.amdgcn.sched.barrier(i32 immarg)',
           'declare void @llvm.amdgcn.sched.group.barrier(i32 immarg, i32 immarg, i32 immarg)')
MAILBOX = re.compile(r'\bearly::Tx\b|\bpush::Post\b|\bpush2::|\bpush4::|\bnano4::(Publish|Relay)\b|^pfwire::')
KERNEL = re.compile(r'^\t\.section\t\.text\.(\S+?),[^\n]*\n(?:\t\.(?:protected|globl|hidden|weak|p2align)[^\n]*\n){0,3}?[^\n]*; -- Begin function', re.M)


def run(*command):
    done = subprocess.run([str(c) for c in command], capture_output=True, text=True)
    if done.returncode:
        sys.exit(f'{command[0]}: {done.stderr[:800]}')
    return done.stdout


def barrier(kind):
    """The IR for a hint (LLVM's AMDGPUUsage, llvm.amdgcn.sched.barrier and .group.barrier): M no memory access moves across,
    S<mask> only what the mask allows (0 nothing, 2 vector arithmetic, 16 card memory, 128 shared memory), G<mask>_<a>_<b>_<n>
    n times a group of a loads (32: from card memory, 256: from shared memory) and then b vector instructions."""
    if kind == 'M':
        return '  call void asm sideeffect "", "~{memory}"()'
    if kind[0] == 'S':
        return f'  call void @llvm.amdgcn.sched.barrier(i32 {int(kind[1:])})'
    mask, loads, sums, times = map(int, kind[1:].split('_'))
    pair = [f'  call void @llvm.amdgcn.sched.group.barrier(i32 {m}, i32 {n}, i32 0)' for m, n in ((mask, loads), (2, sums))]
    return '\n'.join(pair * times)


def split(text):
    """Assembly text into: kernels {symbol: text}, their descriptions {symbol: text}, and where both parts begin and end."""
    begins = [(m.start(), m[1]) for m in KERNEL.finditer(text)]
    tail = re.search(r'^\t\.section\t"?\.AMDGPU\.gpr_maximums|^\t\.ident\t|^\t\.addrsig', text[begins[-1][0]:], re.M) if begins else None
    if not tail or 'amdhsa.kernels:\n' not in text:
        sys.exit('the assembly text does not have the form this script knows. Is this the compiler from scripts/get-rocm.sh?')
    end = begins[-1][0] + tail.start()
    code = {name: text[a:b] for (a, name), b in zip(begins, [a for a, _ in begins[1:]] + [end])}
    first = text.index('amdhsa.kernels:\n') + len('amdhsa.kernels:\n')
    stop = text.find('\namdhsa.', first) + 1
    parts = [part for part in re.split(r'(?=^  - )', text[first:stop], flags=re.M) if part]
    found = [re.search(r'^    \.name:\s+(\S+)', part, re.M) for part in parts]
    if not stop or not all(found):
        sys.exit('the assembly text does not have the form this script knows. Is this the compiler from scripts/get-rocm.sh?')
    about = {name[1]: part for name, part in zip(found, parts)}
    if len(code) != len(begins) or ''.join(code.values()) != text[begins[0][0]:end] or ''.join(about.values()) != text[first:stop]:
        sys.exit('the assembly text does not have the form this script knows')
    return code, about, (begins[0][0], end, first, stop)


def main():
    if len(sys.argv) not in (6, 7):
        sys.exit(__doc__)
    llvm, ir, plain, wanted, out = map(Path, sys.argv[1:6])
    jobs = int(sys.argv[6]) if len(sys.argv) > 6 else 4
    text = plain.read_text()
    code, about, (a, b, c, d) = split(text)
    names = dict(zip(subprocess.run(['c++filt'], input='\n'.join(code), capture_output=True, text=True, check=True).stdout.splitlines(), code))
    rows = [line.split('\t') for line in wanted.read_text().splitlines() if line.strip() and not line.startswith('#')]
    if any(MAILBOX.search(row[0]) for row in rows):
        sys.exit('kernels that write into the other card stay as they were checked (scripts/only-stores.py)')
    if len({row[0] for row in rows}) != len(rows):
        sys.exit(f'{wanted.name}: the same kernel is listed twice')
    missing = [row[0] for row in rows if row[0] not in names]
    rows = [row for row in rows if row[0] in names]
    if not rows:
        sys.exit(f'{plain.name}: none of the kernels in {wanted.name} is in this file')

    with tempfile.TemporaryDirectory() as folder:
        def one(item):
            number, (name, options, hint) = item
            symbol, part = names[name], Path(folder) / f'{number}.ll'
            run(llvm / 'opt', '-passes=internalize,globaldce', f'-internalize-public-api-list={symbol}', '-S', ir, '-o', part)
            lines = part.read_text().split('\n')
            lines[-1:] = [x for x in DECLARE if not any(y.startswith(x.split('(')[0]) for y in lines)] + ['']
            if hint != '-':
                kind, line = hint.split(':')
                lines.insert(int(line), barrier(kind))
            part.write_text('\n'.join(lines))
            made = part.with_suffix('.s')
            extra = [y for x in options.split() if x != '-' for y in ('-mllvm', x)]
            run(llvm / 'clang', '-x', 'ir', *COMPILE, *extra, part, '-o', made)
            new_code, new_about, _ = split(made.read_text())
            return symbol, re.sub(r'\.L(BB|func_end|tmp|JTI|CPI)(\d+)', rf'.L\1r{number}_\2', new_code[symbol]), new_about[symbol]

        with concurrent.futures.ThreadPoolExecutor(jobs) as pool:
            for symbol, new_code, new_about in pool.map(one, enumerate(rows)):
                code[symbol], about[symbol] = new_code, new_about
    out.write_text(text[:a] + ''.join(code.values()) + text[b:c] + ''.join(about.values()) + text[d:])
    out.with_suffix('.names').write_text(''.join(row[0] + '\n' for row in rows))      # build.sh checks that every kernel of the list was found somewhere
    print(f'{plain.name}: {len(rows)} of {len(code)} kernels reordered' + (f', {len(missing)} of the list are not in this file' if missing else ''))


main()
