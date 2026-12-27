// MIPS32 with O32 and hard float: coprocessor 1, numbers as arguments and results, and words that are
// not aligned. For `tools/roundtrip.py --arch mips` and `--arch mipsel`.
#include <math.h>
#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

//@only mips

//@ f64 sum_of_product f64 f64 f64
double sum_of_product(double a, double b, double c) { return a * b + c; }

//@ f64 product_less f64 f64 f64
double product_less(double a, double b, double c) { return a * b - c; }

//@ f64 less_product f64 f64 f64
double less_product(double a, double b, double c) { return c - a * b; }

//@ f32 single_sum_of_product f32 f32 f32
float single_sum_of_product(float a, float b, float c) { return a * b + c; }

//@ f64 four_operations f64 f64
double four_operations(double a, double b) { return (a + b) * (a - b) / (b + 0.5); }

//@ f32 four_single_operations f32 f32
float four_single_operations(float a, float b) { return (a + b) * (a - b) / (b + 0.5f); }

//@ f64 root f64
double root(double a) { return __builtin_sqrt(a); }

//@ f32 single_root f32
float single_root(float a) { return __builtin_sqrtf(a); }

//@ f64 magnitude f64
double magnitude(double a) { return __builtin_fabs(a); }

//@ f64 negated f64
double negated(double a) { return -a; }

//@ f32 single_negated f32
float single_negated(float a) { return -a; }

// Each comparison, with the operands that have no order going either way.
//@ i32 orders f64 f64
int orders(double a, double b) { return (a < b) | (a <= b) << 1 | (a > b) << 2 | (a >= b) << 3 | (a == b) << 4 | (a != b) << 5; }

//@ i32 single_orders f32 f32
int single_orders(float a, float b) { return (a < b) | (a <= b) << 1 | (a > b) << 2 | (a >= b) << 3 | (a == b) << 4 | (a != b) << 5; }

//@ i32 without_order f64 f64
int without_order(double a, double b) { return __builtin_isunordered(a, b) | !(a < b) << 1 | !(a >= b) << 2 | __builtin_islessgreater(a, b) << 3; }

//@ f64 smaller f64 f64
double smaller(double a, double b) { return a < b ? a : b; }

//@ f32 single_larger f32 f32
float single_larger(float a, float b) { return a > b ? a : b; }

//@ f64 chosen_by_word f64 f64 i32
double chosen_by_word(double a, double b, int which) { return which ? a : b; }

//@ i32 word_chosen_by_order f64 f64 i32 i32
int word_chosen_by_order(double a, double b, int c, int d) { return a <= b ? c : d; }

//@ i32 branch_on_order f64 f64 u32*
int branch_on_order(double a, double b, unsigned *p) {
    if (a < b) { p[0] += 3; return 1; }
    if (a == b) { p[1] ^= 5; return 2; }
    p[2] = 7;
    return 3;
}

//@ i32 truncated f64
int truncated(double a) { return (int)a; }

//@ i32 single_truncated f32
int single_truncated(float a) { return (int)a; }

//@ u32 truncated_without_sign f64
unsigned truncated_without_sign(double a) { return (unsigned)a; }

//@ i32 rounded_as_set f64
int rounded_as_set(double a) { return __builtin_lrint(a); }

//@ i32 single_rounded_as_set f32
int single_rounded_as_set(float a) { return __builtin_lrintf(a); }

//@ f64 from_word i32
double from_word(int a) { return a; }

//@ f32 single_from_word i32
float single_from_word(int a) { return a; }

//@ f64 from_word_without_sign u32
double from_word_without_sign(unsigned a) { return a; }

//@ f64 widened f32
double widened(float a) { return a; }

//@ f32 narrowed f64
float narrowed(double a) { return a; }

//@ i64 long_truncated f64
long long long_truncated(double a) { return (long long)a; }

//@ f64 from_long i64
double from_long(long long a) { return a; }

