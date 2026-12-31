#!/usr/bin/env python3
"""Compares the types that two builds of bloodcomp show with those of the source.

    check_types.py OLD NEW [PROGRAM...]

Takes programs with debug information (`-g`), removes that from copies, and looks at each parameter, result and stack
variable in the output of `fragments`. Without a PROGRAM, it builds the C files in tests/fixtures/. Large programs show more:
those that keep numbers and pointers in the same field, such as Lua and SQLite, found errors that no test had.

  right   the type of the source. A number has to have its width, but not its sign.
  vague   says less: a number as wide as an address or `void *` for a pointer, a number for a `bool`
  wrong   says something else. A pointer to a number of the right place in a structure counts here, too.
  lost    `void` for a function that returns something
  extra   a result of a function that has none

It fails if more numbers become pointers, or more results get lost, than the other way round. Both are easy to
overlook, because the code still does the same. Needs pyelftools.
"""
import argparse
import collections
import concurrent.futures
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

from elftools.elf.elffile import ELFFile

BUILDS = [("gcc", "-O0"), ("gcc", "-O2"), ("clang", "-O2"), ("aarch64-linux-gnu-gcc", "-O0"), ("aarch64-linux-gnu-gcc", "-O2")]
STRIP = {"EM_X86_64": "objcopy", "EM_386": "objcopy", "EM_AARCH64": "aarch64-linux-gnu-objcopy", "EM_ARM": "arm-none-eabi-objcopy"}
# `local_18` is so many bytes below the stack pointer at the start, and debug information counts from before the call.
PUSHED = {"EM_X86_64": 8, "EM_386": 4}
# Types of the C library that the output has by name.
NAMED = {b"FILE", b"DIR"}
TRANSPARENT = {"DW_TAG_typedef", "DW_TAG_const_type", "DW_TAG_volatile_type", "DW_TAG_restrict_type", "DW_TAG_atomic_type"}


def described(die):
    """A type in debug information: ("int", bits), ("float", bits), ("bool",), ("pointer", to), ("record", name), ..."""
    while True:
        if die.tag == "DW_TAG_typedef" and die.attributes["DW_AT_name"].value in NAMED: return "record", die.attributes["DW_AT_name"].value.decode()
        if die.tag not in TRANSPARENT: break
        if "DW_AT_type" not in die.attributes: return ("void",)
        die = die.get_DIE_from_attribute("DW_AT_type")
    inside = lambda: described(die.get_DIE_from_attribute("DW_AT_type")) if "DW_AT_type" in die.attributes else ("void",)
    if die.tag == "DW_TAG_pointer_type": return "pointer", inside()
    if die.tag == "DW_TAG_array_type": return "array", inside()
    if die.tag in ("DW_TAG_structure_type", "DW_TAG_union_type"): return "record", die.attributes["DW_AT_name"].value.decode() if "DW_AT_name" in die.attributes else ""
    if die.tag == "DW_TAG_enumeration_type": return "int", die.attributes["DW_AT_byte_size"].value * 8
    if die.tag != "DW_TAG_base_type": return ("other",)
    kind, bits = die.attributes["DW_AT_encoding"].value, die.attributes["DW_AT_byte_size"].value * 8
    return ("bool",) if kind == 2 else ("float", bits) if kind == 4 else ("int", bits) if kind in (5, 6, 7, 8, 16) else ("other",)


def typed(die):
    """The type that `die` has. A copy that the compiler made of a function refers to the original for it."""
    while "DW_AT_type" not in die.attributes:
        origin = next((a for a in ("DW_AT_abstract_origin", "DW_AT_specification") if a in die.attributes), None)
        if not origin: return ("void",)
        die = die.get_DIE_from_attribute(origin)
    return described(die.get_DIE_from_attribute("DW_AT_type"))


def frame_offset(place):
    """The distance that a location of the form `fbreg N` has, or None."""
    if not isinstance(place, list) or not place or place[0] != 0x91: return None
    value = sum((byte & 0x7F) << 7 * k for k, byte in enumerate(place[1:]))
    return value - (1 << 7 * (len(place) - 1)) if place[-1] & 0x40 else value


