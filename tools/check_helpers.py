#!/usr/bin/env python3
"""Assemble the C helpers in isolation and together for each target that uses them.

    tools/check_helpers.py [--arm64 COMPILER] [fma round ...]

Uses GNU cross compilers, or Clang (BLOOD_CC or clang) without a sysroot.
A missing target or a compiler producing objects for a different target fails the check.
"""

import argparse
import concurrent.futures
import os
import pathlib
import re
import shutil
import subprocess
import tempfile

SOURCE = pathlib.Path(__file__).resolve().parent.parent / "src" / "emit" / "unit" / "unit.blood"
# GNU triple, ELF class, machine number, extra compiler options.
TARGETS = {
    "x86": ("x86_64-linux-gnu", 2, 62, []),
    "i386": ("i686-linux-gnu", 1, 3, ["-m32", "-msse2"]),
    "arm64": ("aarch64-linux-gnu", 2, 183, []),
    "arm32": ("arm-linux-gnueabihf", 1, 40, ["-march=armv7-a", "-mfpu=vfpv3-d16", "-marm"]),
    "mips32": ("mipsel-linux-gnu", 1, 8, []),
}


def constant(text: str, name: str, quote: str = '"""') -> str:
    start = text.index(f"const {name}: str = {quote}") + len(f"const {name}: str = {quote}")
    return text[start : text.index('"""' if quote == '"""' else '"#', start)].lstrip("\n")


def groups(helpers: str) -> dict[str, tuple[list[str], str]]:
    """Definitions have to precede their users: the emitter walks `uses` once backwards."""
    out = {}
    for group in helpers.lstrip("\n@").split("\n@"):
        header, body = group.split("\n", 1)
        name, *uses = header.split()
        if name in out or uses and (uses[0] != "uses" or len(uses) == 1):
            raise ValueError(f"duplicate or malformed helper: {header}")
        for other in uses[1:]:
            if other not in out:
                raise ValueError(f"{name}: missing or late dependency {other}")
        out[name] = uses[1:], body + "\n"
    return out


def implied(name: str) -> list[str]:
    """What `Printer.use_helper` adds because of a helper's name."""
    out = [base for start, base in (("x87_", "x87"), ("aes_", "aes"), ("sha", "sha"), ("repe_", "compared"), ("repne_", "compared"), ("atomic_", "atomic")) if name.startswith(start)]
    if not name.startswith("x87_") and re.search("x[8421]", name):
        out.append("lanes")
    if name.startswith(("aes_", "sha", "rcp_", "rsqrt_", "half_")):
        out.append("xmm")
    return out


def selections(text, every):
    """Map requests to definitions just as a unit does, without trying unrelated machines."""
    common = {"bits_to_float", "rotate", "mul_high", "early_divide", "wide_divide", "atomic", "atomic_access", "atomic_limit"}
    shared = {"raw_syscall", "thread_offset", "fma", "round"}
    narrow = {"rest_in_a_row"}
    i386 = {"popping_call", "takes_place"}
    arm32 = {"arm32_code", "four_words", "read_fpscr", "write_fpscr"}
    mips32 = {"mips_trap_if_overflow"}
    # The ARM64 vector section follows the last of the shared lane operations.
    names = list(every)
    arm64 = set(names[names.index("lanes_of_one"):names.index("shl_each_u32x2")])
    arm64.update(("places", "rest_arm64", "mirror_bits"))
    wide = {"atomic_compare_swap128", "exceptions", "rest", "shadow_stack", "read_pid", "read_fsbase", "read_gsbase",
            "do_wrfsbase", "do_wrgsbase", "do_incsspq", "do_warn", "crc32_u64", "float128_of", "float128_word"}
    table = text.split("const TARGET_HELPERS:", 1)[1].split("\n]", 1)[0]
    variants = {target: {} for target in TARGETS}
    for machine, name, group in re.findall(r'\(\.(\w+),\s*"(\w+)",\s*"(\w+)"\)', table):
        row = variants[machine.lower()]
        if name in row or name not in every or group not in every:
            raise ValueError(f"{machine}: duplicate or unknown helper {name} -> {group}")
        row[name] = group
    intel = set(every) - i386 - arm32 - arm64 - mips32 - narrow - {group for row in variants.values() for group in row.values()}
    for target, roots in (("x86", intel), ("i386", intel - wide | i386 | narrow), ("arm64", arm64 | shared | {"atomic_compare_swap128", "do_warn"}),
                          ("arm32", arm32 | shared | narrow), ("mips32", mips32 | narrow | {"round"})):
        yield target, {name: variants[target].get(name, name) for name in sorted(roots | common)}


def closure(every, names):
    wanted = set(names)
    for name in names:
        wanted.update(implied(name))
    for other in reversed(every):
        if other in wanted:
            wanted.update(every[other][0])
    if missing := wanted - every.keys():
        raise ValueError(f"missing helpers: {sorted(missing)}")
    return "".join(body for other, (_, body) in every.items() if other in wanted)