// Where O32 puts arguments: numbers first, in `$f12` and `$f14`; after a word, in general registers.
//@ f64 number_and_word f64 i32
double number_and_word(double a, int n) { return n > 0 ? a / n : a * 3; }

//@ f32 single_and_words f32 i32 i32
float single_and_words(float a, int n, int m) { return a * n - m; }

//@ f64 word_and_number i32 f64
double word_and_number(int n, double a) { return a * n; }

//@ f32 word_and_single i32 f32
float word_and_single(int n, float a) { return a + n; }

//@ f64 single_and_number f32 f64
double single_and_number(float a, double b) { return a - b; }

//@ f64 number_and_single f64 f32 i32
double number_and_single(double a, float b, int n) { return a * b + n; }

//@ f32 three_singles f32 f32 f32
float three_singles(float a, float b, float c) { return a * b - c; }

//@ f64 numbers_and_words f64 f64 i32 i32
double numbers_and_words(double a, double b, int n, int m) { return a * n + b * m; }

//@ f64 five_numbers f64 f64 f64 f64 f64
double five_numbers(double a, double b, double c, double d, double e) { return a - b + c * d - e; }

//@ f64 words_then_number i32 i32 i32 i32 f64 i32
double words_then_number(int a, int b, int c, int d, double x, int e) { return x * (a - b) + (c ^ d) - e; }

//@ f64 second_number_only f64 f64
double second_number_only(double a, double b) { return b + 1; }

//@ i32 word_behind_numbers f64 f64 i32
int word_behind_numbers(double a, double b, int n) { return n * 3; }

// Calls with numbers.
__attribute__((noinline)) double scaled(double a, int n) { return a * n; }
__attribute__((noinline)) float single_mixed(float a, float b, int n) { return a * n + b; }
__attribute__((noinline)) double counted(int n, double a) { return a + n; }

//@ f64 calls_with_numbers f64 f64 i32
double calls_with_numbers(double a, double b, int n) { return scaled(a, n) + single_mixed(a, b, n) - counted(n, b); }

//@ f64 kept_across_calls f64 f64
double kept_across_calls(double a, double b) {
    double c = scaled(a, 3);
    double d = scaled(b, 5);
    return a * c + b * d;
}

//@ f64 library_numbers f64 f64
double library_numbers(double a, double b) { return fmod(a, b + 3) + ldexp(a, 3) + floor(b); }

//@ f64 through_pointer f64 i32
double through_pointer(double a, int n) {
    double (*volatile f)(double, int) = scaled;
    return f(a, n) + 1;
}

//@ f64 words_through_pointer i32 f64
double words_through_pointer(int n, double a) {
    double (*volatile f)(int, double) = counted;
    return f(n, a) * 2;
}

// Calls through a table say nothing about the callee, so only the registers do.
__attribute__((noinline)) double halved(double a, int n) { return a / 2 - n; }
__attribute__((noinline)) double discounted(int n, double a) { return a - n * 0.25; }
__attribute__((noinline)) float single_blend(float a, float b, int n) { return a - b * n; }
double (*number_table[2])(double, int) = { scaled, halved };
double (*word_table[2])(int, double) = { counted, discounted };
float (*single_table[2])(float, float, int) = { single_mixed, single_blend };

//@ f64 numbers_by_table f64 i32 i32
double numbers_by_table(double a, int n, int k) { return number_table[k & 1](a + 1, n) * 2; }

//@ f64 words_by_table i32 f64 i32
double words_by_table(int n, double a, int k) { return word_table[k & 1](n + 1, a) + 1; }

//@ f32 singles_by_table f32 f32 i32 i32
float singles_by_table(float a, float b, int n, int k) { return single_table[k & 1](a * b, b - a, n) + 1; }

// The arguments are where the callee wants them already. `$f12` and `a0` cannot both be meant.
//@ f64 number_passed_on f64 i32 i32
double number_passed_on(double a, int n, int k) { return number_table[k & 1](a, n); }

//@ f64 word_passed_on i32 f64 i32
double word_passed_on(int n, double a, int k) { return word_table[k & 1](n, a); }

