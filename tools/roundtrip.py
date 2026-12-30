#!/usr/bin/env python3
"""Checks that decompiled functions do what the originals did.

Compiles each source with several compilers and optimization levels. For each build it decompiles the
functions marked `//@`, compiles the result, and calls both versions with the same random
arguments. Results and buffers have to match.

A function whose output still contains UNMODELLED or UNDEFINED says itself that it is incomplete,
so it counts as "partial". A "WRONG" function looks complete and is not: those are the bugs. A gap does
not excuse what the function calls, and a function that nothing could be compared of is left out by name.
A result that the text of a function does not return is WRONG too, although it may still be in its register:
see forget_registers.c.

With `--arch arm32` or `--arch arm64`, cross compilers build the two libraries, and arm_runner.c calls
them under qemu-arm (hard float) or qemu-aarch64. For 32-bit ARM, the usual builds have both Thumb and ARM code. `--arch i386` does the same with `-m32`, without an emulator.
For MIPS32 O32 use `--arch mips` (big endian) or `--arch mipsel` (little endian). Both run `//@only mips`
tests, including comparisons of integer overflow exceptions and the memory written before them. Install
qemu-user, gcc-{mips,mipsel}-linux-gnu and libc6-dev-{mips,mipsel}-cross; add Clang for clang builds.
`--readable` checks the output for reading instead of
the one for compiling, one function at a time: what a function calls or reads is a second copy of the original.
"""
import argparse
import collections
import concurrent.futures
import ctypes
import itertools
import json
import math
import mmap
import os
import pickle
import random
import re
import shutil
import signal
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

# Newer systems pack the relocations of their files, which most of these do not.
BUILDS = ["gcc -O0", "gcc -O1", "gcc -O2", "gcc -O3 -Wl,-z,pack-relative-relocs", "gcc -Os", "clang -O0", "clang -O1", "clang -O2", "clang -O3", "clang -Os"]
# GCC for 32-bit ARM makes Thumb code unless it is told otherwise, and Clang makes ARM code.
ARM_BUILDS = [*(f"gcc -O{level} -mthumb" for level in "0123s"), *(f"gcc -O{level} -marm" for level in "02s"), *(f"clang -O{level}" for level in "0123s"), "clang -O2 -mthumb"]
SCALARS = {
    "i8": ctypes.c_int8, "i16": ctypes.c_int16, "i32": ctypes.c_int32, "i64": ctypes.c_int64,
    "u8": ctypes.c_uint8, "u16": ctypes.c_uint16, "u32": ctypes.c_uint32, "u64": ctypes.c_uint64,
    "f32": ctypes.c_float, "f64": ctypes.c_double, "n": ctypes.c_int32, "void": None, "text": ctypes.c_char_p,
}
COUNT = 24
DEFAULT_TRIALS = 300
# What is said about a function if every trial had to be skipped.
NOTHING = "nothing to compare with, since the original crashed or did not finish every time"
PR_SET_DUMPABLE = 4
NEITHER, ORIGINAL, REBUILT, DONE = range(4)
# How long all trials of one function may take: on the processor, and on the clock.
SECONDS, REAL_SECONDS = 10, 600
# The original arithmetic wraps, addresses are just numbers, and memory has no types.
FLAGS = ["-std=gnu17", "-fno-strict-overflow", "-fno-delete-null-pointer-checks", "-fno-strict-aliasing", "-fno-builtin"]
# Current compilers no longer take these. GCC 13 only makes them errors without -w.
STRICT = ["-Werror=int-conversion", "-Werror=incompatible-pointer-types"]


def errors_in(text):
    """What a compiler said, without its warnings about decompiled code."""
    return "\n".join(re.findall(r"^.*(?:error:|undefined|multiple|overflow|cannot find).*$", text, re.M)) or text


def read_specs(source, arch):
    """The functions to test, those of them that belong in a library of their own (see `Interfaces`), and the
    names of those that exist on another architecture only. A line `//@only x86-64` or `//@outside` speaks for
    all functions after it. Last come the lines `//@lost NAME ARCH BUILDS`: a function whose decompiled version is
    known to lose its result, or a part of it, in the builds that match this regular expression. `//@wrong` has the
    same form and names faults of other kinds. Both can end with the issue for the fault, such as `#393`. A line that
    fits nothing is an error (see `dead_lines`).

    `long` and `ulong` have as many bits as an address. Functions between `#ifdef __SIZEOF_INT128__` and `#endif` are
    for 64 bits only."""
    specs, outside, elsewhere, lost, only, is_outside, is_wide = [], [], [], [], arch, False, False
    bits = 64 if arch in ("x86-64", "arm64") else 32
    with open(source) as lines:
        for line in lines:
            if line.strip() == "//@outside":
                is_outside = True
            elif line.startswith("#ifdef __SIZEOF_INT128__"):
                is_wide = True
            elif line.startswith("#endif"):
                is_wide = False
            elif line.startswith("//@"):
                result, name, *args = line[3:].split()
                if result == "only":
                    only = name
                elif result in ("lost", "wrong"):
                    if args[0] == arch:
                        issue = f" ({args.pop()})" if re.fullmatch(r"#\d+", args[-1]) else ""
                        lost.append((result, name, " ".join(args[1:]), issue))
                elif (only == arch or (only == "mips" and arch == "mipsel")) and (bits == 64 or not is_wide):
                    result, *args = [re.sub(r"^(u?)long\b", lambda m: f"{m[1] or 'i'}{bits}", kind) for kind in (result, *args)]
                    (outside if is_outside else specs).append((name, result, args))
                else:
                    elsewhere.append(name)
    return specs, outside, elsewhere, lost


def dead_lines(source, arch, builds):
    """What is wrong with each line `//@lost` or `//@wrong` that fits nothing: no architecture, no function that is tested
    there, or none of its usual builds, which for `arch` can also be one of `builds`."""
    found = []
    # MIPS has one name for both byte orders.
    machines = [machine for machine in TARGETS if machine != "mipsel"]
    with open(source) as lines:
        for number, line in enumerate(lines, 1):
            kind, *words = line[3:].split() if line.startswith("//@") else [""]
            if kind in ("lost", "wrong") and (len(words) < 3 or words[1] not in machines):
                found.append(f"{source}:{number}: //@{kind} needs a function, one of {', '.join(machines)}, and builds")
    if found:
        return found
    for machine in machines:
        specs, outside, _, lost = read_specs(source, machine)
        names, usual = {spec[0] for spec in [*specs, *outside]}, [*TARGETS[machine]().builds, *(builds if machine == arch else [])]
        for kind, name, pattern, *_ in lost:
            if name not in names:
                found.append(f"{source}: //@{kind} {name}: no function of this name is tested on {machine}")
            elif not any(re.fullmatch(pattern, build) for build in usual):
                found.append(f"{source}: //@{kind} {name}: `{pattern}` fits no build for {machine}")
    return found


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


