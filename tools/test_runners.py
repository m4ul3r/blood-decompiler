"""Regression tests for interrupted native and Thumb comparisons, and for results that get lost."""
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

if __package__:
    from . import roundtrip, thumb_calls
else:
    import roundtrip
    import thumb_calls


def builds(arch):
    """Whether a compiler here can make a library for `arch`. Many systems know `gcc -m32`, but not the headers and libraries for it."""
    compiler = roundtrip.TARGETS[arch]().compiler("gcc")
    if not shutil.which(compiler[0]):
        return False
    with tempfile.TemporaryDirectory() as work:
        return not subprocess.run([*compiler, "-shared", "-fPIC", "-x", "c", "-", "-o", f"{work}/a.so"], input="#include <errno.h>\n",
                                  capture_output=True, text=True).returncode


class NativeTests(unittest.TestCase):
    def compare(self, original, rebuilt):
        return roundtrip.isolated(SimpleNamespace(f=original), SimpleNamespace(f=rebuilt),
                                  ("f", "i32", []), None, roundtrip.Trials(2, 1, None))

    def test_only_completed_comparisons_are_same(self):
        self.assertEqual(self.compare(lambda: 7, lambda: 7), ("", 4, 0))
        for code in (0, 9):
            with self.subTest(code=code):
                def leave(): return os._exit(code)
                self.assertEqual(self.compare(leave, lambda: 7), (roundtrip.NOTHING, 2, 2))
                message, calls, skipped = self.compare(lambda: 7, leave)
                self.assertIn(f"left the process (exit {code})", message)
                self.assertEqual((calls, skipped), (2, 0))

    def test_original_exit_skips_only_that_input(self):
        trials = roundtrip.Trials(2, 1, None)
        first = roundtrip.number(trials.random("f"), "i32")

        def original(x):
            if x == first: os._exit(0)
            return x

        result = roundtrip.isolated(SimpleNamespace(f=original), SimpleNamespace(f=lambda x: x + 1),
                                    ("f", "i32", ["i32"]), None, trials)
        self.assertIn("decompiled gives", result[0])
        self.assertEqual(result[1:], (3, 1))

    def test_signals_and_python_errors(self):
        def crash(): os.kill(os.getpid(), signal.SIGKILL)
        def error(): raise ValueError("bad call")
        self.assertEqual(self.compare(crash, lambda: 0), (roundtrip.NOTHING, 2, 2))
        self.assertEqual(self.compare(lambda: 0, crash), ("f: crashed with SIGKILL", 2, 0))
        self.assertEqual(self.compare(error, lambda: 0), ("raised ValueError: bad call", 1, 0))


