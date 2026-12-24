#!/usr/bin/env python3
"""Checks in the compiler's intermediate code (LLVM IR) that no kernel reads through an address in another card.

Usage: only-stores.py DEVICE.ll [--self-test] [--list]
It follows every such address from the kernel arguments through all calculations, copies on the thread's own stack and
called functions. Allowed: calculating with the address, comparing it, and using it as the target of a store.
Everything else is reported, also every step this script does not understand.
--self-test follows an address in the OWN card instead. The own mailbox is read, so this has to report something.

What it relies on: the argument types below. It reports a kernel that takes a type it does not know. A plain pointer such
as float * says nothing about the card, so it is taken for an address in the own card. Addresses can also lie in memory:
a kernel that loads one from there is reported, unless it is listed below."""
import collections
import itertools
import re
import shutil
import subprocess
import sys

text = open(sys.argv[1]).read()
self_test = '--self-test' in sys.argv
# Where the address of the other card sits in each argument type (field numbers).
# The bytes behind it are checked too: if somebody changes one of these types, the script stops instead of looking at the wrong field.
FOREIGN = {'early::Tx': [(0,)], 'nc::push::Post': [(1,)], 'push4::Final': [(6,)], 'push4::Boxes': [(0, 0), (0, 1), (0, 2)],
           'push2::Columns': [(0,)], 'nano4::Publish': [(0, 0, 0), (0, 0, 1), (0, 0, 2)], 'nano4::Relay': [(1,)]}
BYTES = {'early::Tx': [0], 'nc::push::Post': [56], 'push4::Final': [72], 'push4::Boxes': [0, 8, 16], 'push2::Columns': [0],
         'nano4::Publish': [0, 8, 16], 'nano4::Relay': [64]}
SIZE = {'early::Tx': 56, 'nc::push::Post': 64, 'push4::Final': 88, 'push4::Boxes': 24, 'push2::Columns': 48, 'nano4::Publish': 64, 'nano4::Relay': 72}
OWN = {'nc::push::Post': [(0, 0)], 'push4::Final': [(0, 0, 0)]}
# Argument types we read in the source: they only hold addresses in the own card, or none at all.
LOCAL = set('''early::Rx nc::IndexRow nc::KeyStore nc::Slab nano4::BackWeights nano4::Batch nano4::EarlySlice nano4::Experts nano4::HC nano4::Matrix nano4::NextHC nano4::Plane
    nano4::QBatch nano4::RowGDP nano4::RowSingle nano4::ScanWeights nc::early_hc::Input nc::push::Local nc::q4::View nc::s72::Q8 nc::tp2::EarlySlice
    nc::tp2::HC nc::tp2::Projection pf_gdp pf_single push2::Step qz_topk_tab'''.split())
# Kernels that take addresses out of memory. We read in the source where these come from: all lie in the own card.
FROM_MEMORY = {'nc::k_nc_gdp_restore_snap'}
types = {m[1]: (m[2], m[3]) for m in re.finditer(r'(?m)^%"?((?:struct|union|class)\.[^"=]+?)"? = type (<?)\{ (.*?) \}>?$', text)}


def split(s):
    out, depth = [''], 0
    for ch in s:
        depth += ch in '([{<'
        depth -= ch in ')]}>'
        if ch == ',' and not depth:
            out.append('')
        else:
            out[-1] += ch
    return [x.strip() for x in out if x.strip()]


def fields(t):
    t = t.strip()
    if t.startswith('%'):
        packed, body = types[t[1:].strip('"')]
        return split(body), bool(packed)
    if t.startswith('{'):
        return split(t[1:-1]), False
    m = re.fullmatch(r'\[(\d+) x (.*)\]', t)
    return [m[2]] * int(m[1]), False


