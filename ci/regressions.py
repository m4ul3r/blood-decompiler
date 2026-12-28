"""Compare the pull request with its base, not with a fixed count of known findings.

    python3 ci/regressions.py base BASE_DIRECTORY OUTPUT
    python3 ci/regressions.py lint BASE_DIRECTORY
    python3 ci/regressions.py roundtrip OLD_TOOL NEW_TOOL SOURCE... [ROUNDTRIP_OPTIONS]
"""
import collections
import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile


def blood(directory, *args, **options):
    # Each directory names its version of Blood. Never overwrite the base's manifest or lock with the candidate's.
    return subprocess.run(["blood", *args], cwd=directory, **options)


def pin(directory):
    found = re.search(r'^\s*toolchain: "([^"]+)"', (pathlib.Path(directory) / "package.blood").read_text(), re.MULTILINE)
    return found and found[1]


def lint(directory):
    # Moving code changes both spans and expression ids. Count repetitions within each definition.
    done = blood(directory, "lint", "--json", stdout=subprocess.PIPE)
    try:
        report = json.loads(done.stdout)
    except json.JSONDecodeError as error:
        sys.exit(f"{directory}: blood lint exited {done.returncode} without a JSON report: {error}")
    if not {"warnings", "advice", "findings"} <= report.keys():
        # A failed compilation also returns JSON and exits 1, but is not a lint verdict.
        diagnostics = "\n".join(report.get("diagnostics", [])) or str(report)
        sys.exit(f"{directory}: blood lint failed before reporting findings:\n{diagnostics}")
    # Warnings exit 1 even when they were present on the base; advice alone exits 0.
    if done.returncode != bool(report["warnings"]):
        sys.exit(f"{directory}: inconsistent lint status {done.returncode}")
    print(f"{directory}: {report['warnings']} warnings, {report['advice']} advice")
    return collections.Counter((f["severity"], f["rule"], f["def_name"], f["message"]) for f in report["findings"])


def compare_lint(base, head):
    if pin(base) != pin(head):
        # Another version has other rules, so findings would be new that the pull request has nothing to do with.
        print(f"::notice::Blood {pin(base)} and {pin(head)}: lint findings are not compared")
        return False
    old = lint(base)
    added = lint(head) - old
    for (severity, rule, definition, message), count in sorted(added.items()):
        print(f"{definition}: {count} new {severity} [{rule}]: {message}")
    # As for `blood lint` itself, advice alone is no failure. Its texts can change with a size or a count, too.
    return any(severity == "warning" for severity, *_ in added)


def roundtrip(tool, args):
    runner = pathlib.Path(__file__).resolve().parents[1] / "tools" / "roundtrip.py"
    with tempfile.TemporaryDirectory() as work:
        report = pathlib.Path(work) / "report.json"
        done = subprocess.run([sys.executable, runner, "--report", report, tool, *args])
        # A compiler or runner error can also exit 1, but won't produce a complete report.
        results = {(entry["build"], entry["source"], name): outcome
                   for entry in json.loads(report.read_text()) for name, (outcome, _) in entry["functions"].items()}
    if done.returncode != ("WRONG" in results.values()):
        sys.exit(f"{tool}: round trip failed")
    return results


def compare_roundtrip(base, head, *args):
    new = roundtrip(head, args)
    # The base can have everything wrong if the pull request repairs that.
    if "same" not in new.values():
        sys.exit(f"{head}: no successful comparisons")
    old = roundtrip(base, args)
    if old.keys() != new.keys():
        sys.exit("round trip did not cover the same functions in both runs")
    failed = False
    for key, result in new.items():
        if result != old[key] and (result == "WRONG" or old[key] == "same"):
            print(f"{', '.join(key)}: {old[key]} -> {result}")
            failed = True
    return failed


if __name__ == "__main__":
    if sys.argv[1:2] == ["base"] and len(sys.argv) == 4:
        base, output = sys.argv[2:]
        blood(base, "toolchain", "install", pin(base), check=True)
        blood(base, "pkg", "fetch", check=True)
        if compare_lint(base, "."):
            sys.exit(1)
        blood(base, "build", "-o", os.path.abspath(output), check=True)
        sys.exit(0)
    if sys.argv[1:2] == ["lint"] and len(sys.argv) == 3:
        sys.exit(compare_lint(sys.argv[2], "."))
    if sys.argv[1:2] == ["roundtrip"] and len(sys.argv) >= 5:
        sys.exit(compare_roundtrip(*sys.argv[2:]))
    sys.exit(__doc__)
