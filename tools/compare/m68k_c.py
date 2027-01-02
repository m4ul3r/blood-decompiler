#!/usr/bin/env python3
"""Compare bloodcomp's native C with qemu-m68k -cpu m68000.

Only built-in synthetic routines are executed. There is no ROM input.
Usage: python3 tools/compare/m68k_c.py TOOL [--cc gcc] [--mode unit|decompile|fragments|all] [--all]
"""
import argparse
from pathlib import Path
import random
import re
import struct
import subprocess
import sys
import tempfile

import m68k_semantics as ops


# The guest writes D0-D7, A0-A7, SR and the entire scratch stack as one record.
BASE, RETURN, CODE = 0x10000, 0x10080, 0x10100
BUFFER, STACK_BYTES = 0x100000, 64
RECORD = struct.Struct(f'>16IH{STACK_BYTES}s')
NATIVE_RECORD = struct.Struct(RECORD.format + 'H')  # also report undefined_ccr
STACK = BUFFER + RECORD.size - STACK_BYTES
REGS = [f'{kind}{i}' for kind in 'DA' for i in range(8)]
MODES = ('unit', 'decompile', 'fragments')


def arithmetic(full):
    if full:
        return list(ops.cases())
    # Preserve every opcode/width, without always selecting the same operands.
    groups = {}
    for case in ops.cases():
        groups.setdefault(case[0], []).append(case)
    rng = random.Random(68000)
    return [case for group in groups.values() for case in rng.sample(group, 2)]


def fixtures(image):
    entries = {}
    extra_roots = []

    def add(name, code):
        pc = CODE + len(image)
        entries[pc] = name
        image.extend(bytes.fromhex(code))
        return pc

    # LINK/UNLK, save D0-D1/A0 predecrement, clobber and restore postincrement.
    add('stack frame', '707f 72fe 2040 4e56 fff8 48e7 c080 4280 4281 91c8 4cdf 0103 4e5e 4e75')
    # Overwrite the low word, read back bytes, word and long. Byte pushes on A7 step by two.
    add('big-endian memory', '41ef fff8 20bc 8123 4567 317c a1b2 0002 1018 1218 3418 2620 1f00 181f 4e75')
    # Four iterations, then a taken BEQ and a fall-through BNE.
    add('conditional branches', '7003 7200 5281 51c8 fffc 0c81 0000 0004 6702 747f 6602 7607 4e75')
    # DBEQ stops on equality before the counter expires.
    add('conditional DBcc', '7004 7203 5381 57c8 fffc 4e75')
    # BSR into a routine that loads a PC-relative address and calls through A0.
    add('nested register call', '7001 6104 5280 4e75 41fa 0006 4e90 4e75 d080 4e75')
    # Loop over two absolute pointers using (A0,D0.W), JSR (A1). Supply the
    # callback roots explicitly: this tests execution, not the discovery heuristic.
    add('table dispatch', '7000 7201 41fa 0010 2270 0000 4e91 5880 51c9 fff6 4e75')
    target = CODE + len(image) + 8
    extra_roots.extend([target, target + 4])
    image.extend(struct.pack('>II', *extra_roots))
    image.extend(bytes.fromhex('7407 4e75 d482 4e75'))
    # A PC-relative word table with a repeated slot and a guard before the jump.
    add('computed jump', '7001 0c40 0002 6216 d040 303b 0006 4efb 0002 000a 0006 000a 4e75 4e71 4e75 4e75')
    # The caller resumes at a branch target two bytes past the stacked return PC.
    add('edited return address', '7000 6604 6106 7001 7207 4e75 5497 4e75')
    # A callee returns through the popped PC and removes its caller's argument.
    add('stacked PC jump', '2f00 6104 7205 4e75 205f 588f 4ed0')
    # A fixed-address write can alias a saved A2. With identical code shape
    # the second JSR must execute the restored pointer, not the candidate.
    saved = STACK + STACK_BYTES - 12
    for label, address in [('disjoint spill', STACK), ('overwritten spill', saved)]:
        start = add(label, '45fa 0008 4e92 4e92 4e75 2f0a')
        alternate = start + 26
        extra_roots.append(alternate)
        # move.l #alternate,address; movea.l (sp)+,a2; rts; alternate: moveq #7,d0; rts
        image.extend(struct.pack('>HII', 0x23fc, alternate, address))
        image.extend(bytes.fromhex('245f 4e75 7007 4e75'))
    # Enter an independent routine through a stacked PC. Its incoming A5 is
    # not a constant in the listing. Deliberately contradict the analyst's
    # profile in the second run: both the access and the JSR must stay dynamic.
    for label, base in [('A5 scratch write', STACK + 4), ('A5 relocated spill', saved + 4)]:
        add(label, f'2a7c {base:08x} 487a 0004 4e75')
        entry = CODE + len(image)
        extra_roots.extend([entry, entry + 24])
        image.extend(bytes.fromhex('45fa 0008 4e92 4e92 4e75 2f0a 2b7c'))
        image.extend(struct.pack('>I', entry + 24))
        image.extend(bytes.fromhex('fffc 245f 4e75 7007 4e75'))
    # The cell and the byte it points to coincide. The helper must write
    # through the original pointer, not the value after ADDQ.L.
    add('A5 pointer cell', f'2a7c {STACK + 4:08x} 7007 45fa 0008 4e92 4e92 4e75'
                           ' 2f0a 45ed fffc 2b4a fffc 6104 245f 4e75'
                           ' 226d fffc 52ad fffc 1280 4e75')
    # Save A2, then write through an unknown pointer. In one execution
    # the store changes the second JSR target. A frame guard is not an ABI.
    for label, address in [('intact saved register', STACK), ('aliased saved register', saved)]:
        start = add(label, f'207c {address:08x} 45fa 0008 4e92 4e92 4e75 2f0a')
        alternate = start + 28
        extra_roots.append(alternate)
        image.extend(struct.pack('>HI', 0x20bc, alternate))
        image.extend(bytes.fromhex('245f 4e75 7007 4e75'))
    # A zero sentinel and two nonzero bytes use three two-byte A7 slots;
    # draining writes the two bytes and terminator in reverse push order.
    add('sentinel byte stack', f'4879 {STACK:08x} 6104 588f 4e75'
                                ' 206f 0004 1f3c 0000 7001 1f00 7002 1f00 10df 66fc 4e75')
    # Call the same diamond with D0=0 and D0=1. Keep both arms' results:
    # EXG D1,D2 vs ADDQ #1,D1, followed by D5=D1-D2 at the join.
    add('register swap diamond', '7000 610c 2601 2802 2c05 7001 6102 4e75'
                                 ' 7205 74f9 4a80 6704 5281 6002 c342 2a01 9a82 4e75')
    # CMP.B overflows in both signed directions. BLT must take the first
    # branch and BGE the second, even though the wrapped signs say otherwise.
    # The branch over a NOP puts each compare in a fresh block with runtime inputs.
    add('signed overflow branches', '7080 7201 6002 4e71 b001 6d02 7407 707f 72ff 6002 4e71 b001 6c02 7607 4e75')
    # A signed byte fill must do nothing at INT_MIN despite the positive
    # wrapped result. A nonempty pass and a strided search share the bytes.
    add('signed minimum fill', f'207c {STACK:08x} 203c 80000000 6004 10fc 0001 5380 6cf8 4e75')
    add('fill and search', f'207c {STACK:08x} 2248 7002 6004 10fc 007f 5380 6cf8 4210 7cff'
                           ' 4a11 6708 5246 43e9 0002 60f4 4e75')
    # Enter at DBF: copy exactly three bytes, retaining the high word of D1.
    add('copy with a dirty upper word', f'227c {STACK:08x} 22bc 5544 3322 41e9 000a 223c abcd 0003'
                                        ' 6002 10d9 51c9 fffc 4e75')
    # A carry skips the separator, resets two digits and reaches the marker.
    add('backward byte propagation', f'207c {STACK:08x} 20bc 2039 2e39 43e8 0004'
                                     ' 0c21 002e 6602 5389 5211 1611 0c03 0039 6f06 12bc 0030 60e8 4e75')
    # Shift an extended selector, then use its low word for a word store.
    add('scaled word store', f'207c {STACK:08x} 7403 48c2 e782 3602 31bc 1234 3000 4e75')
    # A negative long starts ADDQ/BNE at the test. Either stop exactly
    # before its spill, or change one byte of the subsequent reload.
    for name, count in [('intact negative count', -9), ('touched negative count', -10)]:
        add(name, f'4e56 fff0 76{count & 255:02x} 2d43 fff8 41ee fff0 4aae fff8 6c12'
                  ' 242e fff8 6004 10fc 0030 5282 66f8 282e fff8 4e5e 4e75')
    # Use the two fields of one selector without destroying D1's high lanes.
    add('partitioned selector', f'207c {STACK:08x} 223c aabb ccdd 7412 1202 e609'
                                ' 0242 0007 43f0 2000 1281 4e75')
    # A nested call through a stack pointer repeats, including the last increment.
    add('local counter retry', '4e56 fffc 426e fffe 526e fffe 486e fffe 610e 588f'
                               ' 0c6e 0004 fffe 6dec 4e5e 4e75 206f 0004 3210 4e75')
    # CMP sets all four flags, then BTST replaces Z only. A grouped compare
    # must not erase that intervening write or change the following BEQ.
    add('mixed flag producers', '7002 7201 6002 4e71 b081 0800 0000 6702 747f 4e75')
    # Exit on D1==3 before D0 counts down to zero. Resume at the loop header.
    loop = add('early loop exit', '7005 7200 5281 0c81 0000 0003 6704 5380 66f2 7407 4e75')
    # The first (A0)+ read is overwritten in D0, but must still reach the bus.
    # Push the second and first longwords directly from memory, then pop both.
    ordered = add('ordered stack copies', '41ef fff0 20bc 1234 5678 217c 89ab cdef 0004'
                                         ' 2018 7000 2f10 2f20 221f 241f 4e75')
    return entries, extra_roots, {'LOOP_PC': loop, 'ORDERED_PC': ordered}


