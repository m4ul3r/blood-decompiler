#!/usr/bin/env python3
"""Counts the functions that come out clean. This is the measure for the loop that improves the decompiler.

    tools/climb.py TOOL [--base OLD] [--programs DIR]... [--tests] [--sources ROOT] [--graphs] [--metrics]

A program is a pair of files that we compiled ourselves: NAME without debug information, which the tool gets,
and NAME.dbg with DWARF, which says what is true. Without --programs, tests/fixtures/*.c are built that way with the
compilers that are there (gcc and clang for x86-64, aarch64-linux-gnu-gcc, each with -O0 and -O2), and
the readable round trip checks the very definitions from `fragments FILE` for the functions marked `//@`.
--tests adds them to --programs. Programs supplied by path are never executed.

A function is clean if its text in `fragments FILE`
  1. behaves like the original, where the round trip can call it (WRONG fails; a function that it cannot call
     has no say here),
  2. has as many parameters as the source, a result exactly if the source has one, and no type among them
     that check_types.py calls `wrong`. One that it calls `vague` passes,
  3. has no more `goto` than its source, with those of the functions that were inlined into it (--sources
     says where the files are if they have moved; a file that is not found counts as one without `goto`).
     With --graphs it has the graph of its source instead, by DecBench's parser and distance,
  4. admits nothing: no UNMODELLED, no `// Note:`, no undefined input (`unknown_`).
Functions with structures by value or variable arguments, and copies that the compiler made of a function with
other parameters, have no signature to compare with. They are counted apart.

The score is the number of clean functions. Below it are the functions that fail one axis only, by cause, the
largest group first with three examples: what to work on next. With --base the same is measured for an older
binary, and the exit status is 1 if a function is WRONG that was not, if a result that the source has is
dropped that was not, if a file fails or takes more than three times as long (and a second more), or if
fewer functions are clean. Losing comparisons, turning a match into a partial result, or reducing the number
of verified clean functions also fails. A function that is only no longer clean because it has a note now is no
loss. The rule of check_types.py is a gate as well: more numbers became pointers than the other way round.

For the built-in tests, --shard INDEX COUNT with --base and --json writes unscored measurements for
one zero-based slice. Use --merge-shards FILE... instead of TOOL to check the complete set together.

--metrics also prints lines `METRIC name=value`: clean, wrong, dropped_results, extra_results,
parameters_off (functions with another number of parameters), gotos, notes, unmodelled, undefined_inputs
(all four as the output has them), functions (those with a signature to compare), seconds (user time of the tool) and
wrong_types. verified_clean requires a successful comparison; static_clean has no behavioral verdict.
behavior_coverage is behavior_compared / behavior_eligible among functions with a signature. analysis_failures
counts failed or incomplete programs. With --base: new_wrong, new_partial, new_unchecked and lost_clean.
"""
import argparse
import collections
import concurrent.futures
import glob
import json
import os
import platform
import re
import resource
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

try:
    from elftools.elf.elffile import ELFFile
except ImportError:
    sys.exit("climb.py reads DWARF with pyelftools: `python3 -m pip install pyelftools`, or use a Python that has it")
# Reads types from debug information and compares them with those of the output.
import check_types
import roundtrip

AXES = ["shown", "behavior", "signature", "shape", "admitted"]
# For each machine: its name for roundtrip.py, the builds, and what has to be there apart from the compiler.
OWN = [("x86-64", ["gcc -O0", "gcc -O2", "clang -O0", "clang -O2"], []), ("arm64", ["gcc -O0", "gcc -O2"], ["qemu-aarch64"])]
CROSS = {"arm64": "aarch64-linux-gnu-"}
ORIGINS = ("DW_AT_abstract_origin", "DW_AT_specification")
# What check_types.py does not compare, in its words. The first two mean that a value does not go like a number.
BY_VALUE, LEFT_OUT = ("record", "other"), ("record", "array", "other")

# What roundtrip.py says about a WRONG function, and what is left of that without its numbers.
WRONG = [("crashed with \\w+", ""), ("did not finish", ""), ("does not compile", ""), ("bloodcomp failed", "the tool failed"), ("memory differs", "other memory"),
         ("decompiled gives", "another result"), ("", "differs")]

LITERAL = re.compile(r'"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\'|//[^\n]*|/\*.*?\*/', re.S)
GOTO = re.compile(r"\bgoto\b")
DEFINE = re.compile(r"^[ \t]*#[ \t]*define[ \t]+(\w+)((?:\\\n|[^\n])*)", re.M)
MARKER = re.compile(r"// Function: (\S+) @ 0x([0-9a-f]+)")
HEAD = re.compile(r"^(.*?[ *])(\w+)\((.*)\) \{$")
ATTRIBUTE = re.compile(r"__attribute__\(\((?:[^()]|\([^()]*\))*\)\)")


def code_of(text):
    """C with its comments and the content of its literals blanked, line for line."""
    return LITERAL.sub(lambda found: re.sub(r"[^\n]", " ", found[0]), text)


