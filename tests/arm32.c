// Trusted AAPCS32 controls for tools/roundtrip.py. The same inputs are passed
// to the original and the decompiled C; every byte of each buffer is compared.
#include <stdint.h>
#include <stdarg.h>

//@only arm32

// Four register words, then the two stack arguments.
//@ u32 stacked_stores u32* u32 u32 u32 u32 u32
uint32_t stacked_stores(uint32_t *out, uint32_t a, uint32_t b, uint32_t c, uint32_t d, uint32_t index) {
    uint32_t slot = index & 15;
    uint32_t prior = out[slot];
    out[slot] = (a - b) ^ (c + d);
    return out[slot] + prior;
}

// A 64-bit argument skips r1, and a second one skips a stack word.
//@ u64 aligned_words u32 u64 u32 u64
uint64_t aligned_words(uint32_t a, uint64_t b, uint32_t c, uint64_t d) {
    return (b ^ d) + ((uint64_t)c << 32 | a);
}

// The second float backfills s1; the double belongs in d1.
//@ f64 backfill_float f32 f64 f32
double backfill_float(float a, double b, float c) {
    return b + (double)(a - c);
}

//@ f32 scale_if_positive f32 f32 i32
float scale_if_positive(float a, float b, int32_t scale) {
    return scale > 0 ? a * b : a - b;
}

//@ i32 extend_narrow i8 u16 i16 u8
int32_t extend_narrow(int8_t a, uint16_t b, int16_t c, uint8_t d) {
    return (a * 257 + b) - (c * 7 + d);
}

//@ u32 indexed_dispatch u32 u32 u32*
uint32_t indexed_dispatch(uint32_t k, uint32_t x, uint32_t *out) {
    switch (k & 15) {
    case 0: out[1] = x + 42; break;
    case 1: out[2] += x; break;
    case 2: out[0] = x >> 3; break;
    case 3: out[0] ^= x; break;
    case 4: out[1] = x / 13; break;
    case 5: out[0] = x - out[2]; break;
    case 6: out[2] = x * 17; break;
    default: return x;
    }
    return out[0] ^ out[1] ^ out[2];
}

// An actual VLA must remain local, not a context transfer.
//@ u32 local_array n u32*
uint32_t local_array(uint32_t n, const uint32_t *src) {
    volatile uint32_t local[n + 1];
    for (uint32_t i = 0; i <= n; i++) local[i] = src[i] ^ n;
    return local[0] + local[n];
}

static __attribute__((noinline)) uint32_t weighted(uint32_t count, ...) {
    va_list ap;
    va_start(ap, count);
    uint32_t sum = 0;
    for (uint32_t i = 0; i < count; i++) sum = sum * 17 + va_arg(ap, uint32_t);
    va_end(ap);
    return sum;
}

//@ u32 across_varargs u32 u32 u32 u32
uint32_t across_varargs(uint32_t a, uint32_t b, uint32_t c, uint32_t d) {
    return weighted(4, a, b, c, d);
}

// The run-time library divides on processors without an instruction for it. Its signed remainder goes on in the
// middle of the signed division, with the flags of a comparison.
//@ i32 signed_remainder i32 i32
int32_t signed_remainder(int32_t a, int32_t b) { return (a >> 1) % (b | 1); }

//@ i32 signed_quotient i32 i32
int32_t signed_quotient(int32_t a, int32_t b) { return (a >> 1) / (b | 1); }

//@ u32 small_parts u32 u32
uint32_t small_parts(uint32_t a, uint32_t b) { b |= 1; return a / b * 31 + a % b; }

// A remainder of 64 bits comes back in r2 and r3.
//@ i64 wide_remainder i64 i64
int64_t wide_remainder(int64_t a, int64_t b) { return (a >> 1) % (b | 1); }

//@ u64 wide_parts u64 u64 u64*
uint64_t wide_parts(uint64_t a, uint64_t b, uint64_t *quotient) { b |= 1; *quotient = a / b; return a % b; }

