"""Compare the pull request with its base, not with a fixed count of known findings.

    python3 ci/regressions.py lint BASE_DIRECTORY
    python3 ci/regressions.py roundtrip OLD_TOOL NEW_TOOL SOURCE... [ROUNDTRIP_OPTIONS]
    python3 ci/regressions.py index-version BASE [MERGE]
"""
import collections
import functools
import json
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


INDEX_SOURCE = "src/project/index.blood"
# A PR can straddle a move of the file. Its earlier commits still use the old paths.
INDEX_PATHS = (INDEX_SOURCE, "project/index.blood", "project_index.blood")


def compare_index_version(base, merge="HEAD"):
    """Compare the tested merge with its first parent, not with the branch point."""
    def git(*args):
        done = subprocess.run(["git", *args], capture_output=True, text=True)
        if done.returncode:
            sys.exit(f"git {' '.join(args)}: {done.stderr.strip()}")
        return done.stdout.strip()

    @functools.cache
    def version(commit):
        paths = git("ls-tree", "--full-tree", "--name-only", commit, "--", *INDEX_PATHS).splitlines()
        if not paths and commit not in (base, merge):
            # A parent on an old branch can predate the index itself.
            return None
        if len(paths) != 1:
            sys.exit(f"{commit}: expected one source for INDEX_VERSION, found {len(paths)}")
        source = git("cat-file", "blob", f"{commit}:{paths[0]}")
        values = re.findall(r"^[ \t]*(?:priv|pub)\s+const\s+INDEX_VERSION\s*:\s*i64\s*=\s*([0-9]+)[ \t]*(?://.*)?$",
                            source, re.MULTILINE)
        if len(values) != 1:
            sys.exit(f"{commit}: expected one decimal INDEX_VERSION in {paths[0]}")
        return int(values[0])

    if git("rev-parse", "--is-shallow-repository") != "false":
        sys.exit("Checking INDEX_VERSION needs the full history (fetch-depth: 0)")
    base, merge = [git("rev-parse", "--verify", "--end-of-options", f"{rev}^{{commit}}") for rev in (base, merge)]
    old, new = version(base), version(merge)
    print(f"INDEX_VERSION: base {old}, merge {new}")
    if new > old:
        return False
    if new < old:
        print(f"::error file={INDEX_SOURCE}::INDEX_VERSION would go backwards from {old} to {new}. "
              f"Keep {old} if the layout is unchanged, otherwise raise it to {old + 1}.")
        return True

    # When both sides raise the number to the same value, Git merges the edits without a conflict.
    # Even the branch point can have that value after a merge from main. Walk both sides of every
    # merge, including those where Git would normally follow just one parent for this file.
    history = git("log", "--full-history", "--format=%H %P", f"{base}..{merge}", "--",
                  *(f":(top){path}" for path in INDEX_PATHS))
    for line in history.splitlines():
        commit, *parents = line.split()
        # A merge that inherits the number from either parent did not choose a number of its own.
        number = version(commit)
        if number is not None and all(number != version(parent) for parent in parents):
            print(f"::error file={INDEX_SOURCE}::{commit[:8]} changed INDEX_VERSION, but the base already uses "
                  f"{old}. Raise INDEX_VERSION to {old + 1}.")
            return True
    return False


if __name__ == "__main__":
    if sys.argv[1:2] == ["lint"] and len(sys.argv) == 3:
        base = sys.argv[2]
        if pin(base) == pin("."):
            blood(base, "pkg", "fetch", check=True)
        sys.exit(compare_lint(base, "."))
    if sys.argv[1:2] == ["roundtrip"] and len(sys.argv) >= 5:
        sys.exit(compare_roundtrip(*sys.argv[2:]))
    if sys.argv[1:2] == ["index-version"] and len(sys.argv) in (3, 4):
        sys.exit(compare_index_version(*sys.argv[2:]))
    sys.exit(__doc__)