class LostResultTests(unittest.TestCase):
    ORIGINAL = """#include <stdint.h>
//@ f64 number f64
double number(double x) { return x * 3; }
//@ f32 small f32
float small(float x) { return x * 3; }
//@ i32 word i32
int32_t word(int32_t x) { return x * 3; }
//@ i64 half i64
int64_t half(int64_t x) { return x * 3; }
//@ i32 cut i32
int32_t cut(int32_t x) { return x * 3; }
//@ f64 other_kind f64
double other_kind(double x) { return x * 3; }
//@ i32 zero i32
int32_t zero(int32_t x) { return 0; }
//@ u64 widens u32
uint64_t widens(uint32_t x) { return x; }
//@ i64 signs i32
int64_t signs(int32_t x) { return x; }
//@ u64 loaded i64*
uint64_t loaded(int64_t *p) { int64_t x = p[1]; p[2] = x * 3; return (uint32_t)x; }
//@ i32 extended i32
int32_t extended(int32_t x) { return (int8_t)x; }
//@ i32 fills u8* u8*
int32_t fills(uint8_t *a, const uint8_t *b) { char t[32]; for (int i = 0; i < 32; i++) t[i] = b[i]; for (int i = 0; i < 32; i++) a[i] = t[31 - i]; return 0; }
//@ void nothing i32 i32*
void nothing(int32_t x, int32_t *p) { *p += x; }
"""
    # As if decompiled. The calculations are still there, so the results would be in their registers.
    REBUILT = """#include <stdint.h>
void number(double x) {
    *(volatile double *)&x = x * 3;
}
void small(float x) {
    *(volatile float *)&x = x * 3;
}
void word(int32_t x) {
    *(volatile int32_t *)&x = x * 3;
}
int32_t half(int64_t x) {
    return x * 3;
}
int8_t cut(int32_t x) {
    return x * 3;
}
int64_t other_kind(double x) {
    *(volatile double *)&x = x * 3;
    return 1;
}
void zero(int32_t x) {
}
int32_t widens(uint32_t x) {
    return x;
}
int32_t signs(int32_t x) {
    return x;
}
int32_t loaded(int64_t *p) {
    int64_t x = p[1];
    p[2] = x * 3;
    return x;
}
int8_t extended(int32_t x) {
    return x;
}
void fills(uint8_t *a, const uint8_t *b) {
    char t[32];
    for (int i = 0; i < 32; i++) t[i] = b[i];
    for (int i = 0; i < 32; i++) a[i] = t[31 - i];
}
void nothing(int32_t x, int32_t *p) {
    *p += x;
}
"""
    # The second register of a pair. A division leaves the remainder in it on x86-64.
    PAIRS = """#include <stdint.h>
struct words { int64_t a, b; };
struct numbers { double a, b; };
#ifndef OUTSIDE
__attribute__((noinline)) struct words divide(int64_t a, int64_t b) { b = (b & 255) + 1; return (struct words){ a / b, a % b }; }
__attribute__((noinline)) struct numbers around(double a) { return (struct numbers){ a + 1, a - 1 }; }
#else
//@outside
struct words divide(int64_t a, int64_t b);
struct numbers around(double a);
//@ void uses_words i64 i64 i64*
void uses_words(int64_t a, int64_t b, int64_t *p) { struct words t = divide(a, b); p[0] = t.a; p[1] = t.b; }
//@ void uses_numbers i32 f64*
void uses_numbers(int32_t a, double *p) { struct numbers t = around((int16_t)a); p[0] = t.a; p[1] = t.b; }
#endif
"""
    REBUILT_PAIRS = """#include <stdint.h>
int64_t divide(int64_t a, int64_t b) {
    return a / ((b & 255) + 1);
}
double around(double a) {
    return a + 1;
}
"""

    def outcomes(self, arch, original, rebuilt):
        """What becomes of each function if the text `rebuilt` stands for the decompiled `original`."""
        target = roundtrip.TARGETS[arch]()
        emulator = getattr(target, "emulator", None)
        if not builds(arch) or emulator and not shutil.which(emulator):
            self.skipTest(f"no compiler or emulator for {arch}")
        with tempfile.TemporaryDirectory() as folder:
            place = Path(folder)
            (place / "made").mkdir()
            (place / "lost.c").write_text(original)
            (place / "made/lost.c").write_text(rebuilt)
            subprocess.run([sys.executable, roundtrip.__file__, "--tool-is-source", "--arch", arch, "--builds", "gcc -O1", "--trials", "40",
                            "--report", place / "report", place / "made", place / "lost.c"], capture_output=True, text=True)
            return {name: outcome for name, (outcome, _) in json.loads((place / "report").read_text())[0]["functions"].items()}

    def test_what_the_text_does_not_return_is_wrong(self):
        for arch in roundtrip.TARGETS:
            with self.subTest(arch=arch):
                found = self.outcomes(arch, self.ORIGINAL, self.REBUILT)
                self.assertEqual({name for name, outcome in found.items() if outcome == "same"}, {"extended", "nothing"})
                self.assertEqual(len(found), 13)

    def test_the_second_register_of_a_pair(self):
        for arch in ("x86-64", "arm64"):
            with self.subTest(arch=arch):
                self.assertEqual(self.outcomes(arch, self.PAIRS, self.REBUILT_PAIRS), {"uses_words": "WRONG", "uses_numbers": "WRONG"})

    def test_known_losses(self):
        known = self.ORIGINAL + "//@lost word x86-64 gcc -O1 #397\n//@lost nothing x86-64 gcc .*\n//@lost half x86-64 clang .*\n"
        found = self.outcomes("x86-64", known, self.REBUILT.replace("*(volatile int32_t *)&x = x * 3;", 'register int32_t r __asm__("eax") = x * 3; __asm__ volatile("" :: "r"(r));'))
        self.assertEqual((found["word"], found["nothing"], found["half"]), ("lost", "same", "WRONG"))

    def test_known_faults(self):
        original = "//@ i32 right i32\nint right(int a) { return a; }\n//@ i32 wrong i32\nint wrong(int a) { return a; }\n"
        rebuilt = "int right(int a) { return a; }\nint wrong(int a) { return a + 1; }\n"
        for builds, expected in (("gcc -O1", "known"), ("gcc -O2", "WRONG"), ("gcc -O1 #393", "known"), ("gcc -O2 #393", "WRONG")):
            found = self.outcomes("x86-64", f"//@wrong wrong x86-64 {builds}\n" + original, rebuilt)
            self.assertEqual(found, {"right": "same", "wrong": expected})

    def test_lines_for_known_faults_fit_something(self):
        source = "//@ i32 same i32\nint same(int a) { return a; }\n//@only x86-64\n//@ i32 here i32\nint here(int a) { return a; }\n"
        cases = [("//@wrong same x86-64 gcc -O[12]", ""), ("//@wrong here x86-64 .*", ""), ("//@wrong same arm32 clang -O2 -mthumb", ""),
                 ("//@wrong same x86-64 gcc -O1 -march=znver3", ""), ("//@wrong sane x86-64 gcc -O1", "no function of this name"),
                 ("//@lost here arm64 gcc -O1", "no function of this name"), ("//@wrong same x86-64 gcc -O7", "fits no build"),
                 ("//@lost same arm32 gcc -O2", "fits no build"), ("//@wrong same arm23 gcc -O2", "needs a function"), ("//@wrong same x86-64", "needs a function")]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "same.c"
            for line, expected in cases:
                with self.subTest(line=line):
                    path.write_text(source + line + "\n")
                    done = subprocess.run([sys.executable, roundtrip.__file__, "--tool-is-source", "--builds", "gcc -O1,gcc -O1 -march=znver3", "--trials", "2", folder, path],
                                          capture_output=True, text=True)
                    self.assertEqual((done.returncode, expected in done.stderr), (1 if expected else 0, True), done.stderr)
        fixtures = Path(roundtrip.__file__).parent.parent / "tests" / "fixtures"
        for path in fixtures.iterdir():
            if path.suffix == ".c":
                self.assertEqual(roundtrip.dead_lines(str(path), "x86-64", []), [])

    def test_a_long_is_as_wide_as_an_address(self):
        source = """//@ long sums long ulong* i64
#ifdef __SIZEOF_INT128__
//@ u64 wide u64
#endif
//@ u64 other u64
"""
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "long.c"
            path.write_text(source)
            wide, narrow = (roundtrip.read_specs(str(path), arch) for arch in ("arm64", "arm32"))
        self.assertEqual(wide[0], [("sums", "i64", ["i64", "u64*", "i64"]), ("wide", "u64", ["u64"]), ("other", "u64", ["u64"])])
        self.assertEqual(narrow[0], [("sums", "i32", ["i32", "u32*", "i64"]), ("other", "u64", ["u64"])])
        self.assertEqual(narrow[2], ["wide"])

    def test_the_text_is_built_for_the_same_instruction_set(self):
        target = roundtrip.TARGETS["arm32"]()
        for build, mode in (("gcc -O2", "-mthumb"), ("gcc -O2 -marm", "-marm"), ("clang -O2", "-marm"), ("clang -O2 -mthumb", "-mthumb")):
            target.rebuild_like(build)
            self.assertEqual(target.mode, [mode])