def fixture_reference(image, entry, folder):
    # ops.qemu captures D0/D1 and CCR for isolated opcodes. These routines also
    # need identical code addresses, an actual return address and a writable stack.
    # Place a Linux ELF launcher in the gap before CODE. Zero D0-A6 from BSS,
    # set SP and CCR, then JSR so the return PC on the stack is exactly RETURN.
    start = struct.pack('>HHIHIHHHI', 0x4cf9, 0x7fff, BUFFER, 0x2e7c, BUFFER + RECORD.size,
                        0x44fc, 0x10, 0x4eb9, entry)
    # MOVEM and MOVE from SR (unprivileged on the 68000) snapshot before write/exit.
    end = struct.pack('>HHIHI', 0x48f9, 0xffff, BUFFER, 0x40f9, BUFFER + 64)
    end += struct.pack('>HHHIHI', 0x7004, 0x7201, 0x243c, BUFFER, 0x263c, RECORD.size)
    end += bytes.fromhex('4e40 7001 7200 4e40')
    pc = RETURN - len(start)
    header = struct.pack('>16sHHIIIIIHHHHHH', b'\x7fELF\1\2\1', 2, 4, 1, pc, 52, 0, 0, 52, 32, 1, 0, 0, 0)
    header += struct.pack('>8I', 1, 0, BASE, BASE, CODE + len(image) - BASE,
                          BUFFER + RECORD.size - BASE, 7, 0x1000)
    exe = folder / 'fixture'
    exe.write_bytes((header.ljust(pc - BASE, b'\0') + start + end).ljust(CODE - BASE, b'\0') + image)
    exe.chmod(0o700)
    output = subprocess.check_output(['qemu-m68k', '-cpu', 'm68000', exe], cwd=folder, timeout=5)
    if len(output) != RECORD.size:
        raise ValueError(f'QEMU at {entry:#x}: got {len(output)} bytes, expected {RECORD.size}')
    return RECORD.unpack(output)


# Native-only runtime contract checks: Linux QEMU cannot run supervisor STOP
# or capture the translator's exits from an uncaptured/undefined destination.
# Machine code, initial SR, expected result, exception vector.
PROBES = [
    ('60fe', 0x10, 'M68K_LIMIT', 0),                     # BRA to self
    ('4ed0', 0x10, 'M68K_UNMAPPED', 0),                  # JMP (A0), A0=0
    ('80c1 4e75', 0x10, 'M68K_EXCEPTION', 5),            # DIVU by zero
    ('4e72 2000', 0x10, 'M68K_EXCEPTION', 8),            # user STOP
    ('4e72 2000', 0x2010, 'M68K_STOPPED', 0),            # supervisor STOP
    ('4e70 4e75', 0x2010, 'M68K_NO_BUS', 0),             # RESET requires a device hook
    ('4e76 4e75', 0x12, 'M68K_EXCEPTION', 7),            # TRAPV with V set
    ('4e73', 0x10, 'M68K_EXCEPTION', 8),                 # user RTE must not read a frame
    ('70ff 7201 80c1 6702 7400 4e75', 0x10, 'M68K_UNDEFINED', 0),  # DIVU overflow; BEQ
    ('70fa 4800 4e75', 0x10, 'M68K_UNDEFINED', 0),       # NBCD of invalid packed decimal
    ('4e47', 0x10, 'M68K_EXCEPTION', 39),                # TRAP #7
    ('4eb9', 0x10, 'M68K_UNMODELLED', 0),                # truncated JSR; must be last
]


# Readable output has no global dispatcher. Let each generated function decide
# whether it owns the current PC, including interior blocks reached on return.
ADAPTER = r'''
#include <stdio.h>
#include <string.h>

static enum m68k_result m68k_run(struct m68k_state *s, uint32_t until_pc, uint64_t budget) {
    while (s->pc != until_pc) {
        uint64_t remaining = budget;
        unsigned char before[sizeof *s];
        memcpy(before, s, sizeof before);
        enum m68k_result result = M68K_UNMAPPED;
        for (size_t i = 0; i < sizeof functions / sizeof *functions; ++i) {
            result = functions[i](s, until_pc, &budget);
            if (result != M68K_UNMAPPED) break;
            if (remaining != budget || memcmp(before, s, sizeof before)) {
                fprintf(stderr, "function %zu changed state on unmapped PC %#x\n", i, s->pc);
                exit(1);
            }
        }
        if (result != M68K_TRANSFER) return result;
        if (budget >= remaining) {
            fprintf(stderr, "transfer to %#x did not consume a block\n", s->pc);
            exit(1);
        }
    }
    return M68K_DONE;
}
'''


