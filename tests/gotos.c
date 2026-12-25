// Code that an optimizing compiler keeps once although the source has it in several places, for
// tools/roundtrip.py: see roundtrip.c for what the `//@` lines mean.
#include <stdint.h>

#define KEEP __attribute__((noinline))

static KEEP void note(int *p, int v) { p[7] = p[7] * 31 + v; }
static KEEP int probe(int *p, int v) { p[6] += v; return (p[6] ^ v) & 3; }

// The same two statements end two branches, and the rest of the function comes before them: only jumps lead there.
//@ i32 two_endings i32* i32
int two_endings(int *p, int n) {
    if (n > 0) {
        p[0] += n;
        if (probe(p, n) == 2) { note(p, 1); return -1; }
        p[1]++;
    } else {
        p[2] -= n;
        if (probe(p, 3) == 1) { note(p, 1); return -1; }
        p[3]++;
    }
    note(p, n);
    return p[1] + p[6];
}

// The same two statements end three paths, and the code runs into them from two: the third keeps its jump.
//@ i32 same_ending i32* i32
int same_ending(int *p, int n) {
    if (n < 0) { note(p, 1); return -1; }
    if (p[0] > n) {
        if (probe(p, n) == 2) { note(p, 1); return -1; }
        p[1]++;
    }
    if (probe(p, 5) == 1) { note(p, 1); return -1; }
    note(p, n);
    return p[1] + p[6];
}

// One of several places leaves the value that all others compute.
//@ i32 same_value i32* i32
int same_value(int *p, int n) {
    int *q;
    if (n > 0) {
        q = p + (n & 3);
        if (*q > 100) q = p + 5;
    } else if (n > -4) {
        q = p + 4;
    } else if (probe(p, n) == 1) {
        q = p[2] < 9 ? p + 1 : p + 5;
    } else {
        q = p + 5;
    }
    note(p, *q);
    return *q + n;
}

// A condition with a call in it: both ways out of it that fail run the same code.
//@ i32 both_fail i32* i32
int both_fail(int *p, int n) {
    if (p[0] != 0 && probe(p, n) != 0) {
        note(p, 3);
        p[2] = n;
    } else {
        note(p, 4);
        p[3] = n;
    }
    return p[2] - p[3];
}

// A loop that two tests leave for the same statements, and one that falls out of it into others.
//@ i32 leaves_twice i32* n
int leaves_twice(int *p, int n) {
    int s = 0;
    for (int i = 0; i < (n & 7); i++) {
        if (p[i] < 0) { note(p, s); return s - 1; }
        s += p[i];
        if (s > 1000) { note(p, s); return s - 1; }
    }
    note(p, 2);
    return s;
}
