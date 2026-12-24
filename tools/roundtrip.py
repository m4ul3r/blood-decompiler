#!/usr/bin/env python3
"""Checks that decompiled functions do what the originals did.

Compiles each source with several compilers and optimization levels. For each build it decompiles the
functions marked `//@`, compiles the result, and calls both versions with the same random
arguments. Results and buffers have to match.

A function whose output still contains UNMODELLED or UNDEFINED says itself that it is incomplete,
so it counts as "partial". A "WRONG" function looks complete and is not: those are the bugs.
"""
import argparse
import collections
import concurrent.futures
import ctypes
import math
import mmap
import os
import random
import re
import signal
import struct
import subprocess
import sys
import tempfile

# Newer systems pack the relocations of their files, which most of these do not.
BUILDS = ["gcc -O0", "gcc -O1", "gcc -O2", "gcc -O3 -Wl,-z,pack-relative-relocs", "gcc -Os", "clang -O0", "clang -O1", "clang -O2", "clang -O3", "clang -Os"]
SCALARS = {
    "i8": ctypes.c_int8, "i16": ctypes.c_int16, "i32": ctypes.c_int32, "i64": ctypes.c_int64,
    "u8": ctypes.c_uint8, "u16": ctypes.c_uint16, "u32": ctypes.c_uint32, "u64": ctypes.c_uint64,
    "f32": ctypes.c_float, "f64": ctypes.c_double, "n": ctypes.c_int32, "void": None, "text": ctypes.c_char_p,
}
COUNT = 24
PR_SET_DUMPABLE = 4
# The original arithmetic wraps, addresses are just numbers, and memory has no types.
FLAGS = ["-fno-strict-overflow", "-fno-delete-null-pointer-checks", "-fno-strict-aliasing"]


def read_specs(source):
    specs = []
    for line in open(source):
        if line.startswith("//@"):
            result, name, *args = line[3:].split()
            specs.append((name, result, args))
    return specs