class FragmentBindingTests(unittest.TestCase):
    def check_binding(self, target):
        # A different result on each call also catches the two sides sharing one counter.
        with tempfile.TemporaryDirectory() as work:
            source = Path(work) / "collisions.c"
            source.write_text("""
static int counter;
int getpid(void) { return --counter; }
int correct(int x) { return getpid() + x; }
int incorrect(int x) { return getpid() + x; }
""")
            trials = roundtrip.Trials(5, 1, target.nan)
            target.prepare(None, work, {}, trials)
            original = str(source.with_suffix(".so"))
            roundtrip.build_readable(target, source, "gcc -O0", original)

            def fragment(name):
                op = "+" if name == "correct" else "-"
                return f"extern int getpid(void);\nint {name}(int x) {{\n    return x {op} getpid();\n}}\n"

            specs = [(name, "i32", ["i32"]) for name in ("correct", "incorrect")]
            _, _, results, compared = roundtrip.compare_readable(
                target, None, original, specs, trials, work + "/one", "bindings", False, fragment)
            self.assertEqual(compared, {"correct", "incorrect"})
            self.assertEqual(results["correct"], ("same", ""))
            self.assertEqual(results["incorrect"][0], "WRONG")
            self.assertIn("decompiled gives", results["incorrect"][1])

    def test_a_function_of_the_twin_is_not_the_rebuilt_one(self):
        with tempfile.TemporaryDirectory() as work:
            source = Path(work) / "twin.c"
            source.write_text("int helper(int x) { return x + 1; }\nint wanted(int x) { return helper(x); }\n")
            target, trials = roundtrip.Native(), roundtrip.Trials(5, 1, roundtrip.Native.nan)
            target.prepare(None, work, {}, trials)
            original = str(source.with_suffix(".so"))
            roundtrip.build_readable(target, source, "gcc -O0", original)
            _, _, results, compared = roundtrip.compare_readable(
                target, None, original, [("wanted", "i32", ["i32"])], trials, work + "/one", "twin", False,
                lambda name: "extern int helper(int);\nint other(int x) {\n    return helper(x);\n}\n")
            self.assertEqual((results["wanted"], compared), (("WRONG", "wanted: the rebuilt library lacks it"), set()))

    def test_native_twin_precedes_libc(self):
        self.check_binding(roundtrip.Native())

    @unittest.skipUnless(shutil.which("aarch64-linux-gnu-gcc") and shutil.which("qemu-aarch64"),
                         "requires the AArch64 compiler and QEMU")
    def test_guest_twin_precedes_libc(self):
        self.check_binding(roundtrip.TARGETS["arm64"]())


