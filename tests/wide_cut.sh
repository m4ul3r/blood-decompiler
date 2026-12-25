#!/bin/sh
# Stands for a decompiler that cuts a result of 64 bits down to 32. The round trip has to call that WRONG:
#     tools/roundtrip.py --readable --only whole_word tests/wide_cut.sh tests/wide.c    # also with --arch arm64
cat <<'END'
#include <stdint.h>

// Function: whole_word @ 0x0
int32_t whole_word(int64_t a1, int64_t a2) {
    return a1 * 3 + a2;
}
END