class Interfaces:
    """Writes random functions that hand each other numbers and small structures by value.

    Each `pass_K` takes a few of them and returns one: as it came, changed in part, put together anew, or as another
    `pass_J` returns it. `check_K` calls it and writes down every number in the result. Some of the checks are for a
    library of their own, which the decompiler does not get to see. Then only the function itself shows what it
    takes and returns. Numbers stay small enough that no calculation gives infinity or "not a number".
    """

    SCALARS = ["int8_t", "uint8_t", "int16_t", "uint16_t", "int32_t", "uint32_t", "int64_t", "uint64_t", "float", "float", "double", "double"]
    STRUCTURES = [
        ["double"] * 2, ["float"] * 2, ["float"] * 3, ["float"] * 4, ["double"] * 3, ["double"] * 4, ["float"], ["double"],
        ["double", "int64_t"], ["int64_t", "double"], ["int32_t", "float"], ["float", "int32_t"], ["float", "double"], ["double", "float"],
        ["float", "float", "double"], ["float", "float", "int64_t"], ["int64_t", "float", "float"], ["int32_t", "int32_t", "double"],
        ["int64_t"] * 2, ["int64_t"] * 3, ["int32_t"] * 2, ["int32_t"] * 3, ["int16_t"] * 3, ["int8_t"] * 3, ["int8_t"] * 5, ["uint8_t"],
        ["uint8_t", "uint32_t"], ["int16_t", "int64_t"], ["uint64_t", "uint8_t"], ["double", "int64_t", "double"], ["int32_t"] * 6,
    ]
    REAL = ("float", "double")

    def __init__(self, seed):
        self.rng = random.Random(seed)
        # The functions so far: name, result, parameters, and how deep their calls go.
        self.made = []

    def fields(self, kind):
        """The names and types of the numbers in a value of type `kind`, after its name."""
        if not kind.startswith("struct"):
            return [("", kind)]
        return [(f".{'abcdef'[k]}", field) for k, field in enumerate(self.STRUCTURES[int(kind.split("s")[-1])])]

    def number(self, kind, numbers):
        """An expression of the scalar type `kind`, from some of the `numbers`."""
        r = self.rng
        same = [name for name, other in numbers if (other in self.REAL) == (kind in self.REAL)]
        rest = [name for name, other in numbers if (other in self.REAL) != (kind in self.REAL)]
        if kind in self.REAL:
            one = r.choice(same) if same and r.random() < 0.85 else f"({kind})(int16_t){r.choice(rest)}" if rest else f"{r.randrange(1, 40)}.5f"
            if r.random() < 0.5:
                return f"({kind}){one}"
            return f"({kind})({one} {r.choice(['+', '-'])} {r.choice(same) if same else '0.25f'})" if r.random() < 0.7 else f"({kind})({one} * {r.choice(['2.0f', '-1.0f', '0.5f', '3.0f'])})"
        if rest and r.random() < 0.15:
            return f"({kind})({r.choice(rest)} < {r.choice(rest)})"
        one = r.choice(same) if same else str(r.randrange(1, 100))
        if r.random() < 0.4:
            return f"({kind}){one}"
        return f"({kind})({one} {r.choice(['+', '-', '^', '*', '&'])} {r.choice([*same, str(r.randrange(1, 1000))])})"

    def value(self, kind, numbers, whole=()):
        """An expression of type `kind`. `whole` has the variables that could already be one, with their types."""
        ready = [name for name, other in whole if other == kind]
        if ready and self.rng.random() < 0.6:
            return self.rng.choice(ready)
        if not kind.startswith("struct"):
            return self.number(kind, numbers)
        return f"({kind}){{{', '.join(self.number(field, numbers) for _, field in self.fields(kind))}}}"

    def answer(self, result, numbers, params):
        """Lines that return a `result`, and how deep the calls in them go."""
        r = self.rng
        ready = [name for name, kind in params if kind == result]
        others = [f for f in self.made if f[1] == result and f[3] < 3]
        if ready and result.startswith("struct") and r.random() < 0.4:
            name = r.choice(ready)
            part, field = r.choice(self.fields(result))
            changed = f"-{name}{part}" if field in self.REAL and r.random() < 0.5 else self.number(field, numbers)
            return [f"{name}{part} = {changed};", f"return {name};"], 0
        if others and r.random() < 0.4:
            callee, _, wanted, depth = r.choice(others)
            return [f"return {callee}({', '.join(self.value(kind, numbers, params) for kind in wanted)});"], depth + 1
        return [f"return {self.value(result, numbers, params)};"], 0

    def function(self, k):
        r = self.rng
        structures = [f"struct s{n}" for n in range(len(self.STRUCTURES))]
        result = r.choice(structures) if r.random() < 0.7 else r.choice(self.SCALARS)
        kinds = [result if r.random() < 0.25 else r.choice(structures if r.random() < 0.45 else self.SCALARS) for _ in range(r.choice([1, 1, 2, 2, 3, 3, 4, 5, 7, 9]))]
        params = [(f"p{n}", kind) for n, kind in enumerate(kinds)]
        numbers = [(name + part, field) for name, kind in params for part, field in self.fields(kind)]
        lines, depth = self.answer(result, numbers, params)
        if r.random() < 0.35:
            other, more = self.answer(result, numbers, params)
            left, right = r.choice(numbers), r.choice(numbers)
            lines = [f"if ({left[0]} < {right[0]}) {{", *(f"    {line}" for line in other), "}", *lines]
            depth = max(depth, more)
        self.made.append((f"pass_{k}", result, kinds, depth))
        head = f"{result} pass_{k}({', '.join(f'{kind} {name}' for name, kind in params)})"

        # Every number that goes in is another one, so that none can stand for its neighbor.
        count, given = 0, []
        for kind in kinds:
            parts = []
            for _, field in self.fields(kind):
                count += 1
                source = r.choice(["a", "b"])
                parts.append(f"({field})(int16_t)({source} + {count * 37}) / 4" if field in self.REAL else f"({field})({source} * {2 * count + 1} + {count * 0x1010101})")
            given.append(f"({kind}){{{', '.join(parts)}}}" if kind.startswith("struct") else parts[0])
        check = [f"//@ void check_{k} i64 i32 u64*", f"void check_{k}(int64_t a, int32_t b, uint64_t *mem) {{", f"    {result} r = pass_{k}({', '.join(given)});"]
        for n, (part, field) in enumerate(self.fields(result)):
            bits = {"float": f"((union {{ float f; uint32_t u; }}){{ r{part} }}).u", "double": f"((union {{ double f; uint64_t u; }}){{ r{part} }}).u"}
            check.append(f"    mem[{n}] = {bits.get(field, f'r{part}')};")
        return head, lines, "\n".join([*check, "}", ""])

    def file(self, first, last):
        out = ["#include <stdint.h>", ""]
        for n, kinds in enumerate(self.STRUCTURES):
            out.append(f"struct s{n} {{ {' '.join(f'{kind} {letter};' for letter, kind in zip('abcdef', kinds))} }};")
        inside, outside = [], []
        for k in range(first, last):
            head, lines, check = self.function(k)
            kind = self.rng.choice(["alone", "exported", "static"])
            text = "\n".join([f"{'static ' if kind == 'static' else ''}__attribute__((noinline)) {head} {{", *(f"    {line}" for line in lines), "}", ""])
            if kind == "alone":
                outside += [f"{head};", check]
            inside.append(text if kind == "alone" else text + check)
        return "\n".join([*out, "", "#ifndef OUTSIDE", *inside, "#else", "//@outside", *outside, "#endif", ""])


class Trials(collections.namedtuple("Trials", ["count", "seed", "nan"])):
    """How often to call each function, and which inputs it gets. `nan` is what the processor itself makes for "not a
    number". No other goes in, since C does not say which one of two of them is the result."""

    def random(self, name):
        rng = random.Random(f"{name} {self.seed}")
        rng.nan = self.nan
        return rng


def number(rng, kind):
    if kind == "n":
        return rng.choice([0, 1, 2, 3, COUNT, rng.randrange(COUNT + 1)])
    if kind[0] == "e":
        special = [0.0, -0.0, 0.5, -0.5, 1.5, 2.5, -2.5, 1e-310, 3e9, -1e19, math.inf, -math.inf, rng.nan]
        return rng.choice([*special, rng.uniform(-100, 100), rng.uniform(-1e6, 1e6)])
    if kind[0] == "f":
        if rng.random() < 0.15:
            return rng.choice([-0.0, 1e-310, 1e-40, math.inf, -math.inf, rng.nan])
        return rng.choice([0.0, 1.0, -1.5, 2.25, rng.uniform(-100, 100), rng.uniform(0, 1e6)])
    bits = int(kind[1:])
    edge = [0, 1, 2, 7, 10, -1, -2, 1 << (bits - 1), (1 << (bits - 1)) - 1, (1 << bits) - 1]
    value = rng.choice([rng.choice(edge), rng.randrange(-20, 60), rng.getrandbits(bits)]) & ((1 << bits) - 1)
    return value - (1 << bits) if kind[0] == "i" and value >> (bits - 1) else value


def make_args(rng, kinds, order="="):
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
            if out and isinstance(out[-1], bytes) and kinds[len(out) - 1] == kind and rng.random() < 0.1:
                # Two equal buffers, or nothing would ever get past the first difference.
                out.append(out[-1])
                continue
            values = [number(rng, element) for _ in range(COUNT * 4)]
            if rng.random() < 0.5 and element[0] not in "ef":
                values = [rng.randrange(0, 100) for _ in values]
            if rng.random() < 0.3:
                values.sort()
            code = {"i8": "b", "u8": "B", "i16": "h", "u16": "H", "i32": "i", "u32": "I", "i64": "q", "u64": "Q", "f32": "f", "f64": "d", "e32": "f", "e64": "d"}[element]
            out.append(struct.pack(f"{order}{len(values)}{code}", *values))
        else:
            out.append(number(rng, kind))
    return out