class Sources:
    """How many `goto`s the source of a function has, by file and line."""

    def __init__(self, roots):
        self.roots, self.files = roots, {}

    def locate(self, path):
        if os.path.isfile(path):
            return path
        parts = path.split("/")
        for root in self.roots:
            for first in range(1, len(parts)):
                found = os.path.join(root, *parts[first:])
                if os.path.isfile(found):
                    return found
        return None

    def read(self, path):
        """The code of a file, where each of its lines starts, and the `goto`s that each macro brings which the file
        or a header next to it defines. Nothing here knows which definition counts, so it is the one with the most."""
        if path not in self.files:
            found, self.files[path] = self.locate(path), None
            if found:
                text = Path(found).read_text(errors="replace")
                code = code_of(text)
                starts = [0, *(at.end() for at in re.finditer("\n", code))]
                bodies, macros = DEFINE.findall(code), {}
                for header in re.findall(r'^[ \t]*#[ \t]*include[ \t]+"([^"\n]+)"', text, re.M):
                    header = os.path.join(os.path.dirname(found), header)
                    if os.path.isfile(header):
                        bodies.extend(DEFINE.findall(code_of(Path(header).read_text(errors="replace"))))
                # Twice more for macros that use each other.
                for _ in range(3):
                    counts = [(name, len(GOTO.findall(body)) + sum(macros.get(word, 0) for word in re.findall(r"\w+", body))) for name, body in bodies]
                    macros = {name: max(count for other, count in counts if other == name) for name in {name for name, count in counts if count}}
                self.files[path] = code, starts, macros
        return self.files[path]

    def gotos(self, path, line):
        """None if the file is not there, or if no function starts in that line."""
        file = self.read(path) if path else None
        if not file or not 0 < line <= len(file[1]):
            return None
        code, starts, macros = file
        close = matching(code, code.find("(", starts[line - 1]), "(", ")")
        first, end = code.find("{", close), code.find(";", close)
        # An old definition has the types of its parameters between the two, a declaration at most an attribute.
        between = ATTRIBUTE.sub("", code[close + 1:end]).strip() if end >= 0 else "?"
        if close < 0 or first < 0 or (end < first and not between):
            return None
        body = code[first:matching(code, first, "{", "}") + 1]
        return len(GOTO.findall(body)) + (sum(macros.get(word, 0) for word in re.findall(r"\w+", body)) if macros else 0)


def matching(code, start, opening, closing):
    """Where the bracket at `start` closes, or -1."""
    depth = 0
    for at in re.finditer(f"[{re.escape(opening + closing)}]", code[start:] if start >= 0 else ""):
        depth += 1 if at[0] == opening else -1
        if depth == 0:
            return start + at.start()
    return -1


class Truth:
    """What the debug information of a program says about each of its functions, by address."""

    def __init__(self, path, sources):
        self.sources, self.tables, self.functions = sources, {}, {}
        with open(path, "rb") as file:
            elf = ELFFile(file)
            # The lowest bit of a Thumb function's address is not part of it.
            self.mask, self.word = ~1 if elf["e_machine"] == "EM_ARM" else ~0, elf.elfclass
            names, places = collections.defaultdict(set), collections.defaultdict(set)
            table = elf.get_section_by_name(".symtab")
            for symbol in table.iter_symbols() if table else ():
                if symbol["st_info"]["type"] == "STT_FUNC" and symbol["st_shndx"] != "SHN_UNDEF":
                    names[symbol["st_value"] & self.mask].add(symbol.name)
                    places[symbol.name].add(symbol["st_value"] & self.mask)
            self.dwarf = elf.get_dwarf_info()
            for unit in self.dwarf.iter_CUs():
                self.walk(unit.get_top_DIE(), names, places)
        del self.dwarf, self.tables

    def walk(self, parent, names, places):
        for die in parent.iter_children():
            if die.tag == "DW_TAG_namespace":
                self.walk(die, names, places)
            if die.tag != "DW_TAG_subprogram" or "DW_AT_declaration" in die.attributes:
                continue
            name = self.attribute(die, "DW_AT_name")
            if name is None or not ("DW_AT_low_pc" in die.attributes or "DW_AT_ranges" in die.attributes):
                continue
            name = name.value.decode(errors="replace")
            if "DW_AT_low_pc" in die.attributes:
                address = die.attributes["DW_AT_low_pc"].value & self.mask
            elif len(places[name]) == 1:
                # In two parts, which the compiler does to code that rarely runs. The symbol says where it starts.
                address = next(iter(places[name]))
            else:
                continue
            if address == 0:
                continue
            source = die
            while any(origin in source.attributes for origin in ORIGINS):
                source = source.get_DIE_from_attribute(next(origin for origin in ORIGINS if origin in source.attributes))
            parameters = [check_types.typed(child) for child in source.iter_children() if child.tag == "DW_TAG_formal_parameter"]
            result = check_types.typed(source)
            apart = None
            if names[address] and name not in names[address]:
                apart = "a copy that the compiler made"
            elif any(child.tag == "DW_TAG_unspecified_parameters" for child in source.iter_children()):
                apart = "variable arguments"
            elif any(kind[0] in BY_VALUE for kind in (result, *parameters)):
                apart = "a structure by value"
            file, line = self.declared(source)
            gotos = self.sources.gotos(file, line)
            inlined = sum(self.sources.gotos(*self.declared(origin)) or 0 for origin in self.inlined(die)) if gotos is not None else 0
            self.functions[address] = dict(name=name, result=result, parameters=parameters, apart=apart, file=file, line=line,
                                           gotos=None if gotos is None else gotos + inlined)

    def attribute(self, die, name):
        """An attribute of a function, which a copy of an inlined one leaves to the one that it came from."""
        for _ in range(8):
            if name in die.attributes:
                return die.attributes[name]
            origin = next((origin for origin in ORIGINS if origin in die.attributes), None)
            if origin is None:
                return None
            die = die.get_DIE_from_attribute(origin)

    def declared(self, die):
        """The file and line of a function's definition."""
        file, line = self.attribute(die, "DW_AT_decl_file"), self.attribute(die, "DW_AT_decl_line")
        if file is None or line is None:
            return None, 0
        unit = die.cu
        if unit.cu_offset not in self.tables:
            program = self.dwarf.line_program_for_CU(unit)
            top = unit.get_top_DIE().attributes
            base = top["DW_AT_comp_dir"].value.decode(errors="replace") if "DW_AT_comp_dir" in top else ""
            names = []
            if program:
                header = program.header
                # Since DWARF 5 both lists start with the unit's own entry. Before that, 0 stood for it.
                folders = [d.decode(errors="replace") for d in header.include_directory]
                folders = folders if header.version >= 5 else [base, *folders]
                names = [os.path.join(base, folders[entry.dir_index] if entry.dir_index < len(folders) else "", entry.name.decode(errors="replace"))
                         for entry in header.file_entry]
                names = names if header.version >= 5 else [None, *names]
            self.tables[unit.cu_offset] = names
        names = self.tables[unit.cu_offset]
        return (os.path.normpath(names[file.value]) if file.value < len(names) and names[file.value] else None), line.value

    def inlined(self, die):
        """The functions that were inlined into this one, once for each time."""
        for child in die.iter_children():
            if child.tag in ("DW_TAG_lexical_block", "DW_TAG_inlined_subroutine"):
                if child.tag == "DW_TAG_inlined_subroutine" and "DW_AT_abstract_origin" in child.attributes:
                    yield child.get_DIE_from_attribute("DW_AT_abstract_origin")
                yield from self.inlined(child)