class Generator:
    """Writes random C functions on integers of every width and sign.

    Undefined behavior is kept out: shifts and divisors are masked into range, indexes stay in
    bounds, every loop counts to a small constant, and signed overflow wraps with -fwrapv.
    """

    TYPES = ["int8_t", "uint8_t", "int16_t", "uint16_t", "int32_t", "uint32_t", "int64_t", "uint64_t"]
    SHORT = {"int8_t": "i8", "uint8_t": "u8", "int16_t": "i16", "uint16_t": "u16", "int32_t": "i32", "uint32_t": "u32", "int64_t": "i64", "uint64_t": "u64"}

    def __init__(self, seed):
        self.rng = random.Random(seed)

    def constant(self):
        return self.rng.choice(["0", "1", "2", "3", "7", "10", "100", "255", "-1", "-7", "0x80", "0xffff", "0x7fffffff", "0x80000000u", "0x123456789abLL", "1000", "31", "-128"])

    def expression(self, depth):
        r, e = self.rng, self.expression
        if depth <= 0 or r.random() < 0.15:
            kind = r.random()
            if kind < 0.65:
                return r.choice(self.names)
            if kind < 0.8:
                return f"{r.choice(self.arrays)}[{r.choice(self.names)} & 15]"
            return self.constant()
        kind = r.random()
        if kind < 0.42:
            return f"({e(depth - 1)} {r.choice(['+', '-', '*', '&', '|', '^'])} {e(depth - 1)})"
        if kind < 0.54:
            return f"(({r.choice(self.TYPES)})({e(depth - 1)}))"
        if kind < 0.66:
            wide = r.choice(["int32_t", "uint32_t", "int64_t", "uint64_t"])
            return f"(({wide})({e(depth - 1)}) {r.choice(['<<', '>>'])} ({e(depth - 1)} & {63 if '64' in wide else 31}))"
        if kind < 0.74:
            wide = r.choice(["int32_t", "uint32_t", "int64_t", "uint64_t"])
            divisor = str(r.choice([2, 3, 5, 7, 10, 16, 100, 641, 1000])) if r.random() < 0.6 else f"(({wide})({e(depth - 1)} & 1023) + 1)"
            return f"(({wide})({e(depth - 1)}) {r.choice(['/', '%'])} {divisor})"
        if kind < 0.86:
            return f"({e(depth - 1)} {r.choice(['<', '<=', '>', '>=', '==', '!=', '&&', '||'])} {e(depth - 1)})"
        if kind < 0.95:
            return f"({e(depth - 1)} ? {e(depth - 1)} : {e(depth - 1)})"
        return f"({r.choice(['-', '~', '!'])} {e(depth - 1)})"

    def statements(self, depth, indent):
        r, lines = self.rng, []
        pad = "    " * indent
        for _ in range(r.randrange(1, 4)):
            kind = r.random()
            if kind < 0.5 or depth <= 0:
                target = r.choice(self.locals) if r.random() < 0.75 else f"{r.choice(self.arrays)}[{r.choice(self.names)} & 15]"
                lines.append(f"{pad}{target} {r.choice(['=', '=', '+=', '-=', '^=', '*=', '|='])} {self.expression(3)};")
            elif kind < 0.72:
                lines += [f"{pad}if ({self.expression(2)}) {{", *self.statements(depth - 1, indent + 1), f"{pad}}}"]
                if r.random() < 0.5:
                    lines[-1:] = [f"{pad}}} else {{", *self.statements(depth - 1, indent + 1), f"{pad}}}"]
            elif kind < 0.92:
                i = f"i{len(self.names)}"
                self.names.append(i)
                lines.append(f"{pad}for (int {i} = 0; {i} < {r.choice([3, 8, 16])}; {i}++) {{")
                if r.random() < 0.3:
                    lines.append(f"{pad}    if ({self.expression(1)}) {r.choice(['break', 'continue'])};")
                lines += [*self.statements(depth - 1, indent + 1), f"{pad}}}"]
                self.names.pop()
            else:
                lines.append(f"{pad}switch ({r.choice(self.names)} & 7) {{")
                for value in sorted(r.sample(range(8), r.randrange(3, 8))):
                    lines += [f"{pad}case {value}:", *self.statements(0, indent + 1)]
                    if r.random() < 0.8:
                        lines.append(f"{pad}    break;")
                lines += [f"{pad}default:", *self.statements(0, indent + 1), f"{pad}}}"]
        return lines

    def function(self, name):
        r = self.rng
        result = r.choice(self.TYPES)
        params = [(r.choice(self.TYPES), f"p{k}") for k in range(r.randrange(1, 5))]
        array = r.choice(self.TYPES)
        self.arrays = ["mem"]
        self.names = [n for _, n in params]
        head = f"{result} {name}({', '.join(f'{t} {n}' for t, n in params)}, {array} *mem)"
        lines = []
        self.locals = []
        for k in range(r.randrange(1, 4)):
            lines.append(f"    {r.choice(self.TYPES)} v{k} = {self.expression(1)};")
            self.names.append(f"v{k}")
            self.locals.append(f"v{k}")
        if r.random() < 0.4:
            lines.append(f"    {r.choice(self.TYPES)} own[16];")
            lines.append(f"    for (int k = 0; k < 16; k++) own[k] = {r.choice(self.names)} + k * {r.randrange(1, 9)};")
            self.arrays.append("own")
        lines += self.statements(3, 1)
        spec = f"//@ {self.SHORT[result]} {name} {' '.join(self.SHORT[t] for t, _ in params)} {self.SHORT[array]}*"
        return "\n".join([spec, head + " {", *lines, f"    return {self.expression(2)};", "}", ""])


