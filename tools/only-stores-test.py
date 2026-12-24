#!/usr/bin/env python3
"""Small made-up kernels for scripts/only-stores.py: it has to accept the harmless ones and report every read."""
import re
import subprocess
import sys
import tempfile
from pathlib import Path

checker = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent / 'scripts/only-stores.py')
TYPES = '''%"struct.push4::Boxes" = type { [3 x ptr] }
%"struct.push2::Step" = type { ptr, i32, i32, i32, i32 }
%"struct.early::Tx" = type { ptr, ptr, %"struct.push2::Step", ptr, i32 }
%"struct.new::Type" = type { ptr }
%"struct.push2::Columns" = type { ptr, ptr, %"struct.push2::Step", ptr }
%struct.Slots = type { [6 x <3 x float>], [2 x ptr] }
%"struct.push4::Final" = type <{ %"struct.push4::Boxes", ptr, %"struct.push2::Step", i32, [4 x i8], i64, ptr, i32, [4 x i8] }>
%"struct.nano4::Relay" = type { [7 x i64], ptr }
'''
BOXES = 'ptr addrspace(4) noundef readonly byref(%"struct.push4::Boxes") align 8 %0'
FINAL = 'ptr addrspace(4) noundef readonly byref(%"struct.push4::Final") align 8 %0'
LAST = ['%s = getelementptr inbounds i8, ptr addrspace(4) %0, i64 72', '%p = load ptr, ptr addrspace(4) %s, align 8']     # the address in the other card
FIRST = '%p = load ptr, ptr addrspace(4) %0, align 8'
STORE = 'store volatile i32 1, ptr %p, align 4'
READ = 'load volatile i32, ptr %{}, align 4'



def loop(test, jump, start='0'):
    """reads through the own addresses at 0, 8, 16 in a loop; the address in the other card sits at 72"""
    return kernel(*LAST, STORE, 'br label %2', '', '2:', f'%i = phi i32 [ {start}, %1 ], [ %n, %2 ]', '%a = getelementptr inbounds nuw [8 x i8], ptr addrspace(4) %0, i32 %i',
                  '%q = load ptr, ptr addrspace(4) %a, align 8', '%x = ' + READ.format('q'), '%n = add nuw nsw i32 %i, 1', *test, f'br i1 {jump}', '', '3:', args=FINAL)


def kernel(*lines, args=BOXES, name='', more=''):
    if not name:        # as the compiler would write it, with the types of the arguments
        name = '_Z4test' + ''.join('N' + ''.join(f'{len(x)}{x}' for x in t.split('::')) + 'E' for t in re.findall(r'struct\.([\w:]+)', args)) + 'j' * args.count(', i32')
    body = '\n'.join('  ' + x for x in lines)
    return f'{TYPES}define protected amdgpu_kernel void @{name}({args}) #0 {{\n{body}\n  ret void\n}}\n{more}'


