// Arguments that are easy to lose: ones that a function only hands on, and words on the stack that look like room for something
// else. For tools/roundtrip.py: see roundtrip.c for what the `//@` lines mean.
#include <stdarg.h>
#include <stdint.h>

#define KEEP __attribute__((noinline))

long seen, other, limit = 40;
struct item { long key, value, extra; };

KEEP long sum3(long a, long b, long c) { return a + 2 * b + 3 * c; }
KEEP long sum4(long a, long b, long c, long d) { return a + 2 * b + 3 * c + 5 * d; }
KEEP long sum6(long a, long b, long c, long d, long e, long f) { return a + 2 * b + 3 * c + 5 * d + 7 * e + 11 * f; }
KEEP long sum7(long a, long b, long c, long d, long e, long f, long g) { return a + 2 * b + 3 * c + 5 * d + 7 * e + 11 * f + 13 * g; }
KEEP long sum8(long a, long b, long c, long d, long e, long f, long g, long h) { return a + 2 * b + 3 * c + 5 * d + 7 * e + 11 * f + 13 * g + 17 * h; }
long (*volatile p3)(long, long, long) = sum3;
long (*volatile p4)(long, long, long, long) = sum4;
long (*volatile p6)(long, long, long, long, long, long) = sum6;
long (*volatile p7)(long, long, long, long, long, long, long) = sum7;
long (*volatile p8)(long, long, long, long, long, long, long, long) = sum8;

KEEP long total(const char *kinds, ...) {
    va_list rest;
    va_start(rest, kinds);
    long sum = 0;
    for (; *kinds; kinds++) sum = sum * 31 + va_arg(rest, long);
    va_end(rest);
    return sum;
}

// A parameter that one path sets anew, to something that it needs for itself as well.
//@ i64 stored_or_own i64 i64 i64
KEEP long stored_or_own(long a, long b, long c) { if (a > 5) { c = b * 3; other = c; } return p3(a, b, c) + 1; }
//@ i64 clamped i64 i64 i64
KEEP long clamped(long a, long b, long c) { if (a > 5) { c = limit; if (c > 100) seen++; } return p3(a, b, c) + 1; }
//@ i64 loaded_or_own i64* i64 i64
KEEP long loaded_or_own(struct item *p, long b, long c) { if (b > 5) { c = p->value; p->extra = c; } return p3(b, b, c) + 1; }

// The same in functions whose callers hand on a parameter that they do not touch, also by several steps.
KEEP long inner(long a, long b, long c) { if (a > 5) { c = b * 3; other = c; } return p3(a, b, c) + 1; }
//@ i64 outer i64 i64 i64
KEEP long outer(long a, long b, long c) { return inner(b, a, c) * 2; }
KEEP long inner4(long a, long b, long c, long d) { if (a > 5) { d = b * 3; other = d; } return p4(a, b, c, d) + 1; }
//@ i64 outer4 i64 i64 i64 i64
KEEP long outer4(long a, long b, long c, long d) { if (a == 7) return 5; return inner4(b, a, c, d) * 2; }
//@ i64 outer4_more i64 i64 i64 i64
KEEP long outer4_more(long a, long b, long c, long d) { return outer4(b, a, c, d) * 2 + 1; }
static KEEP long hidden2(long a, long b, long c, long d) { if (b > 5) { c = a * 3; other = c; d = a ^ b; seen = d; } return p4(a, b, c, d) + 1; }
//@ i64 calls_hidden2 i64 i64 i64 i64
KEEP long calls_hidden2(long a, long b, long c, long d) { return hidden2(b, a, c, d) * 2; }
static KEEP long hidden_chain(long a, long b, long c, long d) { return hidden2(b, a, c, d) * 2; }
//@ i64 calls_chain i64 i64 i64 i64
KEEP long calls_chain(long a, long b, long c, long d) { return hidden_chain(b, a, c, d) * 2; }
//@ i64 recursive i64 i64 i64
KEEP long recursive(long a, long b, long c) { if (a > 5) { c = b * 3; other = c; } if (a > 0 && a < 10) return recursive(a - 1, b, c); return p3(a, b, c) + 1; }
//@ i64 looped i64 i64 i64
KEEP long looped(long a, long b, long c) { long sum = 0; for (int k = 0; k < 3; k++) { sum += p3(a, b, c); c = b * k; other = c; } return sum; }
//@ i64 constant_or_own i64 i64 i64
KEEP long constant_or_own(long a, long b, long c) { if (a > 5) c = 12; return p3(a, b, c) + 1; }

// Clang does not set an argument that the callee ignores, but it sets the ones after that.
KEEP long ignores_first(long a, long b, long c) { return total("ll", b, c) + 1; }
KEEP long ignores_second(long a, long b, long c) { return total("ll", a, c) * 3; }
//@ i64 skips_ignored i64 i64
KEEP long skips_ignored(long a, long b) { return ignores_first(b, a, b * 3) + ignores_second(a, 1, b + 2); }

