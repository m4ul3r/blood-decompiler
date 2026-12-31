// Functions that read their variable arguments by themselves, for tools/roundtrip.py: what they do with the list. See
// roundtrip.c for the `//@` lines.
#include <stdarg.h>
#include <stdint.h>
#define APART __attribute__((noinline))
APART int64_t walk(int n, va_list ap) { int64_t s = 0; while (n-- > 0) s = s * 31 + va_arg(ap, int64_t); return s; }
APART int64_t twice(int n, ...) { va_list ap, again; va_start(ap, n); va_copy(again, ap); int64_t a = walk(n, ap); va_end(ap); int64_t b = walk(n, again); va_end(again); return a * 3 + b; }
APART int64_t restart(int n, ...) { va_list ap; int64_t s = 0; va_start(ap, n); for (int i = 0; i < n; i++) s = s * 7 + va_arg(ap, int64_t); va_end(ap); va_start(ap, n); for (int i = 0; i < n; i++) s = s * 5 + va_arg(ap, int64_t); va_end(ap); return s; }
APART int pick(void *a, int what, ...) { va_list l; int r = 0; va_start(l, what); switch (what) { case 0: r = 7; break; case 1: r = va_arg(l, int); break; case 2: { int x = va_arg(l, int), y = va_arg(l, int); r = x * 3 - y; break; } case 3: { int x = va_arg(l, int), y = va_arg(l, int), z = va_arg(l, int); r = x + y * 5 + z * 7; break; } default: r = -1; } va_end(l); return r + (a != 0); }
APART int64_t copy_mid(int n, ...) { va_list ap, q; va_start(ap, n); int64_t s = va_arg(ap, int64_t); va_copy(q, ap); s = s * 3 + walk(n - 1, ap); s = s * 5 + va_arg(q, int64_t); va_end(q); va_end(ap); return s; }
//@ i64 t_twice i64 i64
int64_t t_twice(int64_t x, int64_t y) { return twice(3, x, y, x ^ y) + twice(8, x, y, x, y, 1ll, 2ll, 3ll, x); }
//@ i64 t_restart i64 i64
int64_t t_restart(int64_t x, int64_t y) { return restart(2, x, y) + restart(7, x, y, 1ll, 2ll, 3ll, y, x); }
//@ i32 t_pick i32 i32
int t_pick(int a, int b) { return pick(&a, 0) + pick(0, 1, a) * 3 + pick(0, 2, a, b) * 5 + pick(&b, 3, b, a, 4) + pick(0, 9); }
//@ i64 t_mid i64 i64
int64_t t_mid(int64_t x, int64_t y) { return copy_mid(3, x, y, x ^ y); }
APART int64_t through_last(int n, ...) { va_list l; va_start(l, n); int64_t s = 0; while (n--) s = s * 3 + va_arg(l, int64_t); int64_t *p = va_arg(l, int64_t *); s += p[0] * 5 + p[1]; p[1] = s; va_end(l); return s; }
//@ i64 t_through_last i64 i64
int64_t t_through_last(int64_t x, int64_t y) { int64_t t[2] = { x, y }; return through_last(8, x, y, x, y, 1ll, 2ll, 3ll, 4ll, t) + t[0] + t[1]; }
// Lists of numbers. A `long double` is on the stack at a multiple of 16, and if nothing else reads the list, its address is all
// that is left of it. For the others, the test of how many registers the caller has filled stays.
// On ARM64, a `long double` has 128 bits and comes in a vector register. Lists with those are still wrong there.
APART double long_ones(int n, ...) { va_list l; va_start(l, n); long double a = va_arg(l, long double), b = va_arg(l, long double); va_end(l); return (double)(a * 3 - b) + n; }
APART double word_and_long(int n, ...) { va_list l; va_start(l, n); int64_t k = va_arg(l, int64_t); long double v = va_arg(l, long double); int64_t j = va_arg(l, int64_t); va_end(l); return (double)v * k + j + n; }
APART double number_and_long(int n, ...) { va_list l; va_start(l, n); double k = va_arg(l, double); long double v = va_arg(l, long double); double j = va_arg(l, double); va_end(l); return (double)v * k + j + n; }
APART double after_eight(int64_t a, int64_t b, int64_t c, int64_t d, int64_t e, int64_t f, int64_t g, int64_t h, ...) { va_list l; va_start(l, h); long double v = va_arg(l, long double); double w = va_arg(l, double); va_end(l); return (double)v + w * 3 + a + b + c + d + e + f + g * 5 + h; }
APART double after_seven(int64_t a, int64_t b, int64_t c, int64_t d, int64_t e, int64_t f, int64_t g, ...) { va_list l; va_start(l, g); long double v = va_arg(l, long double); va_end(l); return (double)v + a + b + c + d + e + f + g * 3; }
APART double one_number(int n, ...) { va_list l; va_start(l, n); double v = va_arg(l, double); va_end(l); return v * 2 + n; }
APART double all_long(int n, ...) { va_list l; double s = 0; va_start(l, n); for (int i = 0; i < n; i++) s = s * 2 + (double)va_arg(l, long double); va_end(l); return s; }
//@only x86-64
//@ f64 t_long_ones i32 i32
double t_long_ones(int x, int y) { return long_ones(2, (long double)x, (long double)y); }
//@ f64 t_word_and_long i32 i32
double t_word_and_long(int x, int y) { return word_and_long(2, (int64_t)x, (long double)y, (int64_t)y - x); }
//@ f64 t_number_and_long i32 i32
double t_number_and_long(int x, int y) { return number_and_long(1, (double)x, (long double)y, y * 0.5); }
//@ f64 t_after_eight i32 i32
double t_after_eight(int x, int y) { return after_eight(1, 2, 3, x, 5, 6, y, 8, (long double)x, (double)y); }
//@ f64 t_after_seven i32 i32
double t_after_seven(int x, int y) { return after_seven(1, 2, 3, x, 5, 6, y, (long double)x); }
//@ f64 t_one_number i32
double t_one_number(int x) { return one_number(7, (double)x); }
//@ f64 t_all_long i32 i32
double t_all_long(int x, int y) { return all_long(3, (long double)x, (long double)y, 1.5L); }
// Only the registers for numbers are saved here, and what the list takes for the start of that area is below the stack cookie.
APART double many_numbers(int a, int b, int c, int d, int e, int n, ...) { va_list l; double s = 0; va_start(l, n); for (int i = 0; i < n; i++) s = s * 2 + va_arg(l, double); va_end(l); return s + a + b * 2 + e; }
APART double after_two_numbers(double x, double y, int n, ...) { va_list l; va_start(l, n); double s = n ? x : y; s += va_arg(l, double) * 3; va_end(l); return s; }
//@ f64 t_many_numbers i32 i32
double t_many_numbers(int x, int y) { return many_numbers(1, x, 3, 4, y, 10, 1.5, (double)x, 3.5, (double)y, 5.5, 6.5, 7.5, 8.5, 9.5, 10.5); }
//@ f64 t_after_two_numbers i32 i32
double t_after_two_numbers(int x, int y) { return after_two_numbers(x, y, x & 1, y * 0.5); }
#ifdef __x86_64__
APART double all_quads(int n, ...) { va_list l; __float128 s = 0; va_start(l, n); for (int i = 0; i < n; i++) s = s * 2 + va_arg(l, __float128); va_end(l); return (double)s; }
//@ f64 t_all_quads i32 i32
double t_all_quads(int x, int y) { __float128 v = x; return all_quads(3, v + 1, v, (__float128)y); }
#endif
#ifdef __x86_64__
struct __attribute__((aligned(16))) three_words { int64_t a, b, c; };
APART int64_t takes_three(int n, ...) { va_list l; va_start(l, n); struct three_words v = va_arg(l, struct three_words); va_end(l); return v.a * 5 + v.b * 3 + v.c + n; }
//@ i64 t_takes_three i64 i32
int64_t t_takes_three(int64_t x, int y) { struct three_words v = {x, 5, y}; return takes_three(y, v) + 1; }
#endif
#ifdef __x86_64__
APART int64_t behind_a_gap(int64_t a, int64_t b, int64_t c, int64_t d, int64_t e, int64_t f, int64_t g, ...) { va_list l; va_start(l, g); __int128 v = va_arg(l, __int128); va_end(l); return (int64_t)(v >> 64) * 3 + (int64_t)v + a + b + c + d + e + f + g; }
//@ i64 t_behind_a_gap i64 i64
int64_t t_behind_a_gap(int64_t x, int64_t y) { return behind_a_gap(1, 2, 3, 4, 5, 6, 7, (__int128)y << 64 | (uint64_t)x); }
#endif
#ifdef __x86_64__
struct __attribute__((aligned(32))) four_words { int64_t a, b, c, d; };
APART int64_t takes_four(int n, ...) { va_list l; va_start(l, n); int64_t k = va_arg(l, int64_t); struct four_words v = va_arg(l, struct four_words); va_end(l); return v.a * 7 + v.b * 5 + v.c * 3 + v.d + n * k; }
//@ i64 t_takes_four i64 i32
int64_t t_takes_four(int64_t x, int y) { struct four_words v = {x, 2, y, 4}; return takes_four(y, x, v) + 1; }
#endif
APART double all_named(int64_t i, int64_t j, int64_t k, int64_t l, int64_t m, int64_t n, int64_t o, int64_t p, double a, double b, double c, double d, double e, double f, double g, double h, ...) { va_list r; va_start(r, h); double v = va_arg(r, double); va_end(r); return i + j * 2 + k + l * 3 + m + n + o * 5 + p + a + b * 2 + c * 3 + d * 5 + e * 7 + f * 9 + g * 11 + h * 13 + v * 17; }
//@ f64 t_all_named i32 i32
double t_all_named(int x, int y) { return all_named(1, x, 3, y, 5, 6, x, 8, x, y, 1.5, x, 2.5, y, 3.5, x, (double)y); }
APART double nine_in_a_row(int n, ...) { va_list l; va_start(l, n); double s = 0; for (int i = 0; i < 9; i++) s = s * 2 + va_arg(l, double); va_end(l); return s + n; }
//@ f64 t_nine_in_a_row i32 i32
double t_nine_in_a_row(int x, int y) { return nine_in_a_row(x, (double)y, 1.5, (double)x, 2.5, (double)y, 3.5, (double)x, 4.5, (double)y); }
APART double numbers_named(double a, double b, double c, double d, double e, double f, double g, double h, ...) { va_list r; va_start(r, h); double v = va_arg(r, double); va_end(r); return a + b * 2 + c * 3 + d * 5 + e * 7 + f * 9 + g * 11 + h * 13 + v * 17; }
//@ f64 t_numbers_named i32 i32
double t_numbers_named(int x, int y) { return numbers_named(x, y, 1.5, x, 2.5, y, 3.5, x, (double)y); }
#ifdef __x86_64__
APART double sum_whole(int n, ...) { va_list l; va_start(l, n); __float128 s = 0; while (n--) s = s * 2 + va_arg(l, __float128); va_end(l); return (double)s; }
APART double hand_on(__float128 x) { return sum_whole(1, x); }
//@ f64 t_hand_on i32 i32
double t_hand_on(int x, int y) { return hand_on((__float128)x / 3 + y); }
#endif
struct two { double a, b; };
APART double two_after_seven(double a, double b, double c, double d, double e, double f, double g, int n, ...) { va_list l; va_start(l, n); struct two s = va_arg(l, struct two); int m = va_arg(l, int); va_end(l); return a + b * 2 + c * 3 + d * 5 + e * 7 + f * 9 + g * 11 + n + s.a * 13 + s.b * 17 + m; }
//@ f64 t_two_after_seven i32 i32
double t_two_after_seven(int x, int y) { return two_after_seven(x, y, 1.5, x, 2.5, y, 3.5, y, (struct two){x, 4.5}, x); }
struct small { float a, b, c; };
APART double small_numbers(int n, ...) { va_list l; va_start(l, n); struct small s = va_arg(l, struct small); va_end(l); return s.a + s.b * 3 + s.c * 5 + n; }
//@ f64 t_small_numbers i32 i32
double t_small_numbers(int x, int y) { return small_numbers(x, (struct small){y, 8.5f, x}); }
struct unread { int64_t a, b, c; };
APART double unread_words(double a, struct unread s, int c, int d, ...) { va_list l; va_start(l, d); double r = a + c * 2 + d * 3; r = r * 2 + va_arg(l, int); r = r * 2 + va_arg(l, int64_t); r = r * 2 + va_arg(l, double); r = r * 2 + va_arg(l, int64_t); r = r * 2 + va_arg(l, double); r = r * 2 + va_arg(l, int64_t); r = r * 2 + va_arg(l, int64_t); r = r * 2 + va_arg(l, int64_t); va_end(l); return r; }
//@ f64 t_unread_words i32 i32
double t_unread_words(int x, int y) { return unread_words(x, (struct unread){y, y, y}, 1, 2, 3, (int64_t)y, 12.5, (int64_t)y, 2.5, (int64_t)x + y, (int64_t)x + y, (int64_t)y); }
//@only arm64
#ifdef __aarch64__
APART double after_number(double x, ...) { va_list l; va_start(l, x); double v = va_arg(l, double); va_end(l); return v * 3 - x; }
APART double after_both(double x, int n, ...) { va_list l; va_start(l, n); double s = x; for (int i = 0; i < n; i++) s = s * 2 + va_arg(l, double); s += va_arg(l, int64_t); va_end(l); return s; }
//@ f64 t_after_number i32 i32
double t_after_number(int x, int y) { return after_number(x, (double)y); }
//@ f64 t_after_both i32 i32
double t_after_both(int x, int y) { return after_both(x, 2, (double)y, 1.5, (int64_t)x - y); }
#endif
#ifdef __aarch64__
APART int64_t all_wide(int n, ...) { va_list l; va_start(l, n); __int128 s = 0; for (int i = 0; i < n; i++) s = s * 3 + va_arg(l, __int128); va_end(l); return (int64_t)(s >> 64) * 5 + (int64_t)s; }
//@ i64 t_all_wide i64 i64
int64_t t_all_wide(int64_t x, int64_t y) { return all_wide(5, (__int128)x << 64 | (uint64_t)y, (__int128)y, (__int128)5, (__int128)x * y, (__int128)7); }
#endif
#ifdef __aarch64__
APART double row_of_numbers(int n, double a, double b, double c, ...) { va_list l; va_start(l, c); double s = n + a * 3 + b * 5 + c; s = s * 2 + va_arg(l, double); s = s * 2 + va_arg(l, double); s = s * 2 + va_arg(l, double); s = s * 2 + va_arg(l, double); s = s * 2 + va_arg(l, double); s = s * 2 + va_arg(l, double); s = s * 2 + va_arg(l, double); s = s * 2 + va_arg(l, double); va_end(l); return s; }
//@ f64 t_row_of_numbers i32 i32
double t_row_of_numbers(int x, int y) { return row_of_numbers(x, y, 1.5, x, (double)y, 2.5, (double)x, 3.5, 4.5, (double)y, 5.5, (double)x); }
#endif
#ifdef __aarch64__
APART double unread_name(int n, ...) { va_list l; va_start(l, n); double v = va_arg(l, double), w = va_arg(l, double); va_end(l); return v * 5 + w; }
//@ f64 t_unread_name i32 i32
double t_unread_name(int x, int y) { return unread_name(3, (double)((long double)x + y), 1.5); }
#endif
