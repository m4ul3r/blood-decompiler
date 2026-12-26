#!/usr/bin/env python3
"""Decompile DecBench's public targets into an unpacked eval kit's results/.

    blood build -o /tmp/bloodcomp
    tools/evalkit.py /tmp/bloodcomp decbench-evalkit-sample-set
    python3 decbench-evalkit-sample-set/package.py

The binaries are untrusted data. Only the decompiler runs, never the inputs.
Uncovered addresses remain misses. The kit's own packager validates and
restores binary identities separately; no sources or debug copies are needed.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import re
import subprocess
import sys


MARKER = re.compile(r"^// Function: (\w+) @ (0x[0-9a-fA-F]+)$", re.MULTILINE)


def arm32(binary):
    """Only 32-bit ARM can have a Thumb bit on an entry address."""
    with open(binary, "rb") as f:
        head = f.read(64)
        if head.startswith(b"\x7fELF"):
            return int.from_bytes(head[18:20], "big" if head[5:6] == b"\x02" else "little") == 40
        if head.startswith(b"MZ") and len(head) == 64:
            f.seek(int.from_bytes(head[60:64], "little"))
            pe = f.read(6)
            return pe[:4] == b"PE\0\0" and int.from_bytes(pe[4:], "little") in (0x1c0, 0x1c2, 0x1c4)
    return False


def decompile(tool, binary, addresses, timeout):
    targets = {int(a, 16) if isinstance(a, str) else a for a in addresses}
    try:
        run = subprocess.run([tool, "fragments", binary, *map(hex, sorted(targets))],
                             capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return None, f"timeout after {timeout}s"
    if run.returncode:
        return None, run.stderr.strip() or f"exit status {run.returncode}"
    return definitions(binary, targets, run.stdout)


def definitions(binary, targets, code):
    # The decompiler checks Thumb mode and prints the code address. Submit the kit's
    # original selector, but never relabel a containing function as the requested entry.
    thumb = any(a & 1 for a in targets) and arm32(binary)
    names = {}
    for name, value in MARKER.findall(code):
        addr = int(value, 16) & (~1 if thumb else ~0)
        selector = addr | 1 if thumb and addr not in targets else addr
        if selector not in targets or name in names:
            return None, f"unexpected or duplicate definition {name} at {value}"
        targets.remove(selector)
        if thumb:
            targets.discard(addr | 1)
        names[name] = hex(selector)
    if not names:
        return None, "no function definitions"
    error = "missing " + ", ".join(map(hex, sorted(targets))) if targets else None
    return (names, code), error


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("tool", type=Path)
    parser.add_argument("kit", type=Path)
    parser.add_argument("-j", "--jobs", type=int, default=4)
    parser.add_argument("--timeout", type=int, default=30, help="seconds per binary")
    args = parser.parse_args()
    manifest = json.loads((args.kit / "functions.json").read_text())
    if manifest["kit_format_version"] != 1:
        parser.error("unsupported kit format")
    public = manifest["public"]
    output = args.kit / "results"
    output.mkdir(exist_ok=True)
    tool = args.tool.resolve(strict=True)
    binaries = (args.kit / "binaries").resolve()
    for name in public:
        if Path(name).name != name or (binaries / name).resolve().parent != binaries:
            parser.error(f"invalid binary name: {name!r}")
    results = {}
    covered = 0
    with ThreadPoolExecutor(args.jobs) as pool:
        work = pool.map(lambda name: decompile(tool, binaries / name, public[name], args.timeout), public)
        for name, (made, error) in zip(public, work):
            if error:
                print(f"{name}: {error}", file=sys.stderr)
            if made is None:
                continue
            functions, code = made
            filename = name + ".c"
            (output / filename).write_text(code)
            results[filename] = {"binary": name, "functions": functions}
            covered += len(functions)
    if not results:
        sys.exit("no functions recovered")
    submission = {"decompiler": {"name": "bloodcomp"}, "results": results}
    (output / "results.json").write_text(json.dumps(submission, indent=2) + "\n")
    print(f"{covered}/{sum(map(len, public.values()))} functions in {len(results)}/{len(public)} binaries")


if __name__ == "__main__":
    main()
