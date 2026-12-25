#!/usr/bin/env python3
"""Checks which functions `bloodcomp funcs` finds in stripped files.

Takes programs that still have their symbols, strips copies of them, and compares. By default the copies lose
`.eh_frame` as well, which otherwise gives nearly all functions away. For each program this shows

  right   functions that were found, of those that the symbols name
  missed  the others
  false   starts that are none. Each cuts a function in two, which is worse than missing one.

Parts that GCC moves out of a function (`.cold`) and symbols without a size or type count as neither. A start
in the middle of such a part is false as well.
"""
import argparse
import bisect
import concurrent.futures
import pathlib
import re
import struct
import subprocess
import sys
import tempfile

TOOLS = {62: "", 3: "", 183: "aarch64-linux-gnu-", 40: "arm-none-eabi-"}


def run(*command):
    done = subprocess.run([str(c) for c in command], capture_output=True, text=True)
    if done.returncode: raise RuntimeError(f"{command[0]}: {done.stderr.strip()[-500:]}")
    return done.stdout


def symbols(path):
    """The functions that the file names, what counts as neither right nor wrong, and where all of that code ends."""
    sections = {m[1]: m[2] for m in re.finditer(r"^\s*\[\s*(\d+)\] (\S+)", run("readelf", "-SW", path), re.M)}
    functions, neither, ends = set(), set(), {}
    for line in run("readelf", "-sW", path).splitlines():
        part = line.split()
        if len(part) < 8 or part[3] not in ("FUNC", "GNU_IFUNC", "NOTYPE") or part[7].startswith("$") or sections.get(part[6], "") in ("", ".plt", ".init", ".fini"): continue
        address, size = int(part[1], 16), int(part[2], 0)
        (neither if ".cold" in part[7] or size == 0 or part[3] == "NOTYPE" else functions).add(address)
        ends[address] = max(address + size, ends.get(address, 0))
    return functions, neither - functions, ends


def check(tool, path, keep, folder):
    machine = struct.unpack_from("<H", path.read_bytes()[:20], 18)[0]
    functions, neither, ends = symbols(path)
    if machine == 40: functions, neither, ends = {a & ~1 for a in functions}, {a & ~1 for a in neither}, {a & ~1: end & ~1 for a, end in ends.items()}
    copy = folder / f"{abs(hash(path))}-{path.name}"
    if not keep: run(TOOLS[machine] + "objcopy", "--remove-section", ".eh_frame", "--remove-section", ".eh_frame_hdr", path, copy)
    run(TOOLS[machine] + "strip", "--strip-all", "-o", copy, path if keep else copy)
    found = {int(line.split()[0], 16) for line in run(tool, "--no-cache", "funcs", copy).splitlines()}
    # Outside of all named functions there can be code without a symbol, so only the rest is wrong.
    starts, false = sorted(ends), set()
    for at in found - functions - neither:
        k = bisect.bisect(starts, at)
        if k and at < ends[starts[k - 1]]: false.add(at)
    return path, len(functions), functions - found, false


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("tool", type=pathlib.Path)
    parser.add_argument("program", nargs="+", type=pathlib.Path)
    parser.add_argument("--keep-eh-frame", action="store_true")
    parser.add_argument("--verbose", action="store_true", help="list the false starts and what was missed")
    args = parser.parse_args()
    tool = args.tool.resolve()
    total = [0, 0, 0]
    with tempfile.TemporaryDirectory(prefix="functions.") as folder, concurrent.futures.ThreadPoolExecutor(8) as pool:
        for path, count, missed, false in pool.map(lambda p: check(tool, p, args.keep_eh_frame, pathlib.Path(folder)), args.program):
            right = count - len(missed)
            print(f"{path}: {right} of {count} right ({100 * right / max(count, 1):.1f} %), {len(missed)} missed, {len(false)} false")
            if args.verbose:
                for name, some in ("false", false), ("missed", missed):
                    if some: print(f"   {name}:", *(hex(a) for a in sorted(some)))
            total = [a + b for a, b in zip(total, (right, len(missed), len(false)))]
    print(f"total: {total[0]} right ({100 * total[0] / max(total[0] + total[1], 1):.1f} %), {total[1]} missed, {total[2]} false")


if __name__ == "__main__":
    sys.exit(main())
