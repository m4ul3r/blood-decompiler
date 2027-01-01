// Signed divisions by powers of two for tools/roundtrip.py. A compiler makes a shift of them, and moves a negative number up before it, so that
// the result is rounded to zero. See roundtrip.c for the `//@` lines.
#include <stdint.h>

__attribute__((noinline)) int mix(int a, int b) { return a * 31 + (b ^ (b >> 3)); }

//@ i32 eighth i32
int eighth(int x) { return x / 8; }
//@ i32 half i32
int half(int x) { return x / 2; }
//@ i32 largest_part i32
int largest_part(int x) { return x / 0x40000000; }
//@ i64 part_of_long i64
int64_t part_of_long(int64_t x) { return x / 1024; }
//@ i64 part_of_widened i32
int64_t part_of_widened(int x) { return (int64_t)x / 64; }
//@ i32 part_of_short i32
int part_of_short(int x) { short s = (short)x; return s / 4; }
//@ i32 part_of_byte i32
int part_of_byte(int x) { signed char c = (signed char)x; return c / 16; }
//@ i32 rounded_up i32
int rounded_up(int x) { return (x + 3) / 4; }
//@ i32 negative_part i32
int negative_part(int x) { return x / -4; }
//@ i32 minus_part i32
int minus_part(int x) { return -(x / 32); }
//@ i32 rest i32
int rest(int x) { return x % 16; }
//@ i32 odd i32
int odd(int x) { return x % 2; }
//@ i64 rest_of_long i64
int64_t rest_of_long(int64_t x) { return x % 2; }
//@ i64 larger_rest_of_long i64
int64_t larger_rest_of_long(int64_t x) { return x % 4096; }
//@ i32 whole_parts i32
int whole_parts(int x) { return x / 16 * 16; }
//@ i32 both i32
int both(int x) { return mix(x / 8, x % 8); }
//@ i32 bit_at u8* i32
int bit_at(const uint8_t *p, int at) { at &= 63; return (p[at / 8] >> (at & 7)) & 1; }
//@ i32 scaled i32 i32
int scaled(int x, int y) { return mix(x * 100 / 4096, y / 4); }
// None of these rounds to zero.
//@ i32 shifted i32
int shifted(int x) { return x >> 3; }
//@ i32 one_short i32
int one_short(int x) { if (x < 0) x += 6; return x >> 3; }
//@ i32 one_more i32
int one_more(int x) { if (x < 0) x += 8; return x >> 3; }
//@ i32 other_shift i32
int other_shift(int x) { if (x < 0) x += 7; return x >> 2; }
//@ i32 other_sign i32
int other_sign(int x) { if (x > 0) x += 7; return x >> 3; }
//@ i32 moved_and_kept i32 i32*
int moved_and_kept(int x, int *p) { if (x < 0) x += 7; p[0] = x; return x >> 3; }
//@ i32 two_shifts i32
int two_shifts(int x) { if (x < 0) x += 7; return mix(x >> 3, x >> 2); }
//@ i32 cleared i32
int cleared(int x) { if (x < 0) x += 15; return x & 15; }
