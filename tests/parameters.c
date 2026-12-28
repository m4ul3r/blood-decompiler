// How many arguments a call passes in registers, and how many parameters that leaves the caller with, for
// tools/roundtrip.py: see roundtrip.c for what the `//@` lines mean.
#include <stdarg.h>
#include <stdint.h>
#include <stdlib.h>

#define KEEP __attribute__((noinline))

static volatile long seen;
static volatile long never;

static KEEP long total(const char *kinds, ...) {
    va_list rest;
    va_start(rest, kinds);
    long sum = 0;
    for (; *kinds; kinds++) sum = sum * 31 + (*kinds == 'l' ? va_arg(rest, long) : va_arg(rest, int));
    va_end(rest);
    return sum;
}
static KEEP long negated(long a) { return -a; }
static KEEP long tripled(long a) { return a * 3; }
static long (*volatile chosen)(long) = tripled;
// Nobody knows what this leaves in the registers for arguments.
static KEEP long twice(long a, long b) { return chosen(a) * 2 - b; }

// One parameter, and nothing in the other registers but what callers left there. Clang moves the stack pointer
// with `push rax` before the call, which stores no argument.
static KEEP long few(long a) { return total("l", a) + seen; }
// Here they are gone: the call before it has changed them.
//@ long calls_after_another long long long long
KEEP long calls_after_another(long a, long b, long c, long d) { long x = twice(a, b); return few(x) + c * d; }
// And here they still hold what this function was called with.
//@ long calls_first long long
KEEP long calls_first(long a, long b) { if (a < 0) return few(a) + 1; return b * 3; }
//@ long calls_first_of_six long long long long long long
KEEP long calls_first_of_six(long a, long b, long c, long d, long e, long f) { if (a < 0) return few(a) + 1; return b + c * d - e * f; }

// The same through a pointer, where nothing is known about the callee.
static KEEP long through(long (*call)(long), long a) { return call(a) + seen; }
//@ long calls_through long long long
KEEP long calls_through(long a, long b, long c) { long x = twice(a, c); return through(x & 1 ? negated : tripled, x) + b; }
//@ long calls_through_first long long long long
KEEP long calls_through_first(long a, long b, long c, long d) { if (b > 0) return through(b & 1 ? negated : tripled, b) - 1; return a + c * d; }

// A value that was computed for something else is pushed to move the stack pointer.
static KEEP long checked(long a, long b) { long next = b + 1; if (next > 1) return a / b; if (b) return -a; return total("ll", a, next) + 1; }
//@ long divides long long long long long
KEEP long divides(long a, long b, long c, long d, long e) { if (c == 3) return checked(a, b & 7); return twice(c, d) + e; }

// A function that does not return: GCC touches the stack with `push rax` and `pop rax` before it calls one.
static KEEP __attribute__((noreturn)) void stops(const char *kinds, ...) { va_list rest; va_start(rest, kinds); seen += va_arg(rest, long); va_end(rest); abort(); }
static KEEP void too_large(long a) { stops("l", a); }
static KEEP long grown(long a, long b, long c) { if (never) too_large(a); return a * b + c; }
//@ long grows long long
KEEP long grows(long a, long b) { long x = twice(a, b); if (never) too_large(x); return grown(x, a, b); }

// All registers and words on the stack: those are arguments.
//@ long fills_registers long long
KEEP long fills_registers(long a, long b) { return total("lllllll", a, b, a + b, a - b, a * 3, b * 5, a ^ b) + 1; }
//@ long passes_all_on long long long long long
KEEP long passes_all_on(long a, long b, long c, long d, long e) { long x = c * d; if (x > a) seen++; return total("llllll", b, c, d, e, x, x + 1) + 1; }