def read_output(text, mask):
    """What `fragments` shows for each function, by address. A result and the parameters are the text of their types,
    as check_types.py wants them. A parameter is None if its text does not end with its name."""
    preamble, *parts = re.split(r"^(?=// Function: )", text, flags=re.M)
    known = {MARKER.match(part)[1] for part in parts if MARKER.match(part)}
    # A note can name a function. Words of the notes themselves stay, even if a function has that name.
    known = re.compile(r"\b(?:" + "|".join(sorted(map(re.escape, (name for name in known if not re.fullmatch("[a-z]+", name))), key=len, reverse=True)) + r")\b") if known else None
    shown, seen = {}, set()
    for part in parts:
        marker = MARKER.match(part)
        if not marker:
            continue
        address = int(marker[2], 16) & mask
        if address in seen:
            # Neither of two definitions at one address can stand as evidence for the other.
            shown.pop(address, None)
            continue
        seen.add(address)
        lines = part.split("\n")
        head = next((HEAD.match(ATTRIBUTE.sub("", line).strip()) for line in lines[1:] if not line.startswith("//")), None)
        body = code_of("\n".join(line for line in lines if not line.startswith("    extern ")))
        notes = [re.sub(r"0x[0-9a-f]+|\b\d+\b", "#", known.sub("NAME", note) if known else note) for note in re.findall(r"^// Note: (.*)", part, re.M)]
        one = dict(name=marker[1], text=part, gotos=len(GOTO.findall(body)), notes=notes, unmodelled=[u.split()[0] if u.split() else "?" for u in re.findall(r'UNMODELLED\("([^"]*)"', part)],
                   undefined=len(set(re.findall(r"\bunknown_\w+", part))), result=None, parameters=[], variadic=False)
        if head and head[2] == marker[1]:
            given = [] if head[3].strip() in ("void", "") else [p.strip() for p in re.split(r",(?![^()]*\))", head[3])]
            names = [re.fullmatch(r"(.*?)\b\w+", p) for p in given if p != "..."]
            one.update(result=head[1].strip(), parameters=[name and name[1].strip() for name in names], variadic="..." in given)
        shown[address] = one
    return preamble, shown


