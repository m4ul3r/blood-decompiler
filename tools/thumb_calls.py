#!/usr/bin/env python3
"""Checks the arguments of calls in decompiled Cortex-M code.

Generates functions that call variadic functions and function pointers, whose arguments only show in the
machine code, and builds them with GCC and Clang. Each call passes a tag that says how many words it has.
For each build of the decompiler, this counts

  extra, missing  calls whose output passes too many or too few words. Too many do no harm.
  lost            calls that are not in the output at all
  parameters      functions whose output has more parameters than the source

and runs every function next to its recompiled output under qemu-arm. Those are the "same" if their callees
get the same words, and if results and memory match.

With two builds of the decompiler it also lists the functions that only the first one gets right, and fails
if there are any. With --strict, any function that is not the same makes it fail.
"""
import argparse
import collections
import concurrent.futures
import pathlib
import random
import re
import resource
import subprocess
import sys
import tempfile

LEVELS = ["-O1", "-O2", "-O3", "-Os", "-Oz"]
# Cortex-M4 adds the DSP instructions, which the decompiler does not know. Compilers divide with them.
CPUS = ["m3", "m0"]
COMPILERS = {"gcc": ["arm-none-eabi-gcc", "-fno-common"], "clang": ["clang", "--target=thumbv7em-none-eabi", "-fno-common"]}
CROSS = ["arm-none-eabi-gcc", "-mthumb", "-mfloat-abi=soft", "-ffreestanding", "-w"]
# The original arithmetic wraps, addresses are just numbers, and memory has no types. The two halves of the
# program are too far apart for a direct call.
RECOMPILE = CROSS + ["-mcpu=cortex-m4", "-std=gnu17", "-O1", "-fno-builtin", "-mlong-calls", "-fwrapv", "-fno-strict-aliasing", "-fsigned-char", "-ffp-contract=off"]
RUNNER = pathlib.Path(__file__).with_name("thumb_runner.c")

PRELUDE = r"""
#include <stdarg.h>
#ifdef __clang__
#define KEEP __attribute__((noinline, used))
#else
#define KEEP __attribute__((noinline, noclone, used))
#endif
struct box { int at[6]; };
volatile int sink;
int shared[16];
void *volatile table[8];
void **handlers;
int (*volatile hook)(const char *, va_list);
static inline int mix(int n, int x) { return n * 31 + x; }
KEEP int vlog(const char *f, va_list ap) {
    int n = 0;
    for (; *f; f++) {
        if (*f != '%') continue;
        if (f[1] == 'l') { long long x = va_arg(ap, long long); n = mix(mix(n, x), x >> 32); } else n = mix(n, va_arg(ap, int));
    }
    sink = n;
    return n;
}
KEEP int plain(int a) { sink = a; __asm__ volatile("" : : : "r1", "r2", "r3", "ip"); return a + 1; }
KEEP int unbox(struct box *b) { int n = 0; for (int i = 0; i < 6; i++) n = mix(n, b->at[i]); sink = n; return n; }
KEEP int boxed(int a, struct box b) { return mix(a, unbox(&b)); }
KEEP int report(const char *f, ...) { va_list ap; va_start(ap, f); int n = vlog(f, ap); va_end(ap); return n; }
KEEP int trace(int a, const char *f, ...) { va_list ap; va_start(ap, f); int n = vlog(f, ap); va_end(ap); return mix(a, n); }
KEEP int note(int a, int b, int c, const char *f, ...) { va_list ap; va_start(ap, f); int n = vlog(f, ap); va_end(ap); return mix(mix(a, b), mix(c, n)); }
KEEP int five(int a, int b, int c, int d, const char *f, ...) { va_list ap; va_start(ap, f); int n = vlog(f, ap); va_end(ap); return mix(mix(a, b), mix(mix(c, d), n)); }
KEEP int relay(const char *f, ...) { va_list ap; va_start(ap, f); int n = hook(f, ap); va_end(ap); return n; }
KEEP int total(int count, ...) { va_list ap; int n = 0; va_start(ap, count); while (count-- > 0) n = mix(n, va_arg(ap, int)); va_end(ap); sink = n; return n; }
"""
# How many words the variadic functions name, and whether one of them is a format.
VARIADIC = {"report": (1, True), "trace": (2, True), "note": (4, True), "five": (5, True), "relay": (1, True), "total": (1, False)}
CALLEES = ["vlog", "plain", "unbox", "boxed"] + list(VARIADIC)


