#!/usr/bin/env python3
"""Decompiles a whole program or library, compiles the result, and puts it to use.

    tools/rebuild.py BLOODCOMP FILE -o OUT [--root DIR] [--run COMMAND]...

Bash runs every COMMAND twice, each time in an empty directory: as things are, and with OUT in the
place of FILE. Output and exit code have to be the same. OUT.c is what the decompiler wrote.

If FILE is a program, builtins of the shell with its name are off. A library gets the versions that the symbols of
the original have.

A FILE for another machine runs under QEMU, with the libraries from DIR. That is laid out like the root
of a system for that machine.
"""
import argparse
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile

# What the decompiled code relies on, see the comments at the start of OUT.c.
FLAGS = ["-std=gnu17", "-O1", "-fno-strict-overflow", "-fno-delete-null-pointer-checks", "-fno-strict-aliasing", "-fno-builtin"]
# Current compilers no longer take these. GCC 13 only makes them errors without -w.
STRICT = ["-Werror=int-conversion", "-Werror=incompatible-pointer-types"]
# By the number for the machine in the file: the names of its tools and its emulator, and more flags.
MACHINES = {
    40: ("arm-linux-gnueabihf", "qemu-arm", ["-fsigned-char", "-ffp-contract=off"]),
    183: ("aarch64-linux-gnu", "qemu-aarch64", ["-fsigned-char", "-ffp-contract=off"]),
}


# The same for one whose programs run here.
OWN = {3: ["-m32"]}


def capture(*command):
    return subprocess.run(command, capture_output=True, text=True, errors="replace")


def number_of(path):
    with open(path, "rb") as f:
        return int.from_bytes(f.read(20)[18:20], "little")


def machine_of(path):
    """The entry of `MACHINES` for the file, or None if its programs run on this machine."""
    return MACHINES.get(number_of(path))


def write_versions(path, out):
    """Writes which versions the symbols of a library have, for the linker. Returns whether they have any."""
    names, parents, name = {}, {}, None
    for line in capture("readelf", "-VW", path).stdout.partition("Version definition section")[2].partition("Version needs section")[0].splitlines():
        if found := re.search(r"Flags: (\S+).*Name: (\S+)", line):
            # The first one is the name of the library itself.
            name = None if "BASE" in found[1] else found[2]
            if name:
                names[name], parents[name] = set(), []
        elif name and (found := re.search(r"Parent \d+: (\S+)", line)):
            parents[name].append(found[1])
    # What programs get today has `@@`. An older version of the same symbol only counts if there is no such one.
    for sign in ("@@", "@"):
        for symbol, version in re.findall(rf" ([^\s@]+){sign}([^\s@]+)$", capture("readelf", "-sW", "--dyn-syms", path).stdout, re.M):
            if version in names and not any(symbol in others for others in names.values()):
                names[version].add(symbol)
    with open(out, "w") as f:
        for name, symbols in names.items():
            listed = "global: " + " ".join(f"{symbol};" for symbol in sorted(symbols)) if symbols else ""
            f.write(f"{name} {{ {listed} }} {' '.join(parents[name])};\n")
    return bool(names)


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
    # Modules that the program loads may use its functions and variables. Those of a library call its own functions, but
    # a program can have a copy of a variable, which the library then has to use as well.
    kind = ["-rdynamic"] if is_program else ["-shared", "-fPIC", "-Wl,-Bsymbolic-functions", f"-Wl,-soname,{soname}"]
    if not is_program and write_versions(path, out + ".versions"):
        kind.append(f"-Wl,--version-script={out}.versions")
    needed = [f"-l:{name}" for name in re.findall(r"NEEDED.*\[(.+)\]", dynamic) if not name.startswith(("libc.so", "libm.so", "ld-linux"))]
    compiler = ["gcc", *OWN.get(number_of(path), [])]
    if machine:
        # Libraries that those of the program need are only in `root`.
        places = [os.path.join(root, "usr/lib", machine[0]), os.path.join(root, "usr/lib")]
        compiler = [machine[0] + "-gcc", *machine[2], *[f"-L{p}" for p in places], "-Wl,--allow-shlib-undefined"]
    built = capture(*compiler, *FLAGS, *STRICT, *kind, *" ".join(link).split(), "-o", out, out + ".c", "-Wl,--no-as-needed", *needed, "-l:libm.so.6")
    if built.returncode:
        errors = re.findall(r"^.*(?:error:|undefined|multiple|overflow|cannot find).*$", built.stderr, re.M)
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


def run(command, extra, name):
    """Exit code and output of a command. The shell may not have a builtin instead of the program `name`."""
    with tempfile.TemporaryDirectory() as empty:
        # Output of both kinds goes to one place, because its order counts as well.
        command = f"enable -n {shlex.quote(name)} 2>/dev/null\n{command}"
        try:
            done = subprocess.run(["bash", "-c", command], cwd=empty, env={**os.environ, "LC_ALL": "C", **extra},
                                  stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=300)
        except subprocess.TimeoutExpired as late:
            return "none after 300 seconds", late.stdout or b""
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
    different, name = 0, "" if soname else os.path.basename(args.file)
    with tempfile.TemporaryDirectory() as place, tempfile.TemporaryDirectory() as emulated:
        shutil.copy(out, os.path.join(place, soname or os.path.basename(args.file)))
        # Of several programs with the same name, FILE is the one to compare with.
        path = os.path.dirname(os.path.abspath(args.file)) + ":" + os.environ["PATH"]
        plain, extra = ({}, {"LD_LIBRARY_PATH": place}) if soname else ({"PATH": path}, {"PATH": place + ":" + path})
        if machine:
            plain, extra = {"PATH": emulated + ":" + os.environ["PATH"]}, {"PATH": place + ":" + emulated + ":" + os.environ["PATH"]}
            root = os.path.abspath(args.root)
            write_wrappers(machine, root, soname, os.path.abspath(args.file), place, emulated)
        for command in args.run:
            (code, text), (new_code, new_text) = run(command, plain, name), run(command, extra, name)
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