CASES = [
    ('only a store', True, kernel(FIRST, STORE)),
    ('store to one entry of the list', True, kernel('%i = add i32 1, 1', '%a = getelementptr inbounds nuw [8 x i8], ptr addrspace(4) %0, i32 %i', '%p = load ptr, ptr addrspace(4) %a, align 8', STORE)),
    ('store through a copy on the stack', True, kernel('%s = alloca %"struct.push4::Boxes", align 8, addrspace(5)',
        'call void @llvm.memcpy.p5.p4.i64(ptr addrspace(5) %s, ptr addrspace(4) %0, i64 24, i1 false)', '%p = load ptr, ptr addrspace(5) %s, align 8', STORE)),
    ('plain read', False, kernel(FIRST, STORE, '%x = ' + READ.format('p'))),
    ('read behind an offset', False, kernel(FIRST, STORE, '%q = getelementptr inbounds i8, ptr %p, i64 64', '%x = ' + READ.format('q'))),
    ('select between the places of two addresses', False, kernel(FIRST, STORE, '%b = getelementptr inbounds i8, ptr addrspace(4) %0, i64 8',
        '%c = select i1 true, ptr addrspace(4) %0, ptr addrspace(4) %b', '%q = load ptr, ptr addrspace(4) %c, align 8', '%x = ' + READ.format('q'))),
    ('phi over the places of two addresses', False, kernel(FIRST, STORE, '%b = getelementptr inbounds i8, ptr addrspace(4) %0, i64 16', 'br label %2', '', '2:',
        '%c = phi ptr addrspace(4) [ %0, %1 ], [ %b, %2 ]', '%q = load ptr, ptr addrspace(4) %c, align 8', '%x = ' + READ.format('q'))),
    ('second lane of a vector on the stack', False, kernel(FIRST, STORE, '%s = alloca <2 x ptr>, align 16, addrspace(5)', '%v = insertelement <2 x ptr> poison, ptr %p, i64 1',
        'store <2 x ptr> %v, ptr addrspace(5) %s, align 16', '%b = getelementptr inbounds i8, ptr addrspace(5) %s, i32 8', '%q = load ptr, ptr addrspace(5) %b, align 8', '%x = ' + READ.format('q'))),
    ('stored behind an offset, loaded with an index', False, kernel(FIRST, STORE, '%s = alloca [4 x ptr], align 8, addrspace(5)', '%b = getelementptr inbounds i8, ptr addrspace(5) %s, i32 16',
        'store ptr %p, ptr addrspace(5) %b, align 8', '%i = add i32 1, 1', '%c = getelementptr inbounds [8 x i8], ptr addrspace(5) %s, i32 %i', '%q = load ptr, ptr addrspace(5) %c, align 8', '%x = ' + READ.format('q'))),
    ('read through a copy on the stack', False, kernel(FIRST, STORE, '%s = alloca %"struct.push4::Boxes", align 8, addrspace(5)',
        'call void @llvm.memcpy.p5.p4.i64(ptr addrspace(5) %s, ptr addrspace(4) %0, i64 24, i1 false)', '%b = getelementptr inbounds i8, ptr addrspace(5) %s, i32 8', '%q = load ptr, ptr addrspace(5) %b, align 8', '%x = ' + READ.format('q'))),
    ('the place of an address put away', False, kernel(FIRST, STORE, '%s = alloca ptr, align 8, addrspace(5)', '%g = addrspacecast ptr addrspace(4) %0 to ptr', 'store ptr %g, ptr addrspace(5) %s, align 8')),
    ('atomic', False, kernel(FIRST, STORE, '%x = atomicrmw add ptr %p, i32 1 seq_cst, align 4')),
    ('memcpy from the other card', False, kernel(FIRST, STORE, '%s = alloca [4 x i32], align 4, addrspace(5)', 'call void @llvm.memcpy.p5.p0.i64(ptr addrspace(5) %s, ptr %p, i64 16, i1 false)')),
    ('load in handwritten code', False, kernel(FIRST, STORE, '%x = call i32 asm sideeffect "global_load_dword $0, $1, off", "=v,v"(ptr %p) #1')),
    ('read in a function it calls', False, kernel(FIRST, STORE, 'call void @helper(ptr %p)', more='define internal void @helper(ptr %0) #1 {\n  %x = ' + READ.format('0') + '\n  ret void\n}\n')),
    ('address handed out as a number', False, kernel(FIRST, STORE, '%n = ptrtoint ptr %p to i64', '%m = add i64 %n, 64', '%q = inttoptr i64 %m to ptr', '%x = ' + READ.format('q'))),
    ('an argument type nobody has looked at', False, kernel(FIRST, STORE, args=BOXES + ', ptr addrspace(4) noundef readonly byref(%"struct.new::Type") align 8 %1')),
    ('mailbox of the other card not in the table', False, kernel('store volatile i32 1, ptr addrspace(1) %0, align 4', args='ptr addrspace(1) %0', name='_ZN3new4sendEPN5push27ColumnsE')),
    ('index that may leave the own list', False, kernel(*LAST, STORE, '%c = icmp eq i32 1, 2', '%i = select i1 %c, i64 9, i64 0', '%a = getelementptr inbounds [8 x i8], ptr addrspace(4) %0, i64 %i',
        '%q = load ptr, ptr addrspace(4) %a, align 8', '%x = ' + READ.format('q'), args=FINAL)),
    ('index that stays inside the own list', True, kernel(*LAST, STORE, '%c = icmp eq i32 1, 2', '%i = select i1 %c, i64 2, i64 0', '%a = getelementptr inbounds [8 x i8], ptr addrspace(4) %0, i64 %i',
        '%q = load ptr, ptr addrspace(4) %a, align 8', '%x = ' + READ.format('q'), args=FINAL)),
    ('loop over the own list', True, loop(['%c = icmp eq i32 %n, 3'], '%c, label %3, label %2')),
    ('loop with a second condition', True, loop(['%e = icmp ult i32 %n, 3', '%c = select i1 %e, i1 %e, i1 false'], '%c, label %2, label %3')),
    ('loop that runs too far', False, loop(['%c = icmp eq i32 %n, 10'], '%c, label %3, label %2')),
    ('loop that starts behind its end', False, loop(['%c = icmp eq i32 %n, 3'], '%c, label %3, label %2', start='4')),
    ('loop that goes on although the limit is reached', False, loop(['%c = icmp ult i32 %n, 3'], '%c, label %3, label %2')),
    ('loop where one of two conditions is enough', False, loop(['%e = icmp ult i32 %n, 3', '%f = icmp eq i32 1, 1', '%c = select i1 %e, i1 true, i1 %f'], '%c, label %2, label %3')),
    ('loop without a known end', False, loop(['%f = add i32 1, 1', '%c = icmp ult i32 %n, %f'], '%c, label %2, label %3')),
    ('loop with two ways back, one goes further than the other', False, kernel(*LAST, STORE, 'br label %2', '', '2:', '%i = phi i32 [ 0, %1 ], [ %n, %2 ], [ %n, %4 ]',
        '%a = getelementptr inbounds nuw [8 x i8], ptr addrspace(4) %0, i32 %i', '%q = load ptr, ptr addrspace(4) %a, align 8', '%x = ' + READ.format('q'), '%n = add nuw nsw i32 %i, 1',
        '%c = icmp ne i32 %n, 3', 'br i1 %c, label %2, label %4', '', '4:', '%d = icmp ult i32 %n, 4', 'br i1 %d, label %2, label %5', '', '5:', args=FINAL)),
    ('type with another layout than before', False, kernel('%b = getelementptr inbounds i8, ptr addrspace(4) %0, i64 56', '%p = load ptr, ptr addrspace(4) %b, align 8', STORE,
        args='ptr addrspace(4) noundef readonly byref(%"struct.nano4::Relay") align 8 %0')),
    # Holes that an independent review found in an earlier version of the script.
    ('a function fills two variables, the second one is read', False, kernel(FIRST, STORE, '%a = alloca ptr, align 8, addrspace(5)', '%b = alloca ptr, align 8, addrspace(5)',
        'call void @fill(ptr addrspace(5) %a, ptr %p)', 'call void @fill(ptr addrspace(5) %b, ptr %p)', '%q = load ptr, ptr addrspace(5) %b, align 8', '%x = ' + READ.format('q'),
        more='define internal void @fill(ptr addrspace(5) %0, ptr %1) #1 {\n  store ptr %1, ptr addrspace(5) %0, align 8\n  ret void\n}\n')),
    ('a function fills two variables, nobody reads', True, kernel(FIRST, STORE, '%a = alloca ptr, align 8, addrspace(5)', '%b = alloca ptr, align 8, addrspace(5)',
        'call void @fill(ptr addrspace(5) %a, ptr %p)', 'call void @fill(ptr addrspace(5) %b, ptr %p)', '%q = load ptr, ptr addrspace(5) %b, align 8', 'store i32 2, ptr %q, align 4',
        more='define internal void @fill(ptr addrspace(5) %0, ptr %1) #1 {\n  store ptr %1, ptr addrspace(5) %0, align 8\n  ret void\n}\n')),
    ('put away on the stack or in memory', False, kernel(FIRST, STORE, '%s = alloca [4 x ptr], align 8, addrspace(5)', '%g = addrspacecast ptr addrspace(5) %s to ptr', '%m = addrspacecast ptr addrspace(1) %1 to ptr',
        '%t = select i1 true, ptr %m, ptr %g', 'store ptr %p, ptr %t, align 8', args=BOXES + ', ptr addrspace(1) %1', name='_Z4testN5push45BoxesEPv')),
    ('address taken out of memory', False, kernel(FIRST, STORE, '%q = load ptr, ptr addrspace(1) %1, align 8', '%x = ' + READ.format('q'), args=BOXES + ', ptr addrspace(1) %1', name='_Z4testN5push45BoxesEPPv')),
    ('number taken out of memory and used as an address', False, kernel(FIRST, STORE, '%n = load i64, ptr addrspace(1) %1, align 8', '%m = add i64 %n, 64', '%q = inttoptr i64 %m to ptr', '%x = ' + READ.format('q'),
        args=BOXES + ', ptr addrspace(1) %1', name='_Z4testN5push45BoxesEPm')),
    ('number taken out of memory, made wider, used as an address', False, kernel(FIRST, STORE, '%n = load i64, ptr addrspace(1) %1, align 8', '%m = zext i64 %n to i128', '%q = inttoptr i128 %m to ptr', '%x = ' + READ.format('q'),
        args=BOXES + ', ptr addrspace(1) %1', name='_Z4testN5push45BoxesEPm')),
    ('number taken out of memory, a function makes an address of it', False, kernel(FIRST, STORE, '%n = load i64, ptr addrspace(1) %1, align 8', 'call void @look(i64 %n)', args=BOXES + ', ptr addrspace(1) %1',
        name='_Z4testN5push45BoxesEPm', more='define internal void @look(i64 %0) #1 {\n  %q = inttoptr i64 %0 to ptr\n  %x = ' + READ.format('q') + '\n  ret void\n}\n')),
    ('the same through two functions', False, kernel(FIRST, STORE, '%n = load i64, ptr addrspace(1) %1, align 8', 'call void @pass(i64 %n)', args=BOXES + ', ptr addrspace(1) %1',
        name='_Z4testN5push45BoxesEPm', more='define internal void @pass(i64 %0) #1 {\n  %m = add i64 %0, 8\n  call void @look(i64 %m)\n  ret void\n}\n'
        'define internal void @look(i64 %0) #1 {\n  %q = inttoptr i64 %0 to ptr\n  %x = ' + READ.format('q') + '\n  ret void\n}\n')),
    ('number taken out of memory and added to null', False, kernel(FIRST, STORE, '%n = load i64, ptr addrspace(1) %1, align 8', '%q = getelementptr i8, ptr null, i64 %n', '%x = ' + READ.format('q'),
        args=BOXES + ', ptr addrspace(1) %1', name='_Z4testN5push45BoxesEPm')),
    ('the same after a choice', False, kernel(FIRST, STORE, '%n = load i64, ptr addrspace(1) %1, align 8', '%o = select i1 true, ptr null, ptr null', '%q = getelementptr i8, ptr %o, i64 %n', '%x = ' + READ.format('q'),
        args=BOXES + ', ptr addrspace(1) %1', name='_Z4testN5push45BoxesEPm')),
    ('null on one of two ways', False, kernel(FIRST, STORE, '%n = load i64, ptr addrspace(1) %1, align 8', '%o = select i1 true, ptr null, ptr %s', '%q = getelementptr i8, ptr %o, i64 %n', '%x = ' + READ.format('q'),
        '%s = addrspacecast ptr addrspace(1) %1 to ptr', args=BOXES + ', ptr addrspace(1) %1', name='_Z4testN5push45BoxesEPm')),
    ('null in a loop', False, kernel(FIRST, STORE, '%n = load i64, ptr addrspace(1) %1, align 8', 'br label %3', '', '3:', '%o = phi ptr [ null, %2 ], [ %q, %3 ]',
        '%q = getelementptr inbounds i8, ptr %o, i64 %n', '%x = ' + READ.format('q'), 'br i1 true, label %3, label %4', '', '4:', args=BOXES + ', ptr addrspace(1) %1', name='_Z4testN5push45BoxesEPm')),
    ('null through blocks in reverse order', False, kernel(FIRST, STORE, '%n = load i64, ptr addrspace(1) %1, align 8', 'br label %7', '', '3:', '%c = select i1 true, ptr %b, ptr %b', '%q = getelementptr i8, ptr %c, i64 %n', '%x = ' + READ.format('q'), 'br label %8', '',
        '4:', '%b = select i1 true, ptr %a, ptr %a', 'br label %3', '', '5:', '%a = select i1 true, ptr %z, ptr %z', 'br label %4', '', '7:', '%z = select i1 true, ptr null, ptr null', 'br label %5', '', '8:', args=BOXES + ', ptr addrspace(1) %1', name='_Z4testN5push45BoxesEPm')),
    ('null handed to a function that adds the number', False, kernel(FIRST, STORE, '%n = load i64, ptr addrspace(1) %1, align 8', 'call void @look(ptr null, i64 %n)', args=BOXES + ', ptr addrspace(1) %1', name='_Z4testN5push45BoxesEPm',
        more='define internal void @look(ptr %0, i64 %1) #1 {\n  %q = getelementptr i8, ptr %0, i64 %1\n  ' + '%x = ' + READ.format('q') + '\n  ret void\n}\n')),
    ('null that a function returns', False, kernel(FIRST, STORE, '%n = load i64, ptr addrspace(1) %1, align 8', '%o = call ptr @look()', '%q = getelementptr i8, ptr %o, i64 %n', '%x = ' + READ.format('q'), args=BOXES + ', ptr addrspace(1) %1', name='_Z4testN5push45BoxesEPm',
        more='define internal ptr @look() #1 {\n  ret ptr null\n}\n')),
    ('own address handed to a function that adds a number', True, kernel(FIRST, STORE, '%n = load i64, ptr addrspace(1) %1, align 8', '%o = addrspacecast ptr addrspace(1) %1 to ptr', 'call void @look(ptr %o, i64 %n)', args=BOXES + ', ptr addrspace(1) %1', name='_Z4testN5push45BoxesEPm',
        more='define internal void @look(ptr %0, i64 %1) #1 {\n  %q = getelementptr inbounds i8, ptr %0, i64 %1\n  ' + '%x = ' + READ.format('q') + '\n  ret void\n}\n')),
    ('struct with an address out of memory', False, kernel(FIRST, STORE, '%v = load { %"struct.new::Type", i32 }, ptr addrspace(1) %1, align 8', '%q = extractvalue { %"struct.new::Type", i32 } %v, 0, 0', '%x = ' + READ.format('q'), args=BOXES + ', ptr addrspace(1) %1', name='_Z4testN5push45BoxesEPm')),
    ('null on one of two ways, but never used there', True, kernel(FIRST, STORE, '%n = load i64, ptr addrspace(1) %1, align 8', '%s = addrspacecast ptr addrspace(1) %1 to ptr', '%o = select i1 true, ptr null, ptr %s',
        '%q = getelementptr inbounds i8, ptr %o, i64 %n', '%x = ' + READ.format('q'), args=BOXES + ', ptr addrspace(1) %1', name='_Z4testN5push45BoxesEPm')),
    ('number handed to the kernel and used as an address', False, kernel(FIRST, STORE, '%q = inttoptr i64 %1 to ptr', '%x = ' + READ.format('q'), args=BOXES + ', i64 %1', name='_Z4testN5push45BoxesEm')),
    ('function makes an address of a number that belongs to the card', True, kernel(FIRST, STORE, '%b = alloca [4 x i32], align 4, addrspace(5)', '%g = addrspacecast ptr addrspace(5) %b to ptr', '%n = ptrtoint ptr %g to i64',
        'call void @look(i64 %n)', more='define internal void @look(i64 %0) #1 {\n  %q = inttoptr i64 %0 to ptr\n  %x = ' + READ.format('q') + '\n  ret void\n}\n')),
    ('a function takes the address out of memory', False, kernel(FIRST, STORE, '%m = addrspacecast ptr addrspace(1) %1 to ptr', 'call void @look(ptr %m)', args=BOXES + ', ptr addrspace(1) %1', name='_Z4testN5push45BoxesEPPv',
        more='define internal void @look(ptr %0) #1 {\n  %q = load ptr, ptr %0, align 8\n  %x = ' + READ.format('q') + '\n  ret void\n}\n')),
    ('address taken out of memory in the kernel we have read', True, kernel(FIRST, STORE) + 'define protected amdgpu_kernel void @_ZN2nc21k_nc_gdp_restore_snapEPKPf(ptr addrspace(1) %0) #0 {\n'
        '  %p = load ptr, ptr addrspace(1) %0, align 8\n  %x = ' + READ.format('p') + '\n  ret void\n}\n'),
    ('mailbox as the second plain pointer', False, kernel(FIRST, STORE) + kernel('%x = load i32, ptr addrspace(1) %1, align 4', 'store i32 %x, ptr addrspace(1) %0, align 4',
        args='ptr addrspace(1) %0, ptr addrspace(1) %1', name='_ZN5nano44peekEPfPN5push25InboxE').replace(TYPES, '')),
    ('mailbox next to another followed argument', False, kernel('%x = load i32, ptr addrspace(1) %0, align 4', '%p = load ptr, ptr addrspace(4) %1, align 8', 'store volatile i32 %x, ptr %p, align 4',
        args='ptr addrspace(1) %0, ' + BOXES.replace('%0', '%1').replace('push4::Boxes', 'push2::Columns'), name='_ZN5push24testEPNS_5InboxENS_7ColumnsE')),
    ('mailbox next to an argument that is never read', False, kernel(FIRST, STORE) + kernel('%x = load i32, ptr addrspace(1) %0, align 4', args='ptr addrspace(1) %0, ' + BOXES.replace('readonly', 'readnone').replace('%0', '%1').replace('push4::Boxes', 'push2::Columns'),
        name='_ZN5push24testEPNS_5InboxENS_7ColumnsE').replace(TYPES, '')),
    ('struct with an address handed over as a bare pointer', False, kernel(FIRST, STORE) + kernel('%x = load i32, ptr addrspace(1) %0, align 4', args='ptr addrspace(1) %0', name='_ZN5push24testENS_7ColumnsE').replace(TYPES, '')),
    ('name that does not tell the types', False, kernel(FIRST, STORE) + kernel('%x = load i32, ptr addrspace(1) %0, align 4', args='ptr addrspace(1) %0', name='look').replace(TYPES, '')),
    ('type that has grown', False, kernel(FIRST, STORE).replace('type { [3 x ptr] }', 'type { [4 x ptr] }')),
    ('vector of three floats', False, kernel(FIRST, STORE, '%s = alloca %struct.Slots, align 16, addrspace(5)', '%a = getelementptr inbounds %struct.Slots, ptr addrspace(5) %s, i32 0', '%b = getelementptr inbounds i8, ptr addrspace(5) %a, i32 104',
        'store ptr %p, ptr addrspace(5) %b, align 8', '%c = getelementptr inbounds i8, ptr addrspace(5) %s, i32 96', '%i = add i32 1, 1', '%d = getelementptr inbounds [8 x i8], ptr addrspace(5) %c, i32 %i',
        '%q = load ptr, ptr addrspace(5) %d, align 8', '%x = ' + READ.format('q'))),
    ('jump target in quotes', False, kernel(*LAST, STORE, 'br i1 true, label %"a$b", label %5', '', '"a$b":', 'br label %5', '', '5:', '%i = phi i64 [ 0, %1 ], [ 9, %"a$b" ]',
        '%a = getelementptr inbounds nuw [8 x i8], ptr addrspace(4) %0, i64 %i', '%q = load ptr, ptr addrspace(4) %a, align 8', '%x = ' + READ.format('q'), args=FINAL)),
    ('arguments reached from behind', False, kernel(FIRST, STORE, '%k = tail call ptr addrspace(4) @llvm.amdgcn.kernarg.segment.ptr()', '%q = load ptr, ptr addrspace(4) %k, align 8', '%x = ' + READ.format('q'))),
]
wrong = 0
with tempfile.TemporaryDirectory() as folder:
    for name, fine, ir in CASES:
        path = Path(folder) / 'case.ll'
        path.write_text(ir)
        run = subprocess.run([sys.executable, '-I', str(checker), str(path)], capture_output=True, text=True)
        if (run.returncode == 0) != fine or 'Traceback' in run.stderr:
            wrong += 1
            print(f'WRONG {name}: accepted={run.returncode == 0}, expected {fine}\n{run.stdout}{run.stderr[-600:]}')
print(f'{len(CASES) - wrong} of {len(CASES)} cases right')
sys.exit(wrong > 0)
