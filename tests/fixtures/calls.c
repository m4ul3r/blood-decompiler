// Calls, stack frames, jump tables and data layouts that once came out wrong, for tools/roundtrip.py:
// see roundtrip.c for what the `//@` lines mean.
#include <stdarg.h>
#include <stdint.h>
#include <string.h>

typedef uint8_t u8; typedef uint16_t u16; typedef uint32_t u32; typedef uint64_t u64;
#define KEEP __attribute__((noinline))
#define RARE __attribute__((noinline, cold))

// The caller knows which registers a recursive function leaves alone, and keeps values in them.
static KEEP int depth(int n) { return n <= 0 ? 0 : 1 + depth(n - 1 - (n & 1)); }
//@ long keeps_over_recursion i32 long long
KEEP long keeps_over_recursion(int n, long a, long b) { long c = a * 3 + b; int d = depth(n & 31); return c * d + a - b; }

// More named parameters than there are registers, and then the rest.
static KEEP long sum_rest(int a, int b, int c, int d, int e, int f, int g, int count, ...) {
    va_list rest;
    va_start(rest, count);
    long sum = a - b + c - d + e - f + g;
    for (int i = 0; i < count; i++) sum = sum * 3 + va_arg(rest, int);
    va_end(rest);
    return sum;
}
//@ long many_named i32 i32 i32
KEEP long many_named(int a, int b, int c) { return sum_rest(a, b, c, a ^ b, b ^ c, a & c, 7, a & 3, b, c, a); }

static KEEP double sum_mixed(const char *kinds, ...) {
    va_list rest;
    va_start(rest, kinds);
    double sum = 0;
    for (; *kinds; kinds++) sum = sum * 0.5 + (*kinds == 'i' ? va_arg(rest, int) : *kinds == 'l' ? (double)va_arg(rest, long) : va_arg(rest, double));
    va_end(rest);
    return sum;
}
//@ f64 mixed_rest i32 f64 long
KEEP double mixed_rest(int a, double b, long c) { return sum_mixed("idlddid", a, b, c, b * 2, b - 1, a + 1, 0.25) + sum_mixed("i", a); }

// A structure passed by value lies on the stack, in front of other arguments.
struct wide { long a, b, c; int d; };
static KEEP long by_value(int k, struct wide s, long tail) { return k * s.a + s.b - s.c * 2 + s.d + tail; }
//@ long pass_by_value long long i32
KEEP long pass_by_value(long a, long b, int k) { struct wide s = { a, b, a ^ b, k }; return by_value(k, s, a - b) + s.d; }
static KEEP long eight_and_struct(long a, long b, long c, long d, long e, long f, long g, struct wide s, int h) { return a - b + c - d + e - f + g * s.a - s.d + h; }
//@ long struct_among_arguments long long i32
KEEP long struct_among_arguments(long a, long b, int k) { struct wide s = { b, a, k, k + 1 }; return eight_and_struct(a, b, k, 4, a + 5, b + 6, 7, s, k ^ 8); }

// Only the callers know how large it is.
struct large { int v[12]; long rest; };
static KEEP long by_index(struct large s, int k) { long sum = s.rest; for (int i = 0; i < 12; i++) sum = sum * 3 + s.v[(i + k) & 7]; return sum + s.v[(k & 3) + 8]; }
//@ long indexed_struct i32 i32 i32*
KEEP long indexed_struct(int k, int a, const int *p) { struct large s; for (int i = 0; i < 12; i++) s.v[i] = p[i] - a; s.rest = k; return by_index(s, a) - by_index(s, k); }
struct gaps { long first; long unset; int last[4]; };
static KEEP long skips_gaps(struct gaps s, int k) { return s.first * 3 - s.last[k & 3]; }
//@ long struct_with_gaps i32 long
KEEP long struct_with_gaps(int k, long a) { struct gaps s; s.first = a; for (int i = 0; i < 4; i++) s.last[i] = k * (i + 1); return skips_gaps(s, k) + skips_gaps(s, k + 1); }
struct huge { u8 v[600]; int count; };
static KEEP long by_far(struct huge s, int k) { long sum = 0; for (int i = 0; i < s.count; i++) sum = sum * 7 + s.v[(i * k) & 511]; return sum; }
//@ long huge_struct i32 u8*
KEEP long huge_struct(int k, const u8 *p) { struct huge s; for (int i = 0; i < 600; i++) s.v[i] = p[i & 63] + i; s.count = 40; return by_far(s, k); }

// Arguments below an array whose size is only known at run time.
static KEEP long eight(const int *v, int n, long c, long d, long e, long f, long g, long h) { long s = c - d + e - f + g * 3 - h; for (int i = 0; i < n; i++) s = s * 5 + v[i]; return s; }
//@ long below_array i32 i32*
KEEP long below_array(int n, const int *p) {
    int size = (n & 15) + 1;
    int own[size];
    for (int i = 0; i < size; i++) own[i] = p[i] ^ n;
    return eight(own, size, n, p[0], p[1], p[2], p[3], n + 1) + own[size - 1];
}

