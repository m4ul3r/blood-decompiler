// Conditions on the flags of instructions that only define some of them: `bt` (carry, and the zero
// flag from before), `bsf` and `bsr` (zero), `tzcnt` and `lzcnt` (carry and zero), `andn`, `blsr`,
// `blsi`, `blsmsk` and `bzhi` (all but parity). Compilers only test the defined ones; for the others see
// `tools/instructions.py --integer --undefined`. Clang has `bt` and `bsr` in any case, and
// `--builds 'gcc -O2 -mbmi -mbmi2 -mlzcnt,clang -O2 -mbmi -mbmi2 -mlzcnt'` gives the rest.
#include <stdint.h>

//@ i32 bit_is_set u32 u32
int bit_is_set(unsigned x, unsigned n) { if (x & (1u << (n & 31))) return 7; return 3; }
//@ i32 long_bit_is_set u64 u32
int long_bit_is_set(unsigned long long x, unsigned n) { return (x >> (n & 63)) & 1 ? 11 : 5; }
//@ i32 bit_in_memory u32* u32
int bit_in_memory(unsigned *words, unsigned n) { n &= 31; return (words[n >> 5] >> (n & 31)) & 1 ? 2 : 9; }
//@ u32 sets_bit_and_tests u32 u32
unsigned sets_bit_and_tests(unsigned x, unsigned n) { unsigned bit = 1u << (n & 31); if (x & bit) return x + 1; return x | bit; }
//@ i32 lowest_bit u32
int lowest_bit(unsigned x) { return x ? __builtin_ctz(x) : 32; }
//@ i32 highest_bit u32
int highest_bit(unsigned x) { return x ? 31 - __builtin_clz(x) : -1; }
//@ i32 lowest_long_bit u64
int lowest_long_bit(unsigned long long x) { return x ? __builtin_ctzll(x) : 64; }
//@ i32 leading_zeros u32
int leading_zeros(unsigned x) { return x ? __builtin_clz(x) : 32; }
//@ i32 bits_until_empty u32
int bits_until_empty(unsigned x) { int n = 0; while (x) { x &= x - 1; n++; } return n; }
//@ i32 has_none_of u32 u32
int has_none_of(unsigned a, unsigned b) { if ((~a & b) == 0) return 4; return 13; }
//@ i32 is_negative_without u32 u32
int is_negative_without(unsigned a, unsigned b) { if ((int)(~a & b) < 0) return 6; return 1; }
//@ i32 is_power_of_two u32
int is_power_of_two(unsigned x) { return x && !(x & (x - 1)); }
//@ u32 lowest_set_or u32 u32
unsigned lowest_set_or(unsigned x, unsigned other) { unsigned low = x & -x; return low ? low : other; }
//@ u32 mask_to_lowest u32 u32
unsigned mask_to_lowest(unsigned x, unsigned other) { unsigned mask = x ^ (x - 1); return (int)mask < 0 ? other : mask; }
//@ i32 low_bits_empty u32 u32
int low_bits_empty(unsigned x, unsigned n) { n &= 31; if ((x & ((1u << n) - 1)) == 0) return 8; return 15; }