def shown_kind(header, wanted):
    """The kind of the result that a function with this `header` returns, if it is narrower than the one `wanted`, or
    None. It leaves the rest of the register open, so a caller in C extends it."""
    narrow = re.match(r"(?:__attribute__\(\(.*?\)\) )?(?:static )?(bool|char|u?int(?:8|16|32)_t) \w+\(", header)
    if not narrow or wanted[0] not in "iu":
        return None
    kind = {"bool": "u8", "char": "i8"}.get(narrow[1], narrow[1].replace("uint", "u").replace("int", "i").removesuffix("_t"))
    return kind if int(kind[1:]) < int(wanted[1:]) else None


def extended(value, result, shown):
    """What a caller in C makes of a result that is `shown` as something narrower."""
    return SCALARS[result](SCALARS[shown](value).value).value


def call(function, result, kinds, args):
    function.restype = SCALARS[result]
    function.argtypes = [ctypes.c_void_p if isinstance(a, bytes) else SCALARS[k] for k, a in zip(kinds, args)]
    # Page-sized slack on both sides, so that an off-by-one read shows up as a difference.
    buffers = [ctypes.create_string_buffer(b"\x5a" * 64 + a + b"\xa5" * 64, len(a) + 128) if isinstance(a, bytes) else a for a in args]
    value = function(*[ctypes.addressof(b) + 64 if isinstance(a, bytes) else b for a, b in zip(args, buffers)])
    if isinstance(value, float):
        # A function can negate its "not a number" and then has two of them.
        value = struct.pack("d", math.nan if value != value else value)
    return value, [b.raw for a, b in zip(args, buffers) if isinstance(a, bytes)]


def describe_difference(name, args, want, got, same_memory):
    shown = [a[:16].hex() + "..." if isinstance(a, bytes) else a for a in args]
    return f"{name}({', '.join(map(str, shown))}) = {want!r}, decompiled gives {got!r}" + ("" if same_memory else ", and memory differs")


def describe_end(name, number):
    """`number` is the signal that ended the decompiled version."""
    return f"{name}: {'did not finish' if number in (signal.SIGALRM, signal.SIGPROF) else 'crashed with ' + signal.Signals(number).name}"


def compare(original, rebuilt, spec, shown, inputs, skip, progress):
    """Runs in a child process, because a wrong function may crash or never end. `progress` tells the
    parent which trial is running, which of the two versions, and how many calls there were."""
    name, result, kinds = spec
    ours, theirs = getattr(rebuilt, name), getattr(original, name)
    calls = struct.unpack_from("iBi", progress)[2]
    for k, args in enumerate(inputs):
        if k in skip:
            continue
        struct.pack_into("iBi", progress, 0, k, ORIGINAL, calls + 1)
        want = call(theirs, result, kinds, args)
        struct.pack_into("iBi", progress, 0, k, REBUILT, calls + 2)
        calls += 2
        got = call(ours, result, kinds, args)
        # Compilers keep the upper half of a register for an `int` clear, so it may only be right by chance, and the
        # number only if nobody looks there. Both have to be right. What is above 8 or 16 bits can be anything.
        if shown and (got == want or SCALARS[shown] not in (ctypes.c_int32, ctypes.c_uint32)):
            got = extended(got[0], result, shown), got[1]
        if want != got:
            return describe_difference(name, args, want[0], got[0], want[1] == got[1])
    return ""


def isolated(original, rebuilt, spec, shown, trials):
    """What is wrong with a function, or "", and how many calls and skipped trials there were. For `shown`, see `shown_kind`."""
    skip, rng = set(), trials.random(spec[0])
    inputs = [make_args(rng, spec[2]) for _ in range(trials.count)]
    with mmap.mmap(-1, struct.calcsize("iBi")) as progress:
        while len(skip) < trials.count:
            message, k = attempt(original, rebuilt, spec, shown, inputs, skip, progress)
            if k is None:
                break
            skip.add(k)
        else:
            message = NOTHING
        return message, struct.unpack_from("iBi", progress)[2], len(skip)


def attempt(original, rebuilt, spec, shown, inputs, skip, progress):
    """What is wrong, and the trial that has to be skipped if the original does not survive one."""
    # Reset the active trial after a retry, keeping the cumulative call count.
    struct.pack_into("iB", progress, 0, 0, NEITHER)
    read, write = os.pipe()
    child = os.fork()
    if child == 0:
        os.close(read)
        # Incomplete functions crash on purpose, so the system need not write that down.
        ctypes.CDLL(None).prctl(PR_SET_DUMPABLE, 0)
        # The limit is on the time that the processor spends here, as in arm_runner.c, so that a busy machine does
        # not make a function look endless. The one on the clock is for a function that waits for something.
        signal.setitimer(signal.ITIMER_PROF, SECONDS)
        signal.alarm(REAL_SECONDS)
        # Whatever happens, the child ends here. It would go on as another worker of the pool otherwise.
        try:
            message = compare(original, rebuilt, spec, shown, inputs, skip, progress)
        except BaseException as error:
            message = f"raised {type(error).__name__}: {error}"
        try:
            os.write(write, message.encode(errors="replace")[:2000])
            # An empty pipe and exit status zero can also mean the function called exit(0).
            struct.pack_into("iB", progress, 0, 0, DONE)
        finally:
            os._exit(1 if message else 0)
    os.close(write)
    message = os.read(read, 4000).decode(errors="replace")
    os.close(read)
    _, status = os.waitpid(child, 0)
    k, version, _ = struct.unpack_from("iBi", progress)
    if version == ORIGINAL:
        # The compiler can break the original for these arguments. GCC turns `-(x / (y + 1))` into
        # `x / ~y`, for example, which can overflow.
        return "", k
    if os.WIFSIGNALED(status):
        return describe_end(spec[0], os.WTERMSIG(status)), None
    if version != DONE:
        return f"{spec[0]}: left the process (exit {os.WEXITSTATUS(status)})", None
    return message, None


class Unusable(Exception):
    """Says why there is nothing to compare with for a whole build."""


class Broken(Exception):
    """Says why this program could not compare, which tells nothing about the decompiled code. The run fails."""


def in_own_process(work, *arguments):
    """What `work` returns. What it loads is gone afterwards. That matters for libraries whose thread variables have a
    fixed distance from the thread pointer: a process has little room for those that it loads late, and `dlclose` does
    not always give it back."""
    # Not a pipe, which a process that some tested function has left behind would keep open.
    with tempfile.TemporaryFile() as answer:
        child = os.fork()
        if child == 0:
            # Whatever happens, the child ends here, as in `attempt`.
            status = 1
            try:
                try:
                    said = work(*arguments), None
                except Exception as problem:
                    said = None, problem
                answer.write(pickle.dumps(said))
                answer.flush()
                status = 0
            finally:
                os._exit(status)
        _, status = os.waitpid(child, 0)
        if status:
            raise Broken(f"the process that loads the libraries ended with {os.waitstatus_to_exitcode(status)}")
        answer.seek(0)
        said = answer.read()
        if not said:
            raise Broken("the process that loads the libraries ended without a result")
        result, problem = pickle.loads(said)
    if problem:
        raise problem
    return result


class Target:
    """What the machines have in common."""

    # What compiles the decompiled code, unless something needs a certain compiler.
    rebuild = "gcc"
    # What Clang calls a number of 128 bits.
    float128 = "__float128"
    builds = BUILDS
    # Options that decompiled code needs to be the same kind of code as the original.
    mode = []

    def rebuild_like(self, build):
        """Makes `rebuilder` use the instruction set of `build`."""

    def prepare(self, pool, work, specs, trials):
        """Compiles what every rebuilt library gets. It ends each function."""
        self.hooks = os.path.join(work, "forget_registers.o")
        source = os.path.join(os.path.dirname(os.path.abspath(__file__)), "forget_registers.c")
        subprocess.run([*self.compiler("gcc"), "-O1", "-fPIC", "-fno-stack-protector", "-c", "-o", self.hooks, source], check=True)

    def rebuilder(self, name=None, forgets=True):
        """The compiler for decompiled code, with its options. If it `forgets`, what a function does not return by its
        own type is overwritten at its end. A lost result would still be in its register otherwise, and pass for one that
        is there. Nothing but that may come after it: GCC would calculate a result there without -fno-tree-ter, and the
        check of the stack leaves a zero in the register for words."""
        name = name or self.rebuild
        forget = [self.hooks, "-finstrument-functions", "-fno-stack-protector", *(["-fno-tree-ter"] if name == "gcc" else [])]
        return [*self.compiler(name), "-O1", *self.mode, *self.flags, *(forget if forgets else [])]


