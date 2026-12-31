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
//@ long stored_or_own long long long
KEEP long stored_or_own(long a, long b, long c) { if (a > 5) { c = b * 3; other = c; } return p3(a, b, c) + 1; }
//@ long clamped long long long
KEEP long clamped(long a, long b, long c) { if (a > 5) { c = limit; if (c > 100) seen++; } return p3(a, b, c) + 1; }
//@ long loaded_or_own long* long long
KEEP long loaded_or_own(struct item *p, long b, long c) { if (b > 5) { c = p->value; p->extra = c; } return p3(b, b, c) + 1; }

// Only the helper knows that there is a callback. Neither function writes the last argument.
struct reader { long (*read)(struct reader *, long, long); long base; };
KEEP long read_source(struct reader *r, long at, long n) { return r->base + at * 5 + n * 7; }
KEEP long call_read(struct reader *r, long at, long n) {
    long base = r->base;
    return r->read(r, at, n) + base;
}
//@ long read_at long long long
long read_at(long base, long at, long n) { struct reader r = { read_source, base }; return call_read(&r, at, n) * 2; }
static KEEP long read_next(struct reader *r, long at, long n) { long base = r->base; return r->read(r, at, n) - base; }
static KEEP long read_later(struct reader *r, long at, long n) { return read_next(r, at + 1, n) * 3; }
//@ long read_again long long long
long read_again(long base, long at, long n) { struct reader r = { read_source, base }; return read_later(&r, at, n) + n; }

// The same in functions whose callers hand on a parameter that they do not touch, also by several steps.
KEEP long inner(long a, long b, long c) { if (a > 5) { c = b * 3; other = c; } return p3(a, b, c) + 1; }
//@ long outer long long long
KEEP long outer(long a, long b, long c) { return inner(b, a, c) * 2; }
KEEP long inner4(long a, long b, long c, long d) { if (a > 5) { d = b * 3; other = d; } return p4(a, b, c, d) + 1; }
//@ long outer4 long long long long
KEEP long outer4(long a, long b, long c, long d) { if (a == 7) return 5; return inner4(b, a, c, d) * 2; }
//@ long outer4_more long long long long
KEEP long outer4_more(long a, long b, long c, long d) { return outer4(b, a, c, d) * 2 + 1; }
static KEEP long hidden2(long a, long b, long c, long d) { if (b > 5) { c = a * 3; other = c; d = a ^ b; seen = d; } return p4(a, b, c, d) + 1; }
//@ long calls_hidden2 long long long long
KEEP long calls_hidden2(long a, long b, long c, long d) { return hidden2(b, a, c, d) * 2; }
static KEEP long hidden_chain(long a, long b, long c, long d) { return hidden2(b, a, c, d) * 2; }
//@ long calls_chain long long long long
KEEP long calls_chain(long a, long b, long c, long d) { return hidden_chain(b, a, c, d) * 2; }
//@ long recursive long long long
KEEP long recursive(long a, long b, long c) { if (a > 5) { c = b * 3; other = c; } if (a > 0 && a < 10) return recursive(a - 1, b, c); return p3(a, b, c) + 1; }
//@ long looped long long long
KEEP long looped(long a, long b, long c) { long sum = 0; for (int k = 0; k < 3; k++) { sum += p3(a, b, c); c = b * k; other = c; } return sum; }
//@ long constant_or_own long long long
KEEP long constant_or_own(long a, long b, long c) { if (a > 5) c = 12; return p3(a, b, c) + 1; }

// Clang does not set an argument that the callee ignores, but it sets the ones after that.
KEEP long ignores_first(long a, long b, long c) { return total("ll", b, c) + 1; }
KEEP long ignores_second(long a, long b, long c) { return total("ll", a, c) * 3; }
//@ long skips_ignored long long
KEEP long skips_ignored(long a, long b) { return ignores_first(b, a, b * 3) + ignores_second(a, 1, b + 2); }

// A seventh argument that was compared, stored or made in an earlier block before it goes on the stack.
//@ long ptr7_compared long long long long long long
KEEP long ptr7_compared(long a, long b, long c, long d, long e, long f) { long x = a * b; if (x > c) seen++; return p7(a, b, c, d, e, f, x) + 1; }
//@ long ptr7_stored long long long long long long
KEEP long ptr7_stored(long a, long b, long c, long d, long e, long f) { long x = a * b + c; seen = x; return p7(a, b, c, d, e, f, x) + 1; }
//@ long ptr7_earlier long long long long long long
KEEP long ptr7_earlier(long a, long b, long c, long d, long e, long f) { long x; if (a > b) x = a - b; else x = b * 3; return p7(a, b, c, d, e, f, x) + 1; }
//@ long ptr8_compared long long long long long long
KEEP long ptr8_compared(long a, long b, long c, long d, long e, long f) { long x = a * b; if (x > c) seen++; return p8(a, b, c, d, e, f, x, x + 1) + 1; }
//@ long ptr8_stored long long long long long long
KEEP long ptr8_stored(long a, long b, long c, long d, long e, long f) { long x = a * b + c, y = d ^ e; seen = x; seen += y; return p8(a, b, c, d, e, f, x, y) + 1; }

