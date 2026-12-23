#!/usr/bin/env python3
"""Compares `bloodcomp sweep` with `objdump`, instruction by instruction, for x86-64 (`-M intel`) and ARM64.

usage: compare_objdump.py [--show N] BLOODCOMP FILE...

Both tools sweep every executable section, so each address either matches exactly or is counted
under one of: a different text, bytes only objdump can decode, or bytes only bloodcomp accepts.
"""
import collections
import re
import subprocess
import sys
import tempfile

LINE = re.compile(r"^\s*([0-9a-f]+):\t(.*)$")
ARM64 = 183


def machine(path):
    with open(path, "rb") as file:
        return int.from_bytes(file.read(20)[18:20], "little")


def objdump_arm64(path):
    # Symbols called `$d` make objdump print what follows as data. Without them it tries every word,
    # which is what a sweep does.
    with tempfile.NamedTemporaryFile() as bare:
        subprocess.run(["aarch64-linux-gnu-objcopy", "--strip-all", path, bare.name], check=True)
        text = subprocess.run(
            ["aarch64-linux-gnu-objdump", "-d", "--no-show-raw-insn", "-z", bare.name],
            capture_output=True, text=True, check=True).stdout
    found = {}
    for line in text.splitlines():
        match = LINE.match(line)
        if match:
            # An address with a symbol name after it has no 0x. A comment can follow both.
            found[int(match[1], 16)] = re.sub(r"\b(?:0x)?([0-9a-f]+) <.*>(?=  //|$)", r"0x\1", match[2]).rstrip()
    return found


def objdump(path):
    if machine(path) == ARM64:
        return objdump_arm64(path)
    text = subprocess.run(
        ["objdump", "-d", "-M", "intel", "--no-show-raw-insn", "-z", path],
        capture_output=True, text=True, check=True).stdout
    found = {}
    for line in text.splitlines():
        match = LINE.match(line)
        if match:
            # Drop the symbol names objdump adds after an address.
            body = re.sub(r"\s*(#.*|<[^<>]*(<.*>)?[^<>]*>)$", "", match[2]).rstrip()
            found[int(match[1], 16)] = body
    return found


def ours(tool, path):
    text = subprocess.run([tool, "sweep", path], capture_output=True, text=True, check=True).stdout
    found = {}
    for line in text.splitlines():
        addr, body = line.split("\t", 1)
        found[int(addr, 16)] = body.rstrip()
    return found


def normal(text):
    """objdump prints branch targets and shift counts in forms that carry no information."""
    text = re.sub(r"\s+", " ", text)
    return re.sub(r"^((?:bnd |notrack |repz |data16 |rex\.W |cs |ds )*(?:j\w+|call|loop\w*|xbegin)(?:,p[nt])?) ([0-9a-f]+)$", r"\1 0x\2", text)


def main():
    args = sys.argv[1:]
    show = 0
    if args[:1] == ["--show"]:
        show, args = int(args[1]), args[2:]
    tool, files = args[0], args[1:]
    total = collections.Counter()
    kinds = collections.Counter()
    examples = {}
    for path in files:
        want, got = objdump(path), ours(tool, path)
        count = collections.Counter()
        for addr, text in want.items():
            mine = got.get(addr)
            theirs = normal(text)
            if mine is not None and normal(mine) == theirs:
                count["same"] += 1
                continue
            if mine is None:
                kind = "misaligned"
            elif theirs.endswith("(bad)") or theirs.startswith((".byte", ".inst")):
                kind = "only we decode"
            elif mine == "(bad)" or mine.startswith(".inst"):
                kind = "only objdump decodes"
            else:
                kind = "different text"
            count[kind] += 1
            key = (kind, theirs.split(" ")[0])
            kinds[key] += 1
            examples.setdefault(key, (path, addr, theirs, mine))
        total += count
        n = sum(count.values())
        rest = ", ".join(f"{v} {k}" for k, v in count.most_common() if k != "same")
        print(f"{100 * count['same'] / n:9.4f}%  {n:8} instructions  {path.split('/')[-1]}  {rest}")
    n = sum(total.values())
    print(f"{100 * total['same'] / n:9.4f}%  {n:8} instructions  total")
    for key, seen in kinds.most_common(show):
        path, addr, theirs, mine = examples[key]
        print(f"{seen:7}  {key[0]:22} {addr:#x}  objdump: {theirs!r}  ours: {mine!r}")


main()
