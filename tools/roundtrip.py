#!/usr/bin/env python3
"""Checks that decompiled functions do what the originals did.

Compiles each source with several compilers and optimization levels. For each build it decompiles the
functions marked `//@`, compiles the result, and calls both versions with the same random
arguments. Results and buffers have to match.

A function whose output still contains UNMODELLED or UNDEFINED says itself that it is incomplete,
so it counts as "partial". A "WRONG" function looks complete and is not: those are the bugs.

With `--arch arm64`, cross compilers build everything, and arm64_runner.c makes the calls under
qemu-aarch64. `--readable` checks the output for reading instead of the one for compiling, as far as
functions work on their own.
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


def read_specs(source, arch):
    """The functions to test, and the names of those that exist on another architecture only. A line
    `//@only x86-64` says so for all functions after it."""
    specs, elsewhere, only = [], [], arch
    for line in open(source):
        if line.startswith("//@"):
            result, name, *args = line[3:].split()
            if result == "only":
                only = name
            elif only == arch:
                specs.append((name, result, args))
            else:
                elsewhere.append(name)
    return specs, elsewhere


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


def describe_difference(name, args, want, got, same_memory):
    shown = [a[:16].hex() + "..." if isinstance(a, bytes) else a for a in args]
    return f"{name}({', '.join(map(str, shown))}) = {want!r}, decompiled gives {got!r}" + ("" if same_memory else ", and memory differs")


def describe_end(name, number):
    """`number` is the signal that ended the decompiled version."""
    return f"{name}: {'did not finish' if number in (signal.SIGALRM, signal.SIGPROF) else 'crashed with ' + signal.Signals(number).name}"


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
            return describe_difference(name, args, want[0], got[0], want[1] == got[1])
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
        return describe_end(spec[0], os.WTERMSIG(status))
    return message


class Unusable(Exception):
    """Says why there is nothing to compare with for a whole build."""


class Native:
    """Builds for this machine, and calls the functions from here."""

    flags = FLAGS

    def compiler(self, name):
        return [name]

    def prepare(self, pool, work, specs, trials):
        pass

    def compare(self, source, original_path, rebuilt_path, specs, trials, dropped):
        """What is wrong with each function, or "", and counts for the summary."""
        original = ctypes.CDLL(original_path)
        try:
            rebuilt = ctypes.CDLL(rebuilt_path)
        except OSError as problem:
            raise Unusable(f"the rebuilt library does not load: {problem}")
        return {spec[0]: isolated(original, rebuilt, spec, trials) for spec in specs if spec[0] not in dropped}, {}

    def compare_one(self, original_path, rebuilt_path, spec, trials):
        return isolated(ctypes.CDLL(original_path), ctypes.CDLL(rebuilt_path), spec, trials)


def element_layout(kind):
    """The class and the number of bits of a kind that is not a buffer, as arm64_runner.c wants them."""
    if kind in ("void", "text"):
        return kind[0], 64
    return "f" if kind[0] == "f" else "i", ctypes.sizeof(SCALARS[kind]) * 8


def pack_kind(kind):
    if kind == "str" or kind.endswith("*"):
        size = 128 if kind == "str" else COUNT * 4 * ctypes.sizeof(SCALARS[kind[:-1]])
        return struct.pack("<cBH", b"b", 0, size)
    letter, bits = element_layout(kind)
    return struct.pack("<cBH", letter.encode(), bits, 0)


def pack_argument(kind, value):
    if isinstance(value, bytes):
        return value
    letter, bits = element_layout(kind)
    if letter == "f":
        return struct.pack("<f4x" if bits == 32 else "<d", value)
    return struct.pack("<Q", value & ((1 << bits) - 1))


def pack_function(spec, trials):
    """A function and the arguments of all its calls: a `struct function` for arm64_runner.c."""
    name, result, kinds = spec
    rng = random.Random(name)
    head = b"".join(map(pack_kind, [result, *kinds])) + name.encode() + b"\0"
    head += b"\0" * (-len(head) % 8)
    calls = b"".join(pack_argument(kind, value) for _ in range(trials) for kind, value in zip(kinds, make_args(rng, kinds)))
    return struct.pack("<IHH", 8 + len(head) + len(calls), len(kinds), len(name) + 1) + head + calls


def unpack_result(kind, word):
    """A result as arm64_runner.c prints it, in the form that `call` returns."""
    if word[0] == '"':
        return bytes.fromhex(word[1:])
    if kind in ("void", "text"):
        return None
    letter, bits = element_layout(kind)
    raw = struct.pack("<Q", int(word, 16))
    if letter == "f":
        return struct.pack("d", struct.unpack_from("<f" if bits == 32 else "<d", raw)[0])
    return SCALARS[kind].from_buffer_copy(raw).value


class Arm64:
    """Builds with cross compilers, and lets tools/arm64_runner.c make the calls under qemu-aarch64."""

    # A unit has `char` for numbers with a sign, which it is not on ARM otherwise. Without the last flag
    # GCC would fuse additions and multiplications that the original keeps apart.
    flags = [*FLAGS, "-fsigned-char", "-ffp-contract=off"]
    COMPILERS = {"gcc": ["aarch64-linux-gnu-gcc"], "clang": ["clang", "--target=aarch64-linux-gnu"]}

    def compiler(self, name):
        return self.COMPILERS.get(name, [name])

    def prepare(self, pool, work, specs, trials):
        """Builds the runner, and writes the calls for each source once, since all builds make the same."""
        self.runner = os.path.join(work, "arm64_runner")
        source = os.path.join(os.path.dirname(os.path.abspath(__file__)), "arm64_runner.c")
        # Decompiled code may use functions of the mathematical library without asking for that.
        subprocess.run([*self.compiler("gcc"), "-O2", "-o", self.runner, source, "-Wl,--no-as-needed", "-lm"], check=True)
        self.calls = {}
        for path, listed in specs.items():
            self.calls[path] = os.path.join(work, os.path.basename(path)[:-2] + ".calls")
            with open(self.calls[path], "wb") as out:
                out.write(struct.pack("<II", len(listed), trials))
                out.writelines(pool.map(pack_function, listed, [trials] * len(listed), chunksize=4))

    def compare(self, source, original_path, rebuilt_path, specs, trials, dropped):
        lines = self.run(self.calls[source], original_path, rebuilt_path)
        counts = {"calls": sum(int(rest[0]) for rest in lines.values()), "skipped": sum(int(rest[1]) for rest in lines.values())}
        return {spec[0]: self.explain(spec, lines.get(spec[0])) for spec in specs if spec[0] not in dropped}, counts

    def compare_one(self, original_path, rebuilt_path, spec, trials):
        with open(rebuilt_path + ".calls", "wb") as out:
            out.write(struct.pack("<II", 1, trials) + pack_function(spec, trials))
        try:
            return self.explain(spec, self.run(out.name, original_path, rebuilt_path).get(spec[0]))
        except Unusable as problem:
            return f"{spec[0]}: {problem}"

    def run(self, calls, original_path, rebuilt_path):
        """What the runner says about each function, by name."""
        command = ["qemu-aarch64", "-L", "/usr/aarch64-linux-gnu", self.runner, calls, original_path, rebuilt_path]
        done = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace")
        if done.returncode != 0:
            said = [line for line in done.stderr.splitlines() if not line.startswith("qemu: uncaught target signal")]
            raise Unusable(said[-1] if said else f"arm64_runner ended with {done.returncode}")
        return {name: rest for name, *rest in (line.split() for line in done.stdout.splitlines())}

    def explain(self, spec, line):
        name, result, kinds = spec
        if not line:
            return f"{name}: arm64_runner did not report on it"
        outcome, *details = line[2:]
        if outcome == "same":
            return ""
        if outcome == "missing":
            return f"{name}: the {details[0]} library lacks it"
        if outcome == "ended":
            return describe_end(name, int(details[0])) if details[0] != "0" else f"{name}: left the process"
        rng = random.Random(name)
        for _ in range(int(details[0]) + 1):
            args = make_args(rng, kinds)
        return describe_difference(name, args, unpack_result(result, details[1]), unpack_result(result, details[2]), details[3] == "0")


RUNTIME = {"_init", "_fini", "_start", "deregister_tm_clones", "register_tm_clones", "__do_global_dtors_aux", "frame_dummy", "call_weak_fn"}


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


def compile_unit(compiler, text, unit_path, rebuilt_path, libraries):
    """Compiles a unit, dropping functions with errors until the rest compiles. Returns those."""
    dropped = {}
    while True:
        open(unit_path, "w").write(text)
        done = subprocess.run([*compiler, "-shared", "-fPIC", "-w", "-Wl,-Bsymbolic", "-o", rebuilt_path, unit_path, *libraries], capture_output=True, text=True)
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
    return open(path if os.path.exists(path) else source).read()


def check_build(target, tool, source, specs, build, trials, work, show_partial, tool_is_source):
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
    subprocess.run([*target.compiler(compiler), *flags, "-shared", "-fPIC", "-fwrapv", "-fno-builtin", "-Wl,-Bsymbolic", "-w", "-o", original_path, source, *libraries], check=True)
    try:
        unit = replacement(tool, source) if tool_is_source else decompile(tool, original_path)
        texts = {name: with_notes(unit.splitlines(), *span) for name, span in split_functions(unit).items()}
        dropped = compile_unit([*target.compiler(rebuilder), "-O1", *target.flags], unit, unit_path, rebuilt_path, libraries)
        messages, counts = target.compare(source, original_path, rebuilt_path, specs, trials, dropped)
    except Unusable as problem:
        tally["WRONG"] = len(specs)
        return tally, [f"{label} {problem}"]
    tally.update(counts)
    for spec in specs:
        text = texts.get(spec[0], "")
        message = f"{spec[0]} {dropped[spec[0]]}" if spec[0] in dropped else messages[spec[0]]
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


def check_readable(target, tool, source, specs, build, trials, work, show_partial):
    """The same for the output of `fragments`, which takes liberties that `unit` does not. It has neither the
    functions that one calls nor data of the program, so it uses those of the original if they have a name."""
    tally, failures = collections.Counter(), []
    label = f"[{build}, {os.path.basename(source)}]"
    tag = f"{os.path.basename(source)[:-2]}-{build.replace(' ', '')}"
    original_path = os.path.join(work, f"{tag}.so")
    compiler, *flags = build.split()
    subprocess.run([*target.compiler(compiler), *flags, "-shared", "-fPIC", "-fwrapv", "-fno-builtin", "-Wl,-Bsymbolic", "-w", "-o", original_path, source], check=True)
    for spec in specs:
        path = os.path.join(work, f"{tag}-{spec[0]}")
        made = subprocess.run([tool, "--no-cache", "fragments", original_path, spec[0]], capture_output=True, text=True, timeout=60)
        text = made.stdout
        open(path + ".c", "w").write(text)
        # Names that the output needs for itself come with the address behind them.
        shown = re.search(r"^// Function: (\w+) @", text, re.M)
        rename = [f"-D{shown[1]}={spec[0]}"] if shown and shown[1] != spec[0] else []
        built = subprocess.run([*target.compiler("gcc"), "-O1", *target.flags, *rename, "-shared", "-fPIC", "-w", "-Wl,-Bsymbolic,-z,defs", "-o", path + ".so", path + ".c", original_path, "-lm"], capture_output=True, text=True)
        if made.returncode:
            message = f"{spec[0]}: bloodcomp failed: {made.stderr.strip()[-300:]}"
        elif built.returncode and "undefined reference" in built.stderr:
            tally["apart"] += 1
            continue
        elif built.returncode:
            message = f"{spec[0]} does not compile: {built.stderr[:300]}"
        else:
            # The rest of the register means nothing if the output says that a function returns less.
            narrow = {"bool": "u8", "uint8_t": "u8", "char": "i8", "uint16_t": "u16", "int16_t": "i16"}
            kind = narrow.get(text[shown.end():].split("\n")[1].split()[0]) if shown and spec[1][0] in "iu" else None
            message = target.compare_one(original_path, path + ".so", (spec[0], kind or spec[1], spec[2]), trials)
        if not message:
            tally["same"] += 1
        elif "UNMODELLED" in text or "Note:" in text or "unknown_" in text:
            tally["partial"] += 1
            if show_partial:
                failures.append(f"{label} partial: {message}")
        else:
            tally["WRONG"] += 1
            failures.append(f"{label} {message}")
    return tally, failures


TARGETS = {"x86-64": Native, "arm64": Arm64}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("tool")
    parser.add_argument("sources", nargs="*")
    parser.add_argument("--arch", choices=TARGETS, default="x86-64")
    parser.add_argument("--random", type=int, default=0, metavar="N", help="also test N randomly generated functions")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--only", help="names of functions to test, separated by commas")
    parser.add_argument("--builds", help="for example 'gcc -O2,clang -O0'")
    parser.add_argument("--trials", type=int, default=300)
    parser.add_argument("--partial", action="store_true", help="also list the partial functions")
    parser.add_argument("--show", type=int, default=60, metavar="N", help="list at most N functions")
    parser.add_argument("--keep", help="a directory for the compiled and decompiled files")
    parser.add_argument("--readable", action="store_true", help="check the output for reading, one function at a time")
    # Tests this program itself: TOOL is a folder with C files to use in place of decompiled ones.
    parser.add_argument("--tool-is-source", action="store_true", help=argparse.SUPPRESS)
    options = parser.parse_args()
    target = TARGETS[options.arch]()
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
        specs = {}
        for source in options.sources:
            found, elsewhere = read_specs(source, options.arch)
            if elsewhere:
                print(f"{source}: skipped, not for {options.arch}: {', '.join(elsewhere)}")
            # A source with nothing but such functions does not even compile.
            if found or not elsewhere:
                specs[source] = [s for s in found if not options.only or s[0] in options.only.split(",")]
        target.prepare(pool, work, specs, options.trials)
        jobs = []
        for build in builds:
            for source, listed in specs.items():
                check = (check_readable, target, options.tool, source, listed, build, options.trials, work, options.partial) if options.readable else (
                    check_build, target, options.tool, source, listed, build, options.trials, work, options.partial, options.tool_is_source)
                jobs.append((build, pool.submit(*check)))
        for build in builds:
            tally = collections.Counter()
            for _, job in (j for j in jobs if j[0] == build):
                counts, failures = job.result()
                tally += counts
                all_failures += failures
            total += tally
            print(f"{build:10}  {tally['same']:4} same  {tally['partial']:4} partial  {tally['WRONG']:4} WRONG")
    print(f"{'total':10}  {total['same']:4} same  {total['partial']:4} partial  {total['WRONG']:4} WRONG")
    if total["apart"]:
        print(f"{total['apart']} functions need others, or data of the program, and were left out")
    if total["calls"]:
        print(f"{total['calls']} calls, and {total['skipped']} trials left out because the original crashed or did not finish")
    for failure in all_failures[:options.show]:
        print(failure)
    sys.exit(1 if total["WRONG"] else 0)


main()
