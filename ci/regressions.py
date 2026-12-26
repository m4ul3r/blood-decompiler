"""Compare the pull request with its base, not with a fixed count of known findings.

    python3 ci/regressions.py lint BASE_DIRECTORY
    python3 ci/regressions.py roundtrip OLD_TOOL NEW_TOOL SOURCE... [ROUNDTRIP_OPTIONS]
"""
import collections
import json
import pathlib
import subprocess
import sys
import tempfile


def lint(directory):
    # Moving code changes both spans and expression ids. Count repetitions within each definition.
    done = subprocess.run(["blood", "lint", "--json"], cwd=directory, stdout=subprocess.PIPE)
    report = json.loads(done.stdout)
    # Warnings exit 1 even when they were present on the base; advice alone exits 0.
    if done.returncode != bool(report["warnings"]):
        sys.exit(f"{directory}: inconsistent lint status {done.returncode}")
    print(f"{directory}: {report['warnings']} warnings, {report['advice']} advice")
    return collections.Counter((f["severity"], f["rule"], f["def_name"], f["message"]) for f in report["findings"])


def compare_lint(base, head):
    old = lint(base)
    added = lint(head) - old
    for (severity, rule, definition, message), count in sorted(added.items()):
        print(f"{definition}: {count} new {severity} [{rule}]: {message}")
    return bool(added)


def roundtrip(tool, args):
    runner = pathlib.Path(__file__).resolve().parents[1] / "tools" / "roundtrip.py"
    with tempfile.TemporaryDirectory() as work:
        report = pathlib.Path(work) / "report.json"
        done = subprocess.run([sys.executable, runner, "--report", report, tool, *args])
        # A compiler or runner error can also exit 1, but won't produce a complete report.
        results = {(entry["build"], entry["source"], name): outcome
                   for entry in json.loads(report.read_text()) for name, (outcome, _) in entry["functions"].items()}
    if done.returncode != ("WRONG" in results.values()) or "same" not in results.values():
        sys.exit(f"{tool}: round trip failed or no successful comparisons")
    return results


def compare_roundtrip(base, head, *args):
    new = roundtrip(head, args)
    if all(result == "same" for result in new.values()):
        return False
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
    if sys.argv[1:2] == ["lint"] and len(sys.argv) == 3:
        sys.exit(compare_lint(sys.argv[2], "."))
    if sys.argv[1:2] == ["roundtrip"] and len(sys.argv) >= 5:
        sys.exit(compare_roundtrip(*sys.argv[2:]))
    sys.exit(__doc__)
