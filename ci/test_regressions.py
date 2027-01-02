import os
import pathlib
import subprocess
import sys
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


class IndexVersion(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.repo = pathlib.Path(work.name) / "repo"
        self.source = self.repo / "src/project/index.blood"
        self.source.parent.mkdir(parents=True)
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_SYSTEM=os.devnull,
                        GIT_AUTHOR_NAME="Test", GIT_AUTHOR_EMAIL="test@example.com",
                        GIT_COMMITTER_NAME="Test", GIT_COMMITTER_EMAIL="test@example.com")
        self.git("init", "-q", "-b", "main")
        self.change("initial", 24)
        self.git("branch", "work")

    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self.repo, env=self.env, text=True,
                                       stderr=subprocess.STDOUT).strip()

    def change(self, message, value):
        # Distinct messages keep two identical edits from becoming the same commit.
        self.source.write_text(f"priv const INDEX_VERSION: i64 = {value}\n")
        self.git("add", self.source.relative_to(self.repo))
        self.git("commit", "-qm", message)
        return self.git("rev-parse", "HEAD")

    def check(self, base, *candidate, error=None, cwd=None):
        done = subprocess.run([sys.executable, regressions.__file__, "index-version", base, *candidate],
                              cwd=cwd or self.repo, env=self.env, capture_output=True, text=True)
        output = done.stdout + done.stderr
        self.assertEqual(done.returncode, int(error is not None), output)
        if error is not None:
            self.assertIn(error, output)
        return output

    def test_identical_bumps_still_clash_after_updating_the_branch(self):
        self.git("switch", "-q", "work")
        bump = self.change("change the schedule", 25)
        self.check("main")
        self.git("switch", "-q", "main")
        self.change("change the study pack", 25)
        self.check("main", "work", error="Raise INDEX_VERSION to 26")
        self.git("switch", "-q", "work")
        self.git("merge", "-q", "--no-ff", "--no-edit", "main")
        # There is no longer a difference at the version line. CI sees the merge with main first.
        self.git("switch", "-q", "main")
        self.git("merge", "-q", "--no-ff", "--no-edit", "work")
        self.assertIn(bump[:8], self.check("HEAD^1", error="Raise INDEX_VERSION to 26"))
        self.git("switch", "-q", "work")
        self.change("renumber the schedule", 26)
        self.check("main^1")

    def test_inheriting_the_base_version_is_not_a_bump(self):
        self.change("change the study pack", 25)
        self.git("switch", "-q", "work")
        self.git("commit", "--allow-empty", "-qm", "unrelated work")
        self.git("merge", "-q", "--no-ff", "--no-edit", "main")
        self.change("explain the version", "25 // study pack")
        self.check("main")

    def test_a_stacked_branch_is_compared_with_its_own_base(self):
        self.git("switch", "-q", "work")
        self.change("lower change", 25)
        self.git("switch", "-qc", "upper")
        self.change("upper change", 26)
        self.change("explain the change", "26 // schedule")
        self.check("work")
        self.git("switch", "-q", "work")
        self.change("lower change renumbered", 26)
        self.check("main", "upper")
        self.check("work", "upper", error="Raise INDEX_VERSION to 27")

    def test_a_merge_can_itself_choose_a_number(self):
        self.change("new layout on main", 25)
        self.git("switch", "-q", "work")
        self.git("merge", "-q", "--no-ff", "--no-commit", "main")
        bump = self.change("resolve the merge with a third number", 26)
        self.check("main")
        self.git("switch", "-q", "main")
        self.change("another layout", 26)
        self.assertIn(bump[:8], self.check("main", "work", error="Raise INDEX_VERSION to 27"))

    def test_moving_the_file_does_not_hide_an_earlier_bump(self):
        self.git("switch", "-q", "work")
        current = self.source
        self.source = self.repo / "project_index.blood"
        self.git("mv", "src/project/index.blood", "project_index.blood")
        self.git("commit", "-qm", "move the file")
        self.check("main")
        bump = self.change("change the layout at the old path", 25)
        self.source = current
        self.source.parent.mkdir(parents=True, exist_ok=True)
        self.git("mv", "project_index.blood", "src/project/index.blood")
        self.git("commit", "-qm", "move it back")
        self.git("switch", "-q", "main")
        self.change("independent layout", 25)
        self.assertIn(bump[:8], self.check("main", "work", error="Raise INDEX_VERSION to 26"))

    def test_reverting_the_number_does_not_prove_the_layout_was_reverted(self):
        self.git("switch", "-q", "work")
        self.change("change the layout", 25)
        self.change("restore the old number", 24)
        self.check("main", error="Raise INDEX_VERSION to 25")

    def test_resolving_a_merge_with_an_older_version_fails(self):
        self.change("new layout", 25)
        self.git("switch", "-q", "work")
        self.git("merge", "-q", "--no-ff", "--no-edit", "-s", "ours", "main")
        self.check("main", error="backwards from 25 to 24")

    def test_missing_or_ambiguous_version_is_not_a_pass(self):
        for value in ("25 + 1", "25\npriv const INDEX_VERSION: i64 = 26", "OTHER"):
            self.change("unreadable", value)
            self.check("work", error="expected one decimal INDEX_VERSION")
        self.change("restore the old number", 24)
        self.check("work", error="expected one decimal INDEX_VERSION")
        self.check("not-a-revision", error="not-a-revision")

    def test_a_shallow_checkout_cannot_prove_the_number_was_inherited(self):
        self.change("another layout", 25)
        shallow = self.repo.parent / "shallow"
        self.git("clone", "-q", "--depth=1", self.repo.as_uri(), str(shallow))
        self.check("HEAD", cwd=shallow, error="fetch-depth: 0")


def load_tests(loader, tests, pattern):
    # Collect both suites in one invocation. A branch with no tools tests must
    # still exercise the gates above, and failures in either suite stop CI.
    tools = str(pathlib.Path(__file__).resolve().parents[1] / "tools")
    tests.addTests(loader.discover(tools, pattern="test_*.py", top_level_dir=tools))
    return tests


if __name__ == "__main__":
    unittest.main()