//@ u64 merged_remainder u64 u64 u32
uint64_t merged_remainder(uint64_t a, uint64_t b, uint32_t c) { return c & 1 ? a % (b | 1) : a; }

// The function also stores what it returns.
//@ u64 adds_in_place u64* u64
uint64_t adds_in_place(uint64_t *p, uint64_t a) { *p += a; return *p; }

//@ u64 keeps_product u32 u32 u64*
uint64_t keeps_product(uint32_t a, uint32_t b, uint64_t *p) { return *p = (uint64_t)a * b; }

//@ u64 sum_or_first u64 u64 u32
uint64_t sum_or_first(uint64_t a, uint64_t b, uint32_t c) { return c & 1 ? a + b : a; }

// It is already where the next call wants its second argument.
static __attribute__((noinline)) uint32_t fold(uint32_t a, uint64_t b) { return (uint32_t)(b >> 32) * 31 + (uint32_t)b + a; }

//@ u32 passed_remainder u64 u32
uint32_t passed_remainder(uint64_t a, uint32_t b) { return fold(b, a % (b | 1u)); }

// Only the upper half of it matters.
//@ u32 upper_remainder u64 u64
uint32_t upper_remainder(uint64_t a, uint64_t b) { return (a % (b | 1)) >> 32; }

// Structures by value that start in registers and go on on the stack, with an index that crosses over.
struct large { uint32_t v[12], rest; };
static __attribute__((noinline)) uint32_t by_index(struct large s, uint32_t k) { return s.v[k & 7] + s.rest; }

//@ u32 indexed_struct u32 u32 u32*
uint32_t indexed_struct(uint32_t k, uint32_t a, const uint32_t *p) {
    struct large s;
    for (int i = 0; i < 12; i++) s.v[i] = p[i] - a;
    s.rest = k;
    return by_index(s, k);
}

// This one takes more than a hundred words.
struct huge { uint8_t v[600]; uint32_t count; };
static __attribute__((noinline)) uint32_t by_far(struct huge s, uint32_t k) {
    uint32_t sum = 0;
    for (uint32_t i = 0; i < s.count; i++) sum = sum * 7 + s.v[(i * k) & 511];
    return sum;
}

//@ u32 huge_struct u32 u8*
uint32_t huge_struct(uint32_t k, const uint8_t *p) {
    struct huge s;
    for (int i = 0; i < 600; i++) s.v[i] = p[i & 63] + i;
    s.count = 40;
    return by_far(s, k);
}

