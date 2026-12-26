"""Regression tests for interrupted native and Thumb comparisons."""
import os
import shutil
import signal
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


class NativeTests(unittest.TestCase):
    def compare(self, original, rebuilt):
        return roundtrip.isolated(SimpleNamespace(f=original), SimpleNamespace(f=rebuilt),
                                  ("f", "i32", []), roundtrip.Trials(2, 1, None))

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
                                    ("f", "i32", ["i32"]), trials)
        self.assertIn("decompiled gives", result[0])
        self.assertEqual(result[1:], (3, 1))

    def test_signals_and_python_errors(self):
        def crash(): os.kill(os.getpid(), signal.SIGKILL)
        def error(): raise ValueError("bad call")
        self.assertEqual(self.compare(crash, lambda: 0), (roundtrip.NOTHING, 2, 2))
        self.assertEqual(self.compare(lambda: 0, crash), ("f: crashed with SIGKILL", 2, 0))
        self.assertEqual(self.compare(error, lambda: 0), ("raised ValueError: bad call", 1, 0))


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

    def test_native_twin_precedes_libc(self):
        self.check_binding(roundtrip.Native())

    @unittest.skipUnless(shutil.which("aarch64-linux-gnu-gcc") and shutil.which("qemu-aarch64"),
                         "requires the AArch64 compiler and QEMU")
    def test_guest_twin_precedes_libc(self):
        self.check_binding(roundtrip.TARGETS["arm64"]())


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
