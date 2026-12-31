// A pointer that goes down in a loop, by as much as a variable says: see ../locals.c. It is not in tests/fixtures/*.c because it is still
// wrong in a unit, without a note, with Clang for ARM64 at `-O0`. The end of the array is where the first argument on the
// stack would be. With --readable, it is right.
#include <stdint.h>

//@ i32 var_step i32 i32
int var_step(int a, int b) { int x[8] = {a, b, 3, 4, a ^ b, 6, 7, 8}; int k = (b & 1) + 1; int *p = x + 8, s = 0; while (p > x + 1) { p -= k; s = s * 3 + *p; *p += s; } return s + x[0] + x[2] * 3 + x[6] * 5; }
