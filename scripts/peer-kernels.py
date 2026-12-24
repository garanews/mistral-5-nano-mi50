#!/usr/bin/env python3
"""Is the machine code in a finished program the one we checked?

Reading from another card can hang an MI50, so kernels may only store there. scripts/only-stores.py checks that in the
compiler's intermediate code. This script pins the result: a program has to hold exactly the kernels of our build, with
exactly their machine code. The list names the kernels that get an address in another card. All others count in the
checksum over the whole set, so a changed or an additional kernel shows as well.
It compares everything the disassembler shows, with the padding behind each kernel, and the kernel descriptors (entry point,
register counts, stack size). A line it cannot read stops the check. Tables of constants are not compared. The host part,
which decides what a kernel is given, comes from the same pinned source.

Usage: peer-kernels.py <llvm-objdump> check <program> <list>       the program has to match its section in the list
       peer-kernels.py <llvm-objdump> list <program>               prints the section for a list
       peer-kernels.py <llvm-objdump> unpack <program> <folder>    writes the sets of kernels in a program into a folder
"""
import hashlib, re, struct, subprocess, sys, tempfile
from pathlib import Path

# These argument types carry the address of a mailbox on another card. A const Inbox is always the card's own.
PEER = re.compile(r"\bearly::Tx\b|\bpush::Post\b|\bpush2::(Columns|Inbox\*)|\bpush4::(Final|Boxes)\b|\bnano4::(Publish|Relay)\b"
                  r"|^pfwire::(publish|copy_words)\(")

def descriptors(path):
    """{name: checksum} of the kernel descriptors. The entry point has to be the start of the kernel with the same name."""
    data = Path(path).read_bytes()
    start, = struct.unpack_from("<Q", data, 40)
    size, count = struct.unpack_from("<HH", data, 58)
    parts = [struct.unpack_from("<IIQQQQIIQQ", data, start + i * size) for i in range(count)]
    symbols = {}
    for _, kind, _, _, offset, length, link, _, _, each in parts:
        if kind not in (2, 11): continue            # the symbol tables
        names = parts[link][4]
        for at in range(offset, offset + length, each):
            name, _, _, where, value, _ = struct.unpack_from("<IBBHQQ", data, at)
            symbols[data[names + name:data.index(b"\0", names + name)].decode()] = (where, value)
    found = {}
    for name, (where, value) in symbols.items():
        if not name.endswith(".kd"): continue
        _, _, _, address, offset, *_ = parts[where]
        block = data[offset + value - address:][:64]
        entry, = struct.unpack_from("<q", block, 16)
        if value + entry != symbols[name[:-3]][1]: sys.exit(f"{path}: {name} starts somewhere else")
        found[name[:-3]] = hashlib.sha256(block[:16] + block[24:]).hexdigest()
    return found

def inventory(objdump, path):
    """(headline over all kernels and functions, checksum and name of those that can get an address in another card)"""
    text = subprocess.run([objdump, "--mcpu=gfx906", "-d", "-z", "-C", str(path)], check=True, capture_output=True, text=True).stdout
    every, listed, name, code = [], [], None, []
    def close():
        if not name: return
        every.append(hashlib.sha256("\n".join(code).encode()).hexdigest() + " " + name)
        # Functions that kernels call are listed too: their name does not tell what they are given.
        if PEER.search(name) or "s_endpgm" not in {line.split()[0] for line in code}: listed.append(every[-1])
    for line in text.splitlines():
        head = re.match(r"[0-9a-f]+ <(.*)>:$", line)
        if head:
            close(); name, code = head[1], []
        elif name and "//" in line:
            what, _, words = line.partition("//")
            words = words.split(":", 1)[1].split("<")[0].split()
            code.append(what.split()[0] + " " + " ".join(words))
        elif line.strip() and (name or not re.match(r"Disassembly of section |.*:\s+file format |\s*\.amdgcn_target ", line)):
            sys.exit(f"{path}: cannot read this line of the disassembler: {line[:100]}")
    close()
    if not every: sys.exit(f"{path}: no kernels found in it")
    every += [f"{checksum} {name}.kd" for name, checksum in descriptors(path).items()]
    total = hashlib.sha256("\n".join(sorted(every)).encode()).hexdigest()
    return f"### {sum(not line.endswith('.kd') for line in every)} kernels and functions, all together {total}", sorted(listed)