//@ f64 number_used_and_passed_on f64 i32 i32
double number_used_and_passed_on(double a, int n, int k) { return a > 0 ? number_table[k & 1](a, n) : a; }

//@ i32 printed f64 i32 u8*
int printed(double a, int n, char *to) { return snprintf(to, 40, "%.3f %d %g", a, n, a * n); }

// Memory.
struct mixed { int n; float f; double d; double more[4]; };

//@ f64 fields u8* i32
double fields(struct mixed *m, int k) { m->d = m->f * m->n + m->more[k & 3]; m->f += 1; return m->d; }

//@ f64 sum_of_numbers f64* n
double sum_of_numbers(const double *a, int n) { double s = 0; for (int i = 0; i < n; i++) s += a[i]; return s; }

//@ f32 sum_of_singles f32* n
float sum_of_singles(const float *a, int n) { float s = 0; for (int i = 0; i < n; i++) s += a[i] * 0.5f; return s; }

//@ void scale_all f64* n f64
void scale_all(double *a, int n, double by) { for (int i = 0; i < n; i++) a[i] *= by; }

//@ i32 count_above f64* n f64
int count_above(const double *a, int n, double limit) { int c = 0; for (int i = 0; i < n; i++) if (a[i] > limit) c++; return c; }

// Words at any address: `lwl` with `lwr`, `swl` with `swr`.
struct __attribute__((packed)) odd { char c; unsigned a; unsigned short h; unsigned b; unsigned more[3]; };

//@ u32 unaligned_word u8*
unsigned unaligned_word(const struct odd *p) { return p->a + p->b; }

//@ void unaligned_store u8* u32 u32
void unaligned_store(struct odd *p, unsigned a, unsigned b) { p->a = a; p->b = b ^ a; }

//@ void unaligned_copy u8* u8*
void unaligned_copy(struct odd *to, const struct odd *from) { *to = *from; }

//@ u32 unaligned_words u8* n
unsigned unaligned_words(const unsigned char *p, int n) {
    unsigned sum = 0, word;
    for (int i = 0; i < n; i++) { memcpy(&word, p + 1 + 3 * i, 4); sum = sum * 31 + word; }
    return sum;
}

//@ void unaligned_exchange u8* u8*
void unaligned_exchange(unsigned char *a, unsigned char *b) {
    unsigned x, y;
    memcpy(&x, a + 1, 4);
    memcpy(&y, b + 2, 4);
    memcpy(a + 1, &y, 4);
    memcpy(b + 2, &x, 4);
}

// Instructions that GCC only has for other options, in assembly. Each function is `NAME: BODY; jr $31` with the
// last instruction of the body in the delay slot.
#define ASSEMBLY(name, body, last) __asm__(".text\n.set push\n.set noreorder\n.globl " #name "\n.type " #name ",@function\n" #name ":\n" body "\njr $31\n" last "\n.set pop\n.size " #name ", .-" #name "\n")

//@ f64 negated_sum_of_product f64 f64 f64
ASSEMBLY(negated_sum_of_product, "ldc1 $f2,16($29)", "nmadd.d $f0,$f2,$f12,$f14");
//@ f64 negated_product_less f64 f64 f64
ASSEMBLY(negated_product_less, "ldc1 $f2,16($29)", "nmsub.d $f0,$f2,$f12,$f14");
//@ f32 single_negated_sum_of_product f32 f32 f32
ASSEMBLY(single_negated_sum_of_product, "mtc1 $6,$f2", "nmadd.s $f0,$f2,$f12,$f14");
//@ f32 single_negated_product_less f32 f32 f32
ASSEMBLY(single_negated_product_less, "mtc1 $6,$f2", "nmsub.s $f0,$f2,$f12,$f14");

