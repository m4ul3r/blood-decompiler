// How wide a result is, and which parts it has, for tools/roundtrip.py: see roundtrip.c for what the `//@` lines mean.
#include <stdint.h>

typedef uint8_t u8; typedef uint32_t u32; typedef uint64_t u64;
#define KEEP __attribute__((noinline))

struct flag_and_word { u8 flag; u32 word; };
struct two_numbers { double a, b; };

#ifndef OUTSIDE
// Writing 32 bits clears the other 32, so this is the same code as for an `int`, and output for reading declares
// that. A caller widens it, and the round trip accepts either way to do so.
//@ u64 half_of_shift i64
KEEP u64 half_of_shift(int64_t a) { return (u32)(a >> 1); }
// Here the upper half is no extension of the lower one. `tests/wide_cut.sh` stands for a decompiler that loses it,
// which the round trip must not accept.
//@ i64 whole_word i64 i64
KEEP int64_t whole_word(int64_t a, int64_t b) { return a * 3 + b; }

// GCC moves a minus into a divisor that it can negate for free: a difference, or one that is taken from a constant.
// The smallest number divided by -1 traps.
//@ i32 minus_over_difference i32 i32 i32
KEEP int32_t minus_over_difference(int32_t a, int32_t b, int32_t c) { a = (int32_t)((u32)a << 31); return -(u32)(a / ((b & 3) + 2 - (c & 1))); }
//@ i32 rest_minus_quotient i32 i32 i32
KEEP int32_t rest_minus_quotient(int32_t a, int32_t b, int32_t c) { a = (int32_t)((u32)a << 31); return c - (u32)(a / (4 - (b & 3))); }
// It leaves a divisor alone that is just a name, as this one is without optimization, so that needs no cast.
//@ i32 minus_over_name i32 i32
KEEP int32_t minus_over_name(int32_t a, int32_t b) { a = (int32_t)((u32)a << 31); b = (b & 3) + 1; return -(u32)(a / b) ^ b; }

// A zero in the second member takes an instruction that clears the upper half of the register, with whatever was in the
// register before still between the two.
KEEP struct flag_and_word flag_and_zero(float a, float b) { return (struct flag_and_word){a < b, 0}; }
// The second number is this function's own on one path, where it also needs it for something else, and what
// another function returns on the other. That one takes more than fits into registers, so calling it is no jump.
static KEEP struct two_numbers scaled(struct two_numbers p, int64_t by, struct two_numbers q, struct two_numbers r, struct two_numbers s, double t) {
    return (struct two_numbers){p.a * by + q.a - r.a + s.a * t, p.b - q.b + r.b - s.b};
}
KEEP struct two_numbers own_or_passed(int8_t a, int8_t b, int8_t c) {
    if (a < c) return scaled((struct two_numbers){b, a}, b - a, (struct two_numbers){-(double)a, a}, (struct two_numbers){b - 0.25, c + 0.25}, (struct two_numbers){a - 0.25, a + 0.25}, c);
    return (struct two_numbers){c + 0.25, a};
}
#else
//@outside
struct flag_and_word flag_and_zero(float a, float b);
struct two_numbers own_or_passed(int8_t a, int8_t b, int8_t c);

//@ void uses_flag_and_zero i32 i32 u32*
void uses_flag_and_zero(int32_t a, int32_t b, u32 *to) { struct flag_and_word r = flag_and_zero((int16_t)a / 4.0f, (int16_t)b / 4.0f); to[0] = r.flag; to[1] = r.word; }
//@ void uses_own_or_passed i32 i32 f64*
void uses_own_or_passed(int32_t a, int32_t b, double *to) { struct two_numbers r = own_or_passed(a, b, a ^ b); to[0] = r.a; to[1] = r.b; }
#endif