// The upper half of the register counts, because the caller knows that it is 0.
static KEEP u32 low_half(u64 v) { return (u32)(v * 0x9e3779b97f4a7c15ul >> 29); }
//@ u64 widens_result u64
KEEP u64 widens_result(u64 v) { return low_half(v) + (1ull << 33); }

// A number that goes from one call straight to the next, past a pointer.
static KEEP float ratio(int a, int b) { return (float)a / (float)(b | 1); }
static KEEP void put(float *to, int at, float v) { to[at & 3] += v; }
//@ f32 passes_result i32 i32 f32*
KEEP float passes_result(int a, int b, float *to) { put(to, a, ratio(a, b)); put(to, b, ratio(b, a)); return to[a & 3]; }

// Both halves of a result, one of them kept over another call.
struct pair { long first, second; };
static KEEP struct pair split(long v, long by) { struct pair p = { v / by, v % by }; return p; }
//@ long keeps_second long long
KEEP long keeps_second(long a, long b) { struct pair p = split(a, (b & 1023) + 1), q = split(b, (p.second & 7) + 1); return p.second * 3 + q.first - q.second; }

// Functions that a pointer selects, with numbers of both kinds.
static KEEP double blend(double a, int k, double b) { return a * k + b; }
static KEEP double other_blend(double a, int k, double b) { return b - a / (k | 1); }
static KEEP double apply(double (*f)(double, int, double), double a, double b, int k) { return f(a, k, b) + f(b, k + 1, a); }
//@ f64 applies i32 f64 f64
KEEP double applies(int k, double a, double b) { return apply(k & 1 ? blend : other_blend, a, b, k); }

// The program can change this table, so jumping through it is a call and not a `switch`.
typedef long (*handler)(long, long);
static KEEP long handle_sum(long a, long b) { return a + b * 3; }
static KEEP long handle_difference(long a, long b) { return a * 5 - b; }
static KEEP long handle_first(long a, long b) { (void)b; return a ^ 0x55; }
static KEEP long handle_logic(long a, long b) { return (a & b) - (a | b); }
static handler handlers[4] = { handle_sum, handle_difference, handle_first, handle_logic };
KEEP void set_handler(int k, handler f) { handlers[k & 3] = f; }
//@ long calls_handler i32 long long
KEEP long calls_handler(int k, long a, long b) { return handlers[k & 3](a, b); }

// Handing over to another function with the same arguments puts those back where they came from.
typedef long (*taker)(long, long, long, long, long, long, long *, long, int);
static KEEP long takes_nine(long a, long b, long c, long d, long e, long f, long *g, long h, int i) { return a - b + c - d + e - f + *g * 3 - h + i; }
static taker next_taker = takes_nine;
KEEP void set_taker(taker f) { next_taker = f; }
static KEEP long hands_over(long a, long b, long c, long d, long e, long f, long *g, long h, int i) {
    if (*g < h) {
        do { if (a > 9) return takes_nine(i, h, a, b, c, d, g, e, 1); *g += 1 + (i & 7); a += *g & 1; } while (*g < h);
    }
    return next_taker(a, b, c, d, e, f, g, h, i);
}
//@ long calls_through i32 long long
KEEP long calls_through(int i, long a, long b) { long g = i & 15; return hands_over(a & 7, b, a, a ^ b, b - 1, a + 2, &g, (b & 31) + 3, i) + g; }

// Only the caller shows that this one has any arguments on the stack.
static KEEP long wraps(long a, long b, long c, long d, long e, long f, long *g, long h, int i) { return next_taker(a, b, c, d, e, f, g, h, i); }
//@ long calls_wrapper i32 long long
KEEP long calls_wrapper(int i, long a, long b) { long g = i & 15; return wraps(a, b, i, a ^ b, b - 1, a + 2, &g, b & 31, i) + g; }

// One global number that is read with either sign.
static short level;
static KEEP int above(int k) { return level > k; }
static KEEP u32 as_unsigned(void) { return (u16)level; }
//@ long both_signs i32 i32
KEEP long both_signs(int a, int k) { level = (short)a; return above(k) * 100000l + as_unsigned(); }

// Indexes below 0 in 64 bits, and unsigned ones that wrap in 32.
//@ long before_pointer i32* i32
KEEP long before_pointer(const int *p, int k) { const int *q = p + 9; long s = 0; for (long i = -8 - (k & 1); i < 0; i++) s = s * 3 + q[i]; return s; }
//@ long wrapping_index i32* u32
KEEP long wrapping_index(const int *p, u32 k) { u32 at = 4 - (k & 3); return p[(u32)(at - 1)] - p[at + 5] + p[(u64)at * 2]; }

