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
        if (((p[6] += n) & 3) == 2) { p[7] = p[7] * 31 + 1; return -1; }
        p[1]++;
    } else {
        p[2] -= n;
        if (((p[6] += 3) & 3) == 1) { p[7] = p[7] * 31 + 1; return -1; }
        p[3]++;
    }
    p[7] = p[7] * 31 + n;
    return p[1] + p[6];
}

// The same two statements end three paths, and the code runs into them from two: the third keeps its jump.
//@ i32 same_ending i32* i32
int same_ending(int *p, int n) {
    if (n < 0) { p[7] = p[7] * 31 + 1; return -1; }
    if (p[0] > n) {
        if (((p[6] += n) & 3) == 2) { p[7] = p[7] * 31 + 1; return -1; }
        p[1]++;
    }
    if (((p[6] += 5) & 3) == 1) { p[7] = p[7] * 31 + 1; return -1; }
    p[7] = p[7] * 31 + n;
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
    } else if (((p[6] += n) & 3) == 1) {
        p[2]++;
        q = p[2] < 9 ? p + 1 : p + 5;
    } else {
        q = p + 5;
    }
    p[7] = p[7] * 31 + *q;
    return *q + n;
}

// Three ways lead to the same store, which is not the end of the function.
//@ i32 same_store i32* i32
int same_store(int *p, int n) {
    if (n > 7) {
        p[0] = n;
    } else if (n > 3) {
        p[1] += n;
        if (p[1] > 50) p[2] = 1; else p[3] = -n;
    } else if (p[4] != 0) {
        p[4]--;
        if (p[5] > n) p[2] = n; else p[3] = -n;
    } else {
        p[3] = -n;
    }
    p[7] = p[7] * 31 + p[3];
    return p[2] + p[3];
}

// A loop that two tests leave for the same statements, and one that falls out of it into others.
//@ i32 leaves_twice i32* n
int leaves_twice(int *p, int n) {
    int s = 0;
    for (int i = 0; i < (n & 7); i++) {
        if (p[i] < 0) { p[9] = p[9] * 31 + s; return s - 1; }
        s += p[i];
        if (s > 1000) { p[9] = p[9] * 31 + s; return s - 1; }
    }
    p[9] = p[9] * 31 + 2;
    return s;
}

// A condition with a call in it: both ways out of it that fail run the same code, and each call counts.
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

// The shared statements read again what the paths to them have just written, and count how often they run.
//@ i32 reads_again i32* i32
int reads_again(int *p, int n) {
    volatile int *v = p;
    if (n > 2) {
        v[0] = n;
        if (v[1] > n) { v[2] += v[0]; goto done; }
        v[1]--;
    } else if (n < -2) {
        if (probe(p, v[3]) == 0) goto done;
    }
    v[0] = v[0] + v[1];
    v[4]++;
done:
    v[5] += v[0];
    note(p, v[4]);
    v[1] = v[5] ^ n;
    v[3]++;
    p[8] = p[8] * 3 + v[1];
    return v[0] + v[4];
}

// Jumps to a shared ending from a `switch`, from one case into the next, and from a loop that has no other end.
//@ i32 from_everywhere i32* i32
int from_everywhere(int *p, int n) {
    int left = 5;
    while (1) {
        switch (p[left] & 7) {
        case 0: p[0]++; break;
        case 1: if (n > 3) goto bad; p[1] += n;
        case 2: p[2] ^= left; break;
        case 3: if (probe(p, left) == 1) goto bad; p[left]++; continue;
        case 4: note(p, n); return p[2];
        case 5: p[left] = 0; if (n < 0) goto bad; break;
        default: p[3] -= left;
        }
        if (--left == 0) { note(p, 2); return left - n; }
        if (p[6] > 1000) { p[6] = 0; goto bad; }
        p[left] ^= 4;
        p[6] += 90;
    }
bad:
    p[9] += left;
    note(p, 3);
    return -1;
}

// Compilers let a path jump past what it is known not to change: `n = p[3]` for some, `n = 0` and the test for others.
//@ i32 clamped i32* i32
int clamped(int *p, int n) {
    if ((unsigned)n > 65536u) n = 65536;
    if ((unsigned)n > (unsigned)p[3]) n = p[3];
    if (n > 0) note(p, p[4] - n);
    p[5] = n;
    p[3] ^= n;
    return n;
}

//@ i32 to_letter i32* i32
int to_letter(int *p, int n) {
    int c = p[n & 7] == -1 ? 'D' : (p[n & 7] & 127);
    if (c < 'B') c = 'A'; else if (c > 'B') c = 'C';
    p[8] = c;
    note(p, c);
    return c;
}

// More checks in a row than anyone would nest, with an exit that they share, in a loop, and with the last one deciding.
//@ i32 many_checks i32* i32
int many_checks(int *p, int n) {
    int line = 0;
    if (p[0] == n + 0) { line = 1; goto bad; }
    p[3] += 2;
    if (p[1] == n + 1) { line = 2; goto bad; }
    p[4] += 3;
    if (p[2] == n + 2) { line = 3; goto bad; }
    p[5] += 4;
    if (p[3] == n + 3) { line = 4; goto bad; }
    p[6] += 5;
    if (p[4] == n + 4) { line = 5; goto bad; }
    p[7] += 6;
    if (p[5] == n + 5) { line = 6; goto bad; }
    p[0] += 7;
    if (p[6] == n + 6) { line = 7; goto bad; }
    p[1] += 8;
    if (p[7] == n + 7) { line = 8; goto bad; }
    p[2] += 9;
    if (p[0] == n + 8) { line = 9; goto bad; }
    p[3] += 10;
    if (p[1] == n + 9) { line = 10; goto bad; }
    p[4] += 11;
    return n;
bad:
    note(p, line);
    p[1] -= line;
    p[2] ^= n;
    return -line;
}

//@ i32 many_continues i32* n
int many_continues(int *p, int n) {
    int s = 0;
    for (int k = 0; k < n; k++) {
        if (((p[0] >> (k & 7)) & 3) == 0) { s += 1; continue; }
        p[1] ^= s;
        if (((p[1] >> (k & 7)) & 3) == 1) { s += 2; continue; }
        p[2] ^= s;
        if (((p[2] >> (k & 7)) & 3) == 2) { s += 3; continue; }
        p[3] ^= s;
        if (((p[3] >> (k & 7)) & 3) == 3) { s += 4; continue; }
        p[4] ^= s;
        if (((p[4] >> (k & 7)) & 3) == 0) { s += 5; continue; }
        p[5] ^= s;
        if (((p[5] >> (k & 7)) & 3) == 1) { s += 6; continue; }
        p[6] ^= s;
        if (((p[6] >> (k & 7)) & 3) == 2) { s += 7; continue; }
        p[7] ^= s;
        if (((p[7] >> (k & 7)) & 3) == 3) { s += 8; continue; }
        p[0] ^= s;
        s ^= p[k & 7];
    }
    return s;
}