class Corpus:
    """The functions of one seed, which are the same for each build."""

    def __init__(self, seed, count, plain, callers):
        self.random = random.Random(seed)
        self.count, self.plain = count, plain
        # By number, for each call: its function, how many words it passes, what it calls, and the words nobody sets.
        self.tags = []
        self.functions = [self.function(k) for k in range(count)]
        self.names = [f"f{k}" for k in range(count)]
        self.parameters = [0 if "(void)" in f else f.split(")")[0].count("int p") for f in self.functions]
        text = self.functions[:]
        if callers:
            # They set exactly the registers for the parameters there are.
            self.names += [f"g{k}" for k in range(count)]
            text += [f"KEEP void g{k}(void) {{ sink = f{k}({', '.join(f'shared[{i}]' for i in range(n))}); }}" for k, n in enumerate(self.parameters)]
        self.source = PRELUDE + "\n".join(text) + "\nvoid _start(void) { for (;;) ; }\n"

    def value(self, params):
        kinds = ["constant", "shared"] + (["parameter"] * 4 + ["sum"] if params else []) + ([] if self.plain else ["quotient"])
        what = self.random.choice(kinds)
        if what == "parameter": return self.random.choice(params)
        if what == "sum": return f"{self.random.choice(params)} + {self.random.randrange(1, 90)}"
        if what == "shared": return f"shared[{self.random.randrange(16)}]"
        # Cortex-M0 calls a helper for this, in between the other arguments.
        if what == "quotient": return f"{self.random.choice(params or ['shared[5]'])} / {self.random.choice([7, 10, 1000])}"
        return str(self.random.randrange(1, 4000))

    def call(self, k, params):
        r = self.random
        kind = r.choice(["pointer", "variadic"])
        if kind == "variadic": kind = "report" if self.plain else r.choice([*VARIADIC, "report", "boxed"])
        named, has_format = VARIADIC.get(kind, (1, False))
        number = len(self.tags)
        self.tags.append(None)
        # The tag is the first number, wherever that is.
        words, gaps, args, types, form = 1, 0, [], ["int"], ""
        if kind == "boxed":
            args = ["(struct box){{" + ", ".join(self.value(params) for _ in range(6)) + "}}"]
            words = 7
        else:
            if kind in ("trace", "note", "five"):
                args = [self.value(params) for _ in range(named - 2)] + ["FORMAT"]
                words = named
            elif kind != "pointer":
                words, form = 2, "%d "
            for n in range(r.choice([0, 1, 2, 2, 3, 3, 3, 4, 4, 5, 6])):
                if not self.plain and kind != "total" and r.random() < .3:
                    if words % 2: gaps |= 1 << words; words += 1
                    words += 2
                    args.append(f"(long long)({self.value(params)}) * {r.randrange(3, 99999)}")
                    types.append("long long"); form += "%lld "
                else:
                    words += 1
                    args.append(self.value(params)); types.append("int"); form += "%d "
                if words >= 13: break
        tag = 0x5a000000 | number << 4 | words
        self.tags[number] = (f"f{k}", words, kind, gaps)
        args = [f'"{form}"' if a == "FORMAT" else a for a in [hex(tag)] + args]
        if kind == "pointer": return f"((int (*)({', '.join(types)})){r.choice(['table', 'handlers'])}[{r.randrange(8)}])({', '.join(args)})"
        if kind == "total": args = [str(words - 1)] + args
        elif has_format and named == 1: args = [f'"{form}"'] + args
        return f"{kind}({', '.join(args)})"

    def function(self, k):
        r = self.random
        params = [f"p{i}" for i in range(r.choice([0, 1, 2, 2, 3, 3, 4, 4, 4]))]
        head = f"KEEP int f{k}({', '.join('int ' + p for p in params) or 'void'})"
        lines = []
        if params and r.random() < .35: lines.append(f"if ({r.choice(params)} == {r.randrange(9)}) return {r.randrange(5)};")
        elif r.random() < .2: lines.append("if (shared[3]) return 1;")
        if r.random() < .15: lines.append("shared[1] = 1;")
        if r.random() < .15: lines.append('int local[3] = {1, 2, 3}; sink = (int)local; __asm__ volatile("" : : "r"(local) : "memory");')
        if not self.plain and r.random() < .3:
            # The frame has to go before the jump to the last function.
            if r.random() < .8: lines.append(r.choice(["plain(X);", "sink = plain(X);"]).replace("X", self.value(params)) if r.random() < .6 else f"sink = {self.call(k, params)};")
            lines.append(f"return {self.call(k, params)};")
            return f"{head} {{ {' '.join(lines)} }}"
        lines.append(f"int x = {self.call(k, params)};")
        if r.random() < .4: lines.append(f"{r.choice(['x += ', ''])}{self.call(k, params)};")
        if params and r.random() < .4: lines.append(f"x ^= {r.choice(params)};")
        lines.append(r.choice(["return x;", "return x + 1;", "return 0;", "sink = x; return 7;"]))
        return f"{head} {{ {' '.join(lines)} }}"


