#!/bin/sh
# The measure for the loop that improves the decompiler: see "The climb" in SCRATCH.md.
#
# Builds the tool, runs its tests and counts the clean functions with tools/climb.py. The lines `METRIC name=value`
# at the end are for `/autoresearch`; the first one, `clean`, is the score. Fails if the build or a test fails, or
# if a gate of climb.py does. These variables are optional:
#
#   CLIMB_BASE      an older bloodcomp to compare with. Without one there are no gates
#   CLIMB_PROGRAMS  directories with pairs NAME and NAME.dbg, separated by colons, to measure along with tests/fixtures/*.c
#   CLIMB_SOURCES   where the sources of those programs are, if not where their debug information says
#   CLIMB_PYTHON    a Python that has pyelftools (default python3)
set -eu
cd "$(dirname "$0")"
PATH="$HOME/.blood/bin:$PATH"
blood build -o target/bloodcomp
blood test
set -- target/bloodcomp --metrics
[ -z "${CLIMB_BASE:-}" ] || set -- "$@" --base "$CLIMB_BASE"
[ -z "${CLIMB_SOURCES:-}" ] || set -- "$@" --sources "$CLIMB_SOURCES"
old=$IFS
IFS=:
for directory in ${CLIMB_PROGRAMS:-}; do set -- "$@" --tests --programs "$directory"; done
IFS=$old
exec "${CLIMB_PYTHON:-python3}" tools/climb.py "$@"