def judge(want, got, behavior, distance, word):
    """What is wrong with a function: for each axis that it fails the causes, and the numbers for the totals."""
    fails = collections.defaultdict(list)
    one = dict(name=want["name"], apart=want["apart"], fails=fails, result=None, parameters=None, types={}, gotos=0, allowed=want["gotos"], notes=0, unmodelled=0,
               undefined=0, behavior=behavior["outcome"] if behavior else "unchecked", compared=bool(behavior and behavior["compared"]))
    if one["behavior"] == "WRONG":
        fails["behavior"].append(next(cause or found[0] for found, cause in ((re.search(mark, behavior["message"]), cause) for mark, cause in WRONG) if found))
    if got is None:
        fails["shown"].append("no text")
        return one
    one.update(gotos=got["gotos"], notes=len(got["notes"]), unmodelled=len(got["unmodelled"]), undefined=got["undefined"])
    copy = want["apart"] == "a copy that the compiler made"
    if got["result"] is None:
        fails["signature"].append("the first line was not understood")
    elif not copy:
        wanted, given = want["result"] != ("void",), got["result"] != "void"
        one["result"] = "extra" if given and not wanted else "dropped" if wanted and not given else "same"
        if one["result"] != "same":
            fails["signature"].append("void shown as a value" if given else "result dropped")
        more = len(got["parameters"]) - len(want["parameters"])
        if not want["apart"]:
            one["parameters"] = more
            if more or got["variadic"]:
                count = "variable arguments" if not more else f"{'3 or more' if abs(more) >= 3 else abs(more)} parameter{'s' if abs(more) > 1 else ''} too {'many' if more > 0 else 'few'}"
                fails["signature"].append(count)
        rows = [("result", want["result"], got["result"])] if one["result"] == "same" else []
        # As check_types.py chooses them: numbers in registers of their own change the order.
        if not more and not any(kind[0] in ("float", *BY_VALUE) for kind in want["parameters"]):
            rows += [(f"parameter {n + 1}", kind, text) for n, (kind, text) in enumerate(zip(want["parameters"], got["parameters"])) if text]
        one["types"] = {place: (kind[0], text, check_types.judge(kind, text, word)) for place, kind, text in rows if kind[0] not in LEFT_OUT}
        if not want["apart"]:
            fails["signature"] += sorted({f"{place.split()[0]}: {kind} shown as {check_types.shown(text)[0]}".replace(f"{kind} shown as {kind}", f"another {kind}")
                                          for place, (kind, text, verdict) in one["types"].items() if verdict == "wrong"})
    if distance is not None:
        one["distance"] = distance
        if distance != 0:
            fails["shape"].append("another graph than the source" if distance > 0 else "the parser does not read the text")
    elif got["gotos"] > (want["gotos"] or 0):
        fails["shape"].append("gotos beyond the source")
    admitted = sorted({f"note: {note}" for note in got["notes"]} | {f"no model for {u}" for u in got["unmodelled"]})
    fails["admitted"] += admitted or (["undefined input"] if got["undefined"] else [])
    return one


def graphs_of(job, truth, shown, sources):
    """With --graphs: how far the graph of each function is from the one of its source, by address. A function is
    left out if its source does not go through the preprocessor, or if another one has its name. `sources` keeps
    the graphs of each source file for the next tool."""
    from decbench.metrics.ged import GEDMetric
    from decbench.models.decompilation import DecompilationResult, DecompilerMetadata, FunctionDecompilation
    from decbench.utils.cfg import extract_cfgs_from_decompilation, extract_cfgs_from_source

    def parse(texts):
        functions = {name: FunctionDecompilation(name=name, address=k, decompiled_code=text) for k, (name, text) in enumerate(texts.items())}
        return extract_cfgs_from_decompilation(DecompilationResult(binary_path=Path("x"), binary_name="x", functions=functions, decompiler=DecompilerMetadata(decompiler_name="x")))

    names = collections.Counter(one["name"] for one in shown.values())
    wanted = {address: want for address, want in truth.items() if address in shown and want["file"] and names[shown[address]["name"]] == 1}
    for file in sorted({want["file"] for want in wanted.values()} - sources.keys()):
        found = job["sources"].locate(file)
        made = subprocess.run([*job["preprocess"], "-E", "-w", found], capture_output=True, text=True, errors="replace") if found else None
        sources[file] = {}
        if made and made.returncode == 0:
            with tempfile.NamedTemporaryFile("w", suffix=".i") as out:
                out.write(made.stdout)
                out.flush()
                sources[file] = extract_cfgs_from_source(Path(out.name))
    wanted = {address: want for address, want in wanted.items() if want["name"] in sources.get(want["file"], {})}
    ours = parse({shown[address]["name"]: shown[address]["text"] for address in wanted})
    out = {}
    for address, want in wanted.items():
        # The output has another name for a function if it needs that one for itself.
        name = shown[address]["name"]
        if name not in ours:
            ours.update(parse({name: shown[address]["text"]}))
        out[address] = GEDMetric()._compute_uncached(sources[want["file"]][want["name"]], ours[name]).value if name in ours else -1
    return out


def run_tool(tool, path):
    """The text of `fragments` for a whole file, how it ended, and the seconds that it kept a processor busy. Those hardly
    depend on what else runs. The new tool goes first, while all the workers have something to do, so by the clock it
    looked slower than the old one even if both were the same."""
    before = resource.getrusage(resource.RUSAGE_CHILDREN).ru_utime
    try:
        made = subprocess.run([tool, "--no-cache", "fragments", path], capture_output=True, timeout=900)
        status, error, text = made.returncode, made.stderr.decode(errors="replace").strip()[-300:], made.stdout.decode(errors="replace")
    except subprocess.TimeoutExpired:
        status, error, text = "did not finish", "", ""
    except OSError as problem:
        status, error, text = "did not start", str(problem), ""
    # Nothing else that this process has started ends meanwhile.
    return text, status, error, round(resource.getrusage(resource.RUSAGE_CHILDREN).ru_utime - before, 2)