def code_for(headers, every, target, selected):
    body = closure(every, selected.values())
    if TARGETS[target][1] == 1:
        body = "".join(line.replace("(uint64_t p", "(uintptr_t p") for line in body.splitlines(True) if "__int128" not in line)
    # The assembler never sees an unused inline function. Keep even macro-generated
    # functions, and exercise macros and target-specific entry points from live callers.
    body = body.replace("static inline ", "static inline __attribute__((used)) ")
    if "thread_offset" in selected:
        body += 'intptr_t offset(void) { return thread_offset("sample"); }\n'
    if "do_xabort" in selected:
        body += "void abort_tx(void) { do_xabort(1); }\n"
    if "raw_syscall" in selected:
        body += "intptr_t system_call(intptr_t n) { return raw_syscall6(n, 1, 2, 3, 4, 5, 6); }\n"
    if "atomic_compare_swap128" in selected:
        body += "struct pair swap(uintptr_t p) { return atomic_compare_swap128(p, 1, 2, 3, 4); }\n"
    for bits, typ in ((32, "float"), (64, "double")):
        if "fma" in selected:
            for op in ("fma", "fnma", "fms", "fnms"):
                body += f"{typ} try_{op}{bits}({typ} a, {typ} b, {typ} c) {{ return {op}_f{bits}(a, b, c); }}\n"
        if "round" in selected:
            for op in ["roundeven", "floor", "ceil", "trunc", "rint"] + (["round"] if target.startswith("arm") else []):
                body += f"{typ} try_{op}{bits}({typ} x) {{ return {op}_f{bits}(x); }}\n"
    return headers + body


def compiler_for(target, override):
    triple, _, _, flags = TARGETS[target]
    if override:
        compiler = override
    else:
        compiler = shutil.which(triple + "-gcc")
        if not compiler and target == "i386":
            compiler = shutil.which("x86_64-linux-gnu-gcc")
        if not compiler:
            compiler = os.environ.get("BLOOD_CC", "clang")
    if not shutil.which(compiler):
        raise ValueError(f"{target}: no compiler {compiler}")
    if "clang" in pathlib.Path(compiler).name:
        flags = ["--target=" + triple, *flags]
    return [compiler, *flags, "-std=gnu17", "-ffreestanding", "-fsigned-char", "-ffp-contract=off", "-fno-strict-overflow", "-fno-strict-aliasing",
            "-fno-delete-null-pointer-checks", "-fPIC", "-O1", "-Werror=implicit-function-declaration"]


def compiles(compiler, target, code):
    with tempfile.TemporaryDirectory() as tmp:
        obj = pathlib.Path(tmp) / "helper.o"
        done = subprocess.run([*compiler, "-c", "-x", "c", "-", "-o", obj], input=code, capture_output=True, text=True)
        if done.returncode:
            return next((line for line in done.stderr.splitlines() if "error" in line.lower()), done.stderr.strip() or "failed")
        _, width, machine, _ = TARGETS[target]
        if not obj.is_file():
            return f"{compiler[0]} produced no object"
        with obj.open("rb") as f:
            header = f.read(20)
        if header[:6] != b"\x7fELF" + bytes((width, 1)) or int.from_bytes(header[18:20], "little") != machine:
            return f"{compiler[0]} did not produce a {target} object"
    return ""


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for target in TARGETS:
        parser.add_argument("--" + target, metavar="COMPILER")
    parser.add_argument("helpers", nargs="*", help="only these helper groups (before target selection)")
    args = parser.parse_args()
    text = SOURCE.read_text()
    every = groups(constant(text, "HELPERS", 'r#"'))
    tasks = []
    seen = set()
    for target, selected in selections(text, every):
        if args.helpers:
            selected = {name: group for name, group in selected.items() if name in args.helpers}
        if not selected:
            continue
        seen.update(selected)
        # Units need GCC because of the calls in them. Helpers have none, so Clang can stand in for a missing cross compiler.
        headers = constant(text, "HEADERS").replace('#error "Compile this unit with GCC"\n', "")
        if target.startswith("arm"):
            headers += constant(text, "HEADERS_ARM")
        if target == "arm32":
            headers += constant(text, "HEADERS_ARM32")
        try:
            compiler = compiler_for(target, getattr(args, target))
        except ValueError as e:
            parser.error(str(e))
        if error := compiles(compiler, target, headers):
            parser.error(f"{target}: {error}")
        for name, group in selected.items():
            tasks.append((target, name, compiler, code_for(headers, every, target, {name: group})))
        together = code_for(headers, every, target, selected)
        if len(selected) > 1:
            tasks.append((target, "together", compiler, together))
        if target == "arm32":
            tasks.append((target, "thumb", [*compiler, "-mthumb"], together))
    if unknown := set(args.helpers) - seen:
        parser.error(f"unknown helper groups: {sorted(unknown)}")

    def check(task):
        target, name, compiler, code = task
        return target, name, compiles(compiler, target, code)

    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        bad = [(target, name, error) for target, name, error in pool.map(check, tasks) if error]
    for target, name, error in bad:
        print(f"{target}/{name}: {error}")
    print(f"{len(tasks) - len(bad)} of {len(tasks)} helper objects compiled")
    raise SystemExit(bool(bad))


if __name__ == "__main__":
    main()