HARNESS = r'''
#include <stdio.h>
#include <stdlib.h>

static unsigned char rom[IMAGE_SIZE];
static uint32_t entry;

// Offsets from the incoming SP, including the final RTS read.
static const struct { int offset, writing; } accesses[] = {
    {-16, 1}, {-12, 1}, {-16, 0}, {-12, 0}, {-4, 1},
    {-16, 0}, {-8, 1}, {-8, 0}, {-4, 0}, {0, 0}
};
static size_t access_index;

static unsigned char *access_bytes(void *user, uint32_t addr, unsigned n, int writing) {
    if (entry == ORDERED_PC) {
        if (access_index >= sizeof accesses / sizeof *accesses || n != 4 ||
            writing != accesses[access_index].writing ||
            addr != STACK + STACK_BYTES - 4 + accesses[access_index].offset) {
            fprintf(stderr, "entry %#x: unexpected bus access %zu: %s of %u bytes at %#x\n",
                    entry, access_index, writing ? "write" : "read", n, addr);
            exit(1);
        }
        ++access_index;
    }
    if ((n == 1 || n == 2 || n == 4) && (n == 1 || !(addr & 1))) {
        if (addr - STACK <= STACK_BYTES - n) return (unsigned char *)user + (addr - STACK);
        if (!writing && addr - CODE <= sizeof rom - n) return rom + (addr - CODE);
    }
    fprintf(stderr, "entry %#x: invalid %s of %u bytes at %#x\n",
            entry, writing ? "write" : "read", n, addr);
    exit(1);
}

static uint32_t guest_read(void *user, uint32_t addr, unsigned n) {
    unsigned char *p = access_bytes(user, addr, n, 0);
    uint32_t v = 0;
    for (unsigned i = 0; i < n; i++) v = (v << 8) | p[i];
    return v;
}

static void put_be(unsigned char *p, unsigned n, uint32_t v) {
    while (n) { p[--n] = (unsigned char)v; v >>= 8; }
}

static void guest_write(void *user, uint32_t addr, unsigned n, uint32_t v) {
    put_be(access_bytes(user, addr, n, 1), n, v);
}

static void observation_checks(void);

int main(void) {
    if (fread(rom, 1, sizeof rom, stdin) != sizeof rom) return 1;
    observation_checks();
    for (size_t k = 0; k < sizeof checks / sizeof *checks; ++k) {
        const struct check *test = &checks[k];
        unsigned char out[66 + STACK_BYTES + 2] = {0};
        struct m68k_state s = {0};
        entry = test->pc;
        s.pc = entry;
        s.sr = test->sr;
        s.d[0] = test->d0;
        s.d[1] = test->d1;
        s.user = out + 66;
        s.read = guest_read;
        s.write = guest_write;
        s.a[7] = STACK + STACK_BYTES - 4;
        put_be(out + 66 + STACK_BYTES - 4, 4, RETURN_PC);
        access_index = 0;
        // Entry, header and latch use three blocks. The second header must
        // stop before executing; four more blocks finish exactly at RETURN_PC.
        if (entry == LOOP_PC) {
            enum m68k_result stop = m68k_run(&s, RETURN_PC, 3);
            if (stop != M68K_LIMIT || s.pc != LOOP_PC + 4 || s.d[0] != 4 || s.d[1] != 1) {
                fprintf(stderr, "loop budget: result=%d pc=%#x D0=%#x D1=%#x\n",
                        (int)stop, s.pc, s.d[0], s.d[1]);
                return 1;
            }
        }
        enum m68k_result result = m68k_run(&s, RETURN_PC, entry == LOOP_PC ? 4 : 128);
        if (entry == ORDERED_PC && access_index != sizeof accesses / sizeof *accesses) {
            fprintf(stderr, "entry %#x: incomplete bus sequence (%zu accesses)\n", entry, access_index);
            return 1;
        }
        if (result != test->result || (result == M68K_DONE && s.pc != RETURN_PC) ||
            (result == M68K_EXCEPTION && (s.pc != entry || s.vector != test->vector)) ||
            (result == M68K_LIMIT && s.pc != entry) || (result == M68K_UNMAPPED && s.pc != 0)) {
            fprintf(stderr, "entry %#x: result=%d pc=%#x vector=%u, expected %s vector=%u\n",
                    entry, (int)result, s.pc, s.vector, test->name, test->vector);
            return 1;
        }
        if (result != M68K_DONE) continue;
        for (unsigned i = 0; i < 8; ++i) {
            put_be(out + 4*i, 4, s.d[i]);
            put_be(out + 32 + 4*i, 4, s.a[i]);
        }
        put_be(out + 64, 2, s.sr);
        put_be(out + 66 + STACK_BYTES, 2, s.undefined_ccr);
        if (fwrite(out, 1, sizeof out, stdout) != sizeof out) return 1;
    }
    return 0;
}
'''