def check(command, **more):
    done = subprocess.run([str(c) for c in command], capture_output=True, text=True, **more)
    if done.returncode: raise RuntimeError(f"{command[0]}: {done.stderr.strip()[-900:]}")
    return done.stdout


def build(corpus, folder, compiler, level, cpu):
    base = folder / f"{compiler}{level}-{cpu}"
    base.with_suffix(".c").write_text(corpus.source)
    target = ["-mthumb", f"-mcpu=cortex-{cpu}", "-mfloat-abi=soft"]
    check(COMPILERS[compiler] + target + [level, "-ffreestanding", "-w", "-c", f"{base}.c", "-o", f"{base}.o"])
    check(CROSS + [f"-mcpu=cortex-{cpu}", "-nostdlib", "-Wl,-e,_start,--no-warn-rwx-segments", f"{base}.o", "-lgcc", "-o", f"{base}.elf"])
    return base


def words_at(text, at):
    """How many words the call passes that the argument at `at` belongs to."""
    depth, k = 0, at
    while depth >= 0:
        k -= 1
        depth += {")": 1, "(": -1}.get(text[k], 0)
    depth, words = 0, 0
    begin = k + 1
    for k in range(begin, len(text)):
        if text[k] in "([{": depth += 1
        elif text[k] in ")]}": depth -= 1
        if depth < 0 or (depth == 0 and text[k] == ","):
            # A number of 64 bits can be a single argument. It starts at an even word.
            words += 2 + words % 2 if re.match(r"\s*(\(u?int64_t\)|-?\w+LL$)", text[begin:k]) else 1
            begin = k + 1
        if depth < 0: return words


def count_arguments(corpus, text):
    out = collections.Counter()
    cases = []
    for number, (where, words, kind, _) in enumerate(corpus.tags):
        found = re.search(rf"\b{hex(0x5a000000 | number << 4 | words)}\b", text)
        out["calls"] += 1
        if found is None: what, shown = "lost", 0
        else:
            shown = words_at(text, found.start())
            what = "right" if shown == words else "extra" if shown > words else "missing"
        out[what] += 1
        if what != "right": cases.append((what, where, kind, words, shown))
    for k, real in enumerate(corpus.parameters):
        shown = re.search(rf"^\S.*?\bf{k}\((.*?)\) \{{$", text, re.M)[1]
        shown = 0 if shown == "void" else shown.count(",") + 1
        out["functions"] += 1
        if shown > real: out["parameters"] += 1; cases.append(("parameters", f"f{k}", "", real, shown))
    return out, cases


