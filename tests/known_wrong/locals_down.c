// Pointers that go down in a loop, for tools/roundtrip.py --readable with `-O0`: see ../locals.c. They are not in tests/*.c
// because they are still wrong in other builds, without a note. With Clang for ARM64 and `-O1` or `-Os`, the end of the array
// is where the first argument on the stack would be, so the function seems to have variable arguments. `var_step` is wrong in
// a unit, too.
#include <stdint.h>

//@ i32 down_to_start i32 i32
int down_to_start(int a, int b) { int x[4] = {a, b, 3, a ^ b}; int *p = x + 4, s = 0; while (p > x) s = s * 3 + *--p; return s + x[0] - x[3]; }
//@ i32 ge_stop i32 i32
int ge_stop(int a, int b) { int x[4] = {a, b, 3, 4}; int *p = x + 4; while (p >= x + 1) *--p += 7; return x[0] + x[1] * 3 + x[2] * 5 + x[3] * 7; }
//@ i32 two_step i32 i32
int two_step(int a, int b) { int x[6] = {a, b, 3, 4, a ^ b, 6}; int *p = x + 6, s = 0; while (p > x + 1) { p -= 2; s = s * 3 + *p; *p += 5; } return s + x[0] + x[1] * 3 + x[2] * 5 + x[4]; }
//@ i32 two_step_ge i32 i32
int two_step_ge(int a, int b) { int x[6] = {a, b, 3, 4, a ^ b, 6}; int *p = x + 6, s = 0; while (p >= x + 2) { p -= 2; s = s * 3 + *p; *p += 5; } return s + x[0] + x[1] * 3 + x[2] * 5 + x[4]; }
//@ i32 var_step i32 i32
int var_step(int a, int b) { int x[8] = {a, b, 3, 4, a ^ b, 6, 7, 8}; int k = (b & 1) + 1; int *p = x + 8, s = 0; while (p > x + 1) { p -= k; s = s * 3 + *p; *p += s; } return s + x[0] + x[2] * 3 + x[6] * 5; }
//@ i32 old_value i32 i32
int old_value(int a, int b) { int x[6] = {a, b, 3, 4, a ^ b, 6}, s = 0; int *p = x + 5, *q; do { q = p; --p; s = s * 3 + *p; *p += 5; } while (q > x + 1); return s + x[0] + x[1] * 3 + x[2] * 5 + x[3] * 7 + x[4] * 9 + x[5] * 11; }
//@ i32 old_break i32 i32
int old_break(int a, int b) { int x[6] = {a, b, 3, 4, a ^ b, 6}, s = 0; int *p = x + 5; for (;;) { int *q = p--; s = s * 3 + *p; *p += 5; if (q <= x + 1) break; } return s + x[0] + x[1] * 3 + x[2] * 5 + x[3] * 7 + x[4] * 9 + x[5] * 11; }