# Synthetic devices can return an unlisted destination, even for an in-range
# selector. These checks deliberately include an odd device address, which is
# left up to the supplied bus just like any other address in generated C.
OBSERVATIONS = r'''
struct observation {
    unsigned after;
    enum m68k_observation kind;
    uint32_t pc, address, value, expected;
};

struct transfer {
    uint32_t address;
    unsigned bytes;
    bool write;
};

struct probe {
    unsigned char stack[STACK_BYTES];
    unsigned accesses;
    const struct observation *next;
    size_t left;
    uint32_t lookup, offset, window;
    const struct transfer *traffic;
    size_t transfers;
    const uint16_t *samples;
};

static void observe(void *user, enum m68k_observation kind, uint32_t pc,
                    uint32_t address, uint32_t value, uint32_t expected) {
    struct probe *p = user;
    const struct observation *e = p->next;
    if (!p->left || e->after != p->accesses || e->kind != kind || e->pc != pc ||
        e->address != address || e->value != value || e->expected != expected) {
        fprintf(stderr, "entry %#x after access %u: unexpected event %d at %#x: [%#x] = %#x, expected field %#x\n",
                entry, p->accesses, (int)kind, pc, address, value, expected);
        exit(1);
    }
    ++p->next;
    --p->left;
}

// Put the scratch window anywhere on a mirrored 24-bit bus, including across zero.
static uint32_t probe_address(const struct probe *p, uint32_t address) {
    uint32_t i = (address - p->window) & 0xffffffu;
    return i < STACK_BYTES ? STACK + i : address & 0xffffffu;
}

static void probe_access(struct probe *p, uint32_t address, unsigned bytes, bool write) {
    unsigned i = p->accesses++;
    if (!p->traffic) return;
    if (i >= p->transfers || p->traffic[i].address != address ||
        p->traffic[i].bytes != bytes || p->traffic[i].write != write) {
        fprintf(stderr, "entry %#x access %u: unexpected %s of %u bytes at %#x\n",
                entry, i + 1, write ? "write" : "read", bytes, address);
        exit(1);
    }
}

static uint32_t probe_read(void *user, uint32_t address, unsigned bytes) {
    struct probe *p = user;
    probe_access(p, address, bytes, false);
    // The status port returns a fresh word, not the value used to arm it.
    if (p->samples && address == POLL_ADDR) return 0xdead0000u | *p->samples++;
    if (entry == SELECTOR_PC && p->accesses == 3) {
        if (address != p->lookup || bytes != 2 || p->left) {
            fprintf(stderr, "selector: wrong or premature table read at %#x, expected %#x\n", address, p->lookup);
            exit(1);
        }
        return p->offset;
    }
    uint32_t value = guest_read(p->stack, probe_address(p, address), bytes);
    // Only the low byte of a byte transfer is meaningful.
    return entry == BYTE_PC && bytes == 1 ? value | 0xdeadbe00u : value;
}

static void probe_write(void *user, uint32_t address, unsigned bytes, uint32_t value) {
    struct probe *p = user;
    probe_access(p, address, bytes, true);
    guest_write(p->stack, probe_address(p, address), bytes, value);
}

static struct m68k_state probe_start(struct probe *p, uint32_t start, const struct observation *events, size_t count) {
    entry = start;
    p->next = events;
    p->left = count;
    p->window = STACK;
    struct m68k_state s = {0};
    s.user = p;
    s.read = probe_read;
    s.write = probe_write;
    if (count) s.observe = observe;
    s.pc = start;
    s.a[7] = STACK + STACK_BYTES - 4;
    return s;
}

static void check_spill(int enabled, int alias) {
    const uint32_t helper = SPILL_PC + 10, slot = STACK + STACK_BYTES - 12;
    const uint32_t other = 0x12345678u, a1 = 0x11223344u;
    const uint32_t target = alias ? other : helper;
    const struct observation events[] = {
        {2, M68K_SAVED, helper, slot, helper, 2},
        {3, M68K_SAVED, helper, slot - 4, a1, 1},
        {7, M68K_RELOADED, helper + 10, slot - 4, a1, 1},
        {8, M68K_RELOADED, helper + 10, slot, target, 2},
        {10, alias ? M68K_OTHER_TARGET : M68K_CALL_TARGET, SPILL_PC + 6, slot + 4, target, helper}
    };
    struct probe p = {0};
    struct m68k_state s = probe_start(&p, SPILL_PC, events, enabled ? sizeof events / sizeof *events : 0);
    s.a[0] = alias ? slot : STACK;
    s.a[1] = a1;
    s.d[0] = 0xdeadbeefu;
    // Stop just after the first return, then take exactly one more call.
    if (m68k_run(&s, SPILL_PC + 6, 2) != M68K_DONE || m68k_run(&s, target, 1) != M68K_DONE ||
        s.pc != target || s.a[7] != slot + 4 || s.a[1] != a1 || s.a[2] != target || s.d[0] != 0xdeadbeefu ||
        p.left || p.accesses != 10 || guest_read(p.stack, slot + 4, 4) != SPILL_PC + 8) {
        fprintf(stderr, "spill (observer=%d alias=%d): pc=%#x accesses=%u missing=%zu\n",
                enabled, alias, s.pc, p.accesses, p.left);
        exit(1);
    }
}

static void check_wrapped_slots(bool tracking, bool observing, bool alias) {
    // The save starts at bus fffffe. Write the last byte and low word through
    // mirrors, undo both writes, reload, then write once more AFTER the reload.
    const uint32_t slot = 0xfffffeu, original = 0x11223344u;
    const uint32_t byte = alias ? 0x2000001u : 0x2fffffdu, word = byte - 1;
    const struct observation hits[] = {
        {1, M68K_SAVED, WRAPPED_PC, slot, original, 2},
        {2, M68K_SLOT_OVERLAP, WRAPPED_PC + 2, byte, 0xaa, 0x12fffffeu},
        {3, M68K_SLOT_OVERLAP, WRAPPED_PC + 6, byte, 0x44, 0x12fffffeu},
        {4, M68K_SLOT_OVERLAP, WRAPPED_PC + 10, word, 0xbbcc, 0x22fffffeu},
        {5, M68K_SLOT_OVERLAP, WRAPPED_PC + 14, word, 0x3344, 0x22fffffeu},
        {6, M68K_RELOADED, WRAPPED_PC + 18, slot, original, 2}
    };
    const struct observation pair[] = {hits[0], hits[5]};
    const bool hit = tracking && alias;
    struct probe p = {0};
    struct m68k_state s = probe_start(&p, WRAPPED_PC, hit ? hits : pair, !observing ? 0 : hit ? 6 : 2);
    struct m68k_slot storage[1];
    struct m68k_watch w = {.slots = storage, .capacity = 1};
    if (tracking) s.watch = &w;
    s.a[0] = byte;
    s.a[1] = word;
    s.a[2] = original;
    s.a[7] = slot + 4;
    p.window = slot + 8 - STACK_BYTES;
    put_be(p.stack + STACK_BYTES - 4, 4, RETURN_PC);
    if (m68k_run(&s, RETURN_PC, 1) != M68K_DONE || p.left || p.accesses != 8 ||
        s.a[7] != slot + 8 || s.a[2] != original || w.count || w.lost || w.overlap != hit ||
        p.stack[STACK_BYTES - 5] != (alias ? 0x55 : 0x44)) {
        fprintf(stderr, "wrapped slots (watch=%d observer=%d alias=%d): pc=%#x accesses=%u missing=%zu\n",
                tracking, observing, alias, s.pc, p.accesses, p.left);
        exit(1);
    }
}

static void check_nested_slots(size_t capacity) {
    // The outer MOVEM and inner LINK both save A6. Write to each while both
    // live. After UNLK, a single mirrored long store straddles A2 and A6.
    const uint32_t child = NESTED_PC + 18, outer = 0x1000000u, inner = outer - 16;
    const uint32_t a6 = 0x11223344u, a2 = 0x98765432u, split = 0x2fffffeu;
    const bool full = capacity < 3;
    const uint32_t mirror = full ? 0 : 0x1000000u;
    const struct observation events[] = {
        {1, M68K_SAVED, NESTED_PC, outer, a6, 6},
        {2, M68K_SAVED, NESTED_PC, outer - 4, a2, 2},
        {5, M68K_SAVED, child, inner, a6, 6},
        full ? (struct observation){5, M68K_WATCH_LOST, child, inner, M68K_WATCH_FULL, 6}
             : (struct observation){6, M68K_SLOT_OVERLAP, child + 4, inner + 3, 0x44, 0x16fffff0u},
        {7, M68K_SLOT_OVERLAP, child + 8, outer + 3, 0x44, 0x16000000u},
        {8, M68K_RELOADED, child + 12, inner, a6, 6},
        {10, M68K_SLOT_OVERLAP, NESTED_PC + 6, split, 0xaabbccddu, 0x46000000u},
        {10, M68K_SLOT_OVERLAP, NESTED_PC + 6, split, 0xaabbccddu, 0x42fffffcu},
        {12, M68K_RELOADED, NESTED_PC + 12, outer - 4 + mirror, 0x9876aabbu, 2},
        {13, M68K_RELOADED, NESTED_PC + 12, outer + mirror, 0xccdd3344u, 6}
    };
    struct probe p = {0};
    struct m68k_state s = probe_start(&p, NESTED_PC, events, sizeof events / sizeof *events);
    struct m68k_slot storage[3];
    struct m68k_watch w = {.slots = storage, .capacity = capacity};
    s.watch = &w;
    s.d[0] = 0xdeadbeefu;
    s.a[0] = inner + 3;
    s.a[1] = split;
    s.a[2] = a2;
    s.a[3] = outer + 3;
    s.a[6] = a6;
    s.a[7] = outer + 4;
    p.window = outer + 8 - STACK_BYTES;
    put_be(p.stack + STACK_BYTES - 4, 4, RETURN_PC);
    if (m68k_run(&s, RETURN_PC, 1) != M68K_LIMIT || s.pc != child || p.accesses != 4 ||
        w.count != 2 || w.depth != 1 || w.overlap || w.lost ||
        m68k_run(&s, RETURN_PC, 1) != M68K_LIMIT || s.pc != NESTED_PC + 6 || p.accesses != 9 ||
        w.count != 2 || w.depth || !w.overlap || w.lost != full) {
        fprintf(stderr, "nested slots stop (capacity=%zu): pc=%#x accesses=%u live=%zu\n",
                capacity, s.pc, p.accesses, w.count);
        exit(1);
    }
    // A change in the unconnected high byte must not break a reload match.
    s.a[7] += mirror;
    if (m68k_run(&s, RETURN_PC, 1) != M68K_DONE || p.left || p.accesses != 14 ||
        s.d[0] != 0xdeadbeefu || s.a[2] != 0x9876aabbu || s.a[6] != 0xccdd3344u ||
        s.a[7] != outer + 8 + mirror || w.count || w.depth || !w.overlap || w.lost != full) {
        fprintf(stderr, "nested slots resume (capacity=%zu): pc=%#x accesses=%u missing=%zu live=%zu\n",
                capacity, s.pc, p.accesses, p.left, w.count);
        exit(1);
    }
}

static void check_unmatched_reload(void) {
    // Resume the caller with no recorded prologue. Never infer clean coverage.
    const uint32_t slot = STACK + STACK_BYTES - 8, pc = NESTED_PC + 12;
    const struct observation events[] = {
        {3, M68K_RELOADED, pc, slot - 4, 0, 2},
        {3, M68K_WATCH_LOST, pc, slot - 4, M68K_NO_SAVE, 2},
        {4, M68K_RELOADED, pc, slot, 0, 6}
    };
    struct probe p = {0};
    struct m68k_state s = probe_start(&p, NESTED_PC + 6, events, sizeof events / sizeof *events);
    struct m68k_slot storage[2];
    struct m68k_watch w = {.slots = storage, .capacity = 2};
    s.watch = &w;
    s.a[1] = STACK;
    s.a[7] = slot - 8;
    put_be(p.stack + STACK_BYTES - 4, 4, RETURN_PC);
    if (m68k_run(&s, RETURN_PC, 1) != M68K_DONE || p.left || p.accesses != 5 ||
        s.a[7] != slot + 8 || !w.lost || w.count || w.overlap) {
        fprintf(stderr, "unmatched reload: pc=%#x accesses=%u missing=%zu\n", s.pc, p.accesses, p.left);
        exit(1);
    }
}

static void check_selector(int enabled, int32_t index, uint32_t offset, enum m68k_observation kind) {
    const uint32_t table = SELECTOR_PC + 20, target = table + offset;
    const uint32_t word = (uint16_t)index;
    const struct observation events[] = {
        {2, kind, SELECTOR_PC + 2, STACK, word, 4},
        {2, word > 2 || (word & 1) ? M68K_BAD_WORD : M68K_WORD, SELECTOR_PC + 2, STACK, word, 2},
    };
    struct probe p = {.lookup = table + index, .offset = offset};
    struct m68k_state s = probe_start(&p, SELECTOR_PC, events, enabled ? 1 + WORD_PROFILE : 0);
    put_be(p.stack, 2, word);
    s.a[1] = STACK + 4;
    s.a[2] = STACK + 4;
    s.d[0] = 0x98760000u;
    int known = offset == 6 || offset == 8;
    enum m68k_result result = m68k_run(&s, known ? target : RETURN_PC, 1);
    if (result != (known ? M68K_DONE : M68K_UNMAPPED) || s.pc != target || s.d[0] != (0x98760000u | offset) ||
        p.left || p.accesses != 4 || s.a[7] != STACK + STACK_BYTES - 8 ||
        guest_read(p.stack, s.a[7], 4) != SELECTOR_PC + 14) {
        fprintf(stderr, "selector (observer=%d index=%#x): result=%d pc=%#x accesses=%u missing=%zu\n",
                enabled, word, (int)result, s.pc, p.accesses, p.left);
        exit(1);
    }
}

static void check_words(int enabled, uint16_t first, uint16_t second,
                        enum m68k_observation a, enum m68k_observation b) {
    const uint32_t mirror = STACK + 0x2000000u;
    const struct observation events[] = {
        {1, a, WORD_PC, mirror, first, 2},
        {2, b, WORD_PC, STACK + 2, second, 3}
    };
    struct probe p = {0};
    struct m68k_state s = probe_start(&p, WORD_PC, events, enabled && WORD_PROFILE ? 2 : 0);
    put_be(p.stack, 2, first);
    put_be(p.stack + 2, 2, second);
    put_be(p.stack + STACK_BYTES - 4, 4, RETURN_PC);
    s.a[0] = mirror;
    s.a[1] = STACK + 2;
    if (m68k_run(&s, RETURN_PC, 1) != M68K_DONE || p.left || p.accesses != 3 ||
        s.a[0] != mirror + 2 || s.a[1] != STACK + 4 || !!(s.sr & M68K_C) != (second < first)) {
        fprintf(stderr, "word observations (observer=%d): pc=%#x accesses=%u missing=%zu\n",
                enabled, s.pc, p.accesses, p.left);
        exit(1);
    }
}

static void check_bytes(bool enabled) {
    const uint32_t cell = STACK - 8, odd = cell + 1 + 0x2000000u, mirror = cell + 0x3000000u;
    const uint32_t sp = cell + STACK_BYTES - 4;
    const struct transfer traffic[] = {
        {cell, 1, false}, {odd, 1, false}, {cell, 2, false}, {cell, 4, false},
        {cell + 2, 1, false}, {cell, 1, true}, {mirror, 1, false}, {sp, 4, false}
    };
    const struct observation events[] = {
        {1, M68K_BYTE, BYTE_PC, cell, 0xff, 0xff},
        {2, M68K_BYTE, BYTE_PC + 2, odd, 0, 0},
        {7, M68K_BAD_BYTE, BYTE_PC + 14, mirror, 0x52, 0xff}
    };
    struct probe p = {.traffic = traffic, .transfers = sizeof traffic / sizeof *traffic};
    struct m68k_state s = probe_start(&p, BYTE_PC, events, enabled && BYTE_PROFILE ? 3 : 0);
    if (enabled) s.observe = observe;  // No events allowed without a profile.
    p.window = cell;
    put_be(p.stack, 4, 0xff0081abu);
    put_be(p.stack + STACK_BYTES - 4, 4, RETURN_PC);
    s.a[0] = cell;
    s.a[1] = odd;
    s.a[2] = mirror;
    s.a[7] = sp;
    s.d[1] = 0x12345678u;
    s.d[5] = 0x52;
    if (m68k_run(&s, RETURN_PC, 1) != M68K_DONE || p.left || p.accesses != p.transfers ||
        s.a[7] != sp + 4 || s.d[0] != 0xff || s.d[1] != 0x12345600u || s.d[2] != 0xff00 ||
        s.d[3] != 0xff0081abu || s.d[4] != 0x81 || s.d[6] != 0x52 || s.sr || s.undefined_ccr ||
        guest_read(p.stack, STACK, 4) != 0x520081abu) {
        fprintf(stderr, "byte observations (observer=%d): pc=%#x accesses=%u missing=%zu\n",
                enabled, s.pc, p.accesses, p.left);
        exit(1);
    }
}

static void check_a5_alias(void) {
    const uint32_t cell = STACK - 8, mirror = cell + 0x1000000u, sp = cell + STACK_BYTES - 4;
    const struct transfer traffic[] = {{cell, 4, true}, {mirror, 4, false}, {sp, 4, false}};
    struct probe p = {.traffic = traffic, .transfers = sizeof traffic / sizeof *traffic};
    struct m68k_state s = probe_start(&p, A5_ALIAS_PC, NULL, 0);
    s.observe = observe;  // Neither access is a byte read.
    p.window = cell;
    put_be(p.stack + STACK_BYTES - 4, 4, RETURN_PC);
    s.a[0] = mirror;
    s.a[5] = STACK + 4;
    s.a[7] = sp;
    s.d[0] = 0x12345678u;
    if (m68k_run(&s, RETURN_PC, 1) != M68K_DONE || p.accesses != p.transfers ||
        s.a[7] != sp + 4 || s.d[1] != 0x12345678u || guest_read(p.stack, STACK, 4) != s.d[1]) {
        fprintf(stderr, "A5 RAM alias: pc=%#x accesses=%u D1=%#x\n", s.pc, p.accesses, s.d[1]);
        exit(1);
    }
}

static void check_poll(uint32_t start, bool completes) {
    const bool beq = start == POLL_BEQ_PC;
    const uint32_t callback = start + 10, test = start + 26;
    const uint32_t sp = POLL_ADDR + STACK_BYTES - 4;
    const struct transfer traffic[] = {
        {sp - 4, 4, true}, {sp - 8, 4, true}, {POLL_ADDR, 2, true},
        {POLL_ADDR, 2, false}, {POLL_ADDR, 2, false}, {POLL_ADDR, 2, false},
        {sp - 8, 4, false}, {sp - 4, 4, false},
        {sp - 4, 4, true}, {sp - 4, 4, false}, {sp, 4, false}
    };
    // A negative word with a zero low byte distinguishes N from Z. Keep
    // the third sample busy in the runs where the device never responds.
    const uint16_t armed = beq ? 0 : 1;
    const uint16_t samples[] = {armed, beq ? 0 : 0x8000, completes ? (beq ? 0x8000 : 0) : armed};
    struct probe p = {.traffic = traffic, .transfers = sizeof traffic / sizeof *traffic, .samples = samples};
    struct m68k_state s = probe_start(&p, start, NULL, 0);
    p.window = POLL_ADDR;
    put_be(p.stack + STACK_BYTES - 4, 4, RETURN_PC);
    s.a[5] = STACK + 4;
    s.a[7] = sp;
    s.d[0] = 0x11223344u;
    s.d[1] = 0x55667788u;
    s.sr = 0x271f;
    // Caller, callee prologue and two turns. Resume at TST, not the store.
    if (m68k_run(&s, RETURN_PC, 4) != M68K_LIMIT || s.pc != test || p.accesses != 5 ||
        p.stack[0] || p.stack[1] != armed || s.a[7] != sp - 8 || s.a[2] != s.d[0] || s.a[3] ||
        s.sr != (0x2710u | (beq ? M68K_Z : M68K_N)) || s.undefined_ccr) {
        fprintf(stderr, "poll %#x stop: pc=%#x accesses=%u sr=%#x\n", start, s.pc, p.accesses, s.sr);
        exit(1);
    }
    // Attach the observer just for the next sample. No profile covers it.
    s.observe = observe;
    const uint16_t sr = 0x2710u | (!samples[2] ? M68K_Z : samples[2] & 0x8000 ? M68K_N : 0);
    if (m68k_run(&s, RETURN_PC, 1) != M68K_LIMIT || s.pc != (completes ? test + 8 : test) ||
        p.accesses != 6 || s.a[7] != sp - 8 || s.a[2] != 0x11223344u || s.a[3] ||
        s.sr != sr || s.undefined_ccr) {
        fprintf(stderr, "poll %#x resume (completion=%d): pc=%#x accesses=%u sr=%#x\n",
                start, completes, s.pc, p.accesses, s.sr);
        exit(1);
    }
    if (!completes) return;
    s.observe = NULL;
    // Only a real exit may reload A2, return, call through A2 and finish.
    if (m68k_run(&s, RETURN_PC, 4) != M68K_DONE || s.pc != RETURN_PC || p.accesses != p.transfers ||
        s.a[7] != sp + 4 || s.a[2] != callback || s.a[3] != 0x55667788u ||
        s.d[0] != 0x11223344u || s.d[1] != 0x55667788u || s.sr != sr || s.undefined_ccr) {
        fprintf(stderr, "poll %#x return: pc=%#x accesses=%u A2=%#x A3=%#x sr=%#x\n",
                start, s.pc, p.accesses, s.a[2], s.a[3], s.sr);
        exit(1);
    }
}

static void copy_observation(void *user, enum m68k_observation kind, uint32_t pc,
                             uint32_t address, uint32_t value, uint32_t expected) {
    if (kind == M68K_COPY_WINDOW || kind == M68K_BAD_COPY_WINDOW)
        observe(user, kind, pc, address, value, expected);
}

static void check_copy_window(unsigned places, bool enabled) {
    // Stop at the copy helper. Even the failing case must still push the
    // real caller arguments and return PC, with no additional bus reads.
    const uint32_t sp = STACK + STACK_BYTES - 8, first = sp - 4 - 20 + 1;
    const uint32_t n = places + 1;
    const struct observation event = {
        20 + places, places <= 2 ? M68K_COPY_WINDOW : M68K_BAD_COPY_WINDOW,
        COPY_CALL, first, n, 4
    };
    struct probe p = {0};
    struct m68k_state s = probe_start(&p, COPY_START, &event, enabled);
    s.observe = enabled ? copy_observation : NULL;
    s.a[7] = sp;
    s.d[2] = places;
    put_be(p.stack + STACK_BYTES - 4, 4, 0x12345678u);
    if (m68k_run(&s, COPY_HELPER, 32) != M68K_DONE || p.left || p.accesses != event.after ||
        s.a[7] != sp - 52 || guest_read(p.stack, s.a[7], 4) != COPY_CALL + 4 ||
        guest_read(p.stack, s.a[7] + 4, 4) != 0x12345678u ||
        guest_read(p.stack, s.a[7] + 8, 4) != first || guest_read(p.stack, s.a[7] + 12, 4) != n) {
        fprintf(stderr, "copy window (places=%u, observer=%d): pc=%#x accesses=%u missing=%zu\n",
                places, enabled, s.pc, p.accesses, p.left);
        exit(1);
    }
}

static void check_threshold(bool enabled, uint32_t chunk, unsigned zeros, unsigned flags, bool resume) {
    // Negative: stop at the first store, before following an unbounded scan.
    const bool negative = chunk >> 31;
    const uint32_t stop = negative ? THRESHOLD_PC + 4 : RETURN_PC;
    const uint32_t slot = STACK + 12, dest = STACK + 20, sp = STACK + STACK_BYTES - 4;
    struct transfer traffic[9];
    struct observation events[3];
    unsigned n = 0;
    for (unsigned i = 0; i <= zeros; ++i) {
        if (i) traffic[n++] = (struct transfer){dest + i - 1, 1, true};
        traffic[n++] = (struct transfer){slot, 4, false};
        traffic[n++] = (struct transfer){THRESHOLD_TABLE + 4 * i, 4, false};
        events[i] = (struct observation){n, negative ? M68K_NEGATIVE_CHUNK : M68K_THRESHOLD,
                                         THRESHOLD_CMP, THRESHOLD_TABLE, chunk, 2};
    }
    if (!negative) traffic[n++] = (struct transfer){sp, 4, false};
    struct probe p = {.traffic = traffic, .transfers = n};
    struct m68k_state s = probe_start(&p, THRESHOLD_PC, events, enabled && !resume ? zeros + 1 : 0);
    put_be(p.stack + (slot - STACK), 4, resume ? 0 : chunk);
    put_be(p.stack + STACK_BYTES - 4, 4, RETURN_PC);
    s.a[6] = slot + 12;
    s.a[1] = dest;
    s.d[4] = ~chunk;
    s.sr = 0x271f;
    if (resume) {
        // Attach only after the first comparison. Change the frame slot
        // while stopped: subsequent events must use the fresh MOVE.L.
        if (m68k_run(&s, THRESHOLD_PC + 4, 4) != M68K_DONE || p.accesses != 2 || s.d[4]) {
            fprintf(stderr, "threshold pause: pc=%#x accesses=%u\n", s.pc, p.accesses);
            exit(1);
        }
        put_be(p.stack + (slot - STACK), 4, chunk);
        p.next = events + 1;
        p.left = zeros;
        s.observe = observe;
    }
    if (m68k_run(&s, stop, 16) != M68K_DONE || s.pc != stop || p.left || p.accesses != n ||
        s.d[4] != chunk || s.d[1] != zeros || s.a[1] != dest + zeros || s.a[7] != sp + (negative ? 0 : 4) ||
        s.sr != (0x2700u | flags) || s.undefined_ccr ||
        (zeros && guest_read(p.stack, dest, zeros) != (zeros == 1 ? 0x30u : 0x3030u))) {
        fprintf(stderr, "threshold (chunk=%#x observer=%d): pc=%#x accesses=%u missing=%zu sr=%#x\n",
                chunk, enabled, s.pc, p.accesses, p.left, s.sr);
        exit(1);
    }
}

static void check_threshold_bypass(void) {
    // Enter the BLT with inherited flags and no preceding comparison.
    struct probe p = {0};
    struct m68k_state s = probe_start(&p, THRESHOLD_BLT, NULL, 0);
    s.observe = observe;
    s.sr = M68K_Z;
    put_be(p.stack + STACK_BYTES - 4, 4, RETURN_PC);
    if (m68k_run(&s, RETURN_PC, 2) != M68K_DONE || p.accesses != 1 || s.sr != M68K_Z) {
        fprintf(stderr, "threshold bypass: pc=%#x accesses=%u sr=%#x\n", s.pc, p.accesses, s.sr);
        exit(1);
    }
}

static void check_padding(uint32_t pc, bool enabled, uint32_t input, uint32_t stores,
                          uint32_t final, unsigned flags) {
    // Stop before the pretest. A zero BNE input would run through wrap;
    // in that case observe only the test, not the first store.
    const bool wrap = stores == UINT32_MAX;
    const unsigned tests = wrap ? 1 : stores + 1;
    struct observation events[3];
    for (unsigned i = 0; i < tests; ++i) {
        uint32_t n = pc == UP_PC ? input + i : input - i;
        events[i] = (struct observation){i, M68K_PADDING, pc + 6, STACK + i, n, stores - i};
    }
    struct probe p = {0};
    struct m68k_state s = probe_start(&p, pc, events, enabled ? tests : 0);
    s.d[0] = input;
    s.a[0] = STACK;
    put_be(p.stack + STACK_BYTES - 4, 4, RETURN_PC);
    if (m68k_run(&s, pc + 6, 2) != M68K_DONE || s.d[0] != input || p.accesses ||
        m68k_run(&s, wrap ? pc + 2 : RETURN_PC, 10) != M68K_DONE || p.left ||
        p.accesses != (wrap ? 0 : tests) || s.d[0] != final || s.a[0] != STACK + (wrap ? 0 : stores) ||
        s.sr != flags || s.undefined_ccr || (stores == 2 && guest_read(p.stack, STACK, 2) != 0xa5a5)) {
        fprintf(stderr, "padding %#x: input=%#x D0=%#x sr=%#x accesses=%u missing=%zu\n",
                pc, input, s.d[0], s.sr, p.accesses, p.left);
        exit(1);
    }
}

static void check_record(bool enabled) {
    const uint32_t first = 0xfffffff6u;
    const struct observation events[] = {
        {1, M68K_RECORD, RECORD_PC, first, 3, 6},
        {2, M68K_RECORD, RECORD_PC, first + 6, 7, 6},
        {3, M68K_RECORD, RECORD_PC, first + 12, 0, 6}
    };
    struct probe p = {0};
    struct m68k_state s = probe_start(&p, RECORD_PC, events, enabled ? 3 : 0);
    p.window = first;
    s.a[1] = first;
    s.a[7] = first + STACK_BYTES - 4;
    s.d[6] = 0xbeeffffeu;
    p.stack[0] = 3;
    put_be(p.stack + STACK_BYTES - 4, 4, RETURN_PC);
    if (m68k_run(&s, RETURN_PC, 2) != M68K_LIMIT || s.pc != RECORD_PC ||
        s.a[1] != first + 6 || p.accesses != 1) {
        fprintf(stderr, "record pause: pc=%#x accesses=%u\n", s.pc, p.accesses);
        exit(1);
    }
    p.stack[6] = 7;  // A probe must not have sampled this byte early.
    if (m68k_run(&s, RETURN_PC, 5) != M68K_DONE || p.accesses != 4 || p.left ||
        s.a[1] != first + 12 || s.d[6] != 0xbeef0000u || s.sr != (M68K_X | M68K_Z) || s.undefined_ccr) {
        fprintf(stderr, "record resume: pc=%#x sr=%#x accesses=%u missing=%zu\n", s.pc, s.sr, p.accesses, p.left);
        exit(1);
    }
}

static void observation_checks(void) {
    check_threshold_bypass();
    check_threshold(true, 7, 1, 0, true);
    check_poll(POLL_BEQ_PC, false);
    check_poll(POLL_BEQ_PC, true);
    check_poll(POLL_BNE_PC, false);
    check_poll(POLL_BNE_PC, true);
    check_a5_alias();
    check_nested_slots(3);
    check_nested_slots(2);
    check_unmatched_reload();
    check_wrapped_slots(true, true, false);
    for (int enabled = 0; enabled <= 1; ++enabled) {
        check_padding(SIGNED_PC, enabled, 2, 2, UINT32_MAX, M68K_X | M68K_N | M68K_C);
        check_padding(SIGNED_PC, enabled, 0x80000000u, 0, 0x7fffffffu, M68K_V);
        check_padding(UP_PC, enabled, 0xfffffffdu, 2, 0, M68K_X | M68K_Z | M68K_C);
        check_padding(DOWN_PC, enabled, 3, 2, 0, M68K_Z);
        check_padding(DOWN_PC, enabled, 0, UINT32_MAX, UINT32_MAX, M68K_X | M68K_N | M68K_C);
        check_record(enabled);
        check_threshold(enabled, 7, 1, 0, false);
        check_threshold(enabled, 0, 2, M68K_Z, false);
        check_threshold(enabled, 0x80000000u, 0, M68K_V, false);
        check_copy_window(2, enabled);
        check_copy_window(3, enabled);
        check_wrapped_slots(false, enabled, true);
        check_wrapped_slots(true, enabled, true);
        check_spill(enabled, 0);
        check_spill(enabled, 1);
        check_bytes(enabled);
        check_words(enabled, 2, 3, M68K_WORD, M68K_WORD);
        check_words(enabled, 1, 4, M68K_BAD_WORD, M68K_BAD_WORD);
        check_words(enabled, 6, 0, M68K_BAD_WORD, M68K_WORD);
        check_selector(enabled, 0, 6, M68K_SELECTOR);
        check_selector(enabled, 4, 8, M68K_SELECTOR);
        check_selector(enabled, 2, 0x2000, M68K_SELECTOR);
        check_selector(enabled, 1, 0x2000, M68K_BAD_SELECTOR);
        check_selector(enabled, 6, 0x2000, M68K_BAD_SELECTOR);
        check_selector(enabled, -2, 0x2000, M68K_BAD_SELECTOR);
    }
}
'''


