#!/usr/bin/env python3
"""Decompiles a whole program or library, compiles the result, and puts it to use.

    tools/rebuild.py BLOODCOMP FILE -o OUT [--root DIR] [--run COMMAND]...

Bash runs every COMMAND twice, each time in an empty directory: as things are, and with OUT in the
place of FILE. Output and exit code have to be the same. OUT.c is what the decompiler wrote.

A FILE for another machine runs under QEMU, with the libraries from DIR. That is laid out like the root
of a system for that machine.
"""
import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile

# What the decompiled code relies on, see the comments at the start of OUT.c.
FLAGS = ["-O1", "-w", "-fno-strict-overflow", "-fno-delete-null-pointer-checks", "-fno-strict-aliasing", "-fno-builtin"]
# By the number for the machine in the file: the names of its tools and its emulator, and more flags.
MACHINES = {
    40: ("arm-linux-gnueabihf", "qemu-arm", ["-ffp-contract=off"]),
    183: ("aarch64-linux-gnu", "qemu-aarch64", ["-fsigned-char", "-ffp-contract=off"]),
}


def capture(*command):
    return subprocess.run(command, capture_output=True, text=True, errors="replace")


def machine_of(path):
    """The entry of `MACHINES` for the file, or None if it is for this machine."""
    with open(path, "rb") as f:
        return MACHINES.get(int.from_bytes(f.read(20)[18:20], "little"))


def build(bloodcomp, path, out, machine, root):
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
    compiler = ["gcc"]
    if machine:
        # Libraries that those of the program need are only in `root`.
        places = [os.path.join(root, "usr/lib", machine[0]), os.path.join(root, "usr/lib")]
        compiler = [machine[0] + "-gcc", *machine[2], *[f"-L{p}" for p in places], "-Wl,--allow-shlib-undefined"]
    built = capture(*compiler, *FLAGS, *kind, *" ".join(link).split(), "-o", out, out + ".c", "-Wl,--no-as-needed", *needed, "-lm")
    if built.returncode:
        errors = re.findall(r"^.*(?:error|undefined|multiple|overflow).*$", built.stderr, re.M)
        sys.exit("compiling failed:\n" + "\n".join(errors[:10] or [built.stderr[-500:]]))
    gaps = len(re.findall(r"UNMODELLED\(\"", made.stdout))
    print(f"{made.stdout.count(chr(10))} lines of C, {len(re.findall('^}$', made.stdout, re.M))} functions, {gaps} instructions without a model")
    return soname


def write_wrappers(machine, root, soname, path, place, emulated):
    """Makes programs for another machine start like others: the originals from `emulated`, the rebuilt from `place`."""
    def wrap(where, name, program, options=""):
        with open(os.path.join(where, name), "w") as f:
            f.write(f'#!/bin/sh\nexec {machine[1]} -L {root} {options} -0 {name} {program} "$@"\n')
        os.chmod(f.name, 0o755)
    name = os.path.basename(path)
    if not soname:
        os.rename(os.path.join(place, name), os.path.join(place, name + ".rebuilt"))
        wrap(emulated, name, path)
        wrap(place, name, os.path.join(place, name + ".rebuilt"))
        return
    # Programs that use the library are called NAME.root here, because the commands need others, too.
    for program in os.listdir(os.path.join(root, "usr/bin")):
        wrap(emulated, program + ".root", os.path.join(root, "usr/bin", program))
        wrap(place, program + ".root", os.path.join(root, "usr/bin", program), f"-E LD_LIBRARY_PATH={place}")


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
    parser.add_argument("--root", metavar="DIR", help="where the programs and libraries for the machine of FILE are")
    parser.add_argument("--run", action="append", default=[], metavar="COMMAND")
    args = parser.parse_args()
    out = os.path.abspath(args.out)
    machine = machine_of(args.file)
    if machine and not args.root:
        sys.exit("this file is for another machine, whose libraries have to be in --root")
    soname = build(os.path.abspath(args.bloodcomp), os.path.realpath(args.file), out, machine, args.root)
    different = 0
    with tempfile.TemporaryDirectory() as place, tempfile.TemporaryDirectory() as emulated:
        shutil.copy(out, os.path.join(place, soname or os.path.basename(args.file)))
        plain, extra = {}, {"LD_LIBRARY_PATH": place} if soname else {"PATH": place + ":" + os.environ["PATH"]}
        if machine:
            plain, extra = {"PATH": emulated + ":" + os.environ["PATH"]}, {"PATH": place + ":" + emulated + ":" + os.environ["PATH"]}
            root = os.path.abspath(args.root)
            write_wrappers(machine, root, soname, os.path.abspath(args.file), place, emulated)
        for command in args.run:
            (code, text), (new_code, new_text) = run(command, plain), run(command, extra)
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