//@ i64 sign_bits i64
KEEP int64_t sign_bits(int64_t v) { return ((signed char)v >> 7) + ((int64_t)(short)(v >> 8) >> 15) * 3 + ((int64_t)((u64)v << 40) >> 63) * 5; }
//@ long double_minus i32 long
KEEP long double_minus(int k, long v) { long t = -(long)(k < 1); return v - -t; }

// Cases far from 0, below it, and in a part of a byte's range that only the callers ensure.
static volatile int far_start = 0x40081230;
//@ i32 far_cases i32 i32
KEEP int far_cases(int k, int a) {
    switch (far_start + (k & 15)) {
    case 0x40081230: return a * 3;
    case 0x40081231: return a ^ 77;
    case 0x40081232: return a - 9;
    case 0x40081233: return a | 5;
    case 0x40081235: return a & 1000;
    case 0x40081236: return ~a;
    case 0x40081239: return a / 7;
    default: return k;
    }
}
//@ i32 negative_cases i32 i32
KEEP int negative_cases(int k, int a) {
    switch (k % 8) {
    case -6: return a * 3;
    case -5: return a ^ 77;
    case -4: return a - 9;
    case -3: return a | 5;
    case -2: return a & 1000;
    case -1: return ~a;
    case 0: return a / 7;
    default: return k;
    }
}
static KEEP int kind(u8 c, int a) {
    if (c > 0x2d) return 5;
    switch (c) {
    case 0x21: return a * 3;
    case 0x23: return a ^ 77;
    case 0x24: return a - 9;
    case 0x26: return a | 5;
    case 0x27: return a & 1000;
    case 0x2a: return ~a;
    case 0x2d: return a / 7;
    default: return 1;
    }
}
//@ i32 ensured_cases i32 i32
KEEP int ensured_cases(int k, int a) { return kind((u8)(0x21 + (k & 15)), a) + kind((u8)(0x23 + (k & 7)), a); }

// The compiler moves a case that rarely runs out of the function.
static RARE long rare(long a) { return a * 11 + 3; }
//@ long rare_case i32 long long
KEEP long rare_case(int k, long a, long b) {
    switch (k & 7) {
    case 0: return a + b;
    case 1: return a - b;
    case 2: a = rare(a) ^ b; b = rare(b + a); return a * 3 - b;
    case 3: return a ^ b;
    case 4: return a & b;
    case 5: a = rare(b) + a; break;
    case 6: return a | b;
    }
    return a * 7 - b;
}

// A loop around a `switch`: at first, only the case for the first round is known.
//@ long cases_in_loop i32 i32 i32*
KEEP long cases_in_loop(int a, int b, const int *p) {
    u8 x = 1;
    u16 y = 1, z = 1;
    for (int i = 0; i < 16; i++) {
        switch (i & 7) {
        case 2: z ^= (a * (b ? i : b)) > 1; // fallthrough
        case 4: x ^= -a; // fallthrough
        case 5: y += p[a & 15] | 1; // fallthrough
        case 6: break;
        case 7: y = y ? a : z; // fallthrough
        default: y |= ((int8_t)p[a & 15] & z) - (b == p[x & 15]);
        }
    }
    return p[y & 15] * 0x7ffl + z;
}

// An interpreter jumps from each of its cases, through a table that covers every byte.
//@ long threaded u8* long
KEEP long threaded(const u8 *code, long a) {
    static const void *const targets[256] = { [0 ... 40] = &&add, [41 ... 90] = &&twice, [91 ... 97] = &&less, [98 ... 99] = &&swap, [100 ... 200] = &&flip, [201 ... 254] = &&skip, [255] = &&end };
    const u8 *last = code + 60;
    long b = 1;
#define NEXT do { if (code >= last) goto end; goto *targets[*code++]; } while (0)
    NEXT;
add: a += b; b ^= code[-1]; NEXT;
twice: a = a * 2 + 1; NEXT;
less: b -= a < 0 ? 3 : code[-1]; NEXT;
swap: { long t = a; a = b; b = t; } NEXT;
flip: a = ~a - *code; NEXT;
skip: code += 1; NEXT;
end: return a ^ b * 3;
#undef NEXT
}

// Nothing checks the number, because only the callers know that no other can occur.
static KEEP int order(int op, long a, long b) {
    if (a == b) { switch (op) { case 0: case 1: case 2: return 1; case 3: return b > 7; case 4: case 5: return 0; default: __builtin_unreachable(); } }
    switch (op) { case 0: return a < b; case 1: return a <= b; case 2: return a == b; case 3: return a != b; case 4: return a > b; case 5: return a * 3 >= b; default: __builtin_unreachable(); }
}
//@ i32 orders i32 long long
KEEP int orders(int op, long a, long b) { int s = 0; for (int i = 0; i < 6; i++) s = s * 2 + order((int)((u32)(op + i) % 6), a & 15, b & 15); return s; }