def prepare_test(job):
    """Both tools see the same original library. Only the static axes require a matching debug build."""
    path, debug = job["path"], job["debug"]
    command = roundtrip.build_readable(job["target"], job["source"], job["build"], path)
    # Bind the calls to exported entries, never to source names (which may also occur at other addresses).
    with open(path, "rb") as file:
        exports = ELFFile(file).get_section_by_name(".dynsym")
        places, used = {}, set()
        for name, _, _ in job["specs"]:
            addresses = {s["st_value"] for s in exports.get_symbol_by_name(name) or () if s["st_shndx"] != "SHN_UNDEF"}
            if len(addresses) != 1 or name in places or not addresses.isdisjoint(used):
                raise ValueError(f"{job['label']}: expected one unique exported entry for {name}")
            used.update(addresses)
            places[name] = addresses.pop()
    command[command.index("-o") + 1] = debug
    build = subprocess.run([*command, "-g"], capture_output=True)
    problem = "does not compile" if build.returncode else "has other code" if not same_code(path, debug) else ""
    return places, problem


def check_behavior(job, tool, prefix, places, preamble, shown):
    """Record even the functions with no debug information and the comparisons we could not make."""
    specs = [s for s in job["specs"] if places[s[0]] in shown and shown[places[s[0]]]["result"] is not None]
    outcomes, compared = {}, set()
    if specs:
        _, _, outcomes, compared = roundtrip.compare_readable(
            job["target"], tool, job["path"], specs, job["trials"], prefix, job["label"], False,
            lambda name: preamble + shown[places[name]]["text"])
    behavior = {}
    for name, address in places.items():
        if name in outcomes:
            outcome, message = outcomes[name]
        else:
            outcome, message = "unchecked", "missing or ambiguous fragment" if address not in shown else "missing outcome or invalid header"
        behavior[address] = dict(name=name, outcome=outcome, message=message, compared=name in compared)
    return behavior


def measure(job):
    """Everything about one program, for each of the tools."""
    places, problem = prepare_test(job) if "specs" in job else ({}, "")
    truth = Truth(job["debug"], job["sources"]) if not problem else None
    wanted = truth.functions if truth else {}
    runs, graphs = [], {}
    for index, tool in enumerate(job["tools"]):
        text, status, error, seconds = run_tool(tool, job["path"])
        preamble, shown = read_output(text if status == 0 else "", truth.mask if truth else ~0)
        distances = graphs_of(job, wanted, shown, graphs) if job["graphs"] and wanted else {}
        behavior = check_behavior(job, tool, f"{job['path']}-{index}", places, preamble, shown) if places else {}
        functions = {f"{address:x}": judge(want, shown.get(address), behavior.get(address), distances.get(address), truth.word) for address, want in wanted.items()}
        wrong = sorted(item["name"] for item in behavior.values() if item["outcome"] == "WRONG")
        incomplete = any(address not in shown or shown[address]["result"] is None for address in wanted)
        incomplete |= any(item["outcome"] == "unchecked" for item in behavior.values())
        runs.append(dict(status=status, error=error, seconds=seconds, functions=functions, wrong=wrong, shown=len(shown),
                         incomplete=incomplete, debug_error=problem, behavior={f"{address:x}": item for address, item in behavior.items()},
                         unknown=sum(want["gotos"] is None for want in wanted.values())))
    return job["label"], runs


def pairs(folder):
    """The programs of a directory, or the one that a path names."""
    paths = [folder] if os.path.isfile(folder) else sorted(glob.glob(os.path.join(folder, "*")))
    return [dict(label=os.path.basename(path), path=os.path.abspath(path), debug=path + ".dbg", preprocess=["cc"]) for path in paths if os.path.isfile(path + ".dbg")]


def same_code(path, other):
    """Debug information must not change the code, since the tool gets the file without it."""
    texts = []
    for name in (path, other):
        with open(name, "rb") as file:
            section = ELFFile(file).get_section_by_name(".text")
            texts.append(section and (section["sh_addr"], section.data()))
    return texts[0] == texts[1]


def own_programs(work, pool):
    """Schedule trusted sources only. The worker builds each original once, then checks both tools in place."""
    here = os.path.dirname(os.path.abspath(__file__))
    sources = sorted(glob.glob(os.path.join(here, "..", "tests", "fixtures", "*.c")))
    programs, missing = [], []
    for machine, builds, needed in OWN:
        there = [b for b in builds if shutil.which(CROSS.get(machine, "") + b.split()[0])] if machine != "x86-64" or platform.machine() in ("x86_64", "AMD64") else []
        there = there if all(shutil.which(n) for n in needed) else []
        missing += [f"{machine} {b}" for b in builds if b not in there]
        if not there:
            continue
        folder = os.path.join(work, machine)
        os.makedirs(folder, exist_ok=True)
        target = roundtrip.TARGETS[machine]()
        trials = roundtrip.Trials(roundtrip.DEFAULT_TRIALS, 1, target.nan)
        # Readable comparisons generate calls one function at a time. Only the runner is shared.
        target.prepare(pool, folder, {}, trials)
        for source in sources:
            specs, outside, elsewhere, _ = roundtrip.read_specs(source, machine)
            if elsewhere and not (specs or outside):
                continue
            for build in there:
                tag = os.path.basename(source)[:-2] + "-" + build.replace(" ", "")
                path = os.path.join(folder, tag + ".so")
                programs.append(dict(label=f"{machine}/{tag}", path=path, debug=path + ".dbg", build=build,
                                     source=source, specs=specs, trials=trials, target=target, preprocess=target.compiler(build.split()[0])))
    return programs, missing