// The lowest case is negative, and its distance from 0 ends up in the address of the table.
//@ i32 negative_cases i32 i32
int32_t negative_cases(int32_t k, int32_t a) {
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

// The table would start below address 0, or far behind the end of the program.
//@ i32 high_cases u16 i32
int32_t high_cases(uint16_t k, int32_t a) {
    switch (k) {
    case 65529: return a * 3;
    case 65530: return a ^ 77;
    case 65531: return a - 9;
    case 65532: return a | 5;
    case 65533: return a & 1000;
    case 65534: return ~a;
    case 65535: return a / 7;
    default: return k;
    }
}

static volatile int32_t far_start = 0x40081230;
//@ i32 far_cases i32 i32
int32_t far_cases(int32_t k, int32_t a) {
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

// A large structure that is copied to the stack for each call, and whose address the callee passes on.
struct settings { int32_t words[50]; };
static __attribute__((noinline)) int64_t all_settings(const struct settings *s) {
    int64_t sum = 0;
    for (int32_t i = 0; i < 50; i++) sum = sum * 31 + s->words[i];
    return sum;
}
static __attribute__((noinline)) int64_t with_settings(int32_t a, const char *b, int32_t c, struct settings s) {
    int64_t sum = all_settings(&s);
    return s.words[42] ? sum * a + *b : sum + c;
}
//@ i64 structure_by_value i32* i32
int64_t structure_by_value(const int32_t *p, int32_t k) {
    struct settings s;
    for (int32_t i = 0; i < 50; i++) s.words[i] = p[i & 15] + i;
    int64_t sum = with_settings(k, "x", 3, s);
    s.words[42] = 0;
    return sum - with_settings(k, "y", 5, s);
}

// Nothing shows what the function behind a pointer takes.
static int32_t from_settings(struct settings s, int32_t k) { return s.words[k & 31] * 3 + s.words[49] - k; }
static int32_t (*volatile behind)(struct settings, int32_t) = from_settings;
//@ i32 structure_to_pointer i32* i32
int32_t structure_to_pointer(const int32_t *p, int32_t k) {
    struct settings s;
    for (int32_t i = 0; i < 50; i++) s.words[i] = p[i & 15] - i;
    return behind(s, k);
}

// The first word on the stack has no value. The next member and the
// argument after the structure must still reach the indirect call.
struct partial_record { uint32_t a, b, c, d, unset, last; };
static uint32_t read_partial(struct partial_record s, uint32_t k) {
    return s.a + 3 * s.last + 7 * k;
}
static uint32_t (*volatile partial_call)(struct partial_record, uint32_t) = read_partial;
//@ u32 unset_stack_member u32 u32
uint32_t unset_stack_member(uint32_t a, uint32_t k) {
    struct partial_record s;
    s.a = a; s.b = 2; s.c = 3; s.d = 4; s.last = a * 3;
    return partial_call(s, k) + 1;
}

// Only the caller shows that `wraps` has arguments on the stack, with a word between them that nobody sets.
typedef int64_t (*taker)(int64_t, int64_t, int32_t, int64_t);
static int64_t takes_four(int64_t a, int64_t b, int32_t c, int64_t d) { return a * 3 - b + c * 5 + (d >> 1); }
static volatile taker next_taker = takes_four;
static __attribute__((noinline)) int64_t wraps(int64_t a, int64_t b, int32_t c, int64_t d) { return next_taker(a, b, c, d); }
//@ i64 calls_wrapper i32 i64 i64
int64_t calls_wrapper(int32_t i, int64_t a, int64_t b) { return wraps(a, b, i, a ^ b) + 1; }

// Clang keeps the place for the arguments of the inner call on the stack without optimization.
typedef int64_t (*large_taker)(int64_t, int64_t, int64_t, int64_t, int64_t, int64_t, int64_t *, int64_t, int32_t);
static int64_t takes_nine(int64_t a, int64_t b, int64_t c, int64_t d, int64_t e, int64_t f, int64_t *g, int64_t h, int32_t i) {
    return a - b + c - d + e - f + *g * 3 - h + i;
}
static volatile large_taker next_large = takes_nine;
static __attribute__((noinline)) int64_t hands_over(int64_t a, int64_t b, int64_t c, int64_t d, int64_t e, int64_t f, int64_t *g, int64_t h, int32_t i) {
    if (*g < h) {
        do {
            if (a > 9) return takes_nine(i, h, a, b, c, d, g, e, 1);
            *g += 1 + (i & 7);
            a += *g & 1;
        } while (*g < h);
    }
    return next_large(a, b, c, d, e, f, g, h, i);
}
//@ i64 calls_through i32 i64 i64
int64_t calls_through(int32_t i, int64_t a, int64_t b) {
    int64_t g = i & 15;
    return hands_over(a & 7, b, a, a ^ b, b - 1, a + 2, &g, (b & 31) + 3, i) + g;
}

// Several calls that share their last instructions, which pass different things in the same place on the stack.
static __attribute__((noinline)) int64_t gather(const char *kinds, ...) {
    va_list list;
    va_start(list, kinds);
    int64_t sum = 0;
    for (; *kinds; kinds++) sum = sum * 31 + (*kinds == 'd' ? (int64_t)(va_arg(list, double) * 16) : *kinds == 'p' ? *va_arg(list, int64_t *) : va_arg(list, int64_t));
    va_end(list);
    return sum;
}
//@ i64 shared_call i32 i64 i32
int64_t shared_call(int32_t k, int64_t a, int32_t n) {
    int64_t there = a ^ 0x1234567890abcdef;
    double d = n * 0.25;
    switch (k & 3) {
    case 0: return gather("iiidp", (int64_t)1, (int64_t)2, a, d, &there) + there;
    case 1: return gather("iiiip", (int64_t)1, (int64_t)2, a, a + 1, &there) + there;
    case 2: return gather("iiiiip", (int64_t)1, (int64_t)2, a, a + 1, a - 1, &there) + there;
    default: return gather("iiiipp", (int64_t)1, (int64_t)2, a, a * 7, &there, &there) + there;
    }
}

static __attribute__((noinline)) int64_t eight_values(const int32_t *v, int32_t n, int64_t c, int64_t d, int64_t e, int64_t f, int64_t g, int64_t h) {
    int64_t sum = c - d + e - f + g * 3 - h;
    for (int32_t i = 0; i < n; i++) sum = sum * 5 + v[i];
    return sum;
}

// The arguments on the stack are below an array whose size is only known at run time.
//@ i64 below_array i32 i32*
int64_t below_array(int32_t n, const int32_t *p) {
    int32_t size = (n & 15) + 1;
    int32_t own[size];
    for (int32_t i = 0; i < size; i++) own[i] = p[i] ^ n;
    return eight_values(own, size, n, p[0], p[1], p[2], p[3], n + 1) + own[size - 1];
}

static __attribute__((noinline)) uint64_t both_words(uint32_t a, uint32_t b) {
    return ((uint64_t)b << 32 | (a ^ 0x5a5a)) & 0x3fffffff3fffffff;
}

// What a call leaves in r0 and r1 goes into one register for numbers, in either order or only in part.
//@ f64 halves_in_order u32 u32
double halves_in_order(uint32_t a, uint32_t b) {
    union { uint64_t n; double d; } x = { both_words(a, b) };
    return x.d;
}

//@ f64 halves_swapped u32 u32
double halves_swapped(uint32_t a, uint32_t b) {
    uint64_t v = both_words(a, b);
    union { uint64_t n; double d; } x = { v << 32 | v >> 32 };
    return x.d;
}

//@ f32 upper_half u32 u32
float upper_half(uint32_t a, uint32_t b) {
    union { uint32_t n; float f; } x = { both_words(a, b) >> 32 };
    return x.f;
}

// A comparison of 64 bits limits the index.
//@ i32 wide_cases i64 i32
int32_t wide_cases(int64_t k, int32_t a) {
    switch (k) {
    case -7: return a * 3;
    case -6: return a ^ 77;
    case -5: return a - 9;
    case -4: return a | 5;
    case -3: return a & 1000;
    case -2: return ~a;
    case -1: return a / 7;
    case 0: return a >> 3;
    default: return a + 1;
    }
}

// An interpreter jumps from each of its cases, through a table that covers every byte. GCC only sets the mark for Thumb
// right before the jump.
//@ i64 threaded u8* i64
int64_t threaded(const uint8_t *code, int64_t a) {
    static const void *const targets[256] = {
        [0 ... 40] = &&add, [41 ... 90] = &&twice, [91 ... 97] = &&less, [98 ... 99] = &&swap, [100 ... 200] = &&flip, [201 ... 254] = &&skip, [255] = &&end,
    };
    const uint8_t *last = code + 60;
    int64_t b = 1;
#define NEXT do { if (code >= last) goto end; goto *targets[*code++]; } while (0)
    NEXT;
add: a += b; b ^= code[-1]; NEXT;
twice: a = a * 2 + 1; NEXT;
less: b -= a < 0 ? 3 : code[-1]; NEXT;
swap: { int64_t t = a; a = b; b = t; } NEXT;
flip: a = ~a - *code; NEXT;
skip: code += 1; NEXT;
end: return a ^ b * 3;
#undef NEXT
}