// The same after a format.
//@ long var7_compared str long long long long long
KEEP long var7_compared(const char *kinds, long b, long c, long d, long e, long f) { long x = c * d; if (x > b) seen++; return total("llllll", b, c, d, e, f, x) + 1; }
//@ long var8_compared str long long long long long
KEEP long var8_compared(const char *kinds, long b, long c, long d, long e, long f) { long x = c * d; if (x > b) seen++; return total("lllllll", b, c, d, e, f, x, x ^ b) + 1; }

// Jumps to another function with all registers, and calls that each have words of their own on the stack.
//@ long jumps6 long long long long long long
KEEP long jumps6(long a, long b, long c, long d, long e, long f) { return p6(a, b, c, d, e, f); }
//@ long jumps6_checked long long long long long long
KEEP long jumps6_checked(long a, long b, long c, long d, long e, long f) { if (a > 5) seen++; else seen = b; return p6(a, b, c, d, e, f); }
//@ long jumps6_changed long long long long long long
KEEP long jumps6_changed(long a, long b, long c, long d, long e, long f) { if (a > 5) { f = b * 3; seen = f; } return p6(a, b, c, d, e, f); }
//@ long jumps7_changed long long long long long long long
KEEP long jumps7_changed(long a, long b, long c, long d, long e, long f, long g) { if (a > 5) { g = b * 3; seen = g; } return p7(a, b, c, d, e, f, g); }
//@ long calls7_changed long long long long long long long
KEEP long calls7_changed(long a, long b, long c, long d, long e, long f, long g) { if (a > 5) { g = b * 3; seen = g; } return p7(a, b, c, d, e, f, g) + 1; }
//@ long calls8_changed long long long long long long long long
KEEP long calls8_changed(long a, long b, long c, long d, long e, long f, long g, long h) { if (a > 5) { g = b * 3; seen = g; } return p8(a, b, c, d, e, f, g, h) + 1; }
//@ long calls7_twice long long long long long long
KEEP long calls7_twice(long a, long b, long c, long d, long e, long f) { long x = a * b; if (x > c) seen++; long y = p7(a, b, c, d, e, f, x); if (y > d) seen--; return p7(a, b, c, d, e, f, y) + x; }
//@ long calls7_either long long long long long long
KEEP long calls7_either(long a, long b, long c, long d, long e, long f) { long x = a * b; if (x > c) return p7(a, b, c, d, e, f, x) + 1; return p6(a, b, c, d, e, f) + 2; }
//@ long calls7_loop long long long
KEEP long calls7_loop(long a, long b, long c) { long sum = 0; for (long k = 0; k < 4; k++) { long x = a * k; if (x > c) seen++; sum += p7(a, b, c, k, 5, 6, x); } return sum; }