//@ f64 magnitude_of_sum f64 f64
ASSEMBLY(magnitude_of_sum, "add.d $f0,$f12,$f14", "abs.d $f0,$f0");
//@ f64 negated_difference f64 f64
ASSEMBLY(negated_difference, "sub.d $f0,$f12,$f14", "neg.d $f0,$f0");
//@ f32 single_magnitude_of_sum f32 f32
ASSEMBLY(single_magnitude_of_sum, "add.s $f0,$f12,$f14", "abs.s $f0,$f0");
//@ f32 single_negated_difference f32 f32
ASSEMBLY(single_negated_difference, "sub.s $f0,$f12,$f14", "neg.s $f0,$f0");

//@ f64 moved_if_word f64 f64 i32
ASSEMBLY(moved_if_word, "mov.d $f0,$f12\nlw $2,16($29)", "movn.d $f0,$f14,$2");
//@ f64 moved_unless_word f64 f64 i32
ASSEMBLY(moved_unless_word, "mov.d $f0,$f12\nlw $2,16($29)", "movz.d $f0,$f14,$2");
//@ f32 single_moved_if_word f32 f32 i32
ASSEMBLY(single_moved_if_word, "mov.s $f0,$f12", "movn.s $f0,$f14,$6");
//@ f32 single_moved_unless_word f32 f32 i32
ASSEMBLY(single_moved_unless_word, "mov.s $f0,$f12", "movz.s $f0,$f14,$6");
//@ f64 moved_if_ordered f64 f64
ASSEMBLY(moved_if_ordered, "mov.d $f0,$f12\nc.ole.d $fcc3,$f12,$f14", "movt.d $f0,$f14,$fcc3");
//@ f64 moved_unless_ordered f64 f64
ASSEMBLY(moved_unless_ordered, "mov.d $f0,$f12\nc.ult.d $fcc7,$f12,$f14", "movf.d $f0,$f14,$fcc7");
//@ f32 single_moved_if_equal f32 f32
ASSEMBLY(single_moved_if_equal, "mov.s $f0,$f12\nc.ueq.s $f12,$f14", "movt.s $f0,$f14,$fcc0");
//@ f32 single_moved_unless_less f32 f32
ASSEMBLY(single_moved_unless_less, "mov.s $f0,$f12\nc.olt.s $fcc1,$f12,$f14", "movf.s $f0,$f14,$fcc1");

//@ i32 rounded_to_even f64
ASSEMBLY(rounded_to_even, "round.w.d $f0,$f12", "mfc1 $2,$f0");
//@ i32 rounded_up f64
ASSEMBLY(rounded_up, "ceil.w.d $f0,$f12", "mfc1 $2,$f0");
//@ i32 rounded_down f64
ASSEMBLY(rounded_down, "floor.w.d $f0,$f12", "mfc1 $2,$f0");
//@ i32 converted_as_set f64
ASSEMBLY(converted_as_set, "cvt.w.d $f0,$f12", "mfc1 $2,$f0");
//@ i32 single_rounded_to_even f32
ASSEMBLY(single_rounded_to_even, "round.w.s $f0,$f12", "mfc1 $2,$f0");
//@ i32 single_rounded_up f32
ASSEMBLY(single_rounded_up, "ceil.w.s $f0,$f12", "mfc1 $2,$f0");
//@ i32 single_rounded_down f32
ASSEMBLY(single_rounded_down, "floor.w.s $f0,$f12", "mfc1 $2,$f0");
//@ i32 single_converted_as_set f32
ASSEMBLY(single_converted_as_set, "cvt.w.s $f0,$f12", "mfc1 $2,$f0");