def layout(t):
    """size, alignment, offsets of the fields"""
    t = t.strip()
    if re.fullmatch(r'ptr( addrspace\([0146]\))?', t) or t in ('i64', 'double'):
        return 8, 8, []
    if t in ('i32', 'float') or re.fullmatch(r'ptr addrspace\([235]\)', t):
        return 4, 4, []
    if t in ('i16', 'half', 'bfloat'):
        return 2, 2, []
    if t in ('i8', 'i1'):
        return 1, 1, []
    if t == 'i128':
        return 16, 16, []
    m = re.fullmatch(r'<(\d+) x (.*)>', t)
    if m:
        n = int(m[1]) * layout(m[2])[0]
        n = 1 << (n - 1).bit_length()       # three floats take the room of four
        return n, n, []
    parts, packed = fields(t)
    at, align, offs = 0, 1, []
    for p in parts:
        size, a, _ = layout(p)
        a = 1 if packed else a
        at = (at + a - 1) // a * a
        offs.append(at)
        at += size
        align = max(align, a)
    return (at + align - 1) // align * align, align, offs


def offset(t, path):
    at = 0
    for i in path:
        at += layout(t)[2][i]
        t = fields(t)[0][i]
    return at


functions = {}
for m in re.finditer(r'(?m)^define ([^\n]*?)@"?([\w.$]+)"?\((.*)\)([^\n(]*(?:\([^\n]*)?)\{\n((?:.*\n)*?)\}\n', text):
    code = re.sub(r'\basm (?:sideeffect )?"[^"]*", "[^"]*"', 'asm', m[0])
    if re.search(r'%"(?!(?:struct|class|union)\.)|%[\w.]+[-$]|(?m:^("|[\w.]*[-$][^\s:]*:))', code):
        sys.exit(f'{m[2]}: it uses names this script cannot read')
    if '@llvm.amdgcn.kernarg.segment.ptr' in code or '@llvm.amdgcn.dispatch.ptr' in code:
        sys.exit(f'{m[2]}: it reaches its arguments in a way this script does not follow')
    params = []
    for p in split(m[3]):
        name = re.search(r'(%[\w.]+)$', p)
        params.append((p, name[1] if name else None))
    functions[m[2]] = ('amdgpu_kernel' in m[1], params, [z.strip() for z in m[5].split('\n')])
if len(functions) != len(re.findall(r'(?m)^define ', text)):
    sys.exit('could not read every function in this file')

CALC = re.compile(r'(?:getelementptr|addrspacecast|bitcast|phi|select|ptrtoint|inttoptr|add|sub|or|and|shl|lshr|ashr|mul|zext|sext|trunc'
                  r'|extractelement|insertelement|shufflevector|freeze|insertvalue|extractvalue)\b')
names = lambda s: re.findall(r'%[\w.]+', s)
done = {}
WIDE = 1 << 20      # "somewhere in this object"


serial = itertools.count()


class Object:
    """A struct argument or a variable on the stack, and which of its bytes hold an address in the other card."""
    def __init__(self, marks=(), size=WIDE):
        self.marks, self.size, self.id = set(marks), size, next(serial)

    def holds(self, lo, hi):
        return any(lo < b and a < hi for a, b in self.marks)