def split(text):
    """The start of the output, and the text of each function."""
    marks = list(re.finditer(r"^// Function: (\w+) @ 0x[\da-f]+$", text, re.M))
    ends = [m.start() for m in marks[1:]] + [len(text)]
    return text[:marks[0].start()], {m[1]: text[m.start():end] for m, end in zip(marks, ends)}


def join_pairs(text):
    """Two words come back in r0 and r1, which C only does for a number of 64 bits."""
    def call(m):
        types = [t.strip() for t in m[2].split(",")] if m[2] != "void" else []
        own = ", ".join(f"{t} w{i}" for i, t in enumerate(types)) or "void"
        return (f'struct pair {m[1]}({own}) {{ extern long long raw_{m[1]}({m[2]}) __asm__("{m[1]}"); union {{ long long whole; struct pair parts; }} u; '
                f"u.whole = raw_{m[1]}({', '.join(f'w{i}' for i in range(len(types)))}); return u.parts; }}")
    text = re.sub(r"extern struct pair (\w+)\(([^().]*)\);", call, text)
    own = re.search(r"^struct pair (\w+)\(([^().]*)\) \{$", text, re.M)
    if own is None: return text
    names = ", ".join(re.findall(r"(\w+)(?:,|$)", own[2])) if own[2] != "void" else ""
    text = text.replace(own[0], f"static struct pair inner_{own[1]}({own[2]}) {{")
    return text + f"\nlong long {own[1]}({own[2]}) {{ union {{ struct pair parts; long long whole; }} u; u.parts = inner_{own[1]}({names}); return u.whole; }}\n"


LAYOUT = """
PHDRS { original PT_LOAD FLAGS(7); copy PT_LOAD FLAGS(7); }
ENTRY(begin)
SECTIONS {
    . = %d; .original : { KEEP(*(.original)) } :original
    . = 0x400000; .text : { *(.text .text.* .rodata .rodata.*) } :copy
    .data : { *(.data .data.*) *(.bss .bss.* COMMON) } :copy
    /DISCARD/ : { *(.ARM.exidx*) *(.ARM.extab*) *(.comment) *(.ARM.attributes) }
}
"""