def totals(runs):
    """The numbers of one tool over all programs."""
    total = collections.Counter(clean=0, functions=0, verified_clean=0, static_clean=0, behavior_compared=0)
    for run in runs.values():
        total["seconds"] += run["seconds"]
        total["failed"] += run["status"] != 0
        total["wrong"] += len(run["wrong"])
        total["unknown"] += run["unknown"]
        total["unchecked_tests"] += sum(not item["compared"] for item in run["behavior"].values())
        total["analysis_failures"] += bool(run["status"] or run["debug_error"] or run["incomplete"])
        for one in run["functions"].values():
            fails = [axis for axis in AXES if one["fails"].get(axis)]
            total["dropped_results"] += one["result"] == "dropped"
            total["extra_results"] += one["result"] == "extra"
            for name in ("gotos", "notes", "unmodelled"):
                total[name] += one[name]
            total["undefined_inputs"] += one["undefined"]
            total.update("types " + verdict for _, _, verdict in one["types"].values())
            if one["apart"]:
                total["apart"] += 1
                total["apart clean"] += not fails
                total["apart: " + one["apart"]] += 1
                continue
            total["functions"] += 1
            total["clean"] += not fails
            total["verified_clean"] += not fails and one["compared"] and one["behavior"] == "same"
            total["static_clean"] += not fails and not one["compared"]
            total["behavior_compared"] += one["compared"]
            total["parameters_off"] += bool(one["parameters"])
            total["one step"] += len(fails) == 1
            for axis in fails:
                total["fails " + axis] += 1
    total["behavior_eligible"] = total["functions"]
    total["behavior_coverage"] = total["behavior_compared"] / total["functions"] if total["functions"] else 0
    total["seconds"] = round(total["seconds"], 1)
    return total


def is_clean(one):
    return not one["apart"] and not any(one["fails"].values())


def groups(runs):
    """The functions that fail one axis only, by axis and causes, the largest group first."""
    found = collections.defaultdict(list)
    for label, run in sorted(runs.items()):
        for address, one in run["functions"].items():
            fails = [axis for axis in AXES if one["fails"].get(axis)]
            if len(fails) == 1 and not one["apart"]:
                found[fails[0], "; ".join(one["fails"][fails[0]])].append(f"{label}:{one['name']}@0x{address}")
    return sorted(found.items(), key=lambda group: (-len(group[1]), group[0]))


def changes(new, base):
    """Compare entries, not spellings. Behavioral evidence need not have a DWARF counterpart."""
    changed = {name: [] for name in ("new_wrong", "new_partial", "new_unchecked", "lost_clean", "gained_clean")}
    for label, run in new.items():
        old = base[label]
        for address, before in old["behavior"].items():
            after = run["behavior"].get(address)
            name = f"{label}:{before['name']}@0x{address}"
            if before["compared"] and not (after and after["compared"]):
                changed["new_unchecked"].append(name)
            if after and after["outcome"] == "WRONG" and before["outcome"] != "WRONG":
                changed["new_wrong"].append(name)
            if after and after["outcome"] == "partial" and before["outcome"] == "same":
                changed["new_partial"].append(name)
        for address, one in run["functions"].items():
            was = is_clean(old["functions"][address])
            if was != is_clean(one):
                changed["lost_clean" if was else "gained_clean"].append(f"{label}:{one['name']}@0x{address}")
    return {key: sorted(names) for key, names in changed.items()}


def timing_candidates(new, base):
    return [label for label, run in new.items() if run["status"] == 0 == base[label]["status"]
            and run["seconds"] > max(3 * base[label]["seconds"], base[label]["seconds"] + 1)]


def gates(new, base, changed, retime):
    """Why the new tool may not replace the base, if it may not."""
    said = []
    for key, reason in (("new_wrong", "more WRONG"), ("new_partial", "matches became partial"), ("new_unchecked", "comparisons lost")):
        names = changed[key]
        if names:
            said.append(f"{len(names)} {reason} ({', '.join(names[:6])})")
    dropped = sorted(f"{label}:{one['name']}@0x{address}" for label, run in new.items() for address, one in run["functions"].items()
                     if one["result"] == "dropped" and base[label]["functions"][address]["result"] != "dropped")
    if dropped:
        said.append(f"{len(dropped)} more results dropped ({', '.join(dropped[:6])})")
    failed = sorted(label for label, run in new.items() if run["status"] != 0 and base[label]["status"] == 0)
    if failed:
        said.append(f"{len(failed)} more files fail ({', '.join(failed[:6])})")
    # Once more, one after the other, before anything is blamed on the tool.
    slow = sorted(label for label in timing_candidates(new, base) if (lambda old, now: now > max(3 * old, old + 1))(*retime(label)))
    if slow:
        said.append(f"{len(slow)} files take more than three times as long ({', '.join(slow[:6])})")
    before, after = totals(base), totals(new)
    # A note where there was none says what the output cannot know. That is no loss, although the function is not clean with it.
    noted = [one for label, run in new.items() for address, one in run["functions"].items() if is_clean(base[label]["functions"][address])
             and not one["apart"] and [axis for axis in AXES if one["fails"].get(axis)] == ["admitted"] and all(cause.startswith("note: ") for cause in one["fails"]["admitted"])]
    for key, excused in (("clean", len(noted)), ("verified_clean", sum(one["compared"] and one["behavior"] == "same" for one in noted))):
        if after[key] + excused < before[key]:
            said.append(f"fewer {key} functions ({before[key]} -> {after[key]})")
    # The rule of check_types.py. Its other one, about results that got lost, is the second gate above for each function.
    turned = collections.Counter()
    for label, run in new.items():
        for address, one in run["functions"].items():
            for place, (kind, text, _) in one["types"].items():
                old = base[label]["functions"][address]["types"].get(place)
                if old and kind in ("int", "bool") and old[1].endswith("*") != text.endswith("*"):
                    turned[text.endswith("*")] += 1
    if turned[True] > turned[False]:
        said.append(f"{turned[True]} numbers became pointers, and only {turned[False]} the other way round")
    return said


