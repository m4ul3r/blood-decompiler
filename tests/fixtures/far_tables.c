// Tables whose first index is far from 0, for tools/roundtrip.py: see roundtrip.c for what the `//@` lines mean. Compilers join that index
// and the address, so the code names a place that has nothing to do with the table, or that is not there at all.
#include <stdint.h>

typedef uint8_t u8; typedef uint32_t u32;
#define KEEP __attribute__((noinline))

static const int32_t words[8] = { 3, 1, 4, 1, 5, 9, 2, 6 };
static const u8 bytes[12] = { 27, 18, 28, 18, 28, 45, 90, 45, 23, 53, 60, 2 };
static const int16_t halves[6] = { -5, 77, -900, 1234, 9, -31 };
static const double numbers[4] = { 0.5, -3.25, 1e9, 77 };
static const char *const names[5] = { "alpha", "beta", "gamma", "delta", "epsilon" };
//@ i32 far_word u32
KEEP int32_t far_word(u32 a) { int32_t k = (int32_t)(a % 10) + 999; return k >= 1000 && k < 1008 ? words[k - 1000] : -1; }
//@ i32 far_byte u32
KEEP int32_t far_byte(u32 a) { int32_t k = (int32_t)(a % 14) - 60001; return k >= -60000 && k < -59988 ? bytes[k + 60000] : -1; }
//@ i32 far_loop i32
KEEP int32_t far_loop(int32_t a) { u32 t = (u32)a; for (int32_t i = 20000; i < 20006; i++) t = t * 3 + (u32)halves[i - 20000] * (u32)i; return (int32_t)t; }
//@ f64 far_number u32
KEEP double far_number(u32 a) { u32 k = a % 6 + 4999; return k - 5000u < 4 ? numbers[k - 5000] : 1; }
static KEEP int32_t letters(const char *s) { u32 t = 0; while (*s) t = t * 31 + (u8)*s++; return (int32_t)t; }
// Nothing but the lowest index is known here, as for the names of tokens after those of single characters.
static KEEP const char *name_of(int32_t k) { return k >= 257 ? names[k - 257] : "none"; }
//@ i32 far_name u32
KEEP int32_t far_name(u32 a) { return letters(name_of((int32_t)(a % 6) + 256)); }
// Two tables, one of them from its end.
//@ i32 two_far u32
KEEP int32_t two_far(u32 a) { int32_t k = (int32_t)(a % 8) + 3000; if (k < 3000 || k >= 3008) return 0; return words[k - 3000] * 5 - words[3007 - k]; }
