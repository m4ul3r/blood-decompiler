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

    def test_moved_advice_and_another_of_the_same_kind(self):
        for directory in self.base, self.head:
            (directory / "package.blood").write_text('Package { name: "sample" }\n')
        # An unused local makes both lints exit 1. Discarding a pure result is advice only.
        original = 'priv fn answer() -> u8 { 42 }\npub fn main() -> u8 { let unused: u8 = 1; answer(); 0 }\n'
        (self.base / "main.blood").write_text(original)
        (self.head / "main.blood").write_text("\n" + original)
        self.assertFalse(regressions.compare_lint(self.base, self.head))
        (self.head / "main.blood").write_text(original.replace("answer();", "answer(); answer();"))
        self.assertTrue(regressions.compare_lint(self.base, self.head))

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


if __name__ == "__main__":
    unittest.main()