def number(rng, kind):
    if kind == "n":
        return rng.choice([0, 1, 2, 3, COUNT, rng.randrange(COUNT + 1)])
    if kind[0] == "e":
        # One bit pattern for "not a number", since the order of two of them is up to the compiler.
        special = [0.0, -0.0, 0.5, -0.5, 1.5, 2.5, -2.5, 1e-310, 3e9, -1e19, math.inf, -math.inf, math.nan]
        return rng.choice([*special, rng.uniform(-100, 100), rng.uniform(-1e6, 1e6)])
    if kind[0] == "f":
        return rng.choice([0.0, 1.0, -1.5, 2.25, rng.uniform(-100, 100), rng.uniform(0, 1e6)])
    bits = int(kind[1:])
    edge = [0, 1, 2, 7, 10, -1, -2, 1 << (bits - 1), (1 << (bits - 1)) - 1, (1 << bits) - 1]
    value = rng.choice([rng.choice(edge), rng.randrange(-20, 60), rng.getrandbits(bits)]) & ((1 << bits) - 1)
    return value - (1 << bits) if kind[0] == "i" and value >> (bits - 1) else value


def make_args(rng, kinds):
    """Values for one call. Buffers come back as bytes so that each version gets its own copy."""
    out = []
    for kind in kinds:
        if kind == "str":
            size = rng.choice([0, 1, 2, 5, rng.randrange(40)])
            letters = rng.choice(["ab", "0123456789 -", "xy01 az", "abcdefghijklmnopqrstuvwxyzABC"])
            text = "".join(rng.choice(letters) for _ in range(size))
            if rng.random() < 0.3:
                text += text[::-1]
            out.append(text.encode().ljust(128, b"\0"))
        elif kind.endswith("*"):
            element = kind[:-1]
            values = [number(rng, element) for _ in range(COUNT * 4)]
            if rng.random() < 0.5 and element[0] not in "ef":
                values = [rng.randrange(0, 100) for _ in values]
            if rng.random() < 0.3:
                values.sort()
            code = {"i8": "b", "u8": "B", "i16": "h", "u16": "H", "i32": "i", "u32": "I", "i64": "q", "u64": "Q", "f32": "f", "f64": "d", "e32": "f", "e64": "d"}[element]
            out.append(struct.pack(f"{len(values)}{code}", *values))
        else:
            out.append(number(rng, kind))
    return out


def call(function, result, kinds, args):
    function.restype = SCALARS[result]
    function.argtypes = [ctypes.c_void_p if isinstance(a, bytes) else SCALARS[k] for k, a in zip(kinds, args)]
    # Page-sized slack on both sides, so that an off-by-one read shows up as a difference.
    buffers = [ctypes.create_string_buffer(b"\x5a" * 64 + a + b"\xa5" * 64, len(a) + 128) if isinstance(a, bytes) else a for a in args]
    value = function(*[ctypes.addressof(b) + 64 if isinstance(a, bytes) else b for a, b in zip(args, buffers)])
    if isinstance(value, float):
        value = struct.pack("d", value)
    return value, [b.raw for a, b in zip(args, buffers) if isinstance(a, bytes)]


def compare(original, rebuilt, spec, trials, skip, progress):
    """Runs in a child process, because a wrong function may crash or never end. `progress` tells the
    parent which trial is running, and which of the two versions."""
    name, result, kinds = spec
    rng = random.Random(name)
    ours, theirs = getattr(rebuilt, name), getattr(original, name)
    for k in range(trials):
        args = make_args(rng, kinds)
        if k in skip:
            continue
        struct.pack_into("iB", progress, 0, k, 1)
        want = call(theirs, result, kinds, args)
        struct.pack_into("iB", progress, 0, k, 2)
        got = call(ours, result, kinds, args)
        if want != got:
            shown = [a[:16].hex() + "..." if isinstance(a, bytes) else a for a in args]
            return f"{name}({', '.join(map(str, shown))}) = {want[0]!r}, decompiled gives {got[0]!r}" + ("" if want[1] == got[1] else ", and memory differs")
    return ""


