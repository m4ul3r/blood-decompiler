#!/usr/bin/env python3
"""Compiles each helper that a decompiled file can contain on its own, with only what it says it uses.

    tools/check_helpers.py [--arm64 COMPILER]

A helper that uses a macro without saying so works as long as some other helper brings that along, and then
breaks one program in a hundred. A helper passes if it compiles for one of the machines.
"""

import argparse
import concurrent.futures
import pathlib
import re
import shutil
import subprocess

SOURCE = pathlib.Path(__file__).resolve().parent.parent / "emit" / "unit.blood"


def constant(text: str, name: str, quote: str) -> str:
    start = text.index(f"const {name}: str = {quote}") + len(f"const {name}: str = {quote}")
    return text[start : text.index('"""' if quote == '"""' else '"#', start)].lstrip("\n")


def groups(helpers: str) -> list[tuple[str, list[str], str]]:
    """The name, needs and text of each helper, in the order they are printed."""
    out = []
    for line in helpers.splitlines():
        if line.startswith("@"):
            words = line[1:].split(" ")
            out.append((words[0], words[2:], []))
        elif out:
            out[-1][2].append(line)
    return [(name, needs, "\n".join(lines) + "\n") for name, needs, lines in out]


def implied(name: str) -> list[str]:
    """What `Printer.use_helper` adds because of a helper's name."""
    out = [base for start, base in (("x87_", "x87"), ("aes_", "aes"), ("sha", "sha"), ("repe_", "compared"), ("repne_", "compared")) if name.startswith(start)]
    if not name.startswith("x87_") and re.search("x[8421]", name):
        out.append("lanes")
    if name.startswith(("aes_", "sha", "rcp_", "rsqrt_", "half_")):
        out.append("xmm")
    return out


def closure(every: list[tuple[str, list[str], str]], name: str) -> str:
    wanted = {name, *implied(name)}
    for other, needs, _ in reversed(every):
        if other in wanted:
            wanted.update(needs)
    return "".join(text for other, _, text in every if other in wanted)


def compiles(compiler: list[str], code: str) -> str:
    # GCC only warns about a macro or function that is not there, up to version 13. It would be one that is used, but not asked for.
    done = subprocess.run([*compiler, "-O1", "-Werror=implicit-function-declaration", "-fsyntax-only", "-x", "c", "-"], input=code, capture_output=True, text=True)
    return "" if done.returncode == 0 else next((line for line in done.stderr.splitlines() if "error" in line), "failed")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--arm64", default="aarch64-linux-gnu-gcc")
    compiler = parser.parse_args().arm64
    text = SOURCE.read_text()
    common = "#include <stdint.h>\n#include <stddef.h>\n#include <stdbool.h>\n#include <stdarg.h>\n"
    pair = "struct pair { int64_t low, high; };\nstruct doubles { double low, high; };\nstruct floats { float low, high; };\n"
    every = groups(constant(text, "HELPERS", 'r#"'))

    has_arm64 = shutil.which(compiler) is not None

    def check(group: tuple[str, list[str], str]) -> tuple[str, str]:
        code = common + ("" if group[0] in ("pair", "doubles", "floats") else pair) + closure(every, group[0])
        first = compiles(["gcc"], code)
        return group[0], first and (not has_arm64 or compiles([compiler], code)) and first

    with concurrent.futures.ThreadPoolExecutor() as pool:
        bad = [(name, error) for name, error in pool.map(check, every) if error]
    for name, error in bad:
        print(f"{name}: {error}")
    print(f"{len(every) - len(bad)} of {len(every)} helpers compile on their own")
    if bad and not has_arm64:
        print(f"There is no {compiler}, so those for ARM64 only are among the others")
    raise SystemExit(bool(bad))


if __name__ == "__main__":
    main()