// Comparisons that also raise an exception for operands without an order, and the bits of all conditions.
//@ i32 all_orders f64 f64
ASSEMBLY(all_orders,
    "c.f.d $fcc0,$f12,$f14\nc.un.d $fcc1,$f12,$f14\nc.eq.d $fcc2,$f12,$f14\nc.ueq.d $fcc3,$f12,$f14\nc.olt.d $fcc4,$f12,$f14\nc.ult.d $fcc5,$f12,$f14\nc.ole.d $fcc6,$f12,$f14\nc.ule.d $fcc7,$f12,$f14\n"
    "li $2,0\nli $3,1\nmovt $2,$3,$fcc0\nsll $2,$2,1\nli $4,0\nmovt $4,$3,$fcc1\nor $2,$2,$4\nsll $2,$2,1\nli $4,0\nmovt $4,$3,$fcc2\nor $2,$2,$4\nsll $2,$2,1\nli $4,0\nmovt $4,$3,$fcc3\nor $2,$2,$4\nsll $2,$2,1\n"
    "li $4,0\nmovt $4,$3,$fcc4\nor $2,$2,$4\nsll $2,$2,1\nli $4,0\nmovt $4,$3,$fcc5\nor $2,$2,$4\nsll $2,$2,1\nli $4,0\nmovt $4,$3,$fcc6\nor $2,$2,$4\nsll $2,$2,1\nli $4,1\nmovf $4,$0,$fcc7", "or $2,$2,$4");
//@ i32 all_single_orders f32 f32
ASSEMBLY(all_single_orders,
    "c.sf.s $fcc0,$f12,$f14\nc.ngle.s $fcc1,$f12,$f14\nc.seq.s $fcc2,$f12,$f14\nc.ngl.s $fcc3,$f12,$f14\nc.lt.s $fcc4,$f12,$f14\nc.nge.s $fcc5,$f12,$f14\nc.le.s $fcc6,$f12,$f14\nc.ngt.s $fcc7,$f12,$f14\n"
    "li $2,0\nli $3,1\nmovt $2,$3,$fcc0\nsll $2,$2,1\nli $4,0\nmovt $4,$3,$fcc1\nor $2,$2,$4\nsll $2,$2,1\nli $4,0\nmovt $4,$3,$fcc2\nor $2,$2,$4\nsll $2,$2,1\nli $4,0\nmovt $4,$3,$fcc3\nor $2,$2,$4\nsll $2,$2,1\n"
    "li $4,0\nmovt $4,$3,$fcc4\nor $2,$2,$4\nsll $2,$2,1\nli $4,0\nmovt $4,$3,$fcc5\nor $2,$2,$4\nsll $2,$2,1\nli $4,0\nmovt $4,$3,$fcc6\nor $2,$2,$4\nsll $2,$2,1\nli $4,1\nmovf $4,$0,$fcc7", "or $2,$2,$4");

// A branch that only runs its delay slot when it is taken.
//@ i32 likely_branches f64 f64
ASSEMBLY(likely_branches, "li $2,1\nc.olt.d $f12,$f14\nbc1tl 1f\naddiu $2,$2,10\nc.eq.d $fcc2,$f12,$f14\nbc1fl $fcc2,1f\naddiu $2,$2,100\naddiu $2,$2,1000\n1:", "addiu $2,$2,5");

// Numbers at an address made of two registers.
//@ f64 indexed_number f64* u32
ASSEMBLY(indexed_number, "andi $5,$5,31\nsll $5,$5,3", "ldxc1 $f0,$5($4)");
//@ f32 indexed_single f32* u32
ASSEMBLY(indexed_single, "andi $5,$5,31\nsll $5,$5,2", "lwxc1 $f0,$5($4)");
//@ void indexed_store f64* u32 f64
ASSEMBLY(indexed_store, "andi $5,$5,31\nsll $5,$5,3\nmtc1 $7,$f0\nmthc1 $6,$f0", "sdxc1 $f0,$5($4)");
//@ void indexed_single_store f32* u32 f32
ASSEMBLY(indexed_single_store, "andi $5,$5,31\nsll $5,$5,2\nmtc1 $6,$f0", "swxc1 $f0,$5($4)");

