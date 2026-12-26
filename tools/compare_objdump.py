#!/usr/bin/env python3
"""Compares `bloodcomp sweep` with `objdump`, instruction by instruction.

usage: compare_objdump.py [--show N] [--modes] BLOODCOMP FILE...

Both tools sweep every executable section, so each address either matches exactly or is counted
under one of: a different text, bytes only objdump can decode, or bytes only bloodcomp accepts.

32-bit ARM code has two instruction sets and data in between. Files with symbols mark these, and
objdump goes by that. For stripped files, it gets marks for what `bloodcomp modes` found, so that
both decode the same bytes in the same way. `--modes` checks the part that this leaves out: it strips
a copy of each file, and counts how much of the code bloodcomp still prints like in the original.
"""
import collections
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile

LINE = re.compile(r"^\s*([0-9a-f]+):\t(.*)$")
# With its bytes. Where a symbol says that there is a variable, objdump prints single bytes instead.
ARM_LINE = re.compile(r"^\s*([0-9a-f]+):\t(?:[0-9a-f]{8}|[0-9a-f]{4}(?: [0-9a-f]{4})?) *\t(.*)$")
EM_ARM = 40
EM_ARM64 = 183
# Any of these reads all 32-bit ARM code.
ARM_TOOLS = next((p for p in ("arm-linux-gnueabihf-", "arm-linux-gnueabi-", "arm-none-eabi-") if shutil.which(p + "objdump")), "arm-linux-gnueabihf-")


def machine_of(path):
    with open(path, "rb") as file:
        head = file.read(20)
    return struct.unpack_from("<H", head, 18)[0]


def has_marks(path):
    """Whether an ARM file has the symbols that tell its instruction sets apart."""
    text = subprocess.run([ARM_TOOLS + "nm", "-a", "--special-syms", path], capture_output=True, text=True).stdout
    return re.search(r" \$[at](\.|$)", text, re.M) is not None


def add_marks(tool, path, out):
    """Writes a copy of a stripped ARM file with marks for the modes that bloodcomp found."""
    data = open(path, "rb").read()
    at, size, count = struct.unpack_from("<I", data, 32)[0], *struct.unpack_from("<HH", data, 46)
    headers = [struct.unpack_from("<10I", data, at + n * size) for n in range(count)]
    names = b"\0$a\0$t\0$d\0"
    offsets = {"arm": 1, "thumb": 4, "data": 7}
    rows = [bytes(16)]
    for line in subprocess.run([tool, "modes", path], capture_output=True, text=True, check=True).stdout.splitlines():
        addr, mode = line.split("\t")
        addr = int(addr, 16)
        for index, header in enumerate(headers):
            if mode in offsets and header[2] & 4 and header[3] <= addr < header[3] + header[5]:
                rows.append(struct.pack("<IIIBBH", offsets[mode], addr, 0, 0, 0, index))
    symbols = b"".join(rows)
    data += bytes(-len(data) % 16)
    headers.append((0, 2, 0, 0, len(data), len(symbols), count + 1, len(rows), 4, 16))
    headers.append((0, 3, 0, 0, len(data) + len(symbols), len(names), 0, 0, 1, 0))
    data += symbols + names
    data += bytes(-len(data) % 16)
    data = bytearray(data)
    struct.pack_into("<I", data, 32, len(data))
    struct.pack_into("<HH", data, 46, 40, len(headers))
    data += b"".join(struct.pack("<10I", *header) for header in headers)
    out.write(data)
    out.flush()


def objdump(command, path, form):
    text = subprocess.run([*command, "-d", "-z", path], capture_output=True, text=True, check=True).stdout
    found = {}
    for line in text.splitlines():
        match = form.match(line)
        if match:
            found[int(match[1], 16)] = match[2]
    return found


def intel_objdump(path):
    # Drop the symbol names objdump adds after an address.
    return {addr: re.sub(r"\s*(#.*|<[^<>]*(<.*>)?[^<>]*>)$", "", text).rstrip()
            for addr, text in objdump(["objdump", "--no-show-raw-insn", "-M", "intel"], path, LINE).items()}


def arm64_objdump(path):
    # Symbols called `$d` make objdump print what follows as data. Without them it tries every word,
    # which is what a sweep does.
    with tempfile.NamedTemporaryFile() as bare:
        subprocess.run(["aarch64-linux-gnu-objcopy", "--strip-all", path, bare.name], check=True)
        found = objdump(["aarch64-linux-gnu-objdump", "--no-show-raw-insn"], bare.name, LINE)
    # An address with a symbol name after it has no 0x. A comment can follow both.
    return {addr: re.sub(r"\b(?:0x)?([0-9a-f]+) <.*>(?=  //|$)", r"0x\1", text).rstrip() for addr, text in found.items()}


def arm_objdump(tool, path):
    command = [ARM_TOOLS + "objdump"]
    if has_marks(path):
        found = objdump(command, path, ARM_LINE)
    else:
        with tempfile.NamedTemporaryFile() as copy:
            add_marks(tool, path, copy)
            found = objdump(command, copy.name, ARM_LINE)
    return {addr: text.rstrip() for addr, text in found.items() if not re.match(r"\.(word|short|byte)\t", text)}


def ours(tool, path):
    text = subprocess.run([tool, "sweep", path], capture_output=True, text=True, check=True).stdout
    found = {}
    for line in text.splitlines():
        addr, body = line.split("\t", 1)
        found[int(addr, 16)] = body.rstrip()
    return found