class Native(Target):
    """Builds for this machine, and calls the functions from here."""

    flags = FLAGS
    nan = -math.nan
    # What its files say about the machine: how wide addresses are, and its number.
    machine = (64, 62)

    def compiler(self, name):
        return [name]

    @staticmethod
    def load(path, version):
        # Look in this library's dependencies before the host process. In particular,
        # calls from a fragment must reach its twin even when libc exports the same name.
        try:
            return ctypes.CDLL(path, mode=os.RTLD_LOCAL | os.RTLD_DEEPBIND)
        except OSError as problem:
            raise Broken(f"the {version} library does not load: {problem}")

    def missing(self, original, rebuilt, name):
        """What to say if one of the two libraries does not define the function itself. A lookup also finds it in the
        libraries that it was linked with, and the twin of the original is one of those. As `find` in arm_runner.c."""
        for library, version in ((original, "original"), (rebuilt, "rebuilt")):
            # The first of four words is the file that has the address.
            info = (ctypes.c_char_p * 4)()
            found = getattr(library, name, None)
            if not found or not ctypes.CDLL(None).dladdr(found, info) or os.fsdecode(info[0]) != library._name:
                return f"{name}: the {version} library lacks it"
        return ""

    def compare(self, source, original_path, rebuilt_path, specs, shown, trials, dropped):
        """What is wrong with each function, or "", and counts for the summary. `shown` has what `shown_kind` says, by name."""
        found = in_own_process(self.compare_loaded, original_path, rebuilt_path, [spec for spec in specs if spec[0] not in dropped], shown, trials)
        counts = {"calls": sum(calls for _, calls, _ in found.values()), "skipped": sum(skipped for _, _, skipped in found.values())}
        return {name: message for name, (message, _, _) in found.items()}, counts

    def compare_one(self, original_path, rebuilt_path, spec, shown, trials):
        return in_own_process(self.compare_loaded, original_path, rebuilt_path, [spec], {spec[0]: shown}, trials)[spec[0]][0]

    def compare_loaded(self, original_path, rebuilt_path, specs, shown, trials):
        """What `isolated` says about each function, by name. The libraries stay in this process."""
        original, rebuilt = self.load(original_path, "original"), self.load(rebuilt_path, "rebuilt")
        found = {}
        for spec in specs:
            lacks = self.missing(original, rebuilt, spec[0])
            found[spec[0]] = (lacks, 0, 0) if lacks else isolated(original, rebuilt, spec, shown.get(spec[0]), trials)
        return found


def element_layout(kind):
    """The scalar class and number of bits for arm_runner.c."""
    if kind in ("void", "text"):
        return kind[0], 64
    return ("f" if kind[0] == "f" else "s" if kind[0] == "i" else "i"), ctypes.sizeof(SCALARS[kind]) * 8


def pack_kind(kind, order):
    if kind == "str" or kind.endswith("*"):
        size = 128 if kind == "str" else COUNT * 4 * ctypes.sizeof(SCALARS[kind[:-1]])
        return struct.pack(order + "cBH", b"b", 0, size)
    letter, bits = element_layout(kind)
    return struct.pack(order + "cBH", letter.encode(), bits, 0)


def pack_argument(kind, value, order):
    if isinstance(value, bytes):
        return value
    letter, bits = element_layout(kind)
    if letter == "f":
        if bits == 64:
            return struct.pack(order + "d", value)
        return struct.pack(order + ("f4x" if order == "<" else "4xf"), ctypes.c_float(value).value)
    return struct.pack(order + "Q", value & ((1 << bits) - 1))


def arguments(spec, trials, order, edges):
    """The arguments of all calls of a function. Some of the numbers come from `edges`."""
    name, _, kinds = spec
    rng, pick = trials.random(name), trials.random("edges of " + name)
    for _ in range(trials.count):
        yield [pick.choice(edges) if edges and kind in ("f32", "f64") and pick.random() < 0.3 else value for kind, value in zip(kinds, make_args(rng, kinds, order))]


def pack_function(spec, trials, order, edges):
    """A function and the arguments of all its calls: a `struct function` for arm_runner.c."""
    name, result, kinds = spec
    head = b"".join(pack_kind(kind, order) for kind in [result, *kinds]) + name.encode() + b"\0"
    head += b"\0" * (-len(head) % 8)
    calls = b"".join(pack_argument(kind, value, order) for args in arguments(spec, trials, order, edges) for kind, value in zip(kinds, args))
    return struct.pack(order + "IHH", 8 + len(head) + len(calls), len(kinds), len(name) + 1) + head + calls


def unpack_result(kind, word):
    """A result as arm_runner.c prints it, in the form that `call` returns."""
    if word == "SIGFPE":
        return word
    if word[0] == '"':
        return bytes.fromhex(word[1:])
    if kind in ("void", "text"):
        return None
    letter, bits = element_layout(kind)
    raw = struct.pack("<Q", int(word, 16))
    if letter == "f":
        return struct.pack("d", struct.unpack_from("<f" if bits == 32 else "<d", raw)[0])
    return SCALARS[kind].from_buffer_copy(raw).value


class Arm(Target):
    """Call trusted test libraries with the target ABI in a QEMU user process."""

    order = "<"
    edges = []
    float128 = "long double"

    def __init__(self, triple, emulator, machine):
        self.triple = triple
        self.emulator = emulator
        self.machine = machine
        self.launch = [emulator, "-L", "/usr/" + triple]

    # A unit has `char` for numbers with a sign, which it is not on ARM otherwise. Without the last flag
    # GCC would fuse additions and multiplications that the original keeps apart.
    flags = [*FLAGS, "-fsigned-char", "-ffp-contract=off"]
    nan = math.nan

    def compiler(self, name):
        if name == "gcc":
            return [self.triple + "-gcc"]
        if name == "clang":
            flags = ["-march=armv7-a", "-mfpu=vfpv3-d16"] if self.emulator == "qemu-arm" else []
            return ["clang", "--target=" + self.triple, *flags]
        return [name]

    def prepare(self, pool, work, specs, trials):
        """Builds the runner, and writes the calls for each source once, since all builds make the same."""
        super().prepare(pool, work, specs, trials)
        self.runner = os.path.join(work, "arm_runner")
        source = os.path.join(os.path.dirname(os.path.abspath(__file__)), "arm_runner.c")
        # Decompiled code may use functions of the mathematical library without asking for that.
        subprocess.run([*self.compiler("gcc"), "-O2", "-o", self.runner, source, "-Wl,--no-as-needed", "-lm"], check=True)
        self.calls = {}
        for (path, is_outside), listed in specs.items():
            calls = os.path.join(work, f"{os.path.basename(path)[:-2]}{'_outside' if is_outside else ''}.calls")
            self.calls[path, is_outside] = calls
            with open(calls, "wb") as out:
                out.write(struct.pack(self.order + "II", len(listed), trials.count))
                out.writelines(pool.map(pack_function, listed, [trials] * len(listed), [self.order] * len(listed), [self.edges] * len(listed), chunksize=4))

    def compare(self, key, original_path, rebuilt_path, specs, shown, trials, dropped):
        lines = self.run(self.calls[key], original_path, rebuilt_path, shown)
        counts = {"calls": sum(int(rest[0]) for rest in lines.values()), "skipped": sum(int(rest[1]) for rest in lines.values())}
        return {spec[0]: self.explain(spec, lines.get(spec[0]), trials) for spec in specs if spec[0] not in dropped}, counts

    def compare_one(self, original_path, rebuilt_path, spec, shown, trials):
        with open(rebuilt_path + ".calls", "wb") as out:
            out.write(struct.pack(self.order + "II", 1, trials.count) + pack_function(spec, trials, self.order, self.edges))
        try:
            return self.explain(spec, self.run(out.name, original_path, rebuilt_path, {spec[0]: shown}).get(spec[0]), trials)
        except Unusable as problem:
            return f"{spec[0]}: {problem}"

    def run(self, calls, original_path, rebuilt_path, shown):
        """What the runner says about each function, by name."""
        narrow = [word for name, kind in shown.items() if kind for word in (name, "{}{}".format(*element_layout(kind)))]
        command = [*self.launch, self.runner, calls, original_path, rebuilt_path, *narrow]
        done = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace")
        if done.returncode != 0:
            said = [line for line in done.stderr.splitlines() if not line.startswith("qemu: uncaught target signal")]
            message = said[-1] if said else f"arm_runner ended with {done.returncode}"
            raise (Broken if " library does not load: " in message else Unusable)(message)
        return {name: rest for name, *rest in (line.split() for line in done.stdout.splitlines())}

    def explain(self, spec, line, trials):
        name, result, kinds = spec
        if not line:
            return f"{name}: arm_runner did not report on it"
        outcome, *details = line[2:]
        if outcome == "same":
            return NOTHING if int(line[1]) == trials.count else ""
        if outcome == "missing":
            return f"{name}: the {details[0]} library lacks it"
        if outcome == "ended":
            return describe_end(name, int(details[0])) if details[0] != "0" else f"{name}: left the process"
        args = next(itertools.islice(arguments(spec, trials, self.order, self.edges), int(details[0]), None))
        return describe_difference(name, args, unpack_result(result, details[1]), unpack_result(result, details[2]), details[3] == "0")