// One bit is always set, so nothing checks the number.
//@ long certain_bit long long
KEEP long certain_bit(long a, long b) { switch ((a | 10) & 7) { case 1: return 9; case 2: return b + 1; case 3: return b ^ a; case 4: return 8; case 6: return b * 3; case 7: return a - b; default: return b; } }
//@ long below_zero long long
KEEP long below_zero(long a, long b) { switch (a) { case -7: return b + 1; case -6: return b ^ a; case -5: return b * 3; case -4: return a - b; case -3: return b / 3; case -2: return ~b; case -1: return b << 2; case 0: return b >> 3; } return b; }

// Only callers can tell that the upper half of the result matters.
//@ u64 wide_result long i32 i32
KEEP u64 wide_result(long a, int b, int c) { u32 v = (u32)(a >> (b & 63)); return c ? v << (b & 31) : v; }

//@ u64 shifted_low long i32 i32
KEEP u64 shifted_low(long a, int b, int c) { return (u32)(a >> (b & 63)) >> (c & 31); }

// What is loaded here only changes bits that get lost, going around in circles until then.
//@ u32 lost_bits i32* u32
KEEP u32 lost_bits(const int *p, u32 a) {
    u32 v = a;
    for (int i = 0; i < 3; i++) for (int k = 0; k < 3; k++) { v ^= 0x80000000u * ((v >> (p[i] & 31)) + (a & k)); v -= a >> k; }
    return v & 15;
}

// Only the low word of a register goes into the vector, along with whatever was above it before.
//@ u16 spread_word i8 i32*
KEEP u16 spread_word(int8_t a, const int *p) {
    u16 v = p[a & 15] & a;
    for (int i = 0; i < 16; i++) { if (7 < p[i]) continue; v = a - (u32)-i % 3; }
    return (u64)(a && v) % 2;
}

// The second test of an `&&` loads what everything after it depends on. Written out in full, that would
// triple with every step.
//@ i32 long_test i32* i32
KEEP int long_test(int *p, int n) {
    if (n != 0) {
        u32 a = p[n & 15];
#define STEP a = (a ^ (a >> 3)) * (a | 5);
#define STEPS STEP STEP STEP STEP STEP
        STEPS STEPS STEPS STEPS
#undef STEPS
#undef STEP
        if (a > 0x70000000) { p[1]--; return 2; }
    }
    p[0]++;
    return 1;
}

// The compiler doubles a truth value and takes that for the number of the case.
//@ i32 doubled_index i32 i32 i32*
KEEP int doubled_index(int a, int b, int *p) {
    long k = (long)(a != 0) * 2;
    for (int i = 0; i < 16; i++) p[i] += b / 3 + i * 8;
    switch (k) { case 0: p[1] = b; return b + 1; case 1: p[2]--; return a * b; case 2: p[3] ^= b; return a - b; case 3: return p[b & 15]; case 4: p[4] = 7; return 4; case 5: return a ^ 77; case 6: p[a & 15]++; return b * 9; }
    return -1;
}

// Jumping to a function from an array of structures looks like a jump table with large steps.
static KEEP int first_size(int *p, const int *q) { *p = q[1] * 3; return 1; }
static KEEP int second_size(int *p, const int *q) { *p ^= q[0]; return p[3] & 7; }
static const struct filter { long id; int (*size)(int *, const int *); int fixed[10]; } filters[] = { { 3, 0, { 9 } }, { 5, first_size, { 1 } }, { 7, second_size, { 2 } }, { 1, 0, { 77 } } };
//@ i32 filter_size i32* long
KEEP int filter_size(int *p, long id) {
    const struct filter *f = 0;
    for (int k = 0; k < 4; k++) if (filters[k].id == (id & 7)) { f = &filters[k]; break; }
    if (!f) return 8;
    if (f->size) return f->size(p, p + 2);
    *p = f->fixed[0];
    return 0;
}

// GCC moves a minus into the divisor, which must not happen to the decompiled form: the smallest number
// divided by -1 traps.
//@ i32 minus_quotient i32 i32 i32
KEEP int minus_quotient(int a, int b, int c) { a = (int)((u32)a << 31); return -((u32)(a / ((b & 3) + 1)) + c); }
//@ i32 quotient_times i32 i32 i32
KEEP int quotient_times(int a, int b, int c) { a = (int)((u32)a << 31); return (u32)(a / ((b & 3) + 1)) * -7 + c; }

// Twice a byte takes nine bits.
//@ u64 doubled_byte u16 i32 i8*
KEEP u64 doubled_byte(u16 a, int b, const int8_t *p) { u8 v = b || a; v *= b; v += (a ? 0 : 1) ^ p[b & 15]; return (u16)(v + v); }

