// A pointer that goes down in a loop, by as much as a variable says, for tools/roundtrip.py --readable with `-O0`: see
// ../locals.c. It is not in tests/*.c because it is still wrong in other builds, without a note. With Clang for ARM64 and
// `-O1` or `-Os`, the end of the array is where the first argument on the stack would be, so the function seems to have
// variable arguments. A unit is wrong there, too.
#include <stdint.h>

//@ i32 var_step i32 i32
int var_step(int a, int b) { int x[8] = {a, b, 3, 4, a ^ b, 6, 7, 8}; int k = (b & 1) + 1; int *p = x + 8, s = 0; while (p > x + 1) { p -= k; s = s * 3 + *p; *p += s; } return s + x[0] + x[2] * 3 + x[6] * 5; }