class Arm32(Arm):
    """32-bit ARM has two instruction sets. The lowest bit of a function's address says which one it uses, and a program
    can see that."""

    builds = ARM_BUILDS

    def __init__(self):
        super().__init__("arm-linux-gnueabihf", "qemu-arm", (32, 40))

    def rebuild_like(self, build):
        compiler, *flags = build.split()
        chosen = [flag for flag in flags if flag in ("-marm", "-mthumb")]
        self.mode = chosen[-1:] or ["-marm" if compiler == "clang" else "-mthumb"]


class Mips(Arm):
    """Classic MIPS32 hard-float O32. The ELF machine number is the same for both byte orders."""

    # Numbers around the limits of the conversions to integers, which `number` makes for no other machine.
    edges = [math.nan, math.inf, -math.inf, -0.0, 0.0, 0.5, -0.5, 1.5, 2.5, -2.5, 5e-324, 1e308, 2147483647.5, 2147483648.0, -2147483649.0, 4294967296.0, 1e19, 16777217.0]
    # `char` has a sign here, and `madd.d` rounds the product as well, but the compilers do not make one without being asked.
    flags = [*FLAGS, "-ffp-contract=off"]

    def __init__(self, arch):
        super().__init__(arch + "-linux-gnu", "qemu-" + arch, (32, 8))
        self.order = ">" if arch == "mips" else "<"

    def compiler(self, name):
        return [*super().compiler(name), "-mabi=32", *(["-march=mips32r2"] if name == "clang" else [])]

    def prepare(self, pool, work, specs, trials):
        # Also find the target loader in a relocated cross toolchain.
        loader = subprocess.check_output([*self.compiler("gcc"), "-print-file-name=ld.so.1"], text=True).strip()
        if os.path.isabs(loader):
            self.launch[-1] = os.path.dirname(os.path.dirname(os.path.realpath(loader)))
        super().prepare(pool, work, specs, trials)


class I386(Arm):
    """The same runner for i386, where all arguments are on the stack. It needs a compiler that knows `-m32`."""

    def __init__(self):
        super().__init__("i386", None, (32, 3))
        self.launch = []

    flags = FLAGS
    nan = Native.nan
    float128 = Native.float128

    def compiler(self, name):
        return [name, "-m32"]


RUNTIME = {"_init", "_fini", "_start", "deregister_tm_clones", "register_tm_clones", "__do_global_dtors_aux", "frame_dummy", "call_weak_fn"}


# The start of a function's definition, with its name.
HEAD = re.compile(r"^(?:__attribute__\(\((?:[^()]|\([^()]*\))*\)\) )?[^\s;=#/][^;=]*?(\w+?)(?:_at_place)?\([^;]*\) \{$")


def split_functions(unit):
    """The lines each function of a decompiled unit takes up, as (first, last), by name."""
    found, lines = {}, unit.splitlines()
    for start, line in enumerate(lines):
        match = HEAD.match(line)
        if match and not line.startswith("static inline"):
            found[match[1]] = (start, next(n for n in range(start, len(lines)) if lines[n] == "}"))
    return found


def with_notes(lines, first, last):
    """The text of a function and of the comments right above it."""
    while first > 0 and lines[first - 1].startswith("//"):
        first -= 1
    return "\n".join(lines[first:last + 1])


def compile_unit(compiler, text, unit_path, rebuilt_path, libraries):
    """Compiles a unit, dropping functions with errors until the rest compiles and has all that it calls. Returns those."""
    dropped = {}
    while True:
        Path(unit_path).write_text(text)
        # The unit has what the original took from the compiler's own library, which can come with other parts of that again.
        done = subprocess.run([*compiler, *STRICT, "-shared", "-fPIC", "-Wl,-Bsymbolic,-z,muldefs,-z,defs", "-o", rebuilt_path, unit_path, *libraries, "-lm"], capture_output=True, text=True)
        if done.returncode == 0:
            return dropped
        errors = [(int(m[1]) - 1, m[2]) for m in re.finditer(r"\.c:(\d+):\d+: error: (.*)", done.stderr)]
        missing = sorted(set(re.findall(r"undefined reference to `(\w+)'", done.stderr)))
        lines, bad = text.splitlines(), {}
        for name, (first, last) in split_functions(text).items():
            for line, message in errors:
                if first <= line <= last:
                    bad.setdefault(name, (first, last, f"does not compile: {message}: {lines[line].strip()}"))
            for lacks in missing:
                if re.search(rf"\b{lacks}\b", "\n".join(lines[first:last + 1])):
                    bad.setdefault(name, (first, last, f"does not link: nothing defines {lacks}"))
        if not bad:
            sys.exit(f"{unit_path}: {done.stderr[:2000]}")
        for first, last, _ in sorted(bad.values(), reverse=True):
            del lines[first:last + 1]
        dropped.update({name: message for name, (_, _, message) in bad.items()})
        text = "\n".join(lines) + "\n"


def decompile(tool, original_path):
    listed = subprocess.run([tool, "funcs", original_path], capture_output=True, text=True, check=True).stdout
    names = [n for n in (line.split()[2] for line in listed.splitlines()) if n not in RUNTIME and not n.endswith(".cold")]
    try:
        made = subprocess.run([tool, "unit", original_path, *names], capture_output=True, text=True, timeout=60)
    except subprocess.TimeoutExpired:
        raise Unusable("bloodcomp did not finish")
    if made.returncode != 0:
        raise Unusable(f"bloodcomp failed: {made.stderr.strip()[-300:] or made.returncode}")
    return made.stdout


def replacement(folder, source):
    """What `--tool-is-source` takes for the decompiled code: the file of the same name in `folder`, or
    else the source itself."""
    path = os.path.join(folder, os.path.basename(source))
    return Path(path if os.path.exists(path) else source).read_text()


def outside_libraries(target, source, libraries):
    """What has the functions that only another library calls. It is not decompiled, but made for each of the two
    `libraries`."""
    paths = []
    for library in libraries:
        paths.append(library[:-3] + "_outside.so")
        subprocess.run([*target.compiler("gcc"), "-O1", "-fwrapv", "-shared", "-fPIC", "-w", "-DOUTSIDE", "-o", paths[-1], source, os.path.abspath(library)], check=True)
    return paths


def admits(text):
    """Whether the output says itself that something is missing."""
    return "UNMODELLED" in text or "UNDEFINED" in text or "Note:" in text


def reached(texts, names):
    """The functions that those with these `names` call, directly or not."""
    seen, todo = set(names), list(names)
    while todo:
        found = set(re.findall(r"\b(\w+)\(", texts.get(todo.pop(), ""))) & texts.keys() - seen
        seen |= found
        todo += found
    return seen - set(names)


def works_alone(target, compiler, unit, names, spec, shown, original_path, path, trials):
    """Whether a function does what the original did if all that it calls is original code. `names` are the parts of
    the unit that count as the function."""
    lines = unit.splitlines()
    for name, (first, last) in sorted(split_functions(unit).items(), key=lambda found: found[1], reverse=True):
        if name not in names:
            lines[first:last + 1] = [lines[first].removeprefix("static ").removesuffix(" {") + ";"]
    Path(path + ".c").write_text("\n".join([*lines, ""]))
    twin = Twin(original_path, path + "-twin.so")
    rebuild = [*compiler, *STRICT, "-shared", "-fPIC", "-Wl,-Bsymbolic,-z,defs", "-o", path + ".so", path + ".c"]
    built = subprocess.run([*rebuild, twin.path, "-lm"], capture_output=True, text=True)
    missing = set(re.findall(r"undefined reference to `(\w+)'", built.stderr))
    found = {name: place for name in missing if (place := twin.find(name))}
    if missing and len(found) == len(missing):
        Path(path + ".twin.c").write_text(twin.pointers(found, [], False))
        built = subprocess.run([*rebuild, *(f"-D{name}=(*original_{name})" for name in found), "-D_GNU_SOURCE", path + ".twin.c", "-Wl,--no-as-needed", twin.path, "-lm"], capture_output=True, text=True)
    return built.returncode == 0 and not target.compare_one(original_path, path + ".so", spec, shown, trials)