def isolated(original, rebuilt, spec, trials, skip=()):
    progress = mmap.mmap(-1, 8)
    read, write = os.pipe()
    child = os.fork()
    if child == 0:
        os.close(read)
        # Incomplete functions crash on purpose, so the system need not write that down.
        ctypes.CDLL(None).prctl(PR_SET_DUMPABLE, 0)
        signal.alarm(10)
        message = compare(original, rebuilt, spec, trials, skip, progress)
        os.write(write, message.encode()[:2000])
        os._exit(1 if message else 0)
    os.close(write)
    message = os.read(read, 4000).decode(errors="replace")
    os.close(read)
    _, status = os.waitpid(child, 0)
    if os.WIFSIGNALED(status):
        k, version = struct.unpack_from("iB", progress)
        if version == 1:
            # The compiler broke the original for these arguments. GCC turns `-(x / (y + 1))` into
            # `x / ~y`, for example, which can overflow.
            return isolated(original, rebuilt, spec, trials, (*skip, k))
        return f"{spec[0]}: {'did not finish' if os.WTERMSIG(status) == signal.SIGALRM else 'crashed with ' + signal.Signals(os.WTERMSIG(status)).name}"
    return message


RUNTIME = {"_init", "_fini", "_start", "deregister_tm_clones", "register_tm_clones", "__do_global_dtors_aux", "frame_dummy"}


def split_functions(unit):
    """The lines each function of a decompiled unit takes up, as (first, last), by name."""
    found, lines = {}, unit.splitlines()
    for start, line in enumerate(lines):
        match = re.match(r"^[^\s;=#/][^;=]*?(\w+)\([^;]*\) \{$", line)
        if match and not line.startswith("static inline"):
            found[match[1]] = (start, next(n for n in range(start, len(lines)) if lines[n] == "}"))
    return found


def with_notes(lines, first, last):
    """The text of a function and of the comments right above it."""
    while first > 0 and lines[first - 1].startswith("//"):
        first -= 1
    return "\n".join(lines[first:last + 1])


def compile_unit(text, unit_path, rebuilt_path):
    """Compiles a unit, dropping functions with errors until the rest compiles. Returns those."""
    dropped = {}
    while True:
        open(unit_path, "w").write(text)
        done = subprocess.run(["gcc", "-O1", *FLAGS, "-shared", "-fPIC", "-w", "-Wl,-Bsymbolic", "-o", rebuilt_path, unit_path], capture_output=True, text=True)
        if done.returncode == 0:
            return dropped
        errors = [(int(m[1]) - 1, m[2]) for m in re.finditer(r"\.c:(\d+):\d+: error: (.*)", done.stderr)]
        lines, bad = text.splitlines(), {}
        for name, (first, last) in split_functions(text).items():
            for line, message in errors:
                if first <= line <= last:
                    bad.setdefault(name, (first, last, f"does not compile: {message}: {lines[line].strip()}"))
        if not bad:
            sys.exit(f"{unit_path}: {done.stderr[:2000]}")
        for first, last, _ in sorted(bad.values(), reverse=True):
            del lines[first:last + 1]
        dropped.update({name: message for name, (_, _, message) in bad.items()})
        text = "\n".join(lines) + "\n"


