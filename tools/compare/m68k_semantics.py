#!/usr/bin/env python3
"""Compare constant MC68000 lifts with QEMU and Ghidra's P-code emulator.

Only the synthetic instructions generated here are executed. No ROM input.
Usage: GHIDRA_INSTALL_DIR=... python3 tools/compare/m68k_semantics.py target/bloodcomp
"""
import argparse
from collections import Counter
import json
from pathlib import Path
import random
import re
import struct
import subprocess
import tempfile

from ghidra_rom import LANGUAGE


REGISTERS = ('D0', 'D1', 'XF', 'NF', 'ZF', 'VF', 'CF')


def cases():
    rng = random.Random(609)
    boundaries = [(0x80000000, 1), (0xffffffff, 1), (0x7fffffff, 1), (0x80, 0xff), (0x7f, 1),
                  (0x8000, 0xffff), (1, 0x8000), (0, 0), (0x8001, 0x7fff), (0x71234567, 0x4567abcd)]
    # D1 source, D0 destination, or D0 alone. The three sizes have consecutive opmodes.
    sized = [0xd001, 0x9001, 0xb001, 0x8001, 0xc001, 0xb300, 0xd101, 0x9101,
             0x4000, 0x4400, 0x4600, 0x4200, 0x4a00, 0x5200, 0x5300]
    fixed = [0x1001, 0x3001, 0x2001, 0x4840, 0x4880, 0x48c0, 0xc0c1, 0xc1c1,
             0x80c1, 0x81c1, 0x0300, 0x0340, 0x0380, 0x03c0]
    for op in sized + fixed:
        for size in ([0, 64, 128] if op in sized else [0]):
            for a, b in boundaries + [(rng.getrandbits(32), rng.getrandbits(32)) for _ in range(3)]:
                if op in (0x80c1, 0x81c1) and not b & 0xffff:
                    continue  # This comparison has no exception handler.
                yield op | size, a, b, rng.randrange(32)
    for op in (0xe220, 0xe320, 0xe228, 0xe328, 0xe230, 0xe330, 0xe238, 0xe338):
        for size in (0, 64, 128):
            for count in (0, 1, 2, 7, 8, 9, 15, 16, 17, 31, 32, 33, 34, 63, 64, 127):
                yield op | size, rng.getrandbits(32), count, rng.randrange(32)


def snippet(op, a, b, flags):
    # move.l #a,d0; move.l #b,d1; moveq #0,d6; move.w #flags,ccr; instruction
    return struct.pack('>HIHIHHHH', 0x203c, a, 0x223c, b, 0x7c00, 0x44fc, flags, op)


def qemu(inputs, folder):
    # One Linux ELF containing only the fixed register operations above and a write/exit
    # epilogue. This avoids a guest toolchain and one emulator startup per instruction.
    base, buffer = 0x10000, 0x100000
    record = struct.Struct('>II5Bx')
    size = record.size * len(inputs)
    code = bytearray(struct.pack('>HI', 0x2c7c, buffer))  # movea.l #buffer,a6
    for case in inputs:
        code.extend(snippet(*case))
        # SMI, SEQ, SVS, SCS leave flags alone. ROXL.B then copies X into the zero D6.
        # Write D0, D1, XNZVC and a padding byte via (a6)+, in that order.
        code.extend(bytes.fromhex('5bc2 57c3 59c4 55c5 e316 2cc0 2cc1 1cc6 1cc2 1cc3 1cc4 1cc5 1cc6'))
    code.extend(struct.pack('>HHHIHI', 0x7004, 0x7201, 0x243c, buffer, 0x263c, size))
    code.extend(bytes.fromhex('4e40 7001 7200 4e40'))
    header = struct.pack('>16sHHIIIIIHHHHHH', b'\x7fELF\1\2\1', 2, 4, 1, base + 256, 52, 0, 0, 52, 32, 1, 0, 0, 0)
    header += struct.pack('>8I', 1, 0, base, base, 256 + len(code), buffer + size - base, 7, 0x1000)
    exe = folder / 'reference'
    exe.write_bytes(header.ljust(256, b'\0') + code)
    exe.chmod(0o700)
    output = subprocess.check_output(['qemu-m68k', '-cpu', 'm68000', exe], cwd=folder, timeout=15)
    if len(output) != size:
        raise ValueError(f'QEMU produced {len(output)} bytes, expected {size}')
    return [(a, b, *(int(bool(f)) for f in flags)) for a, b, *flags in record.iter_unpack(output)]


