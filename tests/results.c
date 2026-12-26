// What functions return that nothing in their file calls, for tools/roundtrip.py: see roundtrip.c for what the `//@`
// lines mean. The callers are in a library of their own, which the decompiler does not get to see. So only the function
// itself shows which registers hold a part of its result.
#include <stdint.h>

#define KEEP __attribute__((noinline))

struct two_numbers { double a, b; };
struct three_numbers { double a, b, c; };
struct four_numbers { double a, b, c, d; };
struct two_small { float a, b; };
struct three_small { float a, b, c; };
struct four_small { float a, b, c, d; };
struct small_and_wide { float a, b; double c; };
struct word_and_number { int64_t a; double b; };
struct number_and_word { double a; int64_t b; };
struct two_words { int64_t a, b; };
struct word_and_byte { uint64_t a; uint8_t b; };

#ifndef OUTSIDE
KEEP struct two_numbers sum_and_difference(double a, double b) { return (struct two_numbers){ a + b, a - b }; }
KEEP struct three_numbers three_ways(double a, double b) { return (struct three_numbers){ a + b, a - b, b * 0.5 }; }
KEEP struct four_numbers four_ways(double a, double b) { return (struct four_numbers){ a + b, a - b, b * 0.5, a * 3 }; }
KEEP struct two_small small_sums(float a, float b) { return (struct two_small){ a + b, a - b }; }
KEEP struct three_small three_small_ways(float a, float b) { return (struct three_small){ a + b, a - b, b * 0.5f }; }
KEEP struct four_small four_small_ways(float a, float b) { return (struct four_small){ a + b, a - b, b * 0.5f, a * 3 }; }
KEEP struct small_and_wide small_then_wide(float a, float b, double c) { return (struct small_and_wide){ a + b, a * b, c + a }; }
KEEP struct word_and_number word_then_number(int64_t a, double b) { return (struct word_and_number){ a * 7, b * 0.25 }; }
KEEP struct number_and_word number_then_word(double a, int64_t b) { return (struct number_and_word){ a * 0.25, b - 9 }; }
KEEP struct two_words quotient_and_rest(int64_t a, int64_t b) { b = (b & 255) + 1; return (struct two_words){ a / b, a % b }; }

// One part of the result is an argument that the function only copies. It also calculates with the copy.
KEEP struct number_and_word keeps_word(int64_t a) { return (struct number_and_word){ (double)(int16_t)a, a }; }
KEEP struct two_words extends_word(int32_t a) { return (struct two_words){ (int16_t)a * 5, a }; }
KEEP struct word_and_byte tagged_word(uint64_t a, uint8_t tag) { return (struct word_and_byte){ a + 1, tag ^ (a >> 56) }; }

// One path gives the argument back, and the other one what another function returns.
static KEEP struct three_numbers scaled(double by, struct three_numbers p) { return (struct three_numbers){ p.a * by, p.b * by, p.c * by }; }
KEEP struct three_numbers given_or_scaled(struct three_numbers p, float by) { return p.a < p.b ? p : scaled(by, p); }

// The other function only changes the first number, so the second one has to be there before.
KEEP struct two_numbers turns_first(struct two_numbers p) { p.a = -p.a; return p; }
KEEP struct two_numbers through_other(double a, double b) { return turns_first((struct two_numbers){ a * 2, b * 3 }); }

// Nothing on the stack is left for the caller, although its address may still be in a register.
struct pieces { int32_t v[4]; };
KEEP int32_t picks_piece(int32_t k, struct pieces p, int32_t a, int32_t b) { return p.v[k & 3] < a ? a : b; }

#else
//@outside
struct two_numbers sum_and_difference(double a, double b);
struct three_numbers three_ways(double a, double b);
struct four_numbers four_ways(double a, double b);
struct two_small small_sums(float a, float b);
struct three_small three_small_ways(float a, float b);
struct four_small four_small_ways(float a, float b);
struct small_and_wide small_then_wide(float a, float b, double c);
struct word_and_number word_then_number(int64_t a, double b);
struct number_and_word number_then_word(double a, int64_t b);
struct two_words quotient_and_rest(int64_t a, int64_t b);
struct number_and_word keeps_word(int64_t a);
struct two_words extends_word(int32_t a);
struct word_and_byte tagged_word(uint64_t a, uint8_t tag);
struct three_numbers given_or_scaled(struct three_numbers p, float by);
struct two_numbers through_other(double a, double b);
struct pieces { int32_t v[4]; };
int32_t picks_piece(int32_t k, struct pieces p, int32_t a, int32_t b);