def normal(text):
    """Ignore padding such as addr32 on a direct call. On LOOP it selects ECX instead of RCX."""
    text = re.sub(r"\s+", " ", text)
    if "addr32 " in text and not re.search(r"\bloop\w*\b", text):
        text = re.sub(r"\baddr32 ", "", text)
    return re.sub(r"^((?:addr32 |addr16 |bnd |notrack |repz |data16 |rex\.W |cs |ds )*(?:j\w+|call|loop\w*|xbegin)(?:,p[nt])?) ([0-9a-f]+)$", r"\1 0x\2", text)


def normal_arm(text):
    """Drops the names after addresses, and the prefix that addresses have where there are no names."""
    text = re.sub(r" <(?!UN|IT:|und>|impl |illegal )[^\t]*>(?=\)|$|\t)", "", text)
    text = re.sub(r"^((?:b|bl|blx)[a-z.<>]*\t|cbn?z\t\w+, )0x", r"\1", text)
    text = re.sub(r"(\[pc[^\t]*\t@ \(?)0x", r"\1", text)
    text = re.sub(r"(@ \(adr \w+, )0x", r"\1", text)
    return re.sub(r"\s+", " ", text)


def is_undefined(text):
    return text.endswith("(bad)") or text.startswith((".byte", ".inst")) or "<UNDEFINED>" in text or "<illegal " in text or "<undefined>" in text or "??" in text


def compare(tool, path, kinds, examples):
    is_arm = machine_of(path) == EM_ARM
    want = arm_objdump(tool, path) if is_arm else arm64_objdump(path) if machine_of(path) == EM_ARM64 else intel_objdump(path)
    got = ours(tool, path)
    clean = normal_arm if is_arm else normal
    count = collections.Counter()
    for addr, text in want.items():
        mine = got.get(addr)
        theirs = clean(text)
        if mine is not None and (clean(mine) == theirs or (is_arm and is_undefined(mine) and is_undefined(theirs))):
            count["same"] += 1
            continue
        if mine is None:
            kind = "misaligned"
        elif is_undefined(theirs):
            kind = "only we decode"
        elif is_undefined(mine):
            kind = "only objdump decodes"
        else:
            kind = "different text"
        count[kind] += 1
        key = (kind, theirs.split(" ")[0])
        kinds[key] += 1
        examples.setdefault(key, (path, addr, theirs, mine))
    if is_arm:
        extra = len(got.keys() - want.keys())
        if extra:
            count["only we call it code"] = extra
    return count


def compare_modes(tool, path, kinds, examples):
    """Counts the bytes of code that look the same without symbols."""
    count = collections.Counter()
    if machine_of(path) != EM_ARM or not has_marks(path):
        return count
    with tempfile.NamedTemporaryFile() as copy:
        subprocess.run([ARM_TOOLS + "strip", "-o", copy.name, path], check=True)
        want, got = ours(tool, path), ours(tool, copy.name)
    where = sorted(want)
    for addr, following in zip(where, where[1:] + [None]):
        size = following - addr if following is not None and following - addr in (2, 4) else 2
        mine = got.get(addr)
        if mine == want[addr]:
            count["same"] += size
            continue
        kind = "taken for data" if mine is None else "wrong mode"
        count[kind] += size
        kinds[(kind, "")] += 1
        examples.setdefault((kind, ""), (path, addr, want[addr], mine))
    extra = len(got.keys() - want.keys())
    if extra:
        count["data taken for code"] = 2 * extra
    return count


def main():
    args = sys.argv[1:]
    show = 0
    check = compare
    while args and args[0].startswith("--"):
        if args[0] == "--show":
            show, args = int(args[1]), args[2:]
        elif args[0] == "--modes":
            check, args = compare_modes, args[1:]
        else:
            sys.exit(__doc__)
    tool, files = os.path.abspath(args[0]), args[1:]
    unit = "bytes" if check is compare_modes else "instructions"
    total = collections.Counter()
    kinds = collections.Counter()
    examples = {}
    failed = 0
    # Otherwise objdump may ask a server for the debug information of each file.
    os.environ["DEBUGINFOD_URLS"] = ""
    for path in files:
        try:
            count = check(tool, path, kinds, examples)
        except (OSError, subprocess.CalledProcessError) as problem:
            failed += 1
            said = (getattr(problem, "stderr", "") or "").strip().splitlines()
            print(f"failed: {path.split('/')[-1]}  {problem}{': ' + said[-1] if said else ''}", flush=True)
            continue
        total += count
        n = sum(count.values())
        if n == 0:
            continue
        rest = ", ".join(f"{v} {k}" for k, v in count.most_common() if k != "same")
        print(f"{100 * count['same'] / n:9.4f}%  {n:8} {unit}  {path.split('/')[-1]}  {rest}", flush=True)
    n = sum(total.values()) or 1
    rest = ", ".join(f"{v} {k}" for k, v in total.most_common() if k != "same")
    print(f"{100 * total['same'] / n:9.4f}%  {n:8} {unit}  total  {rest}")
    for key, seen in kinds.most_common(show):
        path, addr, theirs, mine = examples[key]
        print(f"{seen:7}  {key[0]:22} {addr:#x}  objdump: {theirs!r}  ours: {mine!r}  {path.split('/')[-1]}")
    if failed:
        sys.exit(f"{failed} of {len(files)} files could not be compared")


if __name__ == "__main__":
    main()