// Unrolled, every comparison is part of the next one.
//@ i32 nested_comparisons i32 u32*
KEEP int nested_comparisons(int v, const u32 *p) { u8 r = v; for (int i = 0; i < 24; i++) r = p[i] > (u32)(r < (u8)p[(i + 1) % 24]); return r; }
// Vectors whose halves are combined, with the sign made separately.
//@ long combined_halves long* i32
KEEP long combined_halves(long *p, int k) { short v = p[k & 15]; for (int i = 0; i < 8; i++) { v += 1; p[k & 7] ^= v * 2; } return p[k & 7]; }

// Pointers that are not aligned, and one to the end of a table.
struct __attribute__((packed)) entry { u8 kind; const char *name; };
static const struct entry entries[] = { { 1, "first" }, { 2, "second" }, { 3, "third" }, { 9, "other" } };
//@ i32 unaligned_names i32
KEEP int unaligned_names(int k) { const struct entry *e = &entries[(u32)k % 4]; return e->kind * 1000 + e->name[1] + (int)strlen(e->name); }
// Arrays at multiples of 64, by declaration and by rounding an address. The callee looks at the lowest bits.
static KEEP u64 low_bits(const u64 *p) { return ((u64)p & 63) * 1000 + p[0] + p[7] * 10; }
//@ u64 aligned_array u64*
KEEP u64 aligned_array(const u64 *p) { __attribute__((aligned(64))) u64 own[8]; for (int i = 0; i < 8; i++) own[i] = p[i] ^ i; return low_bits(own); }
//@ u64 rounded_array u64*
KEEP u64 rounded_array(const u64 *p) { char room[128]; u64 *own = (u64 *)(((u64)room + 63) & ~63ul); for (int i = 0; i < 8; i++) own[i] = p[i] + i; return low_bits(own); }

// GCC rounds down to 256 by writing a zero into the lowest byte. The other two choose the array first, and divide.
static KEEP u64 lowest_byte(const u64 *p) { return ((u64)p & 255) * 1000 + p[0] + p[7] * 10; }
//@ u64 aligned_to_256 u64*
KEEP u64 aligned_to_256(const u64 *p) { __attribute__((aligned(256))) u64 own[8]; for (int i = 0; i < 8; i++) own[i] = p[i] ^ i; return lowest_byte(own); }
//@ u64 rounded_to_256 u64*
KEEP u64 rounded_to_256(const u64 *p) { char room[320]; u64 *own = (u64 *)(((u64)room + 255) & ~255ul); for (int i = 0; i < 8; i++) own[i] = p[i] + i; return lowest_byte(own); }
//@ u64 rounded_choice u64* i32
KEEP u64 rounded_choice(const u64 *p, int k) { char one[128], other[128]; u64 *own = (u64 *)(((u64)(k & 1 ? one : other) + 63) & ~63ul); for (int i = 0; i < 8; i++) own[i] = p[i] - k; return low_bits(own); }
//@ u64 rounded_by_dividing u64*
KEEP u64 rounded_by_dividing(const u64 *p) { char room[192]; u64 *own = (u64 *)(((long)room + 64) / 64 * 64); for (int i = 0; i < 8; i++) own[i] = p[i] * 3; return low_bits(own); }
//@ u64 rounded_to_48 u64*
KEEP u64 rounded_to_48(const u64 *p) { char room[192]; u64 *own = (u64 *)(((u64)room + 47) / 48 * 48); for (int i = 0; i < 8; i++) own[i] = p[i] * 5; return (u64)own % 48 * 1000 + p[1] + own[7]; }
//@ u64 rounded_below u64* i32
KEEP u64 rounded_below(const u64 *p, int k) { char one[320], other[320]; u64 at = (u64)(k & 1 ? one : other) + 200; at -= (unsigned)k % 9 * 8; u64 *own = (u64 *)(at & ~127ul); for (int i = 0; i < 8; i++) own[i] = p[i] + k; return ((u64)own & 127) * 1000 + low_bits(own + 1 - 1); }

// These take several pages, or on ARM64 several steps of 64 KiB, and a loop touches each before use.
static KEEP u64 spread(char *room, u64 size, u64 k) { for (u64 i = 0; i < size; i += 509) room[i] = i + k; return room[size / 509 / 2 * 509] + (u64)(u8)room[0] * 1000; }
//@ u64 large_array i32
KEEP u64 large_array(int k) { char room[150000]; return spread(room, sizeof room, k) + room[509 * ((unsigned)k % 200)]; }
//@ u64 large_variable_array i32
KEEP u64 large_variable_array(int k) { unsigned size = (unsigned)k % 5 * 40000 + 700; char room[size]; return spread(room, size, k) + room[509]; }