def merge_shards(files):
    """Every worker must have scheduled the same corpus and measured its entire slice exactly once."""
    plan, seen, measured, timings = None, set(), {}, {}
    for path in files:
        with open(path) as source:
            part = json.load(source)
        index, count = part["shard"]
        if count != len(files) or not 0 <= index < count or index in seen:
            sys.exit(f"{path}: missing or duplicate metrics shard")
        seen.add(index)
        if plan is None:
            plan = part["plan"]
            if len(plan) < count or len(set(plan)) != len(plan):
                sys.exit(f"{path}: empty shard or duplicate program in metrics plan")
        if part["plan"] != plan or part["measured"].keys() != set(plan[index::count]):
            sys.exit(f"{path}: metrics programs do not match the shard plan")
        measured.update(part["measured"])
        timings.update(part["timings"])
    new, base = ({label: measured[label][side] for label in plan} for side in (0, 1))
    if timings.keys() != set(timing_candidates(new, base)):
        sys.exit("incomplete timing rechecks")
    return new, base, timings


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("tool", nargs="?")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--shard", nargs=2, type=int, metavar=("INDEX", "COUNT"), help="write one slice of paired measurements to --json")
    mode.add_argument("--merge-shards", nargs="+", metavar="FILE", help="score all slices of a comparison together")
    parser.add_argument("--base", metavar="OLD", help="an older binary to compare with; decides the exit status")
    parser.add_argument("--programs", action="append", default=[], metavar="DIR", help="a directory with pairs NAME and NAME.dbg, or one NAME")
    parser.add_argument("--tests", action="store_true", help="also tests/fixtures/*.c, when there are --programs")
    parser.add_argument("--sources", action="append", default=[], metavar="ROOT", help="where the sources of the programs are now")
    parser.add_argument("--graphs", action="store_true", help="for the shape, compare graphs with DecBench's parser instead of counting gotos")
    parser.add_argument("--metrics", action="store_true", help="print METRIC lines at the end")
    parser.add_argument("--json", metavar="FILE", help="write everything about each function there")
    parser.add_argument("--top", type=int, default=12, metavar="N", help="show the N largest groups (default 12)")
    parser.add_argument("--jobs", type=int, default=len(os.sched_getaffinity(0)), metavar="N")
    parser.add_argument("--keep", metavar="DIR", help="a directory for what is built from tests/fixtures/*.c")
    options = parser.parse_args()
    if options.merge_shards:
        if options.tool or options.base or options.programs or options.tests or options.graphs or options.sources or options.keep:
            parser.error("--merge-shards takes reports instead of tools and inputs")
        new, base, timings = merge_shards(options.merge_shards)
        return report(options, new, base, [], timings.__getitem__)
    if not options.tool:
        parser.error("expected TOOL or --merge-shards")
    if options.shard:
        index, count = options.shard
        if not 0 <= index < count or not options.base or not options.json or options.programs or options.metrics:
            parser.error("--shard requires 0 <= INDEX < COUNT, --base and --json; use --metrics when merging")
    if options.graphs:
        try:
            import decbench.metrics.ged, decbench.utils.cfg  # noqa: F401
        except ImportError as problem:
            sys.exit(f"--graphs needs DecBench and its parser (https://github.com/Noelo-Lab/decbench): {problem}")
    tools = [os.path.abspath(tool) for tool in (options.tool, options.base) if tool]
    for tool in tools:
        if not os.access(tool, os.X_OK):
            sys.exit(f"{tool} is not a program")
    with tempfile.TemporaryDirectory() as temporary:
        work = os.path.abspath(options.keep or temporary)
        # An overlapping pair of --programs directories must not count one file twice. Use full paths
        # for collisions even when the basenames of their parent directories are also identical.
        programs = list({p["path"]: p for folder in options.programs for p in pairs(folder)}.values())
        labels = collections.Counter(p["label"] for p in programs)
        for p in programs:
            if labels[p["label"]] > 1:
                p["label"] = p["path"]
        programs.sort(key=lambda p: -os.path.getsize(p["path"]))
        paths = {p["label"]: p["path"] for p in programs}
        sources, missing = Sources(options.sources), []
        with concurrent.futures.ProcessPoolExecutor(max(1, options.jobs)) as pool:
            if options.tests or not options.programs:
                own, missing = own_programs(work, pool)
                # Keep report order, but start the longest builds first: every spec compiles a separate fragment.
                paths.update((p["label"], p["path"]) for p in own)
                own.sort(key=lambda p: len(p["specs"]), reverse=True)
                programs += own
            if not programs:
                sys.exit("no programs: a directory for --programs has pairs NAME and NAME.dbg, and tests/fixtures/*.c need gcc or clang")
            if options.shard:
                if missing:
                    sys.exit("missing builds for metrics: " + ", ".join(missing))
                if count > len(programs):
                    sys.exit("more shards than programs")
                # Deal out the longest builds first, keeping both measurements on one machine.
                plan = [p["label"] for p in programs]
                programs = programs[index::count]
            for p in programs:
                p.update(tools=tools, sources=sources, graphs=options.graphs)
            measured = dict(pool.map(measure, programs))

        def retime(label):
            return [min(run_tool(tool, paths[label])[3] for _ in range(2)) for tool in reversed(tools)]

        order = measured if options.shard else paths
        new = {label: measured[label][0] for label in order}
        base = {label: measured[label][1] for label in order} if options.base else None
        if options.shard:
            # Retime with the original library still on disk, after the worker pool stops.
            timings = {label: retime(label) for label in timing_candidates(new, base)}
            with open(options.json, "w") as out:
                json.dump(dict(shard=options.shard, plan=plan, measured=measured, timings=timings), out)
            print(f"Measured {len(measured)} of {len(plan)} programs; gates run on the combined measurements")
            return
        report(options, new, base, missing, retime)