def adapter(mode, source, expected):
    names = re.findall(r'^enum m68k_result (sub_[0-9a-fA-F]+)\(', source, re.MULTILINE)
    entries = {int(name[4:], 16) for name in names}
    if entries != expected or len(names) != len(entries):
        raise ValueError(f'{mode}: function definitions disagree with funcs: '
                         f'missing={sorted(expected - entries)}, extra={sorted(entries - expected)}, '
                         f'duplicates={len(names) - len(entries)}')
    return ('\nstatic enum m68k_result (*const functions[])(struct m68k_state *, uint32_t, uint64_t *) = {\n'
            + ', '.join(names) + '\n};\n' + ADAPTER)


def native(args, folder, image, inputs, extra_roots, fixture_pcs):
    checks = [f'{{{pc:#x}, {sr}, M68K_DONE, 0, {a:#x}u, {b:#x}u, "M68K_DONE"}}' for pc, a, b, sr in inputs]
    # LEA helper,A2; JSR (A2) twice. Save D0/A1/A2, store through A0,
    # and restore all three. A0 can alias the saved A2.
    fixture_pcs['SPILL_PC'] = CODE + len(image)
    image.extend(bytes.fromhex('45fa 0008 4e92 4e92 4e75 48e7 8060 20bc 1234 5678 4cdf 0601 4e75'))
    # The sole caller supplies A2 from A5. Resume in its callee, discard
    # (A1), then use -4(A2) as a byte index into three word slots.
    extra_roots.append(CODE + len(image))
    image.extend(bytes.fromhex('45ed 0000 6102 4e75'))
    fixture_pcs['SELECTOR_PC'] = CODE + len(image)
    image.extend(bytes.fromhex('3011 302a fffc 303b 000c 4ebb 0008 4a42 6608 4e75 0006 0008 0008 4e75 4e75'))
    # CMPM.W (A0)+,(A1)+ issues two reads at the same PC.
    fixture_pcs['WORD_PC'] = CODE + len(image)
    image.extend(bytes.fromhex('b348 4e75'))
    extra_roots.extend((fixture_pcs['SPILL_PC'], fixture_pcs['WORD_PC']))
    # Read two profiled bytes, a word, a long and an unprofiled byte.
    # Write D5.B through A0, then reread that cell through its A2 mirror.
    fixture_pcs['BYTE_PC'] = CODE + len(image)
    image.extend(bytes.fromhex('1010 1211 3410 2610 1828 0002 1085 1c12 4e75'))
    # MOVE.L D0,-12(A5); MOVE.L (A0),D1; RTS. A0 is a physical alias.
    fixture_pcs['A5_ALIAS_PC'] = CODE + len(image)
    image.extend(bytes.fromhex('2b40 fff4 2210 4e75'))
    extra_roots.extend((fixture_pcs['BYTE_PC'], fixture_pcs['A5_ALIAS_PC']))
    # Save A2; replace and restore a byte and a word; pop A2; write again.
    fixture_pcs['WRAPPED_PC'] = CODE + len(image)
    image.extend(bytes.fromhex('2f0a 10bc 00aa 10bc 0044 32bc bbcc 32bc 3344 245f 10bc 0055 4e75'))
    # MOVEM.L D0/A2/A6,-(SP); BSR child; write a long; MOVEM.L (SP)+,...; RTS.
    # child: LINK A6,#0; write a byte each via A0 and A3; UNLK A6; RTS.
    fixture_pcs['NESTED_PC'] = CODE + len(image)
    image.extend(bytes.fromhex('48e7 8022 610c 22bc aabb ccdd 4cdf 4401 4e75'
                               ' 4e56 0000 10bc 0044 16bc 0044 4e5e 4e75'))
    extra_roots.extend((fixture_pcs['WRAPPED_PC'], fixture_pcs['NESTED_PC']))
    # Keep the status word below the stack and outside both read profiles.
    # LEA callback,A2; BSR poll; JSR (A2); RTS. Callback: MOVEA.L D1,A3; RTS.
    # Poll saves and clobbers A2, arms the port once, then TST.W / Bcc.S
    # repeatedly samples it before restoring A2 and returning.
    status = fixture_pcs['POLL_ADDR'] = STACK - 4
    for name, arm, branch in [('POLL_BEQ_PC', 0, '67f8'), ('POLL_BNE_PC', 1, '66f8')]:
        start = fixture_pcs[name] = CODE + len(image)
        extra_roots.extend((start, start + 10))
        image.extend(bytes.fromhex('45fa 0008 6108 4e92 4e75 2641 4e75 2f0a 2440'
                                   f' 33fc {arm:04x} {status:08x} 4a79 {status:08x} {branch} 245f 4e75'))
    # A four-byte scratch window. Reserve the first byte for rounding,
    # store a point and pad through the inclusive limit in A0.
    fixture_pcs['COPY_START'] = CODE + len(image)
    extra_roots.append(fixture_pcs['COPY_START'])
    image.extend(bytes.fromhex('4e56 ffec 48e7 0c10 2a2e 0008 42ae fff8 4a00 670c'
                               ' 2045 10fc 002d 2a08 52ae fff8 47ee ffec 16fc 0020 2d4b fff4'
                               ' 2d4b fff0 16fc 002e 2242 d3ee fff0 2049 6004 16fc 0030 b7c8 63f8'
                               ' 2648 4213 280b 98ae fff4 2004 5280 2f00 2f2e fff4 2f05'))
    fixture_pcs['COPY_CALL'] = CODE + len(image)
    image.extend(bytes.fromhex('4eba 0016 2004 d0ae fff8 4fef 000c 4cee 0830 ffe0 4e5e 4e75'))
    fixture_pcs['COPY_HELPER'] = CODE + len(image)
    image.extend(bytes.fromhex('226f 0004 206f 0008 222f 000c 2009 6002 12d8 51c9 fffc 4e75'))
    # D1 counts leading zeros written via A1. Compare -12(A6) in D4
    # against the indexed table [10, 1, 0]. A second loop admits direct
    # entry to BLT via BEQ, so that branch is separately dispatchable.
    threshold = fixture_pcs['THRESHOLD_PC'] = CODE + len(image)
    extra_roots.append(threshold)
    prefix = bytes.fromhex('7200 6006 12fc 0030 5281 2641 280b e584 2644 41fa 000e 282e fff4')
    fixture_pcs['THRESHOLD_CMP'] = threshold + len(prefix)
    loop = prefix + bytes.fromhex('b8b0 b800 6de4 4e75')
    fixture_pcs['THRESHOLD_TABLE'] = threshold + len(loop)
    scan = loop + struct.pack('>III', 10, 1, 0)
    image.extend(scan)
    bypass = CODE + len(image)
    extra_roots.append(bypass)
    fixture_pcs['THRESHOLD_BLT'] = bypass + 2 + len(loop) - 4
    image.extend(bytes.fromhex('671e') + scan)
    for name, control in [('SIGNED_PC', '5380 6cf8'), ('UP_PC', '5280 66f8'), ('DOWN_PC', '5380 66f8')]:
        fixture_pcs[name] = CODE + len(image)
        extra_roots.append(fixture_pcs[name])
        image.extend(bytes.fromhex(f'6004 10fc 00a5 {control} 4e75'))
    fixture_pcs['RECORD_PC'] = CODE + len(image)
    extra_roots.append(fixture_pcs['RECORD_PC'])
    image.extend(bytes.fromhex('4a11 6708 5246 43e9 0006 60f4 4e75'))
    for code, sr, result, vector in PROBES:
        pc = CODE + len(image)
        extra_roots.append(pc)
        image.extend(bytes.fromhex(code))
        checks.append(f'{{{pc:#x}, {sr}, {result}, {vector}, 0, 0, "{result}"}}')
    rows = ',\n'.join(checks)
    path = folder / 'cases.bin'
    path.write_bytes(image)
    entries = dict.fromkeys(pc for pc, *_ in inputs)
    entries.update(dict.fromkeys(extra_roots))
    roots = [word for pc in entries for word in ('--entry', hex(pc))]
    command = [args.tool.resolve(), '--raw', 'm68k', '--base', hex(CODE), *roots]
    if args.stack_profile:
        # The first four bytes are scratch, not stack. One fixed write ends
        # exactly at the declared floor; the other changes the actual target.
        command.extend(['--stack', f'{STACK + 4:#x}:{STACK + STACK_BYTES:#x}'])
    if args.a5_profile:
        command.extend(['--a5', hex(STACK + 4)])
    if args.word_profile:
        # With --a5-profile the first cell's mirror constrains the selector.
        # Slot +4 is still inside the table even though this bound excludes it.
        command.extend(['--word', f'{STACK + 0x1000000:#x}:2:2', '--word', f'{STACK + 2:#x}:3:1'])
    if args.byte_profile:
        # Two adjacent bytes below both word cells and the declared stack.
        command.extend(['--byte', f'{STACK - 8 + 0x1000000:#x}:255', '--byte', f'{STACK - 7:#x}:0'])
    modes = MODES if args.mode == 'all' else (args.mode,)
    if args.mode != 'unit':
        listing = subprocess.check_output([*command, 'funcs', path], text=True, timeout=60)
        expected = {int(line.split()[0], 16) for line in listing.splitlines() if line.strip()}
        if missing := entries.keys() - expected:
            raise ValueError(f'funcs omitted requested roots: {sorted(missing)}')
    for mode in modes:
        source = subprocess.check_output([*command, mode, path], text=True, timeout=60)
        src = folder / f'{mode}.c'
        with src.open('w') as f:
            f.write(source)
            if mode != 'unit':
                f.write(adapter(mode, source, expected))
            f.write(f'\n#define WORD_PROFILE {int(args.word_profile)}\n')
            f.write(f'#define BYTE_PROFILE {int(args.byte_profile)}\n')
            for name, pc in fixture_pcs.items():
                f.write(f'\n#define {name} {pc:#x}u\n')
            f.write(f'\n#define CODE {CODE}u\n#define IMAGE_SIZE {len(image)}u\n#define RETURN_PC {RETURN}u\n'
                    f'#define STACK {STACK}u\n#define STACK_BYTES {STACK_BYTES}u\n'
                    'struct check { uint32_t pc, sr; enum m68k_result result; unsigned vector; uint32_t d0, d1; const char *name; };\n'
                    f'static const struct check checks[] = {{\n{rows}\n}};\n')
            f.write(HARNESS)
            f.write(OBSERVATIONS)
        exe = folder / mode
        subprocess.run([args.cc, '-std=c11', '-Wall', '-Wextra', '-Werror', src, '-o', exe], check=True, timeout=90)
        result = subprocess.check_output([exe], input=image, timeout=10)
        expected_size = NATIVE_RECORD.size * len(inputs)
        if len(result) != expected_size:
            raise ValueError(f'{mode} produced {len(result)} bytes, expected {expected_size}')
        yield mode, NATIVE_RECORD.iter_unpack(result)