// A division of 128 bits puts `__udivti3` or `__divti3` of the compiler's library into the file, which must not call itself.
#ifdef __SIZEOF_INT128__
//@ u64 divides_wide u64 u64 u64 u64
KEEP u64 divides_wide(u64 a, u64 b, u64 c, u64 d) { unsigned __int128 v = (unsigned __int128)a << 64 | b, by = (unsigned __int128)(c & 3) << 64 | d | 1; return (u64)(v / by) ^ (u64)(v % by); }
//@ long divides_wide_signed long u64 long
KEEP long divides_wide_signed(long a, u64 b, long c) { __int128 v = (__int128)((unsigned __int128)(u64)a << 64 | b); return (long)(v / (c | 1)) - (long)(v % (c | 1)); }
#endif

static KEEP void skip(const char **p, int k) { *p += k & 3; }
// The address of a string in a variable that another function changes. GCC takes it for one into that variable.
//@ long length_after_skip i32
KEEP long length_after_skip(int k) { const char *p = "a string of thirty-one chars ok"; skip(&p, k); return ((long)strlen(p) + 32) & ~7l; }
//@ long end_after_skip i32
KEEP long end_after_skip(int k) { const char *p = "a string of thirty-one chars ok"; skip(&p, k); return (strcmp(p, "string of thirty-one chars ok") == 0) + (strchr(p, 'r') - p) * 2 + (strchr(p, 0) - p) * 100; }
static const char *const names[] = { "zero", "one", "two", "three", "four" };
//@ i32 from_the_end i32
KEEP int from_the_end(int k) { int n = 0; for (const char *const *p = names + 5; p-- != names;) n = n * 7 + (*p)[k & 1]; return n; }

// Several calls that share their last instructions, which pass different things in the same place on the stack.
static KEEP long gather(const char *kinds, ...) {
    va_list list;
    va_start(list, kinds);
    long sum = 0;
    for (; *kinds; kinds++) sum = sum * 31 + (*kinds == 'L' ? (long)(va_arg(list, long double) * 16) : *kinds == 'p' ? *va_arg(list, long *) : va_arg(list, long));
    va_end(list);
    return sum;
}
//@ long shared_call i32 long f64
KEEP long shared_call(int k, long a, double d) {
    long there = a ^ 0x1234567890abcdef;
    long double x = d;
    switch (k & 3) {
    case 0: return gather("iiiiLp", 1L, 2L, 3L, a, x, &there) + there;
    case 1: return gather("iiiiip", 1L, 2L, 3L, a, a + 1, &there) + there;
    case 2: return gather("iiiiiip", 1L, 2L, 3L, a, a + 1, a - 1, &there) + there;
    default: return gather("iiiiiipp", 1L, 2L, 3L, a, a * 7, a, &there, &there) + there;
    }
}
struct two { long a, b; };
static KEEP long takes_two(int a, int b, int c, int d, int e, struct two s, int f) { return a + b * 2 + c * 3 + d * 5 + e * 7 + f * 11 + (s.a ^ s.b * 13); }
static KEEP long takes_four(int a, int b, int c, int d, int e, struct two s, struct two t) { return a - b + c - d + e + (s.a ^ s.b * 13) + (t.a ^ t.b * 17); }
static long (*volatile with_two)(int, int, int, int, int, struct two, int) = takes_two;
static long (*volatile with_four)(int, int, int, int, int, struct two, struct two) = takes_four;
//@ long pointer_with_struct i32 long long
KEEP long pointer_with_struct(int k, long a, long b) { struct two s = { a, b }, t = { b * 3, a + k }; return with_two(k, 1, 2, 3, k + 4, s, k + 5) + with_four(1, k, 3, 4, 5, s, t); }

// A number that waits in memory on one path, while the other leaves it where the call put it.
static KEEP double root_of(double x) { return x < 0 ? -x * 0.5 : x * 1.5; }
static KEEP void take_down(long *n) { *n = 17; }
static KEEP long made(double x) { return (long)(x * 4); }
static long (*volatile make)(double) = made;
//@ long number_waits f64* i32
KEEP long number_waits(double *p, int k) { double r = root_of(p[0]); long n = k; if (n % 3 == 0) take_down(&n); return make(r) * 31 + n; }
// A large structure that is copied to the stack for each call, and whose address the callee passes on.
struct settings { int words[50]; };
static KEEP long all_settings(const struct settings *s) { long h = 0; for (int i = 0; i < 50; i++) h = h * 31 + s->words[i]; return h; }
static KEEP long with_settings(int a, const char *b, int c, struct settings s) { long h = all_settings(&s); return s.words[42] ? h * a + *b : h + c; }
//@ long structure_by_value i32* i32
KEEP long structure_by_value(const int *p, int k) {
    struct settings s;
    for (int i = 0; i < 50; i++) s.words[i] = p[i & 15] + i;
    long h = with_settings(k, "x", 3, s);
    s.words[k & 31]++;
    return h * 7 + with_settings(k + 1, "y", 4, s);
}