def compile_original(target, command, path, build):
    """Stops if the result is for another machine, since nothing here could call it."""
    subprocess.run(command, check=True)
    with open(path, "rb") as made:
        head = made.read(20)
    big = isinstance(target, Mips) and target.order == ">"
    if head[5] != (2 if big else 1) or (32 * head[4], int.from_bytes(head[18:20], "big" if big else "little")) != target.machine:
        sys.exit(f"`{build}` makes code for another machine than --arch says.")


def check_build(target, tool, source, specs, outside, lost, build, trials, work, show_partial, tool_is_source):
    """Returns how many functions ended up in each class, and what went wrong with the bad ones."""
    tally, failures = collections.Counter(), []
    label = f"[{build}, {os.path.basename(source)}]"
    tag = f"{os.path.basename(source)[:-2]}-{build.replace(' ', '')}"
    original_path, unit_path, rebuilt_path = (os.path.join(work, f"{tag}{end}") for end in (".so", ".c", "_rebuilt.so"))
    compiler, *flags = build.split()
    libraries = ["-lstdc++"] if source.endswith(".cpp") else []
    rebuilder = "gcc"
    if tool_is_source:
        # Another compiler has to make the second version, and may not round differently.
        rebuilder = "clang" if compiler == "gcc" else "gcc"
        flags.append("-ffp-contract=off")
    command = [*target.compiler(compiler), *flags, "-shared", "-fPIC", "-fwrapv", "-fno-builtin", "-Wl,-Bsymbolic", "-w", "-o", original_path, source, *libraries]
    compile_original(target, command, original_path, build)
    target.rebuild_like(build)
    try:
        unit = replacement(tool, source) if tool_is_source else decompile(tool, original_path)
        lines, spans = unit.splitlines(), split_functions(unit)
        texts = {name: with_notes(lines, *span) for name, span in spans.items()}
        shown = {name: shown_kind(lines[spans[name][0]], result) for name, result, _ in specs if name in spans}
        dropped = compile_unit(target.rebuilder(rebuilder), unit, unit_path, rebuilt_path, libraries)
        messages, counts = target.compare((source, False), original_path, rebuilt_path, specs, shown, trials, dropped)
        tally.update(counts)
        if outside:
            if dropped:
                raise Unusable(" ".join(next(iter(dropped.items()))))
            more, counts = target.compare((source, True), *outside_libraries(target, source, (original_path, rebuilt_path)), outside, {}, trials, {})
            messages.update(more)
            tally.update(counts)
        # Functions that are known to lose their result are excused if nothing else is wrong.
        known = {name: issue for kind, name, builds, issue in lost if kind == "wrong" and re.fullmatch(builds, build)}
        lost = {name: issue for kind, name, builds, issue in lost if kind == "lost" and re.fullmatch(builds, build)}
        excused, wrong = set(), [spec for spec in [*specs, *outside] if spec[0] in lost and messages.get(spec[0])]
        if wrong:
            kept_path = f"{rebuilt_path[:-3]}_kept.so"
            compile_unit(target.rebuilder(rebuilder, forgets=False), unit, unit_path[:-2] + "_kept.c", kept_path, libraries)
            pair = original_path, kept_path
            outside_pair = outside_libraries(target, source, pair) if any(spec in outside for spec in wrong) else pair
            excused = {spec[0] for spec in wrong if not target.compare_one(*(outside_pair if spec in outside else pair), spec, shown.get(spec[0]), trials)}
    except Unusable as problem:
        outcomes = {spec[0]: ("WRONG", str(problem)) for spec in [*specs, *outside]}
        return collections.Counter(WRONG=len(outcomes)), [f"{label} {problem}"], dict(build=build, source=source, command=command, functions=outcomes)
    outcomes = {}
    for spec in [*specs, *outside]:
        before = tally.copy()
        # See `Interfaces`: a check says nothing about the function that it is for.
        own = {spec[0], spec[0].replace("check_", "pass_")}
        message = f"{spec[0]} {dropped[spec[0]]}" if spec[0] in dropped else messages[spec[0]]
        partial = message and any(admits(texts.get(name, "")) for name in own)
        if partial and spec in specs and spec[0] not in dropped:
            # That excuses nothing in the functions that it calls.
            callees = reached(texts, own)
            if callees and not any(admits(texts[name]) for name in callees) and works_alone(
                    target, target.rebuilder(rebuilder), unit, own, spec, shown.get(spec[0]), original_path, f"{rebuilt_path[:-3]}-{spec[0]}", trials):
                partial, message = False, f"{message}. One of these is wrong: {', '.join(sorted(callees))}"
        if not message:
            tally["same"] += 1
        elif message == NOTHING:
            tally["apart"] += 1
            failures.append(f"{label} left out: {spec[0]}, {message}")
        elif partial:
            tally["partial"] += 1
            if show_partial:
                failures.append(f"{label} partial: {message}")
        elif spec[0] in excused:
            tally["lost"] += 1
            if show_partial:
                failures.append(f"{label} known to lose its result{lost[spec[0]]}: {message}")
        elif spec[0] in known:
            tally["known"] += 1
            if show_partial:
                failures.append(f"{label} known to be wrong{known[spec[0]]}: {message}")
        else:
            tally["WRONG"] += 1
            failures.append(f"{label} {message}")
        outcomes[spec[0]] = (next(iter(tally - before)), message)
        if spec[0] in lost and outcomes[spec[0]][0] in ("same", "partial"):
            tally["found"] += 1
            failures.append(f"{label} no longer loses its result: {spec[0]}{lost[spec[0]]}. Its line //@lost can go, or name fewer builds")
        if spec[0] in known and outcomes[spec[0]][0] in ("same", "partial"):
            # No failure: what is not there can be right by chance.
            failures.append(f"{label} no longer wrong: {spec[0]}{known[spec[0]]}. Its line //@wrong can go, or name fewer builds")
    return tally, failures, dict(build=build, source=source, command=command, functions=outcomes)


def as_c_calls(header, word):
    """A function that calls the one with this `header` as C does, and what to compile with, if that makes a difference.
    This script calls with any value, but a caller in C passes 0 or 1 for a `bool`, and extends what is narrower than an
    `int`. Compilers rely on the first, and Clang on the second, too. Where registers have a `word` of 32 bits, a number
    comes here extended to all of it, so a `bool` says whether the whole word is zero. Otherwise only 8 bits count."""
    match = re.match(r"(.*?)(\w+)\((.*)\) \{$", header)
    narrow = r"\b(bool|char|u?int(?:8|16)_t) (a\d+)"
    if not match or "..." in header or not re.search(narrow, match[3]):
        return "", []
    result, name, params = match.groups()
    kinds = {parameter: ("uint8_t" if word == 64 else "uintptr_t") if kind == "bool" else kind for kind, parameter in re.findall(narrow, params)}
    given = re.sub(narrow, r"uintptr_t \2", params)
    passed = ", ".join(f"({kinds[a]}){a}" if a in kinds else a for a in re.findall(r"\b[ax]\d+\b", params))
    return f"\n#undef {name}\n{result}{name}({given}) {{ {'' if result == 'void ' else 'return '}{name}_shown({passed}); }}\n", [f"-D{name}={name}_shown"]