def check_build(tool, source, specs, build, trials, work, show_partial):
    """Returns how many functions ended up in each class, and what went wrong with the bad ones."""
    tally, failures = collections.Counter(), []
    label = f"[{build}, {os.path.basename(source)}]"
    tag = f"{os.path.basename(source)[:-2]}-{build.replace(' ', '')}"
    original_path, unit_path, rebuilt_path = (os.path.join(work, f"{tag}{end}") for end in (".so", ".c", "_rebuilt.so"))
    compiler, *flags = build.split()
    subprocess.run([compiler, *flags, "-shared", "-fPIC", "-fwrapv", "-fno-builtin", "-Wl,-Bsymbolic", "-w", "-o", original_path, source], check=True)
    listed = subprocess.run([tool, "funcs", original_path], capture_output=True, text=True, check=True).stdout
    names = [n for n in (line.split()[2] for line in listed.splitlines()) if n not in RUNTIME and not n.endswith(".cold")]
    try:
        made = subprocess.run([tool, "unit", original_path, *names], capture_output=True, text=True, timeout=60)
    except subprocess.TimeoutExpired:
        tally["WRONG"] = len(specs)
        return tally, [f"{label} bloodcomp did not finish"]
    if made.returncode != 0:
        tally["WRONG"] = len(specs)
        return tally, [f"{label} bloodcomp failed: {made.stderr.strip()[-300:] or made.returncode}"]
    texts = {name: with_notes(made.stdout.splitlines(), *span) for name, span in split_functions(made.stdout).items()}
    dropped = compile_unit(made.stdout, unit_path, rebuilt_path)
    original = ctypes.CDLL(original_path)
    try:
        rebuilt = ctypes.CDLL(rebuilt_path)
    except OSError as problem:
        tally["WRONG"] = len(specs)
        return tally, [f"{label} the rebuilt library does not load: {problem}"]
    for spec in specs:
        text = texts.get(spec[0], "")
        message = f"{spec[0]} {dropped[spec[0]]}" if spec[0] in dropped else isolated(original, rebuilt, spec, trials)
        if not message:
            tally["same"] += 1
        elif "UNMODELLED" in text or "UNDEFINED" in text or "Note:" in text:
            tally["partial"] += 1
            if show_partial:
                failures.append(f"{label} partial: {message}")
        else:
            tally["WRONG"] += 1
            failures.append(f"{label} {message}")
    return tally, failures


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("tool")
    parser.add_argument("sources", nargs="*")
    parser.add_argument("--random", type=int, default=0, metavar="N", help="also test N randomly generated functions")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--only", help="names of functions to test, separated by commas")
    parser.add_argument("--builds", help="for example 'gcc -O2,clang -O0'")
    parser.add_argument("--trials", type=int, default=300)
    parser.add_argument("--partial", action="store_true", help="also list the partial functions")
    parser.add_argument("--show", type=int, default=60, metavar="N", help="list at most N functions")
    parser.add_argument("--keep", help="a directory for the compiled and decompiled files")
    options = parser.parse_args()
    builds = options.builds.split(",") if options.builds else BUILDS
    total, all_failures = collections.Counter(), []
    with tempfile.TemporaryDirectory() as temporary, concurrent.futures.ProcessPoolExecutor() as pool:
        work = options.keep or temporary
        os.makedirs(work, exist_ok=True)
        for first in range(0, options.random, 50):
            path = os.path.join(work, f"random{options.seed}_{first}.c")
            generator = Generator(options.seed * 1000003 + first)
            with open(path, "w") as out:
                out.write("#include <stdint.h>\n\n")
                for k in range(first, min(first + 50, options.random)):
                    out.write(generator.function(f"random_{k}") + "\n")
            options.sources.append(path)
        jobs = []
        for build in builds:
            for source in options.sources:
                specs = [s for s in read_specs(source) if not options.only or s[0] in options.only.split(",")]
                jobs.append((build, pool.submit(check_build, options.tool, source, specs, build, options.trials, work, options.partial)))
        for build in builds:
            tally = collections.Counter()
            for _, job in (j for j in jobs if j[0] == build):
                counts, failures = job.result()
                tally += counts
                all_failures += failures
            total += tally
            print(f"{build:10}  {tally['same']:4} same  {tally['partial']:4} partial  {tally['WRONG']:4} WRONG")
    print(f"{'total':10}  {total['same']:4} same  {total['partial']:4} partial  {total['WRONG']:4} WRONG")
    for failure in all_failures[:options.show]:
        print(failure)
    sys.exit(1 if total["WRONG"] else 0)


main()