// A number of either kind. Its bits are returned in `rax` in both cases.
struct number { union { long l; double d; } u; int kind; };
static KEEP double twice(double d) { return d * 2; }
static KEEP long flipped(long a) { return a ^ 5; }
static double (*volatile number_of)(double) = twice;
static long (*volatile integer_of)(long) = flipped;
static KEEP struct number read_number(int k, long a, double d) {
    struct number n;
    if (k & 1) { n.u.d = number_of(d); n.kind = 2; } else { n.u.l = integer_of(a); n.kind = 1; }
    return n;
}
//@ long either_number i32 long f64
KEEP long either_number(int k, long a, double d) {
    struct number n = read_number(k, a, d);
    if (n.kind == 1) return n.u.l;
    return n.u.d > 1e15 || n.u.d < -1e15 || n.u.d != n.u.d ? 3 : (long)(n.u.d * 16);
}

// What one unknown function returns in `xmm0` goes to another one, with calls in between.
static KEEP double width_of(const long *p) { return p[0] & 255; }
static KEEP const char *name_of(int k) { return names[(u32)k % 5]; }
static KEEP long add_column(long table, const char *name, double width, int flags) { return table * 3 + *name + (long)(width * 4) + flags; }
static double (*volatile get_width)(const long *) = width_of;
static const char *(*volatile get_name)(int) = name_of;
static long (*volatile new_column)(long, const char *, double, int) = add_column;
//@ long passes_width long* i32
KEEP long passes_width(const long *p, int k) { double w = get_width(p); const char *name = get_name(k); return new_column(k, name, w, 7); }

// C++ keeps a mark in the lowest bit of a method's address. No function of the original has it set.
struct method { long at, offset; };
#define METHOD static __attribute__((noinline, aligned(16))) long
METHOD first_method(long a) { return a + 1; }
METHOD second_method(long a) { return a * 3; }
METHOD third_method(long a) { return a ^ (a >> 7); }
static long (*const methods[])(long) = { first_method, second_method, third_method };
static KEEP long call_method(struct method m, long a) { return m.at & 1 ? -1 : ((long (*)(long))m.at)(a + m.offset); }
//@ long method_address i32 long
KEEP long method_address(int k, long a) {
    struct method m = { (long)methods[(u32)k % 3], k & 15 }, n = { (long)third_method, 3 };
    return call_method(m, a) * 5 + call_method(n, a);
}

// A table of functions that has none for the first numbers.
static long (*const by_kind[])(long) = { 0, 0, first_method, third_method, second_method };
//@ long table_with_gaps i32 long
KEEP long table_with_gaps(int k, long a) { u32 kind = k & 7; if (kind - 2 >= 3) return -1; return by_kind[kind](a); }

// Two words that an unknown function returns go on in the same registers, with another call in between.
struct value { long kind; const long *at; };
static KEEP struct value value_of(const long *p) { return (struct value){ p[0] & 7, p + 1 }; }
static KEEP struct value next_value(struct value v) { return (struct value){ v.kind + v.at[0], v.at + 1 }; }
static KEEP long joined_values(struct value a, struct value b) { return a.kind * 5 + a.at[0] + (b.kind ^ b.at[1]) * 3; }
static struct value (*volatile make_value)(const long *) = value_of;
static struct value (*volatile step_value)(struct value) = next_value;
static long (*volatile join_values)(struct value, struct value) = joined_values;
//@ long passes_values long*
KEEP long passes_values(const long *p) { struct value a = make_value(p), b = make_value(p + 2); a = step_value(a); return join_values(a, step_value(b)); }

// On ARM64 the first argument arrives where the result goes, so returning it takes no instruction.
//@ long gives_back long i32*
KEEP long gives_back(long a, int *p) { p[a & 7] += (int)a; if (a & 1) p[1] = 3; return a; }
//@ u32 gives_back_part long i16*
KEEP u32 gives_back_part(long a, short *p) { if (a) p[a & 15] ^= 5; return a; }
//@ long does_nothing long
KEEP long does_nothing(long a) { return a; }
// A caller that has another result is not to take the argument for it.
static KEEP void puts_down(double *p, long k) { p[k & 7] = p[k & 3] + 1; }
//@ f64 number_after_store f64* long
KEEP double number_after_store(double *p, long k) { puts_down(p, k); return p[1]; }
// Numbers that are results, although the function needs them for something else and leaves the argument alone.
//@ f32 rounds_and_stores i32 f32* f32 f32
KEEP float rounds_and_stores(int n, float *rest, float x, float y) { double exact = (double)x + y; for (int i = 1; i < (n & 15); i++) exact *= i + (double)x; float near = exact; *rest = (exact - near) / 3; return near; }
//@ f32 copies_and_returns f32* f32
KEEP float copies_and_returns(float *p, float x) { float first = p[0]; p[1] = first; p[2] += x; return first; }
// Clearing or filling memory leaves a constant in the first vector register, on one path or on all.
//@ long gives_back_after_fill long long*
KEEP long gives_back_after_fill(long a, long *p) { if (a & 1) for (int i = 0; i < 8; i++) p[i] = 0x7fffffff; return a; }
//@ void only_stores i32* i32
KEEP void only_stores(int *p, int k) { p[k & 7] = k; }
// Where an index comes from several places, Clang adds it to an aligned address on the stack with a bitwise or.
//@ i32 index_by_or i32 i32 u8*
KEEP int index_by_or(int a, int k, u8 *p) {
    signed char own[16];
    int at = 2;
    for (int i = 0; i < 16; i++) own[i] = 2 + i * 5;
    if (k) {
        if (own[a & 15] == 7) own[k & 15] = 0;
        at = a == k ? 0xffff : a * k;
    }
    p[1] = own[a & 15];
    return own[at & 15] >> (a & 7);
}

