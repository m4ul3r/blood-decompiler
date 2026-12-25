#!/usr/bin/env python3
"""Measure a headless decompiler on stripped ELF files. See score.py for the comparison.

    python3 tools/compare/collect.py bloodcomp target/bin/*/stripped --binary target/bloodcomp
    python3 tools/compare/collect.py ghidra target/bin/*/stripped
    python3 tools/compare/collect.py binja target/bin/*/stripped

Each input must have its own scratch directory. Only this script needs the decompiler APIs
(Binary Ninja's Python bindings or PyGhidra with GHIDRA_INSTALL_DIR set). No target is run.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import resource
import subprocess
import tempfile
import time

from elftools.common.exceptions import ELFError
from elftools.elf.elffile import ELFFile


class Capture:
    """All tools can choose different image bases. Use offsets in .text, not absolute addresses."""

    def __init__(self, path):
        self.path = path
        with path.open('rb') as file:
            elf = ELFFile(file)
            if elf.get_section_by_name('.symtab') or elf.has_dwarf_info(strict=True):
                raise ValueError(f'{path}: strip the symbol table and DWARF first')
            text = elf.get_section_by_name('.text')
            self.start = text['sh_addr']
            self.size = text['sh_size']
            self.machine = elf['e_machine']
        self.widths = bytearray(self.size)
        self.functions = {}
        with path.open('rb') as file:
            self.meta = {'sha256': hashlib.file_digest(file, 'sha256').hexdigest(), 'machine': self.machine}
        self.begin = time.perf_counter()

    def found(self, offset):
        if 0 <= offset < self.size:
            self.functions.setdefault(offset, None)
            return True
        return False

    def rendered(self, offset, text, argc, void, warning):
        self.functions[offset] = {'text': text, 'argc': argc, 'void': void, 'warning': warning}

    def stop_timer(self, who=resource.RUSAGE_SELF):
        # Instruction collection and serialization are outside the rendering measurement.
        self.meta['seconds'] = round(time.perf_counter() - self.begin, 4)
        # A batch shares a process. Use one input per invocation for per-file memory figures.
        self.meta['process_peak_kib'] = resource.getrusage(who).ru_maxrss

    def save(self, engine):
        folder = self.path.parent
        (folder / f'{engine}.widths').write_bytes(self.widths)
        with (folder / f'{engine}.json').open('w') as out:
            json.dump(dict(self.meta, functions=self.functions), out, ensure_ascii=False)
        count = sum(f is not None for f in self.functions.values())
        print(folder.name, engine, f'{count}/{len(self.functions)} bodies', self.meta, flush=True)


# bloodcomp emits one function header per line and a closing brace in column zero.
BODY = re.compile(
    r'^(?P<notes>(?://[^\n]*\n)*)(?P<result>[^\s/;#][^;={}\n]*?)\b'
    r'(?P<name>\w+)\((?P<args>[^;\n]*)\) \{\n.*?^\}', re.M | re.S)


def bloodcomp(c, binary):
    def run(mode):
        return subprocess.run([binary, mode, c.path], capture_output=True, text=True,
                              errors='replace', check=True).stdout

    with binary.open('rb') as file:
        c.meta['version'] = hashlib.file_digest(file, 'sha256').hexdigest()
    if c.machine not in ('EM_X86_64', 'EM_AARCH64'):
        try:
            run('funcs')
        except subprocess.CalledProcessError as error:
            c.meta['unsupported'] = error.stderr.strip().split(': ')[-1]
            return
    shown = run('decompile')
    c.stop_timer(resource.RUSAGE_CHILDREN)
    labels = {}
    inside = bytearray(c.size)
    for line in run('funcs').splitlines():
        addr, length, name = line.split(None, 2)
        addr = int(addr, 16)
        offset = addr - c.start
        for at in range(max(offset, 0), min(offset + int(length), c.size)):
            inside[at] = 1
        if c.found(offset):
            name = re.sub(r'\W', '_', name.split('@')[0])
            labels.setdefault(name, offset)
            labels[f'{name}_{addr:x}'] = offset
    unmatched = 0
    for match in BODY.finditer(shown):
        offset = labels.get(match['name'])
        if offset is None:
            unmatched += 1  # Includes functions outside .text, e.g. _init and _fini.
            continue
        # The parameters of a parameter do not count.
        params, nested = match['args'].strip(), 1
        while nested:
            params, nested = re.subn(r'\([^()]*\)', '', params)
        argc = 0 if params in ('void', '') else params.count(',') + 1 - ('...' in params)
        text = match[0]
        warning = any(word in text for word in ('UNMODELLED(', 'UNDEFINED', '// Note:'))
        c.rendered(offset, text, argc, match['result'].strip() == 'void', warning)
    c.meta['unassigned_bodies'] = unmatched
    # A sweep decodes everything, but the other tools only count what they found to be code. So
    # this takes what lies in a function. An ARM sweep skips inline data. End the preceding instruction
    # at the mode boundary instead of treating an entire literal pool as its final bytes.
    boundaries = iter(())
    if c.machine == 'EM_ARM':
        boundaries = iter(int(line.split()[0], 16) - c.start for line in run('modes').splitlines())
    boundary = next(boundaries, c.size)
    previous = None
    for line in run('sweep').splitlines():
        addr, insn = line.split('\t', 1)
        offset = int(addr, 16) - c.start
        if not 0 <= offset < c.size:
            continue
        if previous is not None:
            c.widths[previous] = min(offset, boundary) - previous
        while boundary <= offset:
            boundary = next(boundaries, c.size)
        previous = offset if inside[offset] and not insn.startswith(('(bad)', '.inst', '.word')) else None
    if previous is not None:
        c.widths[previous] = min(c.size, boundary) - previous


def binja(c):
    os.environ['BN_DISABLE_USER_PLUGINS'] = '1'
    import binaryninja as bn

    c.meta['version'] = bn.core_version()
    view = bn.load(str(c.path))
    try:
        start = view.sections['.text'].start
        blocks = set()
        hlil_count = 0
        for f in view.functions:
            offset = f.start - start
            if not c.found(offset):
                continue
            il = f.hlil
            if il is None or il.root is None:
                continue
            hlil_count += 1
            pc = f.pseudo_c
            if pc is None:
                continue
            body = '\n'.join(str(line) for line in pc.get_linear_lines(il.root))
            if not body.strip():
                continue
            typ = f.type
            header = f'{typ.get_string_before_name()} {f.name}{typ.get_string_after_name()}'
            warning = bool(re.search(r'\bunimplemented\b|\bundefined\b|/\* jump ->', body, re.I))
            c.rendered(offset, header + '\n' + body, len(typ.parameters), str(typ.return_value) == 'void', warning)
        c.stop_timer()
        c.meta['hlil_count'] = hlil_count
        for f in view.functions:
            for block in f.basic_blocks:
                addr, end, arch = block.start, block.end, block.arch
                if (addr, end) in blocks or not start <= addr < start + c.size:
                    continue
                blocks.add((addr, end))
                while addr < min(end, start + c.size):
                    width = view.get_instruction_length(addr, arch)
                    if not width:
                        break
                    c.widths[addr - start] = width
                    addr += width
    finally:
        view.file.close()


def ghidra(c):
    import pyghidra
    if not pyghidra.started():
        pyghidra.start(verbose=False)
    from ghidra.app.decompiler import DecompInterface, DecompileOptions
    from ghidra.framework import Application
    from ghidra.util.task import TaskMonitor

    c.meta['version'] = str(Application.getApplicationVersion())
    with tempfile.TemporaryDirectory(dir=c.path.parent) as work, pyghidra.open_program(
            str(c.path), project_location=work, project_name='bench', analyze=True) as api:
        program = api.getCurrentProgram()
        start = program.getMemory().getBlock('.text').getStart()
        dec = DecompInterface()
        try:
            options = DecompileOptions()
            options.grabFromProgram(program)
            dec.setOptions(options)
            if not dec.openProgram(program):
                raise RuntimeError(str(dec.getLastMessage()))
            for f in program.getFunctionManager().getFunctions(True):
                if f.isExternal():
                    continue
                offset = f.getEntryPoint().subtract(start)
                if not c.found(offset):
                    continue
                result = dec.decompileFunction(f, 60, TaskMonitor.DUMMY)
                if not result.decompileCompleted() or not result.getDecompiledFunction():
                    continue
                text = str(result.getDecompiledFunction().getC())
                if not text.strip():
                    continue
                proto = result.getHighFunction().getFunctionPrototype()
                warning = 'WARNING:' in text or 'halt_baddata(' in text
                c.rendered(offset, text, proto.getNumParams(), str(proto.getReturnType().getName()) == 'void', warning)
            c.stop_timer()
        finally:
            dec.dispose()
        for insn in program.getListing().getInstructions(start, True):
            offset = insn.getAddress().subtract(start)
            if offset >= c.size:
                break
            c.widths[offset] = insn.getLength()


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('engine', choices=('bloodcomp', 'binja', 'ghidra'))
    parser.add_argument('files', type=Path, nargs='+')
    parser.add_argument('--binary', type=Path, default=Path('target/bloodcomp'))
    args = parser.parse_args()
    for path in args.files:
        try:
            capture = Capture(path.resolve())
        except ELFError:
            parser.error(f'{path} is no ELF file')
        if args.engine == 'bloodcomp':
            bloodcomp(capture, args.binary.resolve())
        elif args.engine == 'binja':
            binja(capture)
        else:
            ghidra(capture)
        capture.save(args.engine)


if __name__ == '__main__':
    main()
