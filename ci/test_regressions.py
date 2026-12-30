import json
import pathlib
import tempfile
import unittest

import regressions


class Regressions(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.base = pathlib.Path(work.name) / "base"
        self.head = pathlib.Path(work.name) / "head"
        for directory in self.base, self.head:
            directory.mkdir()

    def test_only_new_warnings_fail(self):
        for directory in self.base, self.head:
            (directory / "package.blood").write_text('Package { name: "sample" }\n')
        # An unused local makes both lints exit 1. Discarding a pure result is advice only.
        original = 'priv fn answer() -> u8 { 42 }\npub fn main() -> u8 { let unused: u8 = 1; answer(); 0 }\n'
        (self.base / "main.blood").write_text(original)
        (self.head / "main.blood").write_text("\n" + original)
        self.assertFalse(regressions.compare_lint(self.base, self.head))
        (self.head / "main.blood").write_text(original.replace("answer();", "answer(); answer();"))
        self.assertFalse(regressions.compare_lint(self.base, self.head))
        (self.head / "main.blood").write_text(original.replace("answer();", "let another: u8 = 2; answer();"))
        self.assertTrue(regressions.compare_lint(self.base, self.head))

    def test_findings_of_another_blood_version_are_not_compared(self):
        for directory, version in (self.base, "0.0.23"), (self.head, "0.0.25"):
            (directory / "package.blood").write_text(f'Package {{\n    name: "sample"\n    toolchain: "{version}"\n}}\n')
        (self.base / "main.blood").write_text("pub fn main() -> u8 { 0 }\n")
        (self.head / "main.blood").write_text("pub fn main() -> u8 { let unused: u8 = 1; 0 }\n")
        self.assertFalse(regressions.compare_lint(self.base, self.head))

    def test_compiler_rejection_is_not_a_lint_verdict(self):
        (self.base / "package.blood").write_text('Package { name: "sample" }\n')
        (self.base / "main.blood").write_text('pub fn main() -> u8 { missing_function() }\n')
        with self.assertRaisesRegex(SystemExit, "missing_function"):
            regressions.lint(self.base)

    def test_cached_verdict_must_cover_each_case_and_be_reusable(self):
        pin = regressions.pin(pathlib.Path(__file__).resolve().parents[1])
        (self.head / "package.blood").write_text(f'Package {{\n    name: "sample"\n    toolchain: "{pin}"\n}}\n')
        source = self.head / "main.blood"
        program = 'fn increment(n: u64) -> u64 { n + 1 }\ntest "increases" (seed: u64) { assert increment(seed) > seed }\n'
        source.write_text(program)
        for _ in range(2):
            report = json.loads(regressions.blood(self.head, "test", "--json", capture_output=True, check=True).stdout)
            regressions.check_tests(report)
        test, = report["choices"]
        self.assertTrue(test["cached"])
        test["observation"]["ran"] -= 1
        with self.assertRaisesRegex(SystemExit, "increases: incomplete"):
            regressions.check_tests(report)
        test["observation"]["ran"] += 1
        test["tier"] = "HostEffectful"
        with self.assertRaisesRegex(SystemExit, "increases: reused"):
            regressions.check_tests(report)

        # The test itself hasn't changed, but the code it calls has.
        source.write_text(program.replace("n + 1", "n"))
        failed = regressions.blood(self.head, "test", "--json", capture_output=True)
        self.assertNotEqual(failed.returncode, 0)
        failure, = json.loads(failed.stdout)["choices"]
        self.assertFalse(failure["cached"])
        self.assertEqual(failure["observation"]["stop"], "Failed")

    def test_one_fix_does_not_excuse_a_new_wrong_function(self):
        source = self.base.parent / "calls.c"
        text = """//@ i32 first i32
int first(int n) { return n & 7; }
//@ i32 second i32
int second(int n) { return n & 3; }
"""
        source.write_text(text)
        args = [source, "--tool-is-source", "--builds", "gcc -O1", "--trials", "3"]
        (self.base / source.name).write_text(text.replace("n & 7", "-1"))
        (self.head / source.name).write_text(text.replace("n & 7", "-2"))
        self.assertFalse(regressions.compare_roundtrip(self.base, self.head, *args))
        (self.head / source.name).write_text(text.replace("n & 3", "-1"))
        self.assertTrue(regressions.compare_roundtrip(self.base, self.head, *args))
        (self.base / source.name).write_text(text.replace("n & 7", "-1").replace("n & 3", "-1"))
        (self.head / source.name).write_text(text)
        self.assertFalse(regressions.compare_roundtrip(self.base, self.head, *args))


def load_tests(loader, tests, pattern):
    # Collect both suites in one invocation. A branch with no tools tests must
    # still exercise the gates above, and failures in either suite stop CI.
    tools = str(pathlib.Path(__file__).resolve().parents[1] / "tools")
    tests.addTests(loader.discover(tools, pattern="test_*.py", top_level_dir=tools))
    return tests


if __name__ == "__main__":
    # Expected negative controls print warnings and Actions notices. Show them only if the test fails.
    unittest.main(buffer=True)
