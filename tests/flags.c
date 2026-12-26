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
int bit_in_memory(unsigned *words, unsigned n) { n &= 255; return (words[n >> 5] >> (n & 31)) & 1 ? 2 : 9; }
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
// What `bsr` and `bsf` do with zero: they leave the register alone. Newer versions of Clang, and rustc, put the answer for
// zero there first.
#ifdef __x86_64__
#define SCAN(name, before, scan, after) __asm__(".text\n.globl " #name "\n.type " #name ",@function\n" #name ":\n " before "\n " scan "\n " after "\n ret\n.size " #name ",.-" #name "\n");
SCAN(zeros_or_32, "movl $63,%eax", "bsrl %edi,%eax", "xorl $31,%eax")
SCAN(zeros_or_64, "movl $127,%eax", "bsrq %rdi,%rax", "xorl $63,%eax")
SCAN(width_of, "movl $63,%eax", "bsrl %edi,%eax", "xorl $-32,%eax\n addl $33,%eax")
SCAN(lowest_or_32, "movl $32,%eax", "bsfl %edi,%eax", "")
SCAN(lowest_or, "movq %rsi,%rax", "bsfq %rdi,%rax", "")
// As rustc does with opt-level=z: the answer is loaded once, before the loop.
SCAN(zeros_of_four, "xorl %edx,%edx\n movl $4,%esi\n pushq $63\n popq %rcx\n1: movl %ecx,%eax", "bsrl %edi,%eax", "xorl $31,%eax\n leal (%rdx,%rdx,2),%edx\n addl %eax,%edx\n shrl $9,%edi\n decl %esi\n jne 1b\n movl %edx,%eax")
#else
unsigned zeros_of_four(unsigned x) { unsigned n = 0; for (int k = 0; k < 4; k++) { n = n * 3 + (x ? __builtin_clz(x) : 32); x >>= 9; } return n; }
int zeros_or_32(unsigned x) { return x ? __builtin_clz(x) : 32; }
int zeros_or_64(unsigned long long x) { return x ? __builtin_clzll(x) : 64; }
int width_of(unsigned x) { return x ? 32 - __builtin_clz(x) : 0; }
int lowest_or_32(unsigned x) { return x ? __builtin_ctz(x) : 32; }
int64_t lowest_or(unsigned long long x, int64_t other) { return x ? __builtin_ctzll(x) : other; }
#endif
//@ i32 zeros_or_32 u32
int zeros_or_32(unsigned x);
//@ i32 zeros_or_64 u64
int zeros_or_64(unsigned long long x);
//@ i32 width_of u32
int width_of(unsigned x);
//@ i32 lowest_or_32 u32
int lowest_or_32(unsigned x);
//@ i64 lowest_or u64 i64
int64_t lowest_or(unsigned long long x, int64_t other);
//@ u32 zeros_of_four u32
unsigned zeros_of_four(unsigned x);
//@ i32 sums_places u64
int sums_places(unsigned long long x) { int n = 0; while (x) { n += __builtin_ctzll(x); x &= x - 1; } return n; }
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