def check(fn, foreign, objects):
    """foreign: parameters that are addresses in the other card. objects: parameter -> ((Object, first, last possible offset), ...)"""
    key = (fn, tuple(sorted(foreign)), tuple(sorted((k, tuple(sorted((o.id, tuple(sorted(o.marks)), lo, hi) for o, lo, hi in v))) for k, v in objects.items())))
    if key in done:
        return done[key]
    done[key] = (set(), collections.Counter())      # a recursive call would end up here
    _, params, lines = functions[fn]
    alien, points = set(foreign), {k: set(v) for k, v in objects.items()}
    for z in lines:                                  # variables on the stack
        m = re.match(r'(%[\w.]+) = alloca (.*?), align', z)
        if m:
            points[m[1]] = {(Object(size=layout(m[2])[0]), 0, 0)}
    problems, kinds = set(), collections.Counter()
    define, block, leave, here = {}, {}, {}, None
    for z in lines:
        m = re.match(r'(\d+|[\w.]+):(?:\s|$)', z)
        if m:
            here = m[1]
        m = re.match(r'(%[\w.]+) = (.*)', z)
        if m:
            define[m[1]], block[m[1]] = re.sub(r', ![\w.]+ ![\w.]+.*$', '', m[2]), here
        m = re.match(r'br i1 (%[\w.]+), label %([\w.]+), label %([\w.]+)', z)
        if m:
            leave[here] = m.groups()

    def implied(x, truth):
        """all conditions that are settled once x is known to be true (or false)"""
        d = define.get(x, '')
        m = re.match(r'select i1 (%[\w.]+), i1 (\S+), i1 (\S+)$', d)
        if m and (m[3] == 'false' if truth else m[2] == 'true'):
            return implied(m[1], truth) + implied(m[2] if truth else m[3], truth)
        m = re.match(r'(and|or) (?:disjoint )?i1 (%[\w.]+), (%[\w.]+)$', d)
        if m and (m[1] == 'and') == truth:
            return implied(m[2], truth) + implied(m[3], truth)
        return [(d, truth)]

    def limits(x, depth=0):
        """smallest and largest value an index can have, or None if that cannot be shown"""
        if re.fullmatch(r'-?\d+', x):
            return int(x), int(x)
        d = define.get(x, '')
        if depth > 8 or not d:
            return None
        if re.match(r'zext i1 ', d):
            return 0, 1
        m = re.match(r'(zext|sext) (?:nneg )?i\d+ (%[\w.]+) to i\d+$', d)
        if m:
            inner = limits(m[2], depth + 1)
            return inner if inner and (m[1] == 'sext' or inner[0] >= 0) else None
        m = re.match(r'select i1 [^,]+, i\d+ (\S+), i\d+ (\S+)$', d)
        if m:
            both = [limits(v, depth + 1) for v in m.groups()]
            return None if None in both else (min(b[0] for b in both), max(b[1] for b in both))
        m = re.match(r'phi i\d+ (.*)', d)
        if not m:
            return None
        found, steps = [], []
        for part in split(m[1]):
            way = re.fullmatch(r'\[ (\S+), %([\w.]+) \]', part)
            if not way:
                return None
            v, source = way.groups()
            if re.match(r'add (?:nuw |nsw )*i\d+ ' + re.escape(x) + ', 1$', define.get(v, '')):
                steps.append((v, source))
            else:
                found.append(limits(v, depth + 1))
        if None in found or not found or len(steps) > 1:     # two ways back: each could undo the limit of the other
            return None
        low, high = min(f[0] for f in found), max(f[1] for f in found)
        for v, source in steps:     # a loop: the jump that closes it must depend on the next value being below a known limit
            jump = leave.get(source)
            if not jump or (jump[1] == block[x]) == (jump[2] == block[x]):
                return None
            for d, truth in implied(jump[0], jump[1] == block[x]):
                m = re.match(r'icmp (?:samesign )?(eq|ne|ult|slt) i\d+ ' + re.escape(v) + r', (\S+)$', d)
                end = limits(m[2], depth + 1) if m and truth == (m[1] != 'eq') else None
                if end and end[0] >= 0 and (m[1] in ('ult', 'slt') or high < end[0] == end[1]):
                    high = max(high, end[1] - 1)
                    break
            else:
                return None
        return low, high

    def move(where, by):
        return {(o, lo + by, hi + by) for o, lo, hi in where}

    def step(z):
        """one instruction: passes on what is known, returns False if it uses a followed address in a way not listed here"""
        m = re.match(r'(%[\w.]+) = (.*)', z)
        out, rest = (m[1], m[2]) if m else (None, z)
        # Meta data and attributes behind the instruction are no operands.
        rest = re.sub(r', ![\w.]+ ![\w.]+.*$', '', rest)
        used = names(rest)
        hot, held = [x for x in used if x in alien], [x for x in used if x in points]
        if not hot and not held:
            return True
        if rest.startswith('alloca') or re.match(r'(?:tail )?call void @llvm\.(?:lifetime|assume|experimental\.noalias)', rest):
            return True
        g = re.match(r'getelementptr (?:inbounds |nuw |nusw )*(.*?), ptr(?: addrspace\(\d\))? (%[\w.]+), i(?:32|64) (\S+)$', rest)
        if g and g[2] in points and not hot:
            if re.fullmatch(r'-?\d+', g[3]):
                new = move(points[g[2]], int(g[3]) * layout(g[1])[0])
            else:       # a variable index: as far as its limits can be shown, otherwise anywhere in the object
                reach, size = limits(g[3]), layout(g[1])[0]
                new = {(o, lo + reach[0] * size, hi + reach[1] * size) if reach and o.size < WIDE else (o, 0, o.size - 1) for o, lo, hi in points[g[2]]}
            points.setdefault(out, set()).update(new)
            return True
        if rest.startswith('getelementptr') and held and not hot:       # any other form: anywhere in the object
            points.setdefault(out, set()).update((o, 0, o.size - 1) for x in held for o, _, _ in points[x])
            return True
        if held and re.match(r'(?:addrspacecast|freeze|bitcast|select|phi)\b', rest):
            for x in held:
                points.setdefault(out, set()).update(points[x])
            if hot:
                alien.add(out)
            if settled and rest[:3] in ('phi', 'sel'):      # the stack in one case, memory this script does not follow in the other
                ways = [split(w[1:-1])[0] for w in split(rest.split(' ', 1)[1].partition('[')[1] + rest.partition('[')[2])] if rest[0] == 'p' \
                    else [w.split(' ', 1)[1] for w in split(rest)[1:]]
                if any(w not in points and w not in alien and w not in ('null', 'poison', 'undef') for w in ways):
                    points[out].add((elsewhere, 0, 0))
            return True
        l = re.match(r'load (?:volatile |atomic )?(.*?), ptr(?: addrspace\(\d\))? (%[\w.]+)', rest)
        if l and l[2] in points and not hot:
            size = layout(l[1])[0]
            if any(o.holds(lo, hi + size) for o, lo, hi in points[l[2]]):
                alien.add(out)
            return True
        c = re.match(r'(?:tail )?call void @llvm\.mem(?:cpy|move)[\w.]*\((.*)\)', rest)
        if c:
            a = split(c[1])
            dst, src = names(a[0]), names(a[1])
            size = re.search(r'i(?:32|64) (\d+)$', a[2])
            if not hot and dst and dst[-1] in points and src and size:
                n = int(size[1])
                for o, lo, hi in points[dst[-1]]:
                    for q, l2, h2 in points.get(src[-1], ()):
                        for a2, b2 in list(q.marks):
                            if lo == hi and l2 == h2:
                                x, y = max(a2 - l2, 0), min(b2 - l2, n)
                                if x < y:
                                    o.marks.add((lo + x, lo + y))
                            elif l2 < b2 and a2 < h2 + n:
                                o.marks.add((lo, hi + n))
                return True
            return not hot and not any(o.holds(lo, hi + (int(size[1]) if size else WIDE)) for x in held for o, lo, hi in points[x])
        if re.match(r'(?:tail )?call void @llvm\.memset', rest):
            return not hot
        s = re.match(r'store (?:volatile |atomic )?(.*), ptr(?: addrspace\(\d\))? (%[\w.]+)(?: \w+)*(?:, align \d+)?$', rest)
        if s:
            value = names(s[1])
            if any(x in points for x in value):
                return False                 # the address of an object is itself put away: not followed
            carries = any(x in alien for x in value)
            if s[2] in points:
                if carries:
                    size = layout(re.match(r'(.*?) (?:%[\w.]+|<.*>)$', s[1])[1])[0]
                    for o, lo, hi in points[s[2]]:
                        o.marks.add((lo, hi + size))
                return True
            if s[2] in alien and not carries:
                stores.add(z)
                return True
            return False
        if re.match(r'icmp\b', rest):
            return True
        if CALC.match(rest) and not held:
            alien.add(out)
            return True
        asm = re.match(r'(?:tail )?call void asm sideeffect "([^"]*)", "([^"]*)"\((.*)\)(?: #|,|$)', rest)
        if asm and not held:
            targets, values = set(), set()
            for b in (x.strip() for x in re.split(r'\\0A(?:\\09)?', asm[1]) if x.strip()):
                st = re.fullmatch(r'global_store_\w+ \$(\d+), \$(\d+), off(?: offset:\d+)?(?: glc)?(?: slc)?', b)
                if st:
                    targets.add(int(st[1]))
                    values.add(int(st[2]))
                elif not re.fullmatch(r's_waitcnt [\w() ]+', b):
                    return False
            where = {i for i, a in enumerate(split(asm[3])) if any(x in alien for x in names(a))}
            if where <= targets and not where & values:
                stores.add(z)
                return True
            return False
        call = re.match(r'(?:tail |musttail |notail )*call .*?@"?([\w.$]+)"?\((.*)\)', rest)
        if call and call[1] in functions:
            args, p2 = split(call[2]), functions[call[1]][1]
            sub = check(call[1], {p2[i][1] for i, a in enumerate(args) if any(x in alien for x in names(a))},
                        {p2[i][1]: tuple(points[n[-1]]) for i, a in enumerate(args) if (n := names(a)) and n[-1] in points})
            problems.update(sub[0])
            inner[z] = sub[1]
            return not out or not hot         # a function that hands an address back is not followed
        # Anything else is fine only on variables that never hold such an address.
        return not hot and not any(o.marks for x in held for o, _, _ in points[x])

    stores, inner, elsewhere, settled = set(), {}, Object(), False
    while True:
        before = (len(alien), sum(len(v) for v in points.values()), sum(len(o.marks) for v in points.values() for o, _, _ in v))
        wrong = [z for z in lines if not step(z)]
        if (len(alien), sum(len(v) for v in points.values()), sum(len(o.marks) for v in points.values() for o, _, _ in v)) == before:
            if settled:
                break
            settled = True      # now it is known which values belong to an object, a last round looks at the others
        if any(len(v) > 64 for v in points.values()):
            wrong = ['an address that moves in a loop']
            break
    problems.update(z[:170] for z in wrong)
    if elsewhere.marks:
        problems.add('an address in the other card may end up in memory')
    kinds['store'] = len(stores) + sum(c['store'] for c in inner.values())
    done[key] = (problems, kinds)
    return done[key]