class Twin:
    """A second copy of the original library, for a decompiled function to call and to read. The two versions
    then change variables of their own, as two whole libraries would.

    `fragments` also names what the library does not export, and places without a name, as the decompiler
    does. A function that uses those is compiled with `NAME` standing for `(*original_NAME)`, and gets these
    pointers in a file of their own, which looks up where the loader has put the copy."""

    def __init__(self, original_path, path):
        self.path, self.places = path, collections.defaultdict(set)
        shutil.copyfile(original_path, path)
        listed = subprocess.run(["readelf", "-sW", path], capture_output=True, text=True, check=True).stdout
        for line in listed.splitlines():
            word = line.split()
            if len(word) == 8 and word[3] in ("FUNC", "OBJECT", "TLS", "NOTYPE") and word[6].isdigit() and word[7][0] != "$":
                # The name as `identifier` in lift/world.blood makes it.
                name = re.sub(r"^[0-9]|[^0-9A-Za-z_]", "_", word[7].split("@")[0])
                self.places[name].add((int(word[1], 16), word[3] == "TLS"))

    def find(self, name):
        """Where `name` is in the file and whether that is among the thread's variables, or None."""
        if len(self.places[name]) == 1:
            return next(iter(self.places[name]))
        # Several things with one name, or one that C needs itself, have their address behind it. On 32-bit
        # ARM the lowest bit of a function's address says that it is Thumb code.
        if at := re.fullmatch(r"(\w+)_([0-9a-f]+)", name):
            same = [place for place in self.places[at[1]] if int(at[2], 16) in (place[0], place[0] & ~1)]
            return same[0] if same else (int(at[2], 16), False) if at[1] == "g" else None
        # All variables of the threads, if the file has no names for them.
        return (0, True) if name == "thread_data" else None

    def pointers(self, found, unknown, threads):
        """C that defines `original_NAME` for each of `found` and fills them in when the library is loaded.
        The `unknown` are registers that the decompiler could not trace: zero, like UNDEFINED in a unit. With
        `threads`, it also has `thread_offset`, for which a unit asks the linker."""
        places = {False: "(char *)info->dlpi_addr + {:#x}", True: "__tls_get_addr((size_t[]){{module, {:#x}}})"}
        known = {"thread_data": 0, **{name: at for name, same in self.places.items() for at, tls in same if tls}}
        offset = [
            "// How far a variable of the threads is from the thread pointer.",
            "intptr_t thread_offset(const char *name) {",
            "    static const struct { const char *name; size_t at; } known[] = {%s};" % ", ".join('{"%s", %#x}' % place for place in known.items()),
            "    for (size_t k = 0; k < sizeof known / sizeof *known; k++)",
            "        if (!strcmp(name, known[k].name)) return (char *)__tls_get_addr((size_t[]){module, known[k].at}) - (char *)__builtin_thread_pointer();",
            "    abort();", "}"]
        return "\n".join([
            "// Where the original library has what the function calls by these names. Made by roundtrip.py.",
            "#include <link.h>", "#include <stdlib.h>", "#include <string.h>",
            *(f"#undef {name}" for name in found),
            "extern void *__tls_get_addr(size_t *);",
            "static size_t module;",
            *(f"{'__thread ' if tls else ''}void *original_{name};" for name, (_, tls) in found.items()),
            *(f"char {name}[16] __attribute__((aligned(16)));" for name in unknown),
            *(offset if threads else []),
            "static int fill(struct dl_phdr_info *info, size_t size, void *unused) {",
            "    const char *file = strrchr(info->dlpi_name, '/');",
            f'    if (strcmp(file ? file + 1 : info->dlpi_name, "{os.path.basename(self.path)}")) return 0;',
            "    module = info->dlpi_tls_modid;",
            *(f"    original_{name} = {places[tls].format(at)};" for name, (at, tls) in found.items()),
            "    return 1;", "}",
            "__attribute__((constructor)) static void find_original(void) { if (!dl_iterate_phdr(fill, 0)) abort(); }", ""])


def compile_helpers(compiler, tool, original_path, path):
    """The functions that decompiled code has for what C has no operator for: an object file, or None, and the
    declaration of each by name. A unit has them before its first prototype, for itself only."""
    try:
        unit = decompile(tool, original_path)
    except Unusable:
        return None, {}
    lines, first = unit.splitlines(), next(iter(split_functions(unit)), "")
    end = next((k for k, line in enumerate(lines) if k and not lines[k - 1] and f"{first}(" in line and line.endswith(";")), 0)
    with open(path + ".c", "w") as out:
        # Headers of the compiler need the two words.
        out.write("\n".join([*(line for line in lines[:end] if line.startswith("#include")), "#define static", "#define inline", *lines[:end], ""]))
    done = subprocess.run([*compiler, "-c", "-fPIC", "-w", "-aux-info", path + ".h", "-o", path + ".o", path + ".c"], capture_output=True, text=True)
    if done.returncode:
        return None, {}
    return path + ".o", {found[1]: found[0] for found in re.finditer(r"extern [^;]*?(\w+) \([^;]*\);", Path(path + ".h").read_text())}


def build_readable(target, source, build, original_path):
    compiler, *flags = build.split()
    command = [*target.compiler(compiler), *flags, "-shared", "-fPIC", "-fwrapv", "-fno-builtin", "-Wl,-Bsymbolic", "-w", "-o", original_path, source]
    compile_original(target, command, original_path, build)
    return command


def check_readable(target, tool, source, specs, build, trials, work, show_partial):
    """The same for the output of `fragments`, which takes liberties that `unit` does not. It has neither the
    functions that one calls nor data of the program, so it uses those of the original (see `Twin`), and the
    helpers that a unit has."""
    label = f"[{build}, {os.path.basename(source)}]"
    prefix = os.path.join(work, f"{os.path.basename(source)[:-2]}-{build.replace(' ', '')}")
    original_path = prefix + ".so"
    command = build_readable(target, source, build, original_path)
    target.rebuild_like(build)
    tally, failures, outcomes, _ = compare_readable(target, tool, original_path, specs, trials, prefix, label, show_partial)
    return tally, failures, dict(build=build, source=source, command=command, functions=outcomes)


def compare_readable(target, tool, original_path, specs, trials, prefix, label, show_partial, fragment=None, *, compiled=None):
    """Check named fragments, or the exact definitions with preamble supplied by climb.py. A compile
    failure can be WRONG without a comparison having taken place."""
    tally, failures, outcomes, compared = collections.Counter(), [], {}, set()
    twin, helpers = Twin(original_path, prefix + "-twin.so"), None
    for spec in specs:
        before = tally.copy()
        path = f"{prefix}-{spec[0]}"
        if fragment is None:
            try:
                made = subprocess.run([tool, "--no-cache", "fragments", original_path, spec[0]], capture_output=True, text=True, timeout=60)
            except subprocess.TimeoutExpired:
                made = subprocess.CompletedProcess([], 1, "", "it did not finish")
            text, failure = made.stdout, made.stderr.strip()[-300:] if made.returncode else None
        else:
            text, failure = fragment(spec[0]), None
        # Names that the output needs for itself come with the address behind them.
        shown = re.search(r"^// Function: (\w+) @", text, re.M)
        definition = text[shown.start():] if shown else text
        header = next((line for line in definition.splitlines() if not line.startswith("//")), "")
        # The complete text includes the preamble. Reuse only a successful link, never a verdict:
        # compare_one loads fresh copies of the original and rebuilt libraries in another process.
        previous = compiled.get(spec[0]) if compiled is not None else None
        bare, error = [], None
        if previous and previous[0] == text:
            path = previous[1]
        else:
            rename = [f"-D{shown[1]}={spec[0]}"] if shown and shown[1] != spec[0] else []
            caller, renames = ("", []) if rename else as_c_calls(header, target.machine[0])
            rename += renames
            with open(path + ".c", "w") as out:
                if target.rebuild == "clang" and "_Float128" in text:
                    # Clang does not know GCC's name for a number of 128 bits.
                    out.write(f"typedef {target.float128} _Float128;\n")
                out.write(text)
                out.write(caller)
            rebuild = [*target.rebuilder(), *STRICT, *rename, "-shared", "-fPIC", "-Wl,-Bsymbolic,-z,defs", "-o", path + ".so", path + ".c"]
            built = subprocess.run([*rebuild, twin.path, "-lm"], capture_output=True, text=True)
            missing = sorted(set(re.findall(r"undefined reference to `(\w+)'", built.stderr)))
            rest = []
            if missing and failure is None:
                found = {name: place for name in missing if (place := twin.find(name))}
                unknown = [name for name in missing if name not in found and name.startswith("unknown_")]
                rest = [name for name in missing if name not in found and name not in unknown and name != "thread_offset"]
                if rest and not helpers:
                    helpers = compile_helpers([*target.compiler("gcc"), "-O1", *target.flags], tool, original_path, prefix + "-helpers")
                if not rest or helpers[0]:
                    # Without a declaration, C takes a function to return an `int`.
                    bare = [name for name in rest if name in helpers[1] and not re.search(rf"^\s*extern\b.*\b{name}\(", text, re.M)]
                    Path(path + ".twin.c").write_text(twin.pointers(found, unknown, "thread_offset" in missing))
                    lines = [helpers[1][name] for name in bare] + ["intptr_t thread_offset(const char *);"] * ("thread_offset" in missing)
                    Path(path + ".h").write_text("\n".join(["#include <stdint.h>", *(f"struct {tag};" for tag in sorted(set(re.findall(r"struct (\w+)", " ".join(lines))))), *lines, ""]))
                    more = [*(f"-D{name}=(*original_{name})" for name in found), "-include", path + ".h", "-D_GNU_SOURCE", path + ".twin.c", *([helpers[0]] if rest else []), "-Wl,--no-as-needed"]
                    built = subprocess.run([*rebuild, *more, twin.path, "-lm"], capture_output=True, text=True)
            if built.returncode:
                error = built.stderr
            elif compiled is not None and not rest:
                # A helper object comes from this tool's `unit`, not the fragment, and may differ.
                compiled[spec[0]] = text, path
        if failure is not None:
            message = f"{spec[0]}: bloodcomp failed: {failure}"
        elif error is not None and "undefined reference" in error:
            tally["apart"] += 1
            lacks = sorted(set(re.findall(r"undefined reference to `(\w+)'", error)))
            message = f"{spec[0]} needs {', '.join(lacks)}"
            outcomes[spec[0]] = ("apart", message)
            failures.append(f"{label} left out: {message}")
            continue
        elif error is not None:
            message = f"{spec[0]} does not compile: {errors_in(error)[:300]}"
        else:
            message = target.compare_one(original_path, path + ".so", spec, shown_kind(header, spec[1]), trials)
            # Count matches and observed mismatches, not skipped trials or runner errors.
            if message == "" or message.startswith((spec[0] + "(", spec[0] + ": crashed with ", spec[0] + ": did not finish", spec[0] + ": left the process")):
                compared.add(spec[0])
        if message == "":
            tally["same"] += 1
        elif message == NOTHING:
            tally["apart"] += 1
            failures.append(f"{label} left out: {spec[0]}, {message}")
        elif admits(definition) or any(not twin.find(name) for name in re.findall(r"\bunknown_\w+", definition)):
            tally["partial"] += 1
            if show_partial:
                failures.append(f"{label} partial: {message}")
        else:
            tally["WRONG"] += 1
            failures.append(f"{label} {message}")
        outcomes[spec[0]] = (next(iter(tally - before)), message)
        if bare and error is None:
            tally["bare"] += 1
            if show_partial:
                failures.append(f"{label} without declaration: {spec[0]} calls {', '.join(bare)}")
    return tally, failures, outcomes, compared


