// Values that a caller keeps in registers which a call may change, because the compiler saw the callee and
// knows that it leaves them alone (GCC's -fipa-ra), for tools/roundtrip.py: see roundtrip.c for what the
// `//@` lines mean.
#include <stdint.h>

typedef int64_t i64; typedef uint64_t u64;
#define KEEP __attribute__((noinline))

static i64 table[16];
static double numbers[4] = { 0.5, 1.25, -3.0, 7.0 };

// Writes a few registers only. `c ^ d` and `c - d` stay where they are across the call.
static KEEP i64 bump(i64 k) { return table[k & 15] += k; }
//@ i64 keeps_across_call i64 i64 i64 i64
KEEP i64 keeps_across_call(i64 a, i64 b, i64 c, i64 d) {
    i64 x = a * b + 3, y = c ^ d;
    i64 r = bump(a);
    return r + x * 7 + y + (c - d) * 5;
}

// The same through a function that only calls that one, twice.
static KEEP i64 bump_twice(i64 k) { return bump(k) + bump(k + 1); }
//@ i64 keeps_across_two i64 i64 i64 i64
KEEP i64 keeps_across_two(i64 a, i64 b, i64 c, i64 d) {
    i64 x = a * b + 3, y = c ^ d;
    i64 r = bump_twice(a);
    return r + x * 7 + y + (c - d) * 5;
}

// And through one that ends by jumping to it.
static KEEP i64 bump_next(i64 k) { return bump(k + 1); }
//@ i64 keeps_across_jump i64 i64 i64 i64
KEEP i64 keeps_across_jump(i64 a, i64 b, i64 c, i64 d) {
    i64 x = a * b + 3, y = c ^ d;
    i64 r = bump_next(a);
    return r + x * 7 + y + (c - d) * 5;
}

// A callee with a loop, and a caller that calls it in a loop of its own.
static KEEP i64 fold(const int32_t *p, i64 n) { i64 s = 0; for (i64 i = 0; i < n; i++) s = s * 31 + p[i]; return s; }
//@ i64 keeps_in_loop i32* i64 i64 i64
KEEP i64 keeps_in_loop(const int32_t *p, i64 a, i64 b, i64 c) {
    i64 s = 0;
    for (i64 i = 1; i < 5; i++) s += fold(p, i) * (a + i) ^ (b - c);
    return s + a * b - c;
}

// Two functions that call each other.
static KEEP i64 odd_steps(u64 n);
static KEEP i64 even_steps(u64 n) { return n == 0 ? 0 : 1 + odd_steps(n - 1); }
static KEEP i64 odd_steps(u64 n) { return n == 0 ? 0 : 2 + even_steps(n - 1); }
//@ i64 keeps_across_circle u64 i64 i64 i64
KEEP i64 keeps_across_circle(u64 n, i64 a, i64 b, i64 c) {
    i64 x = a * 5 - b, y = b ^ c;
    return even_steps(n & 15) * x + y - c;
}

// Numbers stay in vector registers.
static KEEP double scale(double v) { return v * 1.5; }
//@ f64 keeps_number f64 f64 f64
KEEP double keeps_number(double a, double b, double c) {
    double x = b * c;
    return scale(a) + x + b - c;
}

// A callee that returns nothing leaves the register for results alone, too.
static KEEP void count(i64 k) { table[k & 15]++; }
//@ i64 keeps_result i64 i64 i64
KEEP i64 keeps_result(i64 a, i64 b, i64 c) {
    i64 x = a * b - c;
    count(a);
    count(b);
    return x + table[c & 15];
}

// One that returns a number leaves the general registers alone, and the other way round.
static KEEP double pick(i64 k) { return numbers[k & 3]; }
static KEEP i64 near(double v) { table[3] += 1; return (i64)(v * 4.0) + table[3]; }
//@ f64 keeps_both_kinds i64 i64 f64 f64
KEEP double keeps_both_kinds(i64 a, i64 b, double v, double w) {
    i64 x = a * 3 + b;
    double y = v * w - 2.0;
    double p = pick(a);
    i64 q = near(v + p);
    return p * (double)x + y * (double)q + w - (double)b;
}

// A callee with a `switch` writes no more than its cases do.
static KEEP i64 choose(i64 k, i64 v) {
    switch (k & 7) {
    case 0: return v + 1;
    case 1: return v * 3;
    case 2: return v ^ 0x55;
    case 3: return -v;
    case 4: return v >> 3;
    case 5: return v << 2;
    case 6: return v & 0xff0;
    default: return table[v & 15];
    }
}
//@ i64 keeps_across_switch i64 i64 i64 i64
KEEP i64 keeps_across_switch(i64 a, i64 b, i64 c, i64 d) {
    i64 x = a * b + 3, y = c ^ d;
    i64 r = choose(a, b);
    return r + x * 7 + y + (c - d) * 5;
}

// All six arguments stay where they arrived, across four calls.
static KEEP void poke(i64 k) { table[k & 15] ^= k; }
//@ i64 keeps_many i64 i64 i64 i64 i64 i64
KEEP i64 keeps_many(i64 a, i64 b, i64 c, i64 d, i64 e, i64 f) {
    poke(a);
    poke(b + c);
    i64 s = a * 3 + b * 5 + c * 7 + d * 11 + e * 13 + f * 17;
    poke(d ^ e);
    poke(f);
    return s + table[a & 15] + (a ^ b ^ c ^ d ^ e ^ f);
}

// Both halves of a vector register.
typedef int32_t four __attribute__((vector_size(16)));
//@ i64 keeps_vector i32* i64
KEEP i64 keeps_vector(const int32_t *p, i64 k) {
    four a, b;
    __builtin_memcpy(&a, p, 16);
    __builtin_memcpy(&b, p + 4, 16);
    four c = a * b + a;
    i64 r = bump(k);
    four d = c ^ b;
    return r + d[0] + d[1] * 3 + d[2] * 5 + d[3] * 7;
}
