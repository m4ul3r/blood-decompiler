#!/usr/bin/env python3
"""Rebuilds the system's math library and compares every function with the original, bit for bit.

    tools/libm.py BLOODCOMP [LIBM]

It has what other tests lack: functions with `float`, `double` and `long double` results that call each
other, variants that are picked when the library is loaded, `errno`, and old symbol versions. Each
function runs in a process of its own. One that has instructions without a model ends with SIGILL.

Python cannot call functions that take or return a `_Complex long double`, whose two parts come back on the
register stack of the x87 unit. A small C program calls those.
"""
import ctypes
import math
import os
import random
import struct
import subprocess
import sys
import tempfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

FLAGS = ["-std=gnu17", "-O1", "-w", "-fno-strict-overflow", "-fno-delete-null-pointer-checks", "-fno-strict-aliasing", "-fno-builtin", "-shared", "-fPIC", "-Wl,-Bsymbolic"]
ONE = set("""acos acosh asin asinh atan atanh cbrt ceil cos cosh erf erfc exp exp10 exp2 expm1 fabs floor j0 j1 lgamma log log10 log1p log2
logb nearbyint rint round roundeven sin sinh sqrt tan tanh tgamma trunc y0 y1 gamma significand""".split())
TWO = set("""atan2 copysign drem fdim fmax fmin fmod hypot nextafter pow remainder scalb fmaximum fminimum fmaximum_num fminimum_num
fmaxmag fminmag""".split())
# A ctypes scalar result becomes a Python float, but a subclass comes back intact.
# On x86 only the first ten bytes count; the rest are padding.
LONG_BYTES = 10 if os.uname().machine in ("x86_64", "i386", "i686") else ctypes.sizeof(ctypes.c_longdouble)


class LongDouble(ctypes.c_longdouble):
    def __repr__(self):
        return bytes(self)[:LONG_BYTES].hex()


TYPES = {"": (ctypes.c_double, 8), "f": (ctypes.c_float, 4), "l": (LongDouble, LONG_BYTES)}
SPECIAL = [0.0, -0.0, 1.0, -1.0, 0.5, 2.0, 1e-300, 1e300, 5e-324, math.inf, -math.inf, math.nan, math.pi, 1e-10, 1e10, 709.0, -745.0, 3.0, 0.1, 1e22]
# Include an input just above one that would round to one in a Python float.
NEXT_ONE = LongDouble(1)
ctypes.c_ubyte.from_buffer(NEXT_ONE, 0 if sys.byteorder == "little" else LONG_BYTES - 1).value = 1
CALLS = 400
MISSING = 77
# Those with a `_Complex long double`: how many they take, and whether the result is one as well.
COMPLEX = {name + "l": (1, True) for name in "cacos cacosh casin casinh catan catanh ccos ccosh cexp clog clog10 conj cproj csin csinh csqrt ctan ctanh".split()}
COMPLEX.update({name + "l": (1, False) for name in "cabs carg cimag creal".split()}, cpowl=(2, True))
# Those that round a square root once to a smaller type, and how many bits that has.
NARROW = {"dsqrtl": (ctypes.c_double, 8, 53), "fsqrtl": (ctypes.c_float, 4, 24)}
CALLER = r"""
#include <dlfcn.h>
#include <stdio.h>
#include <string.h>
typedef _Complex long double both;
static void show(long double v) {
    unsigned char bytes[16];
    memcpy(bytes, &v, 10);
    if (v != v) printf("nan"); else for (int i = 0; i < 10; i++) printf("%02x", bytes[i]);
}
int main(int argc, char **argv) {
    void *library = dlopen(argv[1], RTLD_NOW), *f = library ? dlsym(library, argv[2]) : 0;
    int count = argv[3][0] - '0', is_complex = argv[3][1] == 'c';
    double v[4] = {0};
    if (!f) { fprintf(stderr, "undefined symbol: %s\n", argv[2]); return MISSING; }
    while (scanf("%la %la", &v[0], &v[1]) == 2 && (count == 1 || scanf("%la %la", &v[2], &v[3]) == 2)) {
        both a = __builtin_complex((long double)v[0], (long double)v[1]), b = __builtin_complex((long double)v[2], (long double)v[3]);
        if (is_complex) {
            both r = count == 2 ? ((both (*)(both, both))f)(a, b) : ((both (*)(both))f)(a);
            show(__real__ r); printf(" "); show(__imag__ r);
        } else show(((long double (*)(both))f)(a));
        printf("\n");
    }
    return 0;
}
"""