def source_types(path):
    """For the address of each function: its result, its parameters, and what is at each place on the stack."""
    functions = {}
    with open(path, "rb") as file:
        elf = ELFFile(file)
        mask = ~1 if elf["e_machine"] == "EM_ARM" else ~0
        if not elf.get_section_by_name(".debug_info"): sys.exit(f"{path} has no debug information")
        for unit in elf.get_dwarf_info().iter_CUs():
            for die in unit.iter_DIEs():
                if die.tag != "DW_TAG_subprogram" or "DW_AT_low_pc" not in die.attributes: continue
                parameters = [typed(d) for d in die.iter_children() if d.tag == "DW_TAG_formal_parameter"]
                variables, work = collections.defaultdict(list), [die]
                while work:
                    for d in work.pop().iter_children():
                        if d.tag == "DW_TAG_lexical_block": work.append(d)
                        if d.tag == "DW_TAG_variable" and "DW_AT_location" in d.attributes and (at := frame_offset(d.attributes["DW_AT_location"].value)) is not None: variables[at].append(typed(d))
                functions[die.attributes["DW_AT_low_pc"].value & mask] = typed(die), parameters, variables
        return functions, elf["e_machine"], elf.elfclass


def shown(text):
    """A type in C, in the same form."""
    name = re.sub(r"\b(const|volatile|struct|union)\b|\*", "", text).strip()
    if name in ("void", "bool"): out = (name,)
    elif name in ("float", "double", "long double"): out = "float", {"float": 32, "double": 64}.get(name, 80)
    elif name == "char" or (width := re.fullmatch(r"u?int(\d+)_t", name)): out = "int", 8 if name == "char" else int(width[1])
    else: out = "record", name
    for _ in range(text.count("*")): out = "pointer", out
    return out


def output_types(tool, path):
    done = subprocess.run([tool, "--no-cache", "fragments", path], capture_output=True, text=True, errors="replace")
    if done.returncode: sys.exit(f"{tool} fails on {path}: {done.stderr.strip()[:300]}")
    functions = {}
    for part in re.split(r"^// Function: ", done.stdout, flags=re.M)[1:]:
        name, address = re.match(r"(\S+) @ (0x[0-9a-f]+)", part).groups()
        head = re.search(r"^(\w[\w ]*[ *]+)\w+\((.*)\) \{$", part, re.M)
        if not head: continue
        parameters = [m and m[1] for m in (re.match(r"(.*?)\b[ax]\d+$", p.strip()) for p in head[2].split(","))] if head[2] not in ("", "void") else []
        variables = {int(m[2], 16): m[1] for m in re.finditer(r"^    (?!return\b|goto\b)(\w[\w ]*[ *]+)local_([0-9a-f]+);$", part, re.M)}
        functions[int(address, 16)] = name, head[1], parameters, variables
    return functions


def judge(want, text, word):
    got = shown(text)
    if got == ("void",): return "right" if want == got else "lost"
    if want == ("void",): return "extra"
    if want[0] == "bool": return "right" if got[0] == "bool" else "vague" if got[0] == "int" else "wrong"
    if want[0] == "int": return "right" if got == want or got[0] == "bool" else "vague" if got[0] == "int" else "wrong"
    if want[0] == "float": return "right" if got == want else "wrong"
    if got == ("int", word): return "vague"
    if got[0] != "pointer": return "wrong"
    to, shown_to = want[1], got[1]
    if to[0] == "array": to = to[1]
    if shown_to == ("void",): return "right" if to == ("void",) else "vague"
    if to[0] in ("void", "other") or shown_to[0] == "record" and re.match(r"(record|shared)_", shown_to[1]): return "vague"
    if to[0] == "pointer": return "right" if shown_to[0] == "pointer" else "vague" if shown_to == ("int", word) else "wrong"
    return "right" if to == shown_to or (to[0], shown_to) == ("bool", ("int", 8)) else "wrong"