// Lists that only numbers are read from. Compilers save only the registers for those then, and leave out what nothing reads.
#define VARIADIC __attribute__((noinline, noclone))
VARIADIC double sum_numbers(int n, ...) { va_list a; va_start(a, n); double s = 0; for (int i = 0; i < n; i++) s = s * 2 + va_arg(a, double); va_end(a); return s; }
VARIADIC double sum_twice(int n, ...) { va_list a, b; va_start(a, n); va_start(b, n); double s = 0; for (int i = 0; i < n; i++) s += va_arg(a, double); for (int i = 0; i < n; i++) s = s * 2 + va_arg(b, double); return s; }
VARIADIC double two_numbers(int n, ...) { va_list a; va_start(a, n); double x = va_arg(a, double), y = va_arg(a, double); return n ? x - y * 3 : y; }
VARIADIC double maybe_two(int n, ...) { va_list a; if (n < 2) return n; va_start(a, n); double x = va_arg(a, double); if (n > 5) x = x * 3 + va_arg(a, double); return x; }
VARIADIC double after_one(double k, int n, ...) { va_list a; va_start(a, n); double s = k; while (n-- > 0) s = s * k + va_arg(a, double); return s; }
VARIADIC double after_three(double k, double l, float m, int n, ...) { va_list a; va_start(a, n); double s = k * l + m; while (n-- > 0) s = s * 2 + va_arg(a, double); return s; }
VARIADIC double times_one(double k, int n, ...) { va_list a; va_start(a, n); double s = va_arg(a, double); return s * k; }
VARIADIC double walk_numbers(int n, va_list a) { double s = 0; while (n-- > 0) s = s * 3 + va_arg(a, double); return s; }
VARIADIC double hands_list(int n, ...) { va_list a; va_start(a, n); double s = walk_numbers(n, a); return s + 1; }
VARIADIC double first_then_list(int n, ...) { va_list a; va_start(a, n); double s = va_arg(a, double); return walk_numbers(n - 1, a) + s * 7; }
VARIADIC double numbers_and_words(int n, ...) { va_list a; va_start(a, n); double s = 0; while (n-- > 0) { s = s * 3 + va_arg(a, double); s += va_arg(a, int); } return s; }
VARIADIC double after_words(int p, int q, int r, int t, int u, int n, ...) { va_list a; va_start(a, n); double s = p + q * 2 + r * 3 + t * 5 + u * 7; while (n-- > 0) s = s * 3 + va_arg(a, double); return s; }
VARIADIC double biggest_number(int n, ...) { va_list a; va_start(a, n); double s = va_arg(a, double); for (int i = 1; i < n; i++) { double x = va_arg(a, double); if (x > s) s = x; } return s; }
//@ f64 numbers_sum i32 i32
double numbers_sum(int a, int b) { double x = a, y = b; return sum_numbers(3, x, y, 1.5) + sum_numbers(11, x, y, 1., 2., 3., 4., 5., y, x, y, 2.5) + sum_twice(2, x, y); }
//@ f64 numbers_two i32 i32
double numbers_two(int a, int b) { double x = a, y = b; return two_numbers(1, x, y) + two_numbers(0, y, x) * 3 + maybe_two(a & 7, x, y); }
//@ f64 numbers_named i32 i32
double numbers_named(int a, int b) { double x = a & 7, y = b & 15; return after_one(x, 3, y, 1., x) + after_one(2, 9, y, 1., x, 3., 4., 5., 6., x, y) + times_one(x, 1, y); }
//@ f64 numbers_named3 i32 i32
double numbers_named3(int a, int b) { double x = a & 7, y = b & 15; return after_three(x, y, 1.5f, 3, y, 1., x) + after_three(2, x, 2.5f, 7, y, 1., x, 3., 4., x, y); }
//@ f64 numbers_hands i32 i32
double numbers_hands(int a, int b) { double x = a, y = b; return hands_list(3, x, y, x - y) + first_then_list(4, x, y, x - y, x + y) + hands_list(10, x, y, 1., 2., 3., 4., 5., 6., x, y); }
//@ f64 numbers_both i32 i32
double numbers_both(int a, int b) { double x = a, y = b; return numbers_and_words(3, x, a, y, b, x - y, 7) + after_words(a & 3, 2, 3, 4, b & 7, 3, x, y, x + y) + biggest_number(4, x, y, x - y, x + y); }

// These go to the stack as a whole once fewer registers for numbers are left than they have. Nothing says what the callee takes.
struct four_numbers { double a, b, c, d; };
struct two_numbers { double a, b; };
KEEP double takes_numbers(double a, double b, double c, double d, double e, double f, struct four_numbers s) { return a + b * 2 + c * 3 + d * 5 + e * 7 + f * 9 + s.a * 11 + s.b * 13 + s.c * 17 + s.d * 19; }
KEEP double takes_pair(int n, double a, double b, double c, double d, double e, double f, double g, struct two_numbers s, int m) { return n + a + b * 2 + c * 3 + d * 5 + e * 7 + f * 9 + g * 11 + s.a * 13 + s.b * 17 + m * 19; }
KEEP double (*volatile to_numbers)(double, double, double, double, double, double, struct four_numbers) = takes_numbers;
KEEP double (*volatile to_pair)(int, double, double, double, double, double, double, double, struct two_numbers, int) = takes_pair;
//@ f64 pass_numbers i32 i32
KEEP double pass_numbers(int x, int y) { struct four_numbers s = {x, y, 1.5, x}; return to_numbers(x, y, 2.5, x, y, 3.5, s); }
//@ f64 pass_pair i32 i32
KEEP double pass_pair(int x, int y) { struct two_numbers s = {y, 1.5}; return to_pair(x, y, 2.5, x, y, 3.5, x, 4.5, s, y); }

// GCC copies this to the stack through a register if it does not optimize.
struct __attribute__((aligned(16))) three_words { long a, b, c; };
KEEP long takes_aligned(int n, struct three_words s) { return s.a * 100 + s.b * 10 + s.c + n; }
KEEP long (*volatile to_aligned)(int, struct three_words) = takes_aligned;
//@ long pass_aligned long i32
KEEP long pass_aligned(long x, int n) { struct three_words s = {x, 5, n}; return to_aligned(n, s) + 1; }

// The callee is not known, so only the register behind it shows that the result before it is a number.
KEEP double two_numbers_in(double a, double b) { return a * 3 + b; }
KEEP double one_number_out(int k) { return k * 1.25; }
double (*volatile to_two)(double, double) = two_numbers_in;
double (*volatile to_one)(int) = one_number_out;
//@ f64 numbers_after_result i32 i32
KEEP double numbers_after_result(int k, int x) { return to_two(to_one(x), k) + to_two(x, to_one(k)); }
//@ f64 more_after_result i32 i32
KEEP double more_after_result(int k, int x) { double r = to_one(k); return r > x ? to_two(r, x) : r; }