def compare(args, folder):
    cases = arithmetic(args.all)
    image = bytearray()
    fixtures_by_pc, extra_roots, fixture_pcs = fixtures(image)
    inputs = [(pc, 0, 0, 0x10) for pc in fixtures_by_pc]
    expected = [fixture_reference(image, pc, folder) for pc in fixtures_by_pc]
    stack = bytes(STACK_BYTES - 4) + struct.pack('>I', RETURN)
    # Only the QEMU launcher loads immediate inputs. Compile each operation
    # once and exercise the generated C with different runtime registers.
    addresses = {}
    for (op, a, b, sr), values in zip(cases, ops.qemu(cases, folder), strict=True):
        if op not in addresses:
            addresses[op] = CODE + len(image)
            image.extend(struct.pack('>HH', op, 0x4e75))
        inputs.append((addresses[op], a, b, sr))
        d0, d1, *bits = values
        flags = sum(bit << i for i, bit in enumerate(reversed(bits)))
        # The shared register operations only touch D0, D1 and CCR; RTS pops RETURN.
        expected.append((d0, d1, *([0] * 13), STACK + STACK_BYTES, flags, stack))

    failures = 0
    for mode, actual in native(args, folder, image, inputs, extra_roots, fixture_pcs):
        failures += compare_mode(mode, inputs, expected, actual, fixtures_by_pc, cases)
    return int(bool(failures))