// Numbers that a function only hands on to a pointer, or to another function that does, and one of two that are known.
static double twice_and_one(double a) { return a * 2 + 1; }
static double three_less(double a, double b) { return a * 3 - b; }
static double with_word(long k, double a) { return a + k * 7; }
static float tripled(float a) { return a * 3; }
static double (*volatile by_one)(double) = twice_and_one;
static double (*volatile by_two)(double, double) = three_less;
static double (*volatile by_word)(long, double) = with_word;
static float (*volatile by_float)(float) = tripled;
static double seen_number;
KEEP double hands_on(double a) { return by_one(a); }
KEEP double hands_on_two(double a, double b) { return by_two(a, b); }
KEEP double swaps_two(double a, double b) { seen_number = b * 2; return by_two(b, a) + 1; }
KEEP double hands_on_later(double a, long k) { if (k == 3) return 0; return by_word(k, a); }
KEEP float hands_on_float(float a) { seen_number += 1; return by_float(a) + 1; }
KEEP double hands_on_twice(double a, double b) { if (a > 3) return b; return hands_on_two(a, b) * 2; }
KEEP double picks_number(int c) { return by_one(c ? 1.5 : 2.5); }
// One call each: without optimization, what is left in the register for integers on ARM64 looks as if it went on to the next one.
//@ f64 number_handed_on f64 f64
KEEP double number_handed_on(double a, double b) { return hands_on(a * 0.5) + b; }
//@ f64 float_handed_on f64 f64
KEEP double float_handed_on(double a, double b) { return hands_on_float((float)b * 0.5f) + a; }
//@ f64 number_picked f64 f64
KEEP double number_picked(double a, double b) { return picks_number(a > 1) + b; }
//@ f64 numbers_handed_on f64 f64
KEEP double numbers_handed_on(double a, double b) { return hands_on_two(b, 0.25) + swaps_two(a, b); }
//@ f64 number_after_word f64 f64
KEEP double number_after_word(double a, double b) { return hands_on_later(a, b > 1 ? 3 : 4) + b; }
//@ f64 numbers_handed_on_twice f64 f64
KEEP double numbers_handed_on_twice(double a, double b) { return hands_on_twice(b, a) + a; }
// Through a pointer, a number that is only handed on goes along if the callers have one there. The pointer has no value in the file.
static KEEP double less_half(double a, double b) { return a - b * 0.5; }
static double (*volatile less_of)(double, double);
KEEP double hands_to_pointer(double a, double b) { return less_of(a, b); }
//@ f64 numbers_to_pointer f64 f64
KEEP double numbers_to_pointer(double a, double b) { less_of = less_half; if (a * 4 < b) return b; return hands_to_pointer(a, b) * 2; }

// The third argument comes back from the stack before the branch, not in the block of the call.
static KEEP int another_word(int k) { return k ^ 13; }
static KEEP double read_first(int k) { return k * 1.25; }
static KEEP int compare_three(double r, double x, double y) { return (r < x) + 2 * (x < y) + 4 * (r < y); }
static double (*volatile read_before_branch)(int);
static int (*volatile compare_numbers)(double, double, double);
//@ i32 numbers_before_branch i32 f64 f64
KEEP int numbers_before_branch(int k, double x, double y) {
    read_before_branch = read_first;
    compare_numbers = compare_three;
    double r = read_before_branch(k);
    return k > 8 ? another_word(k) : compare_numbers(r, x, y);
}

// The move to the second register can precede even the branch that
// decides whether to call. There is no earlier result in this case.
static KEEP int ordered_before(double a, double b) { return a < b ? -1 : a > b; }
static int (*volatile compare_moved)(double, double);
//@ i32 moved_before_branch i32 f64
KEEP int moved_before_branch(int k, double p) {
    compare_moved = ordered_before;
    if (k > 2) return compare_moved(k, p);
    return 0;
}
