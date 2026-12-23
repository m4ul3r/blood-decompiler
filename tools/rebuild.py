#!/usr/bin/env python3
"""Decompiles a whole program or library, compiles the result, and puts it to use.

    tools/rebuild.py BLOODCOMP FILE -o OUT [--run COMMAND]...

Bash runs every COMMAND twice, each time in an empty directory: as things are, and with OUT in the
place of FILE. Output and exit code have to be the same. OUT.c is what the decompiler wrote.
"""
import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile

# What the decompiled code relies on, see the comments at the start of OUT.c.
FLAGS = ["-O1", "-w", "-fno-strict-overflow", "-fno-delete-null-pointer-checks", "-fno-strict-aliasing"]


def capture(*command):
    return subprocess.run(command, capture_output=True, text=True, errors="replace")


def build(bloodcomp, path, out):
    """Returns the name under which programs load the result, or None if it is a program itself."""
    made = capture(bloodcomp, "unit", path)
    if made.returncode:
        sys.exit(f"decompiling failed: {made.stderr[-500:]}")
    with open(out + ".c", "w") as f:
        f.write(made.stdout)
    dynamic = capture("readelf", "-dW", path).stdout
    is_program = "INTERP" in capture("readelf", "-lW", path).stdout
    soname = None if is_program else (re.findall(r"SONAME.*\[(.+)\]", dynamic) or [os.path.basename(path)])[0]
    link = re.findall(r"^// Link with: (.*)$", made.stdout, re.M)
    # Modules that the program loads may use its functions and variables.
    kind = ["-rdynamic"] if is_program else ["-shared", "-fPIC", "-Wl,-Bsymbolic", f"-Wl,-soname,{soname}"]
    needed = [f"-l:{name}" for name in re.findall(r"NEEDED.*\[(.+)\]", dynamic) if not name.startswith(("libc.so", "libm.so", "ld-linux"))]
    built = capture("gcc", *FLAGS, *kind, *" ".join(link).split(), "-o", out, out + ".c", "-Wl,--no-as-needed", *needed, "-lm")
    if built.returncode:
        errors = re.findall(r"^.*(?:error|undefined|multiple|overflow).*$", built.stderr, re.M)
        sys.exit("compiling failed:\n" + "\n".join(errors[:10] or [built.stderr[-500:]]))
    gaps = len(re.findall(r"UNMODELLED\(\"", made.stdout))
    print(f"{made.stdout.count(chr(10))} lines of C, {len(re.findall('^}$', made.stdout, re.M))} functions, {gaps} instructions without a model")
    return soname


def run(command, extra):
    with tempfile.TemporaryDirectory() as empty:
        # Output of both kinds goes to one place, because its order counts as well.
        done = subprocess.run(["bash", "-c", command], cwd=empty, env={**os.environ, "LC_ALL": "C", **extra},
                              stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=300)
        return done.returncode, done.stdout.replace(empty.encode(), b"DIR")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("bloodcomp")
    parser.add_argument("file")
    parser.add_argument("-o", dest="out", required=True)
    parser.add_argument("--run", action="append", default=[], metavar="COMMAND")
    args = parser.parse_args()
    out = os.path.abspath(args.out)
    soname = build(os.path.abspath(args.bloodcomp), os.path.realpath(args.file), out)
    different = 0
    with tempfile.TemporaryDirectory() as place:
        shutil.copy(out, os.path.join(place, soname or os.path.basename(args.file)))
        extra = {"LD_LIBRARY_PATH": place} if soname else {"PATH": place + ":" + os.environ["PATH"]}
        for command in args.run:
            (code, text), (new_code, new_text) = run(command, {}), run(command, extra)
            if (code, text) == (new_code, new_text):
                print(f"same       {command}")
                continue
            different += 1
            print(f"DIFFERENT  {command}\n    exit code {code}, now {new_code}")
            for a, b in zip(text.split(b"\n") + [b""], new_text.split(b"\n") + [b""]):
                if a != b:
                    print(f"    was {a[:200]!r}\n    now {b[:200]!r}")
                    break
    sys.exit(1 if different else 0)


if __name__ == "__main__":
    main()