def readable(names):
    """the names with their argument types, as in the source"""
    tool = shutil.which('c++filt') or shutil.which('llvm-cxxfilt') or sys.exit('missing: c++filt')
    return dict(zip(names, subprocess.run([tool], input='\n'.join(names), capture_output=True, text=True, check=True).stdout.split('\n')))


def signature(name):
    """name without arguments, list of argument types"""
    depth = 0
    for i in range(len(name) - 1, -1, -1):
        depth += (name[i] == ')') - (name[i] == '(')
        if not depth:
            return (name[:i], split(name[i + 1:-1])) if name.endswith(')') else (name, None)
    return name, None


def null_or_not():
    """(values that are null plus a number on every way, values that are it on one of several ways), as (function, value)"""
    made = collections.defaultdict(list)        # value -> what it is made of: other values, 'null' or 'real'
    calls = set()
    def source(fn, x):
        x = x.split()[-1]
        return None if x in ('undef', 'poison') else x if x == 'null' else (fn, x) if x[0] == '%' else 'real'
    for fn, (_, _, lines) in functions.items():
        for z in lines:
            m = re.match(r'(%[\w.]+) = (getelementptr|addrspacecast|freeze|phi|select|bitcast)\b(.*)', z)
            if m:
                parts = split(re.sub(r', ![\w.]+ ![\w.]+.*$', '', m[3]))
                ways = {'p': re.findall(r'\[ ([^,]+),', m[3]), 's': parts[1:], 'g': parts[1:2]}.get(m[2][0], [parts[0].split(' to ')[0]])
                made[fn, m[1]] += [source(fn, w) for w in ways]
            m = re.match(r'(?:(%[\w.]+) = )?(?:tail |musttail |notail )*call .*?@"?([\w.$]+)"?\((.*)\)', z)
            if m and m[2] in functions:
                calls.add(m[2])
                for a, (_, name) in zip(split(m[3]), functions[m[2]][1]):
                    made[m[2], name].append(source(fn, a))
                if m[1]:
                    made[fn, m[1]].append((m[2], 'ret'))
            m = re.match(r'ret (.+)', z)
            if m and m[1] != 'void':
                made[fn, 'ret'].append(source(fn, m[1]))
    for fn, (kernel, params, _) in functions.items():
        if kernel or fn not in calls:
            for _, name in params:
                made[fn, name].append('real')
    empty, real = {'null'}, {'real'} | {x for v in made.values() for x in v if x and x not in made and x != 'null'}
    for known in (empty, real):
        size = -1
        while size != len(known):
            size = len(known)
            known |= {v for v, of in made.items() if known & set(of)}
    return empty - real, empty & real


