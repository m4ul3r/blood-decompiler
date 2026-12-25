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
int64_t t_twice(int64_t x, int64_t y) { return twice(3, x, y, x ^ y) + twice(8, x, y, x, y, 1l, 2l, 3l, x); }
//@ i64 t_restart i64 i64
int64_t t_restart(int64_t x, int64_t y) { return restart(2, x, y) + restart(7, x, y, 1l, 2l, 3l, y, x); }
//@ i32 t_pick i32 i32
int t_pick(int a, int b) { return pick(&a, 0) + pick(0, 1, a) * 3 + pick(0, 2, a, b) * 5 + pick(&b, 3, b, a, 4) + pick(0, 9); }
//@ i64 t_mid i64 i64
int64_t t_mid(int64_t x, int64_t y) { return copy_mid(3, x, y, x ^ y); }