class LoadingTests(unittest.TestCase):
    # Room for such variables runs out after a few libraries that one process loads.
    THREAD = '__thread char room[%d] __attribute__((tls_model("initial-exec")));\nint f(int x) {\n    room[1] = x;\n    return room[1] + x;\n}\n'

    def test_many_libraries_with_thread_variables(self):
        target, trials = roundtrip.Native(), roundtrip.Trials(2, 1, roundtrip.Native.nan)
        spec = ("f", "i32", ["i32"])
        with tempfile.TemporaryDirectory() as work:
            source, library = Path(work) / "f.c", Path(work) / "f.so"
            source.write_text(self.THREAD % 400)
            subprocess.run(["gcc", "-shared", "-fPIC", "-o", library, source], check=True)
            for k in range(16):
                pair = [shutil.copy(library, f"{work}/{version}{k}.so") for version in ("original", "rebuilt")]
                if k % 2:
                    self.assertEqual(target.compare_one(*pair, spec, None, trials), "")
                else:
                    self.assertEqual(target.compare(None, *pair, [spec], {}, trials, {}), ({"f": ""}, {"calls": 4, "skipped": 0}))

    def test_a_library_that_does_not_load_is_an_error_of_the_run(self):
        for arch in ("x86-64", "i386"):
            with self.subTest(arch=arch), tempfile.TemporaryDirectory() as folder:
                if not builds(arch):
                    self.skipTest(f"no compiler for {arch}")
                place = Path(folder)
                (place / "made").mkdir()
                (place / "f.c").write_text("//@ i32 f i32\nint f(int x) { return 2 * x; }\n//@ i32 g i32\nint g(int x) { return x; }\n")
                (place / "made/f.c").write_text(self.THREAD % (1 << 24) + "int g(int x) {\n    return x;\n}\n")
                (place / "good.c").write_text("//@ i32 h i32\nint h(int x) { return x; }\n")
                done = subprocess.run([sys.executable, roundtrip.__file__, "--tool-is-source", "--arch", arch, "--builds", "gcc -O1", "--trials", "4",
                                       "--report", place / "report", place / "made", place / "f.c", place / "good.c"], capture_output=True, text=True)
                self.assertEqual(done.returncode, 1)
                self.assertRegex(done.stdout, r"total +1 same +0 partial +0 WRONG")
                self.assertRegex(done.stderr, r"\Aerror: \[gcc -O1, f\.c\] was not compared: the rebuilt library does not load: .*\n\Z")
                self.assertFalse((place / "report").exists())

    def test_a_library_that_leaves_the_process_is_an_error_of_the_run(self):
        with tempfile.TemporaryDirectory() as folder:
            place = Path(folder)
            (place / "made").mkdir()
            (place / "f.c").write_text("//@ i32 f i32\nint f(int x) { return x; }\n")
            (place / "made/f.c").write_text("#include <stdlib.h>\n__attribute__((constructor)) static void leave(void) {\n    exit(0);\n}\nint f(int x) {\n    return x;\n}\n")
            done = subprocess.run([sys.executable, roundtrip.__file__, "--tool-is-source", "--builds", "gcc -O1", "--trials", "4",
                                   "--report", place / "report", place / "made", place / "f.c"], capture_output=True, text=True)
            self.assertEqual((done.returncode, done.stderr),
                             (1, "error: [gcc -O1, f.c] was not compared: the process that loads the libraries ended without a result\n"))
            self.assertFalse((place / "report").exists())