def from_memory():
    """instructions that take an address out of memory, by function"""
    nowhere, maybe = null_or_not()
    asks, found = collections.defaultdict(set), collections.defaultdict(set)      # asks: parameters a function loads an address through
    turns = collections.defaultdict(set)        # number parameters that a function makes an address of
    while True:
        before = sum(map(len, asks.values())) + sum(map(len, turns.values()))
        for fn, (kernel, params, lines) in functions.items():
            own = {name: {name} for p, name in params if p.startswith('ptr') and ('byref' in p or not kernel)}     # value -> parameters it comes from
            numbers = {name for p, name in params if not p.startswith('ptr')}
            made = {}
            for z in lines:
                m = re.match(r'(%[\w.]+) = (\w+)(.*)', z)
                if m:
                    made[m[1]] = m[2] + m[3]
                    if m[2] == 'alloca' or 'implicitarg.ptr' in z:
                        own[m[1]] = set()
            size = -1
            while size != (size := sum(map(len, own.values())) + len(own)):     # until nothing new turns up
                for v, code in made.items():
                    m = re.match(r'(getelementptr|addrspacecast|freeze|phi|select)\b(.*)', code)
                    if not m:
                        continue
                    base = split(re.sub(r', ![\w.]+ ![\w.]+.*$', '', m[2]))
                    base = {'g': base[1:2], 'p': base, 's': base[1:]}.get(m[1][0], base[:1])
                    base = [x for b in base for x in re.findall(r'(?:ptr(?: addrspace\(\d\))?|\[) (%[\w.]+)', b)] if m[1] != 'phi' else re.findall(r'\[ (%[\w.]+),', m[2])
                    if base and all(b in own or b == v for b in base):
                        own[v] = own.get(v, set()).union(*(own[b] for b in base if b in own))

            def address(z, start):
                """the number `start` becomes an address in instruction z: calculated, handed over, or loaded?"""
                todo, seen = [start], set()
                while todo:
                    x = todo.pop()
                    if x in numbers:
                        turns[fn].add(x)
                        if kernel:
                            found[fn].add(z)    # nobody has checked what the host part hands over here
                    if x in seen or x not in made:
                        continue
                    seen.add(x)
                    if re.match(r'(?:ptrtoint|getelementptr)\b', made[x]):
                        continue
                    if not CALC.match(made[x]):
                        found[fn].add(z)
                    todo += names(re.sub(r', ![\w.]+ ![\w.]+.*$', '', made[x]))

            for z in lines:
                m = re.match(r'(?:%[\w.]+ = )?load (?:volatile |atomic )*(.*)', z)
                if m:
                    what, where = split(m[1])[:2]
                    if re.search(r'\bptr\b(?! addrspace\(3\))|%', what):
                        x = re.fullmatch(r'ptr(?: addrspace\(\d\))? (%[\w.]+)', where)
                        if x and x[1] in own:
                            asks[fn] |= own[x[1]]
                        else:
                            found[fn].add(z)
                m = re.match(r'%[\w.]+ = inttoptr (?:i\d+|<\d+ x i\d+>) (%[\w.]+)', z)      # any width: i64, i128, vectors
                if m:
                    address(z, m[1])
                # Null plus a number is an address made of that number. If the base is null on one way only, "inbounds" rules that out.
                m = re.match(r'(%[\w.]+) = getelementptr( inbounds)?', z)
                if m and ((fn, m[1]) in nowhere or (fn, m[1]) in maybe and not m[2]):
                    base, *places = split(re.sub(r', ![\w.]+ ![\w.]+.*$', '', z))[1:]
                    for x in names(', '.join(places)):
                        address(z, x)
                m = re.match(r'(?:%[\w.]+ = )?(?:tail |musttail |notail )*call .*?@"?([\w.$]+)"?\((.*)\)', z)
                if m and m[1] in functions:
                    for a, (_, name) in zip(split(m[2]), functions[m[1]][1]):
                        if name in asks[m[1]]:
                            x = names(a)
                            if x and x[-1] in own:
                                asks[fn] |= own[x[-1]]
                            else:
                                found[fn].add(z)
                        if name in turns[m[1]]:
                            for x in names(a):
                                address(z, x)
        if sum(map(len, asks.values())) + sum(map(len, turns.values())) == before:
            return found