def pcode(inputs):
    import pyghidra
    pyghidra.start(verbose=False)
    from ghidra.framework import Application
    from ghidra.program.model.lang import LanguageID
    from ghidra.program.util import DefaultLanguageService
    from ghidra.pcode.emu import PcodeEmulator
    from ghidra.pcode.exec import PcodeExecutorStatePiece
    from jpype import JByte

    lang = DefaultLanguageService.getLanguageService().getLanguage(LanguageID(LANGUAGE))
    regs = [lang.getRegister(name) for name in REGISTERS]
    em = PcodeEmulator(lang)
    thread = em.newThread()
    state, space = thread.getState(), lang.getDefaultSpace()
    data = b''.join(struct.pack('>H6x', op) for op, *_ in inputs)
    em.getSharedState().setVar(space.getAddress(0x1000), len(data), False, JByte[:](data))
    outputs = []
    for k, (_, a, b, flags) in enumerate(inputs):
        thread.overrideCounter(space.getAddress(0x1000 + 8 * k))
        for reg, value in zip(regs, (a, b, *(flags >> n & 1 for n in range(4, -1, -1))), strict=True):
            state.setVar(reg, JByte[:](value.to_bytes(reg.getMinimumByteSize(), 'big')))
        thread.stepInstruction()
        outputs.append(tuple(int.from_bytes(bytes(state.getVar(reg, PcodeExecutorStatePiece.Reason.INSPECT)), 'big')
                             for reg in regs))
    return str(Application.getApplicationVersion()), outputs


def lift(tool, inputs, folder):
    path = folder / 'cases.bin'
    data, entries = bytearray(), []
    for case in inputs:
        entries.append(hex(len(data)))
        data.extend(snippet(*case) + b'\x4e\x75')  # rts
    path.write_bytes(data)
    roots = [word for entry in entries for word in ('--entry', entry)]
    command = [tool.resolve(), '--raw', 'm68k', *roots, 'ir', path, *entries]
    text = subprocess.check_output(command, text=True, timeout=30)
    results = {}
    for name, body in re.findall(r'^sub_([a-f0-9]+):\n(.*?)(?=^sub_|\Z)', text, re.M | re.S):
        match = re.search(r'^    return 0x([0-9a-f]+):32 / _ high:0x([0-9a-f]+):32$', body, re.M)
        if not match or 'UNMODELLED' in body:
            raise ValueError(f'missing constant result at sub_{name}')
        bits = {k: int(v) for k, v in re.findall(r'^    ([xnzvc]) = 0x([01]):1$', body, re.M)}
        results[hex(int(name, 16))] = (*[int(x, 16) for x in match.groups()], *(bits.get(k) for k in 'xnzvc'))
    if results.keys() != set(entries):
        raise ValueError('IR did not cover the generated entries')
    return [results[e] for e in entries]


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('tool', type=Path)
    parser.add_argument('--json', type=Path)
    args = parser.parse_args()
    inputs = list(cases())
    with tempfile.TemporaryDirectory(prefix='m68k-cases-') as tmp:
        reference = qemu(inputs, Path(tmp))
        lifted = lift(args.tool, inputs, Path(tmp))
    version, ghidra = pcode(inputs)
    report = dict(cases=len(inputs), fields=0, ghidra_version=version, language=LANGUAGE,
                  tool_mismatches=[], ghidra_mismatches=[])
    for case, expected, got, gh in zip(inputs, reference, lifted, ghidra, strict=True):
        # N and Z are architecturally undefined on word quotient overflow.
        fields = [i for i in range(7) if not (i in (3, 4) and case[0] in (0x80c1, 0x81c1) and expected[5])]
        report['fields'] += len(fields)
        for source, values in (('tool', got), ('ghidra', gh)):
            diff = {REGISTERS[i]: [expected[i], values[i]] for i in fields if expected[i] != values[i]}
            if diff:
                op, a, b, ccr = case
                report[source + '_mismatches'].append(dict(opcode=hex(op), d0=hex(a), d1=hex(b), ccr=hex(ccr),
                                                          qemu_vs_observed=diff))
    print(f"{len(inputs)} cases, {report['fields']} defined fields; Ghidra {version} {LANGUAGE}")
    for key in ('tool_mismatches', 'ghidra_mismatches'):
        counts = Counter(field for diff in report[key] for field in diff['qemu_vs_observed'])
        print(f'{key} vs QEMU m68000: {len(report[key])} cases, {dict(counts)}')
    if args.json:
        if args.json.exists() and args.json.samefile(args.tool):
            parser.error('--json cannot overwrite TOOL')
        args.json.write_text(json.dumps(report, indent=2) + '\n')
    return int(bool(report['tool_mismatches']))


if __name__ == '__main__':
    raise SystemExit(main())