class RebuildTests(unittest.TestCase):
    ORIGINAL = """#include <stdint.h>
int note(int x) { return x * 3; }
int sub(int a, int b) { return a - b; }
int ordered(int x) { int before = note(x); return sub(x + 1, before); }
int narrow(uint8_t a, int16_t b, double c) { return a * 100 + b * 3 + (c > 1); }
"""
    # GCC takes the last argument first here, and Clang the first one.
    TEXTS = {
        "ordered": "extern int note(int), sub(int, int);\nint32_t ordered(int32_t a1) {\n    return sub(a1, note(a1++));\n}\n",
        "narrow": "int32_t narrow(uint8_t a1, int16_t a2, double x1) {\n    return a1 * 100 + a2 * 3 + (x1 > 1);\n}\n",
    }

    def test_clang_shows_an_order_that_c_leaves_open(self):
        specs = [("ordered", "i32", ["i32"]), ("narrow", "i32", ["u64", "i64", "f64"])]
        for compiler, wanted in (("gcc", "same"), ("clang", "WRONG")):
            with self.subTest(compiler=compiler), tempfile.TemporaryDirectory() as work:
                source = Path(work) / "order.c"
                source.write_text(self.ORIGINAL)
                target, trials = roundtrip.Native(), roundtrip.Trials(20, 1, roundtrip.Native.nan)
                target.rebuild = compiler
                target.prepare(None, work, {}, trials)
                original = str(source.with_suffix(".so"))
                roundtrip.build_readable(target, source, "gcc -O1", original)
                _, _, results, _ = roundtrip.compare_readable(target, None, original, specs, trials, work + "/one", "order", False,
                                                              lambda name: "#include <stdint.h>\n// Function: " + name + " @ 0x0\n" + self.TEXTS[name])
                self.assertEqual({name: outcome for name, (outcome, _) in results.items()}, {"ordered": wanted, "narrow": "same"})

    @unittest.skipUnless(shutil.which("arm-linux-gnueabihf-gcc") and shutil.which("qemu-arm"), "requires the ARM compiler and QEMU")
    def test_a_word_becomes_a_bool_as_a_whole(self):
        with tempfile.TemporaryDirectory() as work:
            source = Path(work) / "word.c"
            source.write_text("int is_set(int x) { return x != 0; }\n")
            target, trials = roundtrip.TARGETS["arm32"](), roundtrip.Trials(100, 1, roundtrip.Arm.nan)
            target.prepare(None, work, {}, trials)
            original = str(source.with_suffix(".so"))
            roundtrip.build_readable(target, source, "gcc -O1", original)
            _, _, results, _ = roundtrip.compare_readable(target, None, original, [("is_set", "i32", ["i32"])], trials, work + "/one", "word", False,
                                                          lambda name: "#include <stdint.h>\n#include <stdbool.h>\n// Function: is_set @ 0x0\nbool is_set(bool a1) {\n    return a1;\n}\n")
            self.assertEqual(results["is_set"], ("same", ""))