def objects(program):
    """all sets of gfx906 kernels inside a program or library"""
    data, magic, found = Path(program).read_bytes(), b"__CLANG_OFFLOAD_BUNDLE__", []
    for m in re.finditer(b"CCOB", data):
        version, method = struct.unpack_from("<HH", data.ljust(m.end() + 4, b"\xff"), m.end())
        if 0 < version < 16 and method < 16: sys.exit(f"{program}: it holds packed kernels, this script cannot read them")
    if b"\x10\xff\x10\xad" in data: sys.exit(f"{program}: it holds a package of kernels, this script cannot read that")
    known, at = set(), data.find(magic)
    while at >= 0:
        count, = struct.unpack_from("<Q", data, at + 24)
        if not 0 < count < 16: sys.exit(f"{program}: a set of kernels with {count} entries, this script does not know that")
        entry = at + 32
        for _ in range(count):
            offset, size, length = struct.unpack_from("<QQQ", data, entry)
            name = data[entry + 24:entry + 24 + length]
            if size and not name.startswith(b"host-"):
                if not name.endswith(b"gfx906"): sys.exit(f"{program}: kernels for another card, {name.decode(errors='replace')}")
                found.append(data[at + offset:at + offset + size]); known.add(at + offset)
            entry += 24 + length
        at = data.find(magic, at + 24)
    if not found: sys.exit(f"{program}: no kernels found in it")
    for m in re.finditer(rb"\x7fELF\x02\x01", data):       # code for AMD cards (machine 224) anywhere else
        if data[m.start() + 18:m.start() + 20] == b"\xe0\x00" and m.start() not in known:
            sys.exit(f"{program}: it holds kernels outside the sets this script compares")
    return found

def section(path, program):
    """the sets of kernels that a list expects in this program"""
    found, here = [], False
    for line in Path(path).read_text().splitlines():
        if line.startswith("## "): here = line[3:].strip() == program
        elif here and line.startswith("### "): found.append((line, []))
        elif here and line and line[0] != "#": found[-1][1].append(line)
    if not found: sys.exit(f"{path} has no section for {program}")
    return found

def main():
    if len(sys.argv) != {"check": 5, "list": 4, "unpack": 5}.get((sys.argv + ["", ""])[2]): sys.exit(__doc__)
    objdump, what, program = sys.argv[1:4]
    with tempfile.TemporaryDirectory() as folder:
        files = []
        for i, blob in enumerate(objects(program)):
            files.append(Path(sys.argv[4] if what == "unpack" else folder) / f"kernels-{i}.hsaco"); files[-1].write_bytes(blob)
        if what == "unpack": return print(*files, sep="\n")
        found = sorted(inventory(objdump, file) for file in files)
    if what == "list":
        print("## " + Path(program).name)
        for headline, lines in found: print(headline, *lines, sep="\n")
        return
    expected = sorted(section(sys.argv[4], Path(program).name))
    if found != expected:
        old, new = ({line for headline, lines in side for line in [headline, *lines]} for side in (expected, found))
        for sign, lines in (("only in this build", new - old), ("only in our list", old - new)):
            for line in sorted(lines)[:4]: print(f"{sign}: {line}", file=sys.stderr)
        sys.exit(f"{program}: these kernels are not the checked ones. Do not run this build.")
    print(f"{Path(program).name}: all {sum(int(h.split()[1]) for h, _ in found)} kernels and functions as checked, {sum(len(l) for _, l in found)} of them can get an address in another card")

if __name__ == "__main__":
    main()