def compare_mode(mode, inputs, expected, actual, fixtures_by_pc, cases):
    failures = 0
    for i, ((pc, *_), want, got) in enumerate(zip(inputs, expected, actual, strict=True)):
        mask = 0x1f
        if pc in fixtures_by_pc:
            label = fixtures_by_pc[pc]
        else:
            op, a, b, ccr = cases[i - len(fixtures_by_pc)]
            label = f'op={op:#06x} D0={a:#x} D1={b:#x} CCR={ccr:#x}'
            if op in (0x80c1, 0x81c1) and want[16] & 2:
                mask = 0x13  # N,Z undefined on word quotient overflow.
        diffs = [f'{r}={want[j]:#x}/{got[j]:#x}' for j, r in enumerate(REGS) if want[j] != got[j]]
        if got[18] != (mask ^ 0x1f):
            diffs.append(f'undefined_ccr={mask ^ 0x1f:#x}/{got[18]:#x}')
        if (want[16] ^ got[16]) & mask:
            diffs.append(f'CCR(mask={mask:#x})={want[16] & mask:#x}/{got[16] & mask:#x}')
        if want[17] != got[17]:
            n = next(j for j in range(STACK_BYTES) if want[17][j] != got[17][j])
            diffs.append(f'[{STACK+n:#x}]={want[17][n]:#04x}/{got[17][n]:#04x}')
        if diffs:
            failures += 1
            print(f'{mode}: {pc:#x} {label} QEMU/C: {", ".join(diffs)}', file=sys.stderr)
    print(f'{mode}: Compared {len(inputs)} executions ({len(cases)} operand cases, {len(fixtures_by_pc)} fixtures) '
          f'with QEMU m68000: {failures} mismatches; {len(PROBES)} native status checks and observer checks passed')
    return failures


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('tool', type=Path)
    parser.add_argument('--cc', default='gcc')
    parser.add_argument('--mode', choices=(*MODES, 'all'), default='unit',
                        help='C output to compile and execute against QEMU (default: unit)')
    parser.add_argument('--stack-profile', action='store_true', help='declare the synthetic stack bounds to the tool')
    parser.add_argument('--a5-profile', action='store_true', help='declare the synthetic scratch base, including a deliberately relocated case')
    parser.add_argument('--word-profile', action='store_true', help='check declared word bounds and their 24-bit mirrors')
    parser.add_argument('--byte-profile', action='store_true', help='check declared byte reads and their 24-bit mirrors')
    parser.add_argument('--all', action='store_true', help='run all operands, not two samples per opcode/width')
    args = parser.parse_args()
    try:
        with tempfile.TemporaryDirectory(prefix='m68k-c-') as tmp:
            return compare(args, Path(tmp))
    except subprocess.CalledProcessError as e:
        parser.error(f'{e.cmd[0]} exited with status {e.returncode}')
    except subprocess.TimeoutExpired as e:
        parser.error(f'{e.cmd[0]} timed out after {e.timeout}s')
    except (OSError, ValueError) as e:
        parser.error(str(e))


if __name__ == '__main__':
    raise SystemExit(main())