def report(options, new, base, missing, retime):
    changed = changes(new, base) if base else {}
    failures = [f"{label} fails: {run['status']} {run['error']}" for label, run in sorted(new.items()) if run["status"] != 0] if not base else gates(
        new, base, changed, retime)
    total, before = totals(new), totals(base) if base else None
    total.update({key: len(names) for key, names in changed.items()})

    def both(name):
        return f"{before[name]} -> {total[name]}" if before and before[name] != total[name] else f"{total[name]}"

    print(f"{len(new)} programs, {both('functions')} functions with a signature to compare, {both('seconds')} s of user time")
    for build in missing:
        print(f"left out: {build}")
    for label, run in new.items():
        if run["debug_error"]:
            print(f"behavior only: {label} {run['debug_error']} with -g")
    print(f"clean: {both('clean')}" + (f" ({100 * total['clean'] / total['functions']:.1f} %)" if total["functions"] else ""))
    print(f"verified clean {both('verified_clean')}, static clean {both('static_clean')}, "
          f"behavior compared {both('behavior_compared')} of {both('behavior_eligible')}, "
          f"tests without comparison {both('unchecked_tests')}, analysis failures {both('analysis_failures')}")
    print("fail: " + ", ".join(f"{axis} {both('fails ' + axis)}" for axis in AXES[1:]) + f", no text {both('fails shown')}")
    print(f"apart: {both('apart')} ({', '.join(f'{name[7:]} {both(name)}' for name in sorted(total) if name.startswith('apart: '))}), "
          f"clean on the other axes {both('apart clean')}")
    print(f"WRONG {both('wrong')}, results dropped {both('dropped_results')}, void shown as a value {both('extra_results')}, "
          f"another number of parameters {both('parameters_off')}")
    print(f"gotos {both('gotos')}, notes {both('notes')}, UNMODELLED {both('unmodelled')}, undefined inputs {both('undefined_inputs')}")
    print("types: " + ", ".join(f"{verdict} {both('types ' + verdict)}" for verdict in ("right", "vague", "wrong")))
    if total["unknown"] and not options.graphs:
        print(f"{total['unknown']} functions without their source: every goto of theirs counts (--sources ROOT)")
    if options.graphs:
        judged = sum("distance" in one for run in new.values() for one in run["functions"].values())
        print(f"graphs compared for {judged} functions; gotos counted for the others")
    listed = groups(new)
    print(f"\none step from clean: {both('one step')} functions in {len(listed)} groups")
    for (axis, cause), names in listed[:options.top]:
        print(f"{len(names):6}  {axis}: {cause[:150]}\n            {', '.join(names[::max(1, len(names) // 3)][:3])}")
    if base:
        lost, gained = changed["lost_clean"], changed["gained_clean"]
        print(f"\nagainst the base: {len(gained)} functions became clean, {len(lost)} are no longer")
        for word, names in (("became clean", gained), ("no longer clean", lost)):
            if names:
                print(f"  {word}: {', '.join(names[:options.top])}{' ...' if len(names) > options.top else ''}")
    if options.json:
        with open(options.json, "w") as out:
            json.dump(dict(totals=total, groups=[dict(axis=axis, cause=cause, functions=names) for (axis, cause), names in listed], programs=new,
                           base=base and dict(totals=before, programs=base), changes=changed, failures=failures), out)
    print("\nGATE: " + ("FAIL: " + "; ".join(failures) if failures else "pass"))
    if options.metrics:
        for name in ("clean", "verified_clean", "static_clean", "behavior_coverage", "behavior_compared", "behavior_eligible", "analysis_failures",
                     "unchecked_tests", *changed, "wrong", "dropped_results", "extra_results", "parameters_off", "gotos", "notes", "unmodelled", "undefined_inputs", "functions", "seconds"):
            print(f"METRIC {name}={total[name]}")
        print(f"METRIC wrong_types={total['types wrong']}")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