def compare(old, new, path, folder):
    functions, machine, word = source_types(path)
    copy = pathlib.Path(folder) / f"{abs(hash(path))}-{path.name}"
    subprocess.run([STRIP.get(machine, "objcopy"), "--strip-debug", path, copy], check=True)
    before, after = output_types(old, copy), output_types(new, copy)
    rows = []
    for address in functions.keys() & before.keys() & after.keys():
        result, parameters, variables = functions[address]
        (name, result_1, parameters_1, variables_1), (_, result_2, parameters_2, variables_2) = before[address], after[address]
        rows.append((name, "result", result, result_1, result_2))
        # Numbers in registers of their own change the order.
        if len(parameters) == len(parameters_1) == len(parameters_2) and not any(p[0] in ("float", "record", "other") for p in parameters):
            rows += [(name, "parameter", *row) for row in zip(parameters, parameters_1, parameters_2) if row[1] and row[2]]
        for at, types in variables.items():
            place = -at - PUSHED.get(machine, 0)
            if len(types) == 1 and place in variables_1 and place in variables_2: rows.append((name, "variable", types[0], variables_1[place], variables_2[place]))
    return path.name, [(path.name, name, kind, want, a.strip(), b.strip(), judge(want, a, word), judge(want, b, word)) for name, kind, want, a, b in rows if want[0] not in ("record", "array", "other")]


def build_tests(folder):
    fixtures = pathlib.Path(__file__).resolve().parent.parent / "tests" / "fixtures"
    for compiler, level in BUILDS:
        if not shutil.which(compiler): print(f"without {compiler}, which is not installed"); continue
        for source in sorted(fixtures.glob("*.c")):
            out = pathlib.Path(folder) / f"{source.stem}-{compiler.split('-')[0]}{level}"
            # Some are for one architecture only.
            if subprocess.run([compiler, level, "-g", "-w", "-shared", "-fPIC", "-o", out, source], capture_output=True).returncode == 0: yield out


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("old"); parser.add_argument("new")
    parser.add_argument("programs", nargs="*", type=pathlib.Path)
    parser.add_argument("--show", type=int, default=8, metavar="N", help="list at most N examples of each kind")
    options = parser.parse_intermixed_args()
    with tempfile.TemporaryDirectory() as folder, concurrent.futures.ProcessPoolExecutor() as pool:
        programs = options.programs or list(build_tests(folder))
        jobs = [pool.submit(compare, options.old, options.new, path, folder) for path in programs]
        rows = [row for job in jobs for row in job.result()[1]]
    print(f"{len(programs)} programs")
    print(f"{'':10} {'':4}" + "".join(f"{verdict:>8}" for verdict in ("right", "vague", "wrong", "lost", "extra")))
    for kind in ("parameter", "result", "variable"):
        for label, column in (("old", 6), ("new", 7)):
            tally = collections.Counter(row[column] for row in rows if row[2] == kind)
            print(f"{kind if label == 'old' else '':10} {label}" + " " + "".join(f"{tally[verdict]:8}" for verdict in ("right", "vague", "wrong", "lost", "extra")))
    is_pointer = lambda text: text.endswith("*")
    checks = [
        ("numbers that became pointers", lambda row, a, b: row[3][0] in ("int", "bool") and not is_pointer(row[a]) and is_pointer(row[b])),
        ("results that got lost", lambda row, a, b: row[a + 2] != "lost" and row[b + 2] == "lost"),
        ("other types that became wrong", lambda row, a, b: row[a + 2] != "wrong" and row[b + 2] == "wrong" and not (row[3][0] in ("int", "bool") and is_pointer(row[b]))),
    ]
    is_worse = False
    for k, (label, holds) in enumerate(checks):
        worse, better = [row for row in rows if holds(row, 4, 5)], [row for row in rows if holds(row, 5, 4)] if k != 1 else [row for row in rows if row[6] == "lost" and row[7] != "lost"]
        print(f"\n{label}: {len(worse)}, the other way round: {len(better)}")
        for program, name, kind, want, a, b, *_ in worse[:: max(1, len(worse) // options.show)][: options.show]:
            print(f"  {program} {name}: {kind} is {' to '.join(str(w) for w in flat(want))}, was {a}, now {b}")
        if k < 2 and len(worse) > len(better): is_worse = True
    sys.exit(is_worse)


def flat(kind):
    while kind[0] == "pointer": yield "pointer"; kind = kind[1]
    yield " ".join(str(part) for part in kind)


if __name__ == "__main__":
    main()