// A seventh argument that was compared, stored or made in an earlier block before it goes on the stack.
//@ i64 ptr7_compared i64 i64 i64 i64 i64 i64
KEEP long ptr7_compared(long a, long b, long c, long d, long e, long f) { long x = a * b; if (x > c) seen++; return p7(a, b, c, d, e, f, x) + 1; }
//@ i64 ptr7_stored i64 i64 i64 i64 i64 i64
KEEP long ptr7_stored(long a, long b, long c, long d, long e, long f) { long x = a * b + c; seen = x; return p7(a, b, c, d, e, f, x) + 1; }
//@ i64 ptr7_earlier i64 i64 i64 i64 i64 i64
KEEP long ptr7_earlier(long a, long b, long c, long d, long e, long f) { long x; if (a > b) x = a - b; else x = b * 3; return p7(a, b, c, d, e, f, x) + 1; }
//@ i64 ptr8_compared i64 i64 i64 i64 i64 i64
KEEP long ptr8_compared(long a, long b, long c, long d, long e, long f) { long x = a * b; if (x > c) seen++; return p8(a, b, c, d, e, f, x, x + 1) + 1; }
//@ i64 ptr8_stored i64 i64 i64 i64 i64 i64
KEEP long ptr8_stored(long a, long b, long c, long d, long e, long f) { long x = a * b + c, y = d ^ e; seen = x; seen += y; return p8(a, b, c, d, e, f, x, y) + 1; }

// The same after a format.
//@ i64 var7_compared str i64 i64 i64 i64 i64
KEEP long var7_compared(const char *kinds, long b, long c, long d, long e, long f) { long x = c * d; if (x > b) seen++; return total("llllll", b, c, d, e, f, x) + 1; }
//@ i64 var8_compared str i64 i64 i64 i64 i64
KEEP long var8_compared(const char *kinds, long b, long c, long d, long e, long f) { long x = c * d; if (x > b) seen++; return total("lllllll", b, c, d, e, f, x, x ^ b) + 1; }

// Jumps to another function with all registers, and calls that each have words of their own on the stack.
//@ i64 jumps6 i64 i64 i64 i64 i64 i64
KEEP long jumps6(long a, long b, long c, long d, long e, long f) { return p6(a, b, c, d, e, f); }
//@ i64 jumps6_checked i64 i64 i64 i64 i64 i64
KEEP long jumps6_checked(long a, long b, long c, long d, long e, long f) { if (a > 5) seen++; else seen = b; return p6(a, b, c, d, e, f); }
//@ i64 jumps6_changed i64 i64 i64 i64 i64 i64
KEEP long jumps6_changed(long a, long b, long c, long d, long e, long f) { if (a > 5) { f = b * 3; seen = f; } return p6(a, b, c, d, e, f); }
//@ i64 jumps7_changed i64 i64 i64 i64 i64 i64 i64
KEEP long jumps7_changed(long a, long b, long c, long d, long e, long f, long g) { if (a > 5) { g = b * 3; seen = g; } return p7(a, b, c, d, e, f, g); }
//@ i64 calls7_changed i64 i64 i64 i64 i64 i64 i64
KEEP long calls7_changed(long a, long b, long c, long d, long e, long f, long g) { if (a > 5) { g = b * 3; seen = g; } return p7(a, b, c, d, e, f, g) + 1; }
//@ i64 calls8_changed i64 i64 i64 i64 i64 i64 i64 i64
KEEP long calls8_changed(long a, long b, long c, long d, long e, long f, long g, long h) { if (a > 5) { g = b * 3; seen = g; } return p8(a, b, c, d, e, f, g, h) + 1; }
//@ i64 calls7_twice i64 i64 i64 i64 i64 i64
KEEP long calls7_twice(long a, long b, long c, long d, long e, long f) { long x = a * b; if (x > c) seen++; long y = p7(a, b, c, d, e, f, x); if (y > d) seen--; return p7(a, b, c, d, e, f, y) + x; }
//@ i64 calls7_either i64 i64 i64 i64 i64 i64
KEEP long calls7_either(long a, long b, long c, long d, long e, long f) { long x = a * b; if (x > c) return p7(a, b, c, d, e, f, x) + 1; return p6(a, b, c, d, e, f) + 2; }
//@ i64 calls7_loop i64 i64 i64
KEEP long calls7_loop(long a, long b, long c) { long sum = 0; for (long k = 0; k < 4; k++) { long x = a * k; if (x > c) seen++; sum += p7(a, b, c, k, 5, 6, x); } return sum; }
