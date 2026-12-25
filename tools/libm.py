#!/usr/bin/env python3
"""Rebuilds the system's math library and compares every function with the original, bit for bit.

    tools/libm.py BLOODCOMP [LIBM]

It has what other tests lack: functions with `float`, `double` and `long double` results that call each
other, variants that are picked when the library is loaded, `errno`, and old symbol versions. Each
function runs in a process of its own. One that has instructions without a model ends with SIGILL.
"""
import ctypes
import math
import os
import random
import struct
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

FLAGS = ["-std=gnu17", "-O1", "-w", "-fno-strict-overflow", "-fno-delete-null-pointer-checks", "-fno-strict-aliasing", "-fno-builtin", "-shared", "-fPIC", "-Wl,-Bsymbolic"]
ONE = set("""acos acosh asin asinh atan atanh cbrt ceil cos cosh erf erfc exp exp10 exp2 expm1 fabs floor j0 j1 lgamma log log10 log1p log2
logb nearbyint rint round roundeven sin sinh sqrt tan tanh tgamma trunc y0 y1 gamma significand""".split())
TWO = set("""atan2 copysign drem fdim fmax fmin fmod hypot nextafter pow remainder scalb fmaximum fminimum fmaximum_num fminimum_num
fmaxmag fminmag""".split())
TYPES = {"": (ctypes.c_double, 8), "f": (ctypes.c_float, 4), "l": (ctypes.c_longdouble, 10)}
SPECIAL = [0.0, -0.0, 1.0, -1.0, 0.5, 2.0, 1e-300, 1e300, 5e-324, math.inf, -math.inf, math.nan, math.pi, 1e-10, 1e10, 709.0, -745.0, 3.0, 0.1, 1e22]
CALLS = 400


def signature(name):
    """The argument types, the result type, and how many bytes of the result count."""
    for suffix in ("l", "f", ""):
        if suffix and not name.endswith(suffix):
            continue
        base = name[:-1] if suffix else name
        kind, size = TYPES[suffix]
        for names, args, result in [
            (ONE, [kind], kind), (TWO, [kind] * 2, kind), ({"fma"}, [kind] * 3, kind), ({"ilogb"}, [kind], ctypes.c_int),
            ({"llogb", "lrint", "lround", "llrint", "llround"}, [kind], ctypes.c_long), ({"jn", "yn"}, [ctypes.c_int, kind], kind),
            ({"ldexp", "scalbn"}, [kind, ctypes.c_int], kind), ({"scalbln"}, [kind, ctypes.c_long], kind),
        ]:
            if base in names:
                return args, result, size
    return None


def argument(kind, r):
    if kind in (ctypes.c_int, ctypes.c_long):
        return r.choice([0, 1, 2, 3, -1, 5, -7, 10, 50, 1000, -1000])
    choice = r.random()
    if choice < .35:
        return r.choice(SPECIAL)
    return r.uniform(-20, 20) if choice < .8 else struct.unpack("d", struct.pack("Q", r.getrandbits(64)))[0]


def results(library, name):
    """Calls one function, always with the same arguments."""
    args, result, size = signature(name)
    f = getattr(ctypes.CDLL(library), name)
    f.argtypes, f.restype = args, result
    r = random.Random(name)
    for _ in range(CALLS):
        values = [argument(kind, r) for kind in args]
        v = f(*values)
        # Which "not a number" it is depends on the order of operands, which C leaves open.
        print(values, v if result in (ctypes.c_int, ctypes.c_long) else "nan" if v != v else bytes(result(v))[:size].hex())


def run(library, name):
    try:
        done = subprocess.run([sys.executable, __file__, "--call", library, name], capture_output=True, text=True, timeout=120)
    except subprocess.TimeoutExpired:
        return "did not finish"
    return done.stdout if done.returncode == 0 else f"ended with {done.returncode} {done.stderr.strip()[-80:]}"


def system_library():
    """Where this system has the math library. GCC knows, and prints only the name if there is none."""
    return os.path.realpath(subprocess.run(["gcc", "-print-file-name=libm.so.6"], capture_output=True, text=True, check=True).stdout.strip())


def main():
    if sys.argv[1] == "--call":
        return results(*sys.argv[2:])
    tool = os.path.abspath(sys.argv[1])
    original = sys.argv[2] if len(sys.argv) > 2 else system_library()
    if not os.path.exists(original):
        sys.exit(f"there is no {original}: give the path of libm.so.6 as the second argument")
    listed = subprocess.run(["nm", "-D", "--defined-only", original], capture_output=True, text=True).stdout
    names = sorted({n for n in (line.split()[-1].split("@")[0] for line in listed.splitlines()) if signature(n)})
    with tempfile.TemporaryDirectory() as place:
        source, rebuilt = os.path.join(place, "libm.c"), os.path.join(place, "libm.so")
        with open(source, "w") as out:
            subprocess.run([tool, "unit", original], stdout=out, check=True)
        subprocess.run(["gcc", *FLAGS, "-o", rebuilt, source], check=True)
        with ThreadPoolExecutor(8) as pool:
            pairs = list(pool.map(lambda n: (n, run(original, n), run(rebuilt, n)), names))
    different = 0
    for name, want, got in pairs:
        # Some old names are only there for programs that were linked against them.
        if want == got or "undefined symbol" in want:
            continue
        different += 1
        first = next(((a, b) for a, b in zip(want.splitlines(), got.splitlines()) if a != b), (want[:100], got[:100]))
        print(f"DIFFERENT {name}: was {first[0]}, now {first[1].split('] ')[-1]}")
    print(f"{len(pairs) - different} functions the same, {different} different")
    return 1 if different else 0


if __name__ == "__main__":
    sys.exit(main())