def run(corpus, base, text, folder):
    """Links the original image, at its own address, with its recompiled functions, and runs both."""
    folder.mkdir(exist_ok=True)
    head, parts = split(text)
    own = [f"f{k}" for k in range(corpus.count)]
    symbols = {}
    for line in check(["arm-none-eabi-nm", f"{base}.elf"]).splitlines():
        address, kind, name = line.split()
        symbols[name] = int(address, 16) | (kind in "tT")
    present = [name for name in own + CALLEES if name in parts]
    for name in present: (folder / f"{name}.c").write_text(join_pairs(head + parts[name]))
    # This goes on after a file with errors, and then leaves no object.
    subprocess.run(RECOMPILE + ["-c", *[f"{name}.c" for name in present]], capture_output=True, cwd=folder)
    compiled = [name for name in present if (folder / f"{name}.o").exists()]
    results = {name: "do not compile" for name in own if name not in compiled}
    if len(results) == len(own): return results
    uses = collections.defaultdict(set)
    for line in check(["arm-none-eabi-nm", "-A", "-u", *[f"{name}.o" for name in compiled]], cwd=folder).splitlines():
        file, name = re.match(r"(\w+)\.o:.* (\S+)$", line).groups()
        uses[file].add(name)
        # Data without a symbol gets its address as a name.
        if place := re.fullmatch(r"g_([0-9a-f]+)", name): symbols[name] = int(place[1], 16)
    made, needed = [], {"sink", "shared", "table", "handlers", "hook", "vlog"}
    for name in compiled:
        # The output can say itself that something is not known.
        if all(n in symbols or n.startswith(("unknown_", "__aeabi")) for n in uses[name]): made.append(name); needed |= uses[name]
        elif name in own: results[name] = "are incomplete"
    if len(results) == len(own): return results
    # Recompiled functions call each other.
    check(["arm-none-eabi-ld", "-r", "-o", "copies.o", *[f"{name}.o" for name in made]], cwd=folder)
    check(["arm-none-eabi-objcopy", *[f"--redefine-sym={name}=copy_{name}" for name in made], folder / "copies.o"])
    # The original, with room for its variables that start as zero.
    sections = check(["arm-none-eabi-objdump", "-h", f"{base}.elf"])
    start = int(re.search(r"^\s+\d+ \.text\s+\S+\s+(\S+)", sections, re.M)[1], 16)
    image = folder / "original.bin"
    check(["arm-none-eabi-objcopy", "-O", "binary", f"{base}.elf", image])
    content = image.read_bytes()
    image.write_bytes(content + bytes(max(symbols["_end"], symbols["__bss_end__"]) - start - len(content) + 64))
    check(["arm-none-eabi-objcopy", "-I", "binary", "-O", "elf32-littlearm", "-B", "arm", "--rename-section", ".data=.original", image, folder / "original.o"])
    # A value that the output calls unknown is not the one that the original has.
    lines = ["typedef int (*function)(int, int, int, int);"] + [f"int {n} = 0xeeee0000;" for n in needed if n.startswith("unknown_")]
    lines += [f"extern int copy_{n}(int, int, int, int);" for n in own if n in made]
    lines.append("const function originals[] = {" + ", ".join(f"(function){symbols[n]}" for n in own) + "};")
    lines.append("const function copies[] = {" + ", ".join(f"copy_{n}" if n in made else "0" for n in own) + "};")
    lines.append(f"const int many = {len(own)};")
    lines.append("const unsigned short gaps[] = {" + ", ".join(str(gaps) for _, _, _, gaps in corpus.tags) + "};")
    (folder / "tables.c").write_text("\n".join(lines) + "\n")
    (folder / "layout.ld").write_text(LAYOUT % start)
    known = [f"-Wl,--defsym={n}={symbols[n]}" for n in sorted(needed) if n in symbols]
    program = folder / "both.elf"
    check(RECOMPILE + ["-nostdlib", "-T", folder / "layout.ld", "-Wl,--no-warn-rwx-segments,--build-id=none", *known,
                       RUNNER, folder / "tables.c", folder / "copies.o", folder / "original.o", "-lgcc", "-o", program])
    return run_program(["qemu-arm", program.name], folder, own, results)


def run_program(command, folder, own, results):
    """Require a runs/result pair for every copy. Only what ends the program during a call can be resumed."""
    at = 0
    while len(results) < len(own):
        try:
            done = subprocess.run([*command, str(at)], capture_output=True, text=True, timeout=5, cwd=folder)
            if done.returncode > 0:
                raise RuntimeError(f"{folder}: {command[0]} exited {done.returncode}: {done.stderr.strip()[-900:]}")
            shown, end = done.stdout, "crash" if done.returncode else None
        except subprocess.TimeoutExpired as e:
            shown, end = (e.stdout or b"").decode(), "hang"
        lines = iter(shown.splitlines())
        for k in range(at, len(own)):
            name = own[k]
            if name in results: continue
            if next(lines, None) != f"{k} runs":
                raise RuntimeError(f"{folder}: expected {command[0]} to run {name}")
            row = next(lines, None)
            if row is None:
                # It can also end the program without a crash.
                results[name] = end or "left"
                at = k + 1
                break
            number, _, what = (row or "").partition(" ")
            if number != str(k) or what not in ("same", "calls", "arguments", "memory", "sink", "result"):
                raise RuntimeError(f"{folder}: invalid or missing result for {name}: {row!r}")
            results[name] = what
        else:
            if end or next(lines, None) is not None:
                raise RuntimeError(f"{folder}: unexpected {end or 'output'} after the last function")
    return results