// Whole numbers, so that no calculation gives "not a number".
#define NUMBER(x) ((double)(int16_t)(x) / 4)
//@ void uses_two_numbers i32 i32 f64*
void uses_two_numbers(int32_t a, int32_t b, double *to) { struct two_numbers r = sum_and_difference(NUMBER(a), NUMBER(b)); to[0] = r.a; to[1] = r.b; }
//@ void uses_three_numbers i32 i32 f64*
void uses_three_numbers(int32_t a, int32_t b, double *to) { struct three_numbers r = three_ways(NUMBER(a), NUMBER(b)); to[0] = r.a; to[1] = r.b; to[2] = r.c; }
//@ void uses_four_numbers i32 i32 f64*
void uses_four_numbers(int32_t a, int32_t b, double *to) { struct four_numbers r = four_ways(NUMBER(a), NUMBER(b)); to[0] = r.a; to[1] = r.b; to[2] = r.c; to[3] = r.d; }
//@ void uses_two_small i32 i32 f32*
void uses_two_small(int32_t a, int32_t b, float *to) { struct two_small r = small_sums(NUMBER(a), NUMBER(b)); to[0] = r.a; to[1] = r.b; }
//@ void uses_three_small i32 i32 f32*
void uses_three_small(int32_t a, int32_t b, float *to) { struct three_small r = three_small_ways(NUMBER(a), NUMBER(b)); to[0] = r.a; to[1] = r.b; to[2] = r.c; }
//@ void uses_four_small i32 i32 f32*
void uses_four_small(int32_t a, int32_t b, float *to) { struct four_small r = four_small_ways(NUMBER(a), NUMBER(b)); to[0] = r.a; to[1] = r.b; to[2] = r.c; to[3] = r.d; }
// Compare each member at its own width: a double cannot distinguish adjacent words above 2^53.
//@ void uses_small_and_wide i32 i32 f32* f64*
void uses_small_and_wide(int32_t a, int32_t b, float *small, double *wide) { struct small_and_wide r = small_then_wide(NUMBER(a), NUMBER(b), NUMBER(a - b)); small[0] = r.a; small[1] = r.b; *wide = r.c; }
//@ i64 uses_word_and_number i64 i32 f64*
int64_t uses_word_and_number(int64_t a, int32_t b, double *to) { struct word_and_number r = word_then_number(a, NUMBER(b)); *to = r.b; return r.a; }
//@ i64 uses_number_and_word i64 i32 f64*
int64_t uses_number_and_word(int64_t a, int32_t b, double *to) { struct number_and_word r = number_then_word(NUMBER(b), a); *to = r.a; return r.b; }
//@ void uses_two_words i64 i64 i64*
//@lost uses_two_words x86-64 .* -O[123s].*
void uses_two_words(int64_t a, int64_t b, int64_t *to) { struct two_words r = quotient_and_rest(a, b); to[0] = r.a; to[1] = r.b; }
//@ i64 uses_kept_word i64 f64*
int64_t uses_kept_word(int64_t a, double *to) { struct number_and_word r = keeps_word(a); *to = r.a; return r.b; }
// Only the low byte of the second word belongs to the result, not the trailing padding.
//@ u64 uses_tagged_word u64 u8 u8*
uint64_t uses_tagged_word(uint64_t a, uint8_t tag, uint8_t *to) { struct word_and_byte r = tagged_word(a, tag); *to = r.b; return r.a; }
//@ void uses_extended_word i32 i64*
void uses_extended_word(int32_t a, int64_t *to) { struct two_words r = extends_word(a); to[0] = r.a; to[1] = r.b; }
//@ void uses_given_or_scaled i32 i32 f64*
//@lost uses_given_or_scaled arm64 clang -O[123]
void uses_given_or_scaled(int32_t a, int32_t b, double *to) { struct three_numbers r = given_or_scaled((struct three_numbers){ NUMBER(a), NUMBER(b), NUMBER(a ^ b) }, 3); to[0] = r.a; to[1] = r.b; to[2] = r.c; }
//@ void uses_through_other i32 i32 f64*
void uses_through_other(int32_t a, int32_t b, double *to) { struct two_numbers r = through_other(NUMBER(a), NUMBER(b)); to[0] = r.a; to[1] = r.b; }
//@ i32 uses_piece i32 i32 i32
int32_t uses_piece(int32_t k, int32_t a, int32_t b) { return picks_piece(k, (struct pieces){ { a, b, a ^ b, 7 } }, a - b, b + 1); }
#endif
