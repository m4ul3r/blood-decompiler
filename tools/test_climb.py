"""Exercise the scorer with small, trusted native libraries and controlled fragment output."""
import json
import platform
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import climb
import roundtrip


@unittest.skipUnless(platform.machine() in ("x86_64", "AMD64") and shutil.which("gcc"), "requires native x86-64 gcc")
class Climb(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.source = self.root / "tests" / "sample.c"
        self.source.parent.mkdir()
        self.source.write_text("""//@ i32 answer i32
#ifndef STEP
#define STEP 1
#endif
int answer(int x) { return x + STEP; }
int other(int x) { return x + 2; }
""")
        self.trials = roundtrip.Trials(4, 1, roundtrip.Native.nan)
        self.target = roundtrip.Native()
        self.target.prepare(None, str(self.root), {}, self.trials)
        self.specs = roundtrip.read_specs(str(self.source), "x86-64")[0]
        self.good = self.tool("good", "return ADD(a1);")

    def script(self, name, text):
        file = self.root / name
        file.write_text("#!/bin/sh\nset -eu\n" + text)
        file.chmod(0o755)
        return str(file)

    def tool(self, name, body, note=""):
        # The named request always gives the right answer. Whole-file output uses a preamble,
        # a renamed definition, and the original name on an unrelated entry.
        return self.script(name, f'''case "$1" in funcs) exit 0;; unit) exit 1;; esac
answer=$(nm -D "$3" | awk '$3 == "answer" {{print $1}}')
other=$(nm -D "$3" | awk '$3 == "other" {{print $1}}')
echo '#include <stdint.h>'
if [ "$#" = 4 ]; then
    echo "// Function: answer @ 0x$answer"
    echo 'int32_t answer(int32_t a1) {{'
    echo '    return a1 + 1;'
    echo '}}'
    exit
fi
cat <<EOF
#define ADD(x) ((x) + 1)
#define UNDEFINED 0
// Function: answer @ 0x$other
int32_t answer(int32_t a1) {{
    return a1 + 2;
}}
// Function: renamed @ 0x$answer
{note}int32_t renamed(int32_t a1) {{
    {body}
}}
EOF
''')

    def compare(self, tool, compiler="gcc"):
        path = str(self.root / "original.so")
        label, (new, old) = climb.measure(dict(label="sample", source=str(self.source), specs=self.specs, path=path,
            debug=path + ".dbg", build=compiler + " -O0", target=self.target, trials=self.trials,
            sources=climb.Sources([]), graphs=False, tools=[tool, self.good]))
        new, old = {label: new}, {label: old}
        changed = climb.changes(new, old)
        # A loaded runner can delay an otherwise fast fixture. Give the timing gate
        # the same independent measurements as the CLI, not an assertion failure.
        def retime(program):
            self.assertEqual(program, label)
            return [min(climb.run_tool(binary, path)[3] for _ in range(2)) for binary in (self.good, tool)]

        failures = climb.gates(new, old, changed, retime)
        return new[label], climb.totals(new), climb.totals(old), changed, failures

    def test_whole_definition_not_named_output(self):
        bad = self.tool("bad", "return ADD(a1) + 2;")
        counts, _, _ = roundtrip.check_readable(self.target, bad, str(self.source), self.specs, "gcc -O0", self.trials, str(self.root), False)
        self.assertEqual(counts["same"], 1)
        run, new, old, changed, failures = self.compare(bad)
        self.assertEqual((old["clean"], old["verified_clean"], old["static_clean"]), (2, 1, 1))
        self.assertEqual((new["behavior_compared"], new["behavior_eligible"], new["behavior_coverage"]), (1, 2, 0.5))
        self.assertEqual({f["name"]: f["behavior"] for f in run["functions"].values()}, {"answer": "WRONG", "other": "unchecked"})
        self.assertEqual((new["clean"], new["verified_clean"], new["static_clean"]), (1, 0, 1))
        self.assertEqual(changed["new_wrong"], changed["lost_clean"])
        self.assertTrue(any("more WRONG" in reason for reason in failures))

    def test_identical_body_does_not_hide_a_preamble_change(self):
        bad = self.script("macro", f'"{self.good}" "$@" | sed \'/^#define ADD/s/+ 1/+ 2/\'\n')
        _, new, old, changed, _ = self.compare(bad)
        self.assertEqual((old["wrong"], new["wrong"], len(changed["new_wrong"])), (0, 1, 1))

    def test_identical_fragment_can_use_different_unit_helpers(self):
        fragment = self.tool("fragment", "extern int adjust(int); return adjust(a1);")

        def with_helper(name, step):
            return self.script(name, f'''if [ "$1" != unit ]; then exec "{fragment}" "$@"; fi
cat <<EOF
static inline int adjust(int x) {{ return x + {step}; }}

int answer(int x);

int answer(int x) {{
    return adjust(x);
}}
EOF
''')

        self.good = with_helper("old", 1)
        _, new, old, changed, _ = self.compare(with_helper("new", 2))
        self.assertEqual((old["verified_clean"], new["wrong"], len(changed["new_wrong"])), (1, 1, 1))

    def test_unavailable_is_not_a_match(self):
        tool = self.tool("unavailable", "extern int32_t absent(void); return absent();")
        run, new, old, changed, failures = self.compare(tool)
        self.assertEqual(old["clean"], new["clean"])
        self.assertEqual((new["verified_clean"], new["static_clean"], new["behavior_compared"]), (0, 2, 0))
        self.assertIn("absent", next(iter(run["behavior"].values()))["message"])
        self.assertEqual(len(changed["new_unchecked"]), 1)
        self.assertTrue(any("comparisons lost" in reason for reason in failures))

    def test_missing_output_and_partial_results(self):
        absent = self.script("absent", "exit 0\n")
        run, total, _, changed, failures = self.compare(absent)
        self.assertEqual(next(iter(run["behavior"].values()))["outcome"], "unchecked")
        self.assertEqual((total["analysis_failures"], len(changed["new_unchecked"])), (1, 1))
        self.assertTrue(failures)
        partial = self.tool("partial", "return a1;", "// Note: incomplete\n")
        _, total, _, changed, failures = self.compare(partial)
        self.assertEqual((total["wrong"], len(changed["new_partial"]), len(changed["new_unchecked"])), (0, 1, 0))
        self.assertTrue(any("became partial" in reason for reason in failures))

    def test_a_note_on_a_right_function_is_no_loss(self):
        _, new, old, changed, failures = self.compare(self.tool("noted", "return ADD(a1);", "// Note: incomplete\n"))
        self.assertEqual((old["clean"], new["clean"], len(changed["lost_clean"])), (2, 1, 1))
        self.assertEqual(failures, [])
        # The same note does not excuse a `goto` that the source does not have.
        _, new, _, _, failures = self.compare(self.tool("jumps", "goto out;\nout:\n    return ADD(a1);", "// Note: incomplete\n"))
        self.assertEqual(new["clean"], 1)
        self.assertTrue(any("fewer clean functions" in reason for reason in failures))

    def test_compile_failure_is_wrong_but_not_compared(self):
        _, total, _, changed, _ = self.compare(self.tool("bad", "return undeclared;"))
        self.assertEqual((total["wrong"], total["behavior_compared"], len(changed["new_unchecked"])), (1, 0, 1))

    def test_duplicate_address_supplies_no_verdict(self):
        duplicate = self.tool("duplicate", "return ADD(a1);", "// Function: renamed @ 0x$answer\n")
        run, total, _, changed, _ = self.compare(duplicate)
        self.assertEqual(next(iter(run["behavior"].values()))["outcome"], "unchecked")
        self.assertEqual((total["verified_clean"], total["analysis_failures"], len(changed["new_unchecked"])), (0, 1, 1))

    def test_debug_exclusion_keeps_behavior_gate(self):
        for action, reason in (("exit 1", "does not compile"), ('exec gcc -DSTEP=7 "$@"', "has other code")):
            with self.subTest(reason=reason):
                compiler = self.script("compiler", f'for arg do if [ "$arg" = -g ]; then {action}; fi; done\nexec gcc "$@"\n')
                run, new, _, changed, failures = self.compare(self.tool("bad", "return a1;"), compiler)
                self.assertEqual(run["debug_error"], reason)
                self.assertEqual((new["functions"], new["wrong"], len(changed["new_wrong"])), (0, 1, 1))
                self.assertTrue(any("more WRONG" in reason for reason in failures))

    def test_cli_keeps_distinct_builds_and_ignores_stale_report(self):
        # Give the CLI its own one-file tests/ tree, plus two pairs whose last two path components match.
        (self.root / "tools").mkdir()
        for script in ("climb.py", "roundtrip.py", "check_types.py", "forget_registers.c"):
            (self.root / "tools" / script).symlink_to(Path(climb.__file__).parent / script)
        pairs = []
        for machine in ("a", "b"):
            path = self.root / machine / "bin" / "same"
            path.parent.mkdir(parents=True)
            subprocess.run(["gcc", "-shared", "-g", "-o", path, self.source], check=True)
            shutil.copy(path, str(path) + ".dbg")
            pairs += ["--programs", str(path)]
        (self.root / "x86-64-0.json").write_text("stale")
        command = 'import climb; climb.OWN = [("x86-64", ["gcc -O0"], [])]; climb.main()'
        report = self.root / "score.json"
        done = subprocess.run([sys.executable, "-c", command, self.good, "--base", self.good, "--metrics", "--json", report,
                               "--keep", self.root, "--jobs", "1", "--tests", *pairs], cwd=self.root / "tools", capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr + done.stdout)
        score = json.loads(report.read_text())
        self.assertEqual(len(score["programs"]), 3)
        self.assertEqual((score["totals"]["behavior_eligible"], score["totals"]["verified_clean"]), (6, 1))
        self.assertIn("METRIC static_clean=5\n", done.stdout)
        self.assertIn("METRIC new_unchecked=0\n", done.stdout)


if __name__ == "__main__":
    unittest.main()