def measure(tool, corpus, base, folder, execute):
    text = check([tool, "--no-cache", "fragments", f"{base}.elf", *corpus.names, *CALLEES], timeout=600)
    counts, cases = count_arguments(corpus, text)
    results = run(corpus, base, text, folder) if execute else {}
    return counts, cases, results


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("tool", nargs="+", type=pathlib.Path, help="one build of the decompiler, or an old and a new one")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=100, help="how many functions")
    parser.add_argument("--builds", nargs="+", help="such as 'gcc -Os'. The default is all")
    parser.add_argument("--cpus", nargs="+", default=CPUS, choices=CPUS + ["m4"])
    parser.add_argument("--callers", action="store_true", help="also functions that call them, which show how many parameters there are")
    parser.add_argument("--plain", action="store_true", help="no numbers of 64 bits, structures, helpers or tail calls, and just one variadic function")
    parser.add_argument("--no-run", action="store_true", help="only count")
    parser.add_argument("--strict", action="store_true", help="fail if any function of the last build is not the same")
    parser.add_argument("--verbose", action="store_true", help="list the calls and functions that are not right")
    parser.add_argument("-j", "--jobs", type=int, default=8)
    parser.add_argument("--keep", type=pathlib.Path, help="keep all files in this folder")
    args = parser.parse_args()
    if len(args.tool) > 2: parser.error("more than two builds")
    if args.count < 1: parser.error("--count must be positive")
    if args.strict and args.no_run: parser.error("--strict needs the functions to run")
    # Functions that crash are expected here.
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    corpus = Corpus(args.seed, args.count, args.plain, args.callers)
    chosen = [b.split() for b in args.builds or [f"{c} {level}" for c in COMPILERS for level in LEVELS]]
    with tempfile.TemporaryDirectory(prefix="thumb_calls.") as temporary, concurrent.futures.ThreadPoolExecutor(args.jobs) as pool:
        folder = args.keep or pathlib.Path(temporary)
        folder.mkdir(parents=True, exist_ok=True)
        bases = list(pool.map(lambda b: build(corpus, folder, *b), [(compiler, level, cpu) for compiler, level in chosen for cpu in args.cpus]))
        outcomes = []
        for n, tool in enumerate(args.tool):
            tool = tool.resolve()
            found = list(pool.map(lambda base: measure(tool, corpus, base, folder / f"{base.name}.{n}", not args.no_run), bases))
            outcome = {}
            for compiler in dict.fromkeys(c for c, _ in chosen):
                counts, ran = collections.Counter(), collections.Counter()
                for base, (c, cases, results) in zip(bases, found):
                    if not base.name.startswith(compiler): continue
                    counts += c
                    ran.update(results.values())
                    for name, what in results.items(): outcome[base.name, name] = what
                    if args.verbose:
                        for case in cases: print("  ", base.name, *case)
                        for name, what in sorted(results.items()):
                            if what != "same": print("  ", base.name, name, "differs:", what)
                line = f"{counts['calls']} calls: {counts['extra']} extra, {counts['missing']} missing, {counts['lost']} lost. {counts['functions']} functions: {counts['parameters']} parameters"
                if ran: line += f", {ran['same']} same" + "".join(f", {n} {what}" for what, n in ran.most_common() if what != "same")
                print(f"{tool.name} {compiler}: {line}")
            outcomes.append(outcome)
        if len(outcomes) == 2 and not args.no_run:
            old, new = outcomes
            worse = [key for key in old if old[key] == "same" and new[key] != "same"]
            better = [key for key in new if new[key] == "same" and old[key] != "same"]
            print(f"{len(better)} functions became right, {len(worse)} wrong" + "".join(f"\n   {base} {name}: {new[base, name]}" for base, name in worse))
            if worse: return 1
        if args.strict:
            wrong = {key: what for key, what in outcomes[-1].items() if what != "same"}
            for (base, name), what in sorted(wrong.items()): print(f"   {base} {name}: {what}")
            # Nothing at all would look just as good.
            return 1 if wrong or not outcomes[-1] else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