TARGETS = {
    "x86-64": Native,
    "arm32": Arm32,
    "arm64": lambda: Arm("aarch64-linux-gnu", "qemu-aarch64", (64, 183)),
    "i386": I386,
    "mips": lambda: Mips("mips"),
    "mipsel": lambda: Mips("mipsel"),
}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("tool")
    parser.add_argument("sources", nargs="*")
    parser.add_argument("--arch", choices=TARGETS, default="x86-64")
    parser.add_argument("--random", type=int, default=0, metavar="N", help="also test N randomly generated functions")
    parser.add_argument("--interfaces", type=int, default=0, metavar="N", help="also test N that hand each other numbers and small structures")
    parser.add_argument("--seed", type=int, default=1, help="other generated functions, and other inputs for all")
    parser.add_argument("--only", help="names of functions to test, separated by commas")
    parser.add_argument("--builds", help="for example 'gcc -O2,clang -O0'")
    parser.add_argument("--rebuild", choices=["gcc", "clang"], default="gcc", help="what compiles the decompiled code. Where C leaves an order open, the two can choose differently")
    parser.add_argument("--trials", type=int, default=DEFAULT_TRIALS)
    parser.add_argument("--partial", action="store_true", help="also list the partial functions")
    parser.add_argument("--show", type=int, default=60, metavar="N", help="list at most N functions")
    parser.add_argument("--keep", help="a directory for the compiled and decompiled files")
    parser.add_argument("--readable", action="store_true", help="check the output for reading, one function at a time")
    parser.add_argument("--report", metavar="FILE", help="write there, as JSON, how each build was made and what came of each of its functions")
    # Tests this program itself: TOOL is a folder with C files to use in place of decompiled ones.
    parser.add_argument("--tool-is-source", action="store_true", help=argparse.SUPPRESS)
    options = parser.parse_args()
    if options.rebuild != "gcc" and not options.readable:
        parser.error("--rebuild needs --readable: only that calls each function as C does, which Clang relies on")
    target = TARGETS[options.arch]()
    target.rebuild = options.rebuild
    builds = options.builds.split(",") if options.builds else target.builds
    trials = Trials(options.trials, options.seed, target.nan)
    total, all_failures, report, broken = collections.Counter(), [], [], []
    with tempfile.TemporaryDirectory() as temporary:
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
        for first in range(0, options.interfaces, 50):
            path = os.path.join(work, f"interfaces{options.seed}_{first}.c")
            with open(path, "w") as out:
                out.write(Interfaces(options.seed * 1000003 + first).file(first, min(first + 50, options.interfaces)))
            options.sources.append(path)
        specs, lost = {}, {}
        machine = "mips" if options.arch == "mipsel" else options.arch
        dead = [line for source in options.sources for line in dead_lines(source, machine, builds)]
        if dead:
            sys.exit("\n".join(dead))
        for source in options.sources:
            found, outside, elsewhere, lost[source] = read_specs(source, machine)
            if elsewhere:
                print(f"{source}: skipped, not for {options.arch}: {', '.join(elsewhere)}")
            # A source with nothing but such functions does not even compile.
            if found or outside or not elsewhere:
                for is_outside, listed in ((False, found), (True, outside)):
                    specs[source, is_outside] = [s for s in listed if not options.only or s[0] in options.only.split(",")]
        # Don't fork a machine's worth of workers for a single source and build.
        cpus = getattr(os, "process_cpu_count", os.cpu_count)() or 1
        workers = min(cpus, max(1, len(builds) * len(options.sources)))
        jobs = []
        with concurrent.futures.ProcessPoolExecutor(workers) as pool:
            # Readable fragments generate their own per-function calls in compare_one.
            target.prepare(pool, work, {} if options.readable else specs, trials)
            for build in builds:
                for source, is_outside in specs:
                    if is_outside:
                        continue
                    listed = specs[source, False]
                    check = (check_readable, target, options.tool, source, listed, build, trials, work, options.partial) if options.readable else (
                        check_build, target, options.tool, source, listed, specs[source, True], lost[source], build, trials, work, options.partial, options.tool_is_source)
                    jobs.append((build, source, pool.submit(*check)))
        for build in builds:
            tally = collections.Counter()
            for _, source, job in (j for j in jobs if j[0] == build):
                try:
                    counts, failures, outcomes = job.result()
                except Broken as problem:
                    broken.append(f"error: [{build}, {os.path.basename(source)}] was not compared: {problem}")
                    continue
                tally += counts
                all_failures += failures
                report.append(outcomes)
            total += tally
            print(f"{build:10}  {tally['same']:4} same  {tally['partial']:4} partial  {tally['WRONG']:4} WRONG")
    print(f"{'total':10}  {total['same']:4} same  {total['partial']:4} partial  {total['WRONG']:4} WRONG")
    if total["apart"]:
        print(f"{total['apart']} functions were left out: they need what neither the original nor a unit has, or the original always crashed")
    if total["lost"]:
        print(f"{total['lost']} functions lose their result or a part of it, as the lines //@lost in the sources say")
    if total["known"]:
        print(f"{total['known']} functions are wrong, as the lines //@wrong in the sources say")
    if total["bare"]:
        print(f"{total['bare']} functions call helpers that they do not declare. Those were declared for them here")
    if total["calls"]:
        print(f"{total['calls']} calls, and {total['skipped']} trials left out because the original crashed or did not finish")
    all_failures.sort(key=lambda failure: "] left out: " in failure)
    for failure in all_failures[:options.show]:
        print(failure)
    if broken:
        # Without a report, since that would lack these functions and look complete.
        sys.exit("\n".join(broken))
    if options.report:
        with open(options.report, "w") as out:
            json.dump(report, out)
    sys.exit(1 if total["WRONG"] or total["found"] else 0)


# Not in the processes of the pool: from Python 3.14 on, these load this file again.
if __name__ == "__main__":
    main()