def signature(name):
    """The argument types, the result type, and how many bytes of the result count."""
    if name in NARROW:
        return [LongDouble], *NARROW[name][:2]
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
    if kind is LongDouble and choice < .03:
        return NEXT_ONE
    if choice < .35:
        return r.choice(SPECIAL)
    return r.uniform(-20, 20) if choice < .8 else struct.unpack("d", struct.pack("Q", r.getrandbits(64)))[0]


def near_middle(bits, r):
    """A number whose root is so close to the middle between two of `bits` bits that rounding it twice goes wrong."""
    root = r.getrandbits(bits + 1) | 1 | 1 << bits
    square = root * root
    size = square.bit_length()
    mantissa = min(max((square << 64 >> size) + r.choice([-1, 0, 1]), 1 << 63), (1 << 64) - 1)
    v = LongDouble()
    ctypes.memmove(ctypes.byref(v), struct.pack("<QH", mantissa, 16383 + size - 1), 10)
    return v


def results(library, name):
    """Calls one function, always with the same arguments."""
    args, result, size = signature(name)
    lib = ctypes.CDLL(library)
    try:
        f = getattr(lib, name)
    except AttributeError:
        return MISSING
    f.argtypes, f.restype = args, result
    r = random.Random(name)
    for _ in range(CALLS):
        values = [near_middle(NARROW[name][2], r)] if name in NARROW and r.random() < .8 else [argument(kind, r) for kind in args]
        v = f(*values)
        # Which "not a number" it is depends on the order of operands, which C leaves open.
        if result is LongDouble:
            print(values, "nan" if math.isnan(v.value) else v)
        else:
            print(values, v if result in (ctypes.c_int, ctypes.c_long) else "nan" if v != v else bytes(result(v))[:size].hex())


def run(library, name, caller):
    command, given = [sys.executable, __file__, "--call", library, name], None
    if name in COMPLEX:
        count, is_complex = COMPLEX[name]
        r = random.Random(name)
        values = [[argument(ctypes.c_longdouble, r) for _ in range(2 * count)] for _ in range(CALLS)]
        command, given = [caller, library, name, f"{count}{'c' if is_complex else 'r'}"], "".join(" ".join(v.hex() for v in line) + "\n" for line in values)
    try:
        done = subprocess.run(command, input=given, capture_output=True, text=True, timeout=120)
    except subprocess.TimeoutExpired:
        return None, "did not finish"
    if done.returncode == MISSING:
        return MISSING, "undefined symbol"
    if done.returncode:
        return done.returncode, f"ended with {done.returncode} {done.stderr.strip()[-80:]}"
    return 0, done.stdout if given is None else "".join(f"{a} {b}\n" for a, b in zip(values, done.stdout.splitlines()))


def compare(original, rebuilt, names, caller=None):
    def pair(name):
        status, want = run(original, name, caller)
        # Some old names are only there for programs that were linked against them.
        if status == MISSING:
            return "skipped", None
        code, got = run(rebuilt, name, caller)
        if status == code == 0 and want == got:
            return "same", None
        a, b = next(((a, b) for a, b in zip(want.splitlines(), got.splitlines()) if a != b), (want[:100], got[:100]))
        return "different", f"DIFFERENT {name}: was {a}, now {b.split('] ')[-1]}"

    counts = Counter()
    with ThreadPoolExecutor(8) as pool:
        for verdict, message in pool.map(pair, names):
            counts[verdict] += 1
            if message:
                print(message)
    print(f"{counts['same']} functions the same, {counts['different']} different, {counts['skipped']} skipped")
    return 1 if counts["different"] or not counts["same"] else 0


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
    listed = subprocess.run(["nm", "-D", "--defined-only", original], capture_output=True, text=True, check=True).stdout
    names = sorted({n for n in (line.split()[-1].split("@")[0] for line in listed.splitlines()) if signature(n) or n in COMPLEX})
    with tempfile.TemporaryDirectory() as place:
        source, rebuilt, caller = os.path.join(place, "libm.c"), os.path.join(place, "libm.so"), os.path.join(place, "caller")
        with open(caller + ".c", "w") as out:
            out.write(CALLER)
        subprocess.run(["gcc", "-O1", f"-DMISSING={MISSING}", "-o", caller, caller + ".c", "-ldl"], check=True)
        with open(source, "w") as out:
            subprocess.run([tool, "unit", original], stdout=out, check=True)
        subprocess.run(["gcc", *FLAGS, "-o", rebuilt, source], check=True)
        return compare(original, rebuilt, names, caller)


if __name__ == "__main__":
    sys.exit(main())