class ThumbTests(unittest.TestCase):
    def execute(self, program, results=None):
        # Exercise real pipe contents and exit statuses without a cross compiler or QEMU.
        return thumb_calls.run_program([sys.executable, "-c", program], ".", ["f0", "f1", "f2"],
                                       {} if results is None else results)

    def test_complete_and_uncompiled(self):
        results = self.execute(r'print("0 runs\n0 same\n2 runs\n2 arguments")', {"f1": "do not compile"})
        self.assertEqual(results, {"f0": "same", "f1": "do not compile", "f2": "arguments"})

    def test_empty_partial_and_misordered_reports(self):
        for output in ("", "0 runs\n0 same\n", "0 runs\n0 same\n2 runs\n2 same\n",
                       "0 runs\n1 same\n", "0 runs\n0 same\n0 runs\n0 same\n", "0 runs\n0 unknown\n"):
            with self.subTest(output=output), self.assertRaisesRegex(RuntimeError, "f[01]"):
                self.execute(f"import sys; sys.stdout.write({output!r})")

    def test_function_that_leaves_the_program(self):
        results = self.execute(r'''
import sys
if sys.argv[1] == "0": print("0 runs\n0 same\n1 runs")
if sys.argv[1] == "2": print("2 runs\n2 same")
''')
        self.assertEqual(results, {"f0": "same", "f1": "left", "f2": "same"})

    def test_nonzero_even_after_all_results(self):
        rows = "".join(f"{k} runs\n{k} same\n" for k in range(3))
        for output in ("", rows):
            with self.subTest(output=output), self.assertRaisesRegex(RuntimeError, "exited 7"):
                self.execute(f"import sys; sys.stdout.write({output!r}); sys.exit(7)")

    def test_crash_must_be_during_a_call(self):
        with self.assertRaisesRegex(RuntimeError, "f1"):
            self.execute(r'import os, signal; print("0 runs\n0 same", flush=True); os.kill(os.getpid(), signal.SIGKILL)')
        results = self.execute(r'''
import os, signal, sys
if sys.argv[1] == "0":
    print("0 runs\n0 same\n1 runs", flush=True)
    os.kill(os.getpid(), signal.SIGKILL)
if sys.argv[1] == "2":
    print("2 runs\n2 memory")
''')
        self.assertEqual(results, {"f0": "same", "f1": "crash", "f2": "memory"})


if __name__ == "__main__":
    unittest.main()