// Lists of arguments behind a number that is the only one with a name.
__attribute__((noinline)) double three_more(double first, ...) {
    va_list list; va_start(list, first);
    for (int i = 0; i < 3; i++) first = first * 2 + va_arg(list, double);
    va_end(list); return first;
}
__attribute__((noinline)) double as_many(double count, ...) {
    double sum = 0; va_list list; va_start(list, count);
    for (int i = 0; i < (int)count; i++) sum = sum * 2 + va_arg(list, double);
    va_end(list); return sum;
}
//@ f64 list_after_number f64 f64
double list_after_number(double a, double b) { return three_more(a, b, a + 1, b * 2) + as_many(5, a, b, 3.0, a, b) + as_many(1, b); }

// The words on the stack for a call that comes after a store at an unknown place, and a structure among them.
struct words { int word[37]; };
__attribute__((noinline)) int all_of(const int *p) { int h = 0; for (int i = 0; i < 37; i++) h = h * 31 + p[i]; return h; }
__attribute__((noinline)) int with_words(int a, int b, struct words s) { return all_of(s.word) * a + s.word[20] - b; }
__attribute__((noinline)) int six(int a, int b, int c, int d, int e, int f) { return a - b * 3 + c * 5 - d * 7 + e * 11 - f * 13; }
//@ i32 behind_a_store i32* u32
int behind_a_store(const int *p, unsigned k) {
    struct words s;
    for (int i = 0; i < 37; i++) s.word[i] = p[i & 7] + i;
    int h = with_words(3, k, s);
    s.word[k % 37] += 5;
    h = six(h, s.word[1], s.word[2], h + 1, s.word[k % 5], 9);
    return with_words(h, 4, s);
}

// Use real trapping instructions. C's signed operators under -fwrapv would use the U variants.
//@ i32 checked_add i32 i32
int32_t checked_add(int32_t x, int32_t y) {
    int32_t result;
    __asm__ volatile ("add %0,%1,%2" : "=r"(result) : "r"(x), "r"(y));
    return result;
}

//@ i32 checked_addi i32
int32_t checked_addi(int32_t x) {
    int32_t result;
    __asm__ volatile ("addi %0,%1,-17" : "=r"(result) : "r"(x));
    return result;
}

//@ i32 checked_sub i32 i32
int32_t checked_sub(int32_t x, int32_t y) {
    int32_t result;
    __asm__ volatile ("sub %0,%1,%2" : "=r"(result) : "r"(x), "r"(y));
    return result;
}

// Each call must trap, leaving exactly one store. Even $zero cannot suppress the exception.
//@ void discard_add u32*
void discard_add(volatile uint32_t *p) {
    p[0] = 11;
    __asm__ volatile ("add $0,%0,%0" : : "r"(INT32_MIN) : "memory");
    p[1] = 12;
}

//@ void discard_addi u32*
void discard_addi(volatile uint32_t *p) {
    p[0] = 21;
    __asm__ volatile ("addi $0,%0,1" : : "r"(INT32_MAX) : "memory");
    p[1] = 22;
}

//@ void discard_sub u32*
void discard_sub(volatile uint32_t *p) {
    p[0] = 31;
    __asm__ volatile ("sub $0,$0,%0" : : "r"(INT32_MIN) : "memory");
    p[1] = 32;
}

//@ u32 wrapping_words u32 u32 u32*
uint32_t wrapping_words(uint32_t x, uint32_t y, uint32_t *p) {
    p[0] = x + y;
    p[1] = x - 17;
    return x - y;
}

// A pair skips a1 in registers and a word on the stack. The byte load selects a different
// part of the word in each byte order, and the pair in v0:v1 must agree in both halves.
//@ u64 aligned_pairs u32* u64 u32 u64
uint64_t aligned_pairs(uint32_t *p, uint64_t a, uint32_t b, uint64_t c) {
    uint8_t byte = ((uint8_t *)p)[1];
    p[1] = b ^ byte;
    return a ^ c;
}

//@ i32 narrow_stack i8 u16 i16 u8 i32 i32
int32_t narrow_stack(int8_t a, uint16_t b, int16_t c, uint8_t d, int32_t e, int32_t f) {
    return ((a + b) ^ (c - d)) + (e ^ f);
}