table = OWN if self_test else FOREIGN
checked, bad, stores, unused, unknown = 0, 0, 0, 0, collections.Counter()
plain = readable([fn for fn, f in functions.items()])
loaded = from_memory()
for fn, (kernel, params, _) in sorted(functions.items()):
    title, kinds = signature(plain[fn])
    title = re.sub(r'<.*', '', title).split(' ')[-1]
    if loaded[fn] and title not in FROM_MEMORY and not self_test:
        bad += 1
        print('REPORT', fn[:110], '\n        takes an address out of memory:', sorted(loaded[fn])[0][:150])
    if not kernel:
        continue
    foreign, objects, idle = set(), {}, False
    if params and (kinds is None or len(kinds) != len(params)):
        unknown[f'the name {fn[:80]} does not tell the types'] += 1
        kinds = [''] * len(params)
    for i, ((p, name), kind) in enumerate(zip(params, kinds or ())):
        s = re.search(r'byref\(%"?([^")]+)"?\)', p)
        if not s:
            other = kind == 'push2::Inbox*' or i == 0 and title in ('pfwire::publish', 'pfwire::copy_words')      # a const Inbox is always the card's own
            if re.sub(r'( const| volatile|[*&])*$', '', kind) in FOREIGN:
                unknown[kind + ', not handed over as a copy'] += 1
            elif other and re.search(r'\breadnone\b', p):
                idle = True
            elif other and not self_test:
                foreign.add(name)
            continue
        t, whole = s[1].split('.', 1)[1], '%"' + s[1] + '"'
        t = re.sub(r'\.\d+$', '', t)
        if t in table:
            if re.search(r'\breadnone\b', p):
                idle = True         # the compiler itself notes that this argument is never read
            else:
                places = [offset(whole, path) for path in table[t]]
                if not self_test and (places != BYTES[t] or layout(whole)[0] != SIZE[t]):
                    sys.exit(f'{t} has another layout than the one this script knows: {layout(whole)[0]} bytes, addresses at {places}')
                objects[name] = ((Object([(o, o + 8) for o in places], layout(whole)[0]), 0, 0),)
        elif t not in FOREIGN and t not in LOCAL:
            unknown[t] += 1
    if not foreign and not objects:
        unused += idle
        continue
    problems, kinds = check(fn, foreign, objects)
    checked += 1
    stores += kinds['store']
    if not kinds['store'] and not self_test:
        problems = problems | {'no store found, the address was not followed'}
    if problems:
        bad += 1
        print('REPORT', fn[:110])
        for p in sorted(problems)[:3]:
            print('      ', p)
    elif '--list' in sys.argv:
        print('ok', fn[:110], kinds['store'])
for t, n in sorted(unknown.items()):
    bad += not self_test
    print('REPORT argument type not known here:', t, f'({n} kernels)')
print(f'{checked} kernels with an address in the {"own" if self_test else "other"} card, {stores} stores, {bad} reported, {unused} more never use it, '
      f'followed into {len({k[0] for k in done if not functions[k[0]][0]})} helper functions')
sys.exit((bad == 0) if self_test else (bad > 0 or checked == 0))
