#!/usr/bin/env python3
"""Score collect.py captures without a decompiler installation (pyelftools and GNU objdump).

Each directory holds `full` (original ELF with .symtab), `stripped` (strip --strip-all),
and the three captures. All tools must have seen the same file. One CSV row per file and tool.

    python3 tools/compare/score.py target/bin/* > target/results.csv
"""
import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys

from elftools.elf.elffile import ELFFile

ENGINES = ('bloodcomp', 'ghidra', 'binja')
PREFIX = {'EM_X86_64': '', 'EM_386': '', 'EM_AARCH64': 'aarch64-linux-gnu-', 'EM_ARM': 'arm-linux-gnueabihf-'}
COLD = re.compile(r'\.cold(?:\.\d+)?$')
STRING_OR_COMMENT = re.compile(r'''"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|//[^\n]*|/\*.*?\*/''', re.S)


def functions(elf, table, start, size):
    """Alias names at one start describe a single entry. ARM symbol bit zero selects Thumb."""
    section = elf.get_section_index('.text')
    mask = -2 if elf['e_machine'] == 'EM_ARM' else -1
    entries = {}
    for symbol in table.iter_symbols():
        if symbol['st_shndx'] != section or symbol['st_info']['type'] != 'STT_FUNC':
            continue
        offset = (symbol['st_value'] & mask) - start
        if 0 <= offset < size:
            length, names = entries.setdefault(offset, (0, set()))
            names.add(symbol.name)
            entries[offset] = max(length, symbol['st_size']), names
    return entries


def signature(die):
    """Compare fixed-arity C definitions, not clones or declarations."""
    # With link-time optimization, or if other functions have a copy of it, the code only refers to the function.
    if 'DW_AT_abstract_origin' in die.attributes:
        die = die.get_DIE_from_attribute('DW_AT_abstract_origin')
    attrs = die.attributes
    proto = attrs.get('DW_AT_prototyped')
    if not proto or not proto.value or 'DW_AT_specification' in attrs:
        return None
    count = 0
    for param in die.iter_children():
        if param.tag == 'DW_TAG_unspecified_parameters':
            return None
        if param.tag == 'DW_TAG_formal_parameter':
            if 'DW_AT_artificial' in param.attributes:
                return None
            count += 1
    return count, 'DW_AT_type' not in attrs


def signatures(elf, start, common, entries):
    if not elf.has_dwarf_info(strict=True):
        return {}
    found = {}
    for unit in elf.get_dwarf_info().iter_CUs():
        lang = unit.get_top_DIE().attributes.get('DW_AT_language')
        if not lang or lang.value not in (1, 2, 12, 29, 44):  # C89, C, C99, C11, C17
            continue
        for die in unit.iter_DIEs():
            if die.tag != 'DW_TAG_subprogram' or 'DW_AT_low_pc' not in die.attributes:
                continue
            offset = die.attributes['DW_AT_low_pc'].value - start
            if offset not in common or any('.' in name for name in entries[offset][1]):
                continue
            s = signature(die)
            if s is not None and found.setdefault(offset, s) != s:
                found[offset] = None
    return {offset: s for offset, s in found.items() if s is not None}


def instructions(path, machine, start, size, entries):
    """Reference widths only within sized function extents. Don't treat inter-function padding as code."""
    inside = bytearray(size)
    for offset, (length, _) in entries.items():
        if offset + length <= size:
            inside[offset:offset + length] = b'\1' * length
    command = [PREFIX[machine] + 'objdump', '-dwz', '-j', '.text', str(path)]
    # Otherwise objdump may ask a server for more debug information.
    with subprocess.Popen(command, stdout=subprocess.PIPE, env={**os.environ, 'DEBUGINFOD_URLS': ''}) as proc:
        for line in proc.stdout:
            parts = line.split(b'\t', 3)
            if len(parts) < 3 or not parts[0].endswith(b':') or parts[2].startswith((b'.', b'(bad)')):
                continue
            offset = int(parts[0][:-1], 16) - start
            width = len(parts[1].replace(b' ', b'')) // 2
            if width and 0 <= offset <= size - width and inside[offset] and inside[offset + width - 1]:
                yield offset, width
        if proc.wait():
            raise subprocess.CalledProcessError(proc.returncode, command)


def read_capture(folder, engine, digest, size):
    meta = json.loads((folder / f'{engine}.json').read_text())
    widths = (folder / f'{engine}.widths').read_bytes()
    if meta['sha256'] != digest or len(widths) != size:
        raise ValueError(f'{folder}: stale {engine} capture')
    return {int(k): v for k, v in meta['functions'].items()}, widths, meta


def score(folder):
    full, stripped = folder / 'full', folder / 'stripped'
    with stripped.open('rb') as file:
        digest = hashlib.file_digest(file, 'sha256').hexdigest()
    with full.open('rb') as original, stripped.open('rb') as sample:
        ref, test = ELFFile(original), ELFFile(sample)
        text = ref.get_section_by_name('.text')
        if ref['e_machine'] != test['e_machine'] or text.data() != test.get_section_by_name('.text').data():
            raise ValueError(f'{folder}: original and stripped .text differ')
        start, size = text['sh_addr'], text['sh_size']
        entries = functions(ref, ref.get_section_by_name('.symtab'), start, size)
        dynsym = test.get_section_by_name('.dynsym')
        exposed = set(functions(test, dynsym, start, size)) if dynsym else set()
        real = {a for a, (length, names) in entries.items() if length and a + length <= size
                and not all(COLD.search(n) for n in names)}
        captures = {engine: read_capture(folder, engine, digest, size) for engine in ENGINES}
        common = {a for a in real if all(records.get(a) for records, _, _ in captures.values())}
        source = signatures(ref, start, common, entries)
        machine = ref['e_machine']
    matched = dict.fromkeys(ENGINES, 0)
    covered = dict.fromkeys(ENGINES, 0)
    count = 0
    for offset, length in instructions(full, machine, start, size, entries):
        count += 1
        for engine, (_, widths, _) in captures.items():
            covered[engine] += widths[offset] != 0
            matched[engine] += widths[offset] == length
    for engine, (records, _, meta) in captures.items():
        chars = gotos = warnings = 0
        for offset in common:
            record = records[offset]
            body = record['text'].partition('{')[2].rpartition('}')[0]
            code = STRING_OR_COMMENT.sub(lambda m: '' if m[0].startswith('/') else 'LITERAL', body)
            chars += len(''.join(code.split()))
            gotos += bool(re.search(r'\bgoto\b', code))
            warnings += record['warning']
        yield dict(target=folder.name, machine=machine, engine=engine, version=meta['version'], sha256=digest,
                   unsupported=meta.get('unsupported', ''), reference=len(real), starts=len(real & records.keys()),
                   hidden=len(real - exposed), hidden_starts=len((real - exposed) & records.keys()),
                   unmatched=len(records.keys() - entries.keys()), bodies=sum(bool(records.get(a)) for a in real),
                   instructions=count, covered=covered[engine], exact_width=matched[engine],
                   common=len(common), warnings=warnings, with_goto=gotos, characters=chars,
                   signatures=len(source), arity=sum(records[a]['argc'] == n for a, (n, _) in source.items()),
                   voidness=sum(records[a]['void'] == v for a, (_, v) in source.items()))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('directories', nargs='+', type=Path)
    args = parser.parse_args()
    writer = None
    for folder in args.directories:
        for row in score(folder):
            if writer is None:
                writer = csv.DictWriter(sys.stdout, fieldnames=list(row))
                writer.writeheader()
            writer.writerow(row)


if __name__ == '__main__':
    main()
