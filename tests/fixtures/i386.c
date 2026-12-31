// Tables of addresses, and divisions of two words by one, for tools/roundtrip.py: see roundtrip.c for what the
// `//@` lines mean. Every type has a fixed width, so this file also suits `--arch i386`, where a `long` and
// an address have 32 bits.
#include <stdarg.h>
#include <stdint.h>

// A table of functions. The loader fills in each entry, which is as wide as an address.
int32_t adds(int32_t a, int32_t b) { return a + b; }
int32_t subtracts(int32_t a, int32_t b) { return a - b; }
int32_t multiplies(int32_t a, int32_t b) { return a * b; }
int32_t keeps_first(int32_t a, int32_t b) { return a; }
static int32_t (*const operations[])(int32_t, int32_t) = { adds, subtracts, multiplies, keeps_first };
//@ i32 picks_function i32 i32 u8
int32_t picks_function(int32_t a, int32_t b, uint8_t k) { return operations[k & 3](a, b); }

// Addresses of text, and of rows of numbers that differ in length.
static const char *const words[] = { "none", "single", "pair", "several", "many" };
//@ text picks_word u8
const char *picks_word(uint8_t k) { return words[k % 5]; }
static const int32_t evens[] = { 2, 4, 6, 8 }, odds[] = { 1, 3, 5, 7, 9, 11 }, squares[] = { 1, 4, 9 };
static const int32_t *const rows[] = { evens, odds, squares };
static const uint8_t lengths[] = { 4, 6, 3 };
//@ i32 picks_row u8 u8
int32_t picks_row(uint8_t r, uint8_t k) { return rows[r % 3][k % lengths[r % 3]]; }

// Addresses between numbers of other sizes.
struct entry { uint8_t tag; const char *name; int32_t (*apply)(int32_t, int32_t); uint16_t weight; };
static const struct entry entries[] = { { 'a', "adds", adds, 3 }, { 's', "subtracts", subtracts, 5 }, { 'm', "multiplies", multiplies, 7 } };
//@ i32 picks_entry i32 i32 u8
int32_t picks_entry(int32_t a, int32_t b, uint8_t k) { const struct entry *e = &entries[k % 3]; return e->apply(a, b) * e->weight + e->tag + e->name[k & 3]; }

// Records in writable data that point to each other, and that other files could change.
struct link { int32_t value; struct link *next; };
struct link last_link = { 30, 0 }, middle_link = { 20, &last_link }, first_link = { 10, &middle_link };
//@ i32 follows_links i32
int32_t follows_links(int32_t k) { int32_t sum = 0; for (struct link *l = &first_link; l; l = l->next) sum = sum * k + l->value; return sum; }

// With 32 bits, a compiler takes the division of 64 from its library (`__udivdi3`, `__umoddi3`, `__divdi3`, `__moddi3`).
// Those functions become part of the file. They divide two words by one, with a quotient that fits into a word.
//@ u64 divides_unsigned u64 u64
uint64_t divides_unsigned(uint64_t a, uint64_t b) { return b ? a / b : a; }
//@ u64 remains_unsigned u64 u64
uint64_t remains_unsigned(uint64_t a, uint64_t b) { return b ? a % b : a; }
//@ u64 divides_by_word u64 u32
uint64_t divides_by_word(uint64_t a, uint32_t b) { return b ? a / b + a % b : a; }
//@ i64 divides_signed i64 i64
int64_t divides_signed(int64_t a, int64_t b) { return b == 0 || b == -1 ? -a : a / b; }
//@ i64 remains_signed i64 i64
int64_t remains_signed(int64_t a, int64_t b) { return b == 0 || b == -1 ? a : a % b; }
//@ i64 divides_signed_by_word i64 i32
int64_t divides_signed_by_word(int64_t a, int32_t b) { return b == 0 || b == -1 ? -a : a / b * 3 - a % b; }

// The instruction itself, as code written in assembly has it: a product of two words divided by a third. The
// callers see to it that the quotient fits. Other machines do the same in C.
static inline uint32_t unsigned_ratio(uint32_t a, uint32_t b, uint32_t d, uint32_t *rest) {
    uint64_t product = (uint64_t)a * b;
#if defined(__i386__) || defined(__x86_64__)
    uint32_t low = product, high = product >> 32;
    __asm__("divl %2" : "+a"(low), "+d"(high) : "r"(d) : "cc");
    *rest = high;
    return low;
#else
    *rest = product % d;
    return product / d;
#endif
}
static inline int32_t signed_ratio(int32_t a, int32_t b, int32_t d, int32_t *rest) {
    int64_t product = (int64_t)a * b;
#if defined(__i386__) || defined(__x86_64__)
    uint32_t low = product, high = product >> 32;
    __asm__("idivl %2" : "+a"(low), "+d"(high) : "r"(d) : "cc");
    *rest = high;
    return low;
#else
    *rest = product % d;
    return product / d;
#endif
}
// The same for words of 16 bits, which compilers leave alone as well.
static inline uint16_t short_ratio(uint16_t a, uint16_t b, uint16_t d, uint16_t *rest) {
    uint32_t product = (uint32_t)a * b;
#if defined(__i386__) || defined(__x86_64__)
    uint16_t low = product, high = product >> 16;
    __asm__("divw %2" : "+a"(low), "+d"(high) : "r"(d) : "cc");
    *rest = high;
    return low;
#else
    *rest = product % d;
    return product / d;
#endif
}
static inline int16_t signed_short_ratio(int16_t a, int16_t b, int16_t d, int16_t *rest) {
    int32_t product = (int32_t)a * b;
#if defined(__i386__) || defined(__x86_64__)
    uint16_t low = product, high = product >> 16;
    __asm__("idivw %2" : "+a"(low), "+d"(high) : "r"(d) : "cc");
    *rest = high;
    return low;
#else
    *rest = product % d;
    return product / d;
#endif
}
//@ u16 scales_short u16 u16 u16
uint16_t scales_short(uint16_t a, uint16_t b, uint16_t d) { uint16_t rest, q = short_ratio(a, b & 0x7fff, d | 0x8000, &rest); return q ^ rest * 3; }
//@ i16 scales_signed_short i16 i16 i16
int16_t scales_signed_short(int16_t a, int16_t b, int16_t d) {
    int16_t rest, by = (d & 0x3fff) + 0x4000;
    int16_t q = signed_short_ratio(a, b >> 2, d < 0 ? -by : by, &rest);
    return q ^ rest * 3;
}
//@ u32 scales_unsigned u32 u32 u32
uint32_t scales_unsigned(uint32_t a, uint32_t b, uint32_t d) { uint32_t rest, q = unsigned_ratio(a, b & 0x7fffffff, d | 0x80000000, &rest); return q ^ rest * 3; }
//@ i32 scales_signed i32 i32 i32
int32_t scales_signed(int32_t a, int32_t b, int32_t d) {
    int32_t rest, by = (d & 0x3fffffff) + 0x40000000;
    int32_t q = signed_ratio(a, b >> 2, d < 0 ? -by : by, &rest);
    return q ^ rest * 3;
}

// Functions that return a structure. On i386, they take the address for it off the stack, and on other machines, only
// the larger ones get an address at all. Other files have to find them like that, too, so these are tested by callers
// that take the function from the original.
#define APART __attribute__((noinline))
struct words { int32_t a, b, c; };
struct small { int32_t only; };
struct large { int32_t at[40]; };
APART struct words makes_words(int32_t x, int32_t y) { return (struct words){ x + y, x - y, x * 3 ^ y }; }
APART struct words mixes_words(struct words w, int32_t by) { return (struct words){ w.b * by, w.c - by, w.a + by }; }
APART struct small makes_small(int32_t x) { return (struct small){ x * 5 + 1 }; }
APART struct words hands_on(int32_t x, int32_t y) { return makes_words(y, x + 1); }
APART struct large makes_large(int32_t x) { struct large l; for (int32_t k = 0; k < 40; k++) l.at[k] = x + k * k; return l; }
APART struct words makes_nothing(int32_t x) { struct words w = { 0, 0, 0 }; if (x & 1) w.b = x; return w; }
APART struct words widens_words(int64_t x, float y, double z) { return (struct words){ (int32_t)(x >> 7), y < 3 ? 1 : 2, z < 5 ? 3 : 4 }; }
//@ i32 uses_words i32 i32
int32_t uses_words(int32_t x, int32_t y) { struct words w = makes_words(x, y); return w.a * 7 + w.b * 3 + w.c; }
//@ i32 uses_mixed i32 i32
int32_t uses_mixed(int32_t x, int32_t y) { struct words w = mixes_words(makes_words(x, y), y); w = mixes_words(w, x); return w.a * 7 + w.b * 3 + w.c; }
//@ i32 uses_small i32
int32_t uses_small(int32_t x) { return makes_small(x).only ^ makes_small(x + 1).only * 3; }
//@ i32 uses_handed i32 i32
int32_t uses_handed(int32_t x, int32_t y) { struct words w = hands_on(x, y); return w.a * 7 + w.b * 3 + w.c; }
//@ i32 uses_large i32 u8
int32_t uses_large(int32_t x, uint8_t k) { struct large l = makes_large(x); return l.at[k % 40] * 3 + l.at[39]; }
//@ i32 uses_nothing i32
int32_t uses_nothing(int32_t x) { struct words w = makes_nothing(x); return w.a + w.b * 3 + w.c; }
//@ i32 uses_widened i64 f32 f64
int32_t uses_widened(int64_t x, float y, double z) { struct words w = widens_words(x, y, z); return w.a * 100 + w.b * 10 + w.c; }

// The same through pointers. Only the code around a call shows what the function does to the stack.
struct words (*volatile makers[])(int32_t, int32_t) = { makes_words, hands_on };
struct words (*volatile mixer)(struct words, int32_t) = mixes_words;
int32_t (*volatile adder)(int32_t, int32_t) = adds;
//@ i32 uses_makers i32 i32 u8
int32_t uses_makers(int32_t x, int32_t y, uint8_t k) { struct words w = makers[k & 1](x, y); return w.a * 7 + w.b * 3 + w.c; }
//@ i32 uses_mixer i32 i32 u8
int32_t uses_mixer(int32_t x, int32_t y, uint8_t k) {
    struct words v = makers[k & 1](x, y), w = mixer(v, adder(x, k));
    w = mixer(w, adder(v.a, y));
    return adder(w.a * 7 + w.b * 3, w.c ^ v.c);
}
//@ i32 loops_makers i32 u8
int32_t loops_makers(int32_t x, uint8_t n) { int32_t sum = 0; for (int32_t k = 0; k < (n & 15); k++) { struct words w = makers[k & 1](x, sum); sum = adder(sum, w.a ^ w.c); } return sum; }

// One word that a function of another kind takes off the stack, and functions whose source chooses the registers.
#ifdef __i386__
#define TAKES_ALL __attribute__((stdcall))
#define FIRST_TWO __attribute__((fastcall))
#define FIRST_THREE __attribute__((regparm(3)))
#else
#define TAKES_ALL
#define FIRST_TWO
#define FIRST_THREE
#endif
APART TAKES_ALL int32_t triples(int32_t x) { return x * 3 + 1; }
//@ i32 uses_triples i32
int32_t uses_triples(int32_t x) { return triples(x) - triples(x ^ 5); }
TAKES_ALL int32_t (*volatile tripler)(int32_t) = triples;
//@ i32 uses_tripler i32 i32
int32_t uses_tripler(int32_t x, int32_t y) { return tripler(x) + adder(x, y) + tripler(y); }
// It returns its argument, and what it leaves alone there stays as it was.
int32_t sets_second = 1;
APART TAKES_ALL int32_t *may_set(int32_t *p) { if (sets_second) p[1] = 7; return p; }
//@ i32 uses_may_set i32 i32
int32_t uses_may_set(int32_t x, int32_t y) { int32_t two[2] = { x, y }; sets_second = x & 1; int32_t *p = may_set(two); return p[0] * 3 + p[1]; }

// Numbers come back in the x87 unit. Through a pointer, only what the code does with them shows that a call returns one.
APART double blends(double a, int32_t k, double b) { return a * k + b; }
APART double blends_back(double a, int32_t k, double b) { return b - a / (k | 1); }
APART int64_t flips(int64_t a) { return a ^ 5; }
APART double blends_twice(double (*f)(double, int32_t, double), double a, double b, int32_t k) { return f(a, k, b) + f(b, k + 1, a); }
//@ f64 uses_blends i32 f64 f64
double uses_blends(int32_t k, double a, double b) { return blends_twice(k & 1 ? blends : blends_back, a, b, k); }
double (*volatile blender)(double, int32_t, double) = blends;
int64_t (*volatile flipper)(int64_t) = flips;
struct either { union { int64_t whole; double number; } u; int32_t is_number; };
APART struct either makes_either(int32_t k, int64_t a, double b) {
    struct either e;
    if (k & 1) { e.u.number = blender(b, k, b); e.is_number = 1; } else { e.u.whole = flipper(a); e.is_number = 0; }
    return e;
}
//@ i64 uses_either i32 i64 f64
int64_t uses_either(int32_t k, int64_t a, double b) { struct either e = makes_either(k, a, b); return e.is_number ? e.u.number < 100 : e.u.whole; }

//@only x86-64
#ifdef __x86_64__
// The same with 128 bits: `__udivti3`, `__umodti3`, `__divti3` and `__modti3` divide two words of 64 bits by one.
//@ u64 divides_wide u64 u64 u64 u64
uint64_t divides_wide(uint64_t a, uint64_t b, uint64_t c, uint64_t d) {
    unsigned __int128 x = (unsigned __int128)a << 64 | b, y = (unsigned __int128)(c & 0xffff) << 64 | d | 1;
    return (uint64_t)(x / y) ^ (uint64_t)(x % y) ^ (uint64_t)(x % y >> 64);
}
//@ i64 divides_wide_signed i64 u64 i64
int64_t divides_wide_signed(int64_t a, uint64_t b, int64_t d) {
    __int128 x = (__int128)((unsigned __int128)(uint64_t)a << 64 | b), y = d == 0 || d == -1 ? 3 : d;
    return (int64_t)(x / y) ^ (int64_t)(x / y >> 64) ^ (int64_t)(x % y);
}
//@ i64 scales_wide i64 i64 i64
int64_t scales_wide(int64_t a, int64_t b, int64_t d) {
    __int128 product = (__int128)a * (b >> 2);
    uint64_t low = product, high = product >> 64;
    int64_t by = (d & 0x3fffffffffffffff) + 0x4000000000000000;
    if (d < 0) by = -by;
    __asm__("idivq %2" : "+a"(low), "+d"(high) : "r"(by) : "cc");
    return low ^ high * 3;
}
//@ u64 scales_wide_unsigned u64 u64 u64
uint64_t scales_wide_unsigned(uint64_t a, uint64_t b, uint64_t d) {
    unsigned __int128 product = (unsigned __int128)a * (b >> 1);
    uint64_t low = product, high = product >> 64;
    d |= 0x8000000000000000;
    __asm__("divq %2" : "+a"(low), "+d"(high) : "r"(d) : "cc");
    return low ^ high * 3;
}
#endif

//@only i386
// Other machines return these structures in two registers. There, the output loses the second one where only an unknown
// function gets it or hands it on.
//@ i32 ends_with_pointer i32 i32
int32_t ends_with_pointer(int32_t x, int32_t y) { struct words w = makers[1](x, y); return adder(w.a + w.b, w.c); }

// A function that hands the address for its result on to one behind a pointer.
struct source { struct words (*get)(struct source *self, int32_t k); int32_t base; };
APART struct words gets_words(struct source *self, int32_t k) { return (struct words){ self->base + k, self->base - k, k }; }
struct source some_source = { gets_words, 40 };
struct source *volatile current_source = &some_source;
APART struct words forwards_words(struct source *from, int32_t k) { return from->get(from, k); }
//@ i32 uses_forwarded i32 i32
int32_t uses_forwarded(int32_t x, int32_t k) { struct words w = forwards_words(current_source, x); return w.a + w.b * 3 + w.c * 5 + k; }
// Functions of both kinds in turn, which only the end tells apart if the stack is not kept at a multiple of 16.
APART int32_t follows(int32_t x) { return x + 1; }
int32_t (*volatile follower)(int32_t) = follows;
//@ i32 mixes_kinds i32 i32
int32_t mixes_kinds(int32_t x, int32_t y) { struct words w = makers[0](x, y); int32_t r = follower(w.a); w = makers[1](r, w.b); return adder(w.a, w.c) + follower(w.b); }

// Compilers pass the parameters of a function that only this file calls in registers. All that these do with some of them is to push them
// for a function with any number of arguments.
static __attribute__((noinline)) int32_t adds_up(int32_t n, ...) {
    va_list l;
    int32_t sum = n;
    va_start(l, n);
    while (n-- > 0) sum = sum * 3 + va_arg(l, int32_t);
    va_end(l);
    return sum;
}
static __attribute__((noinline)) int32_t hands_on_two(int32_t a, int32_t b) { return adds_up(2, a, b) * 5; }
static __attribute__((noinline)) int32_t hands_on_twice(int32_t a, int32_t b) { return adds_up(3, 9, b, b) + adds_up(1, a) + a; }
//@ i32 pushes_registers i32 i32
int32_t pushes_registers(int32_t a, int32_t b) { return hands_on_two(b, a) - hands_on_two(a, 7) + hands_on_twice(a + 1, b) - hands_on_twice(b, 3); }

// The same in functions that others can call, where the source has chosen the registers.
__attribute__((noinline)) FIRST_TWO int32_t hands_on_fast(int32_t a, int32_t b, int32_t c) { return adds_up(3, a, b, c) + 1; }
__attribute__((noinline)) FIRST_THREE int32_t hands_on_last(int32_t a, int32_t b, int32_t c) { return adds_up(2, c, b) + adds_up(1, 4); }
//@ i32 uses_chosen_registers i32 i32
int32_t uses_chosen_registers(int32_t a, int32_t b) { return hands_on_fast(a, b + 1, 9) - hands_on_last(b, a, b + 2); }

// A structure on the stack has its padding there, too, which nothing has set. More arguments come after it.
struct padded { int32_t a; double d __attribute__((aligned(8))); };
struct padded_more { int32_t a; int32_t b __attribute__((aligned(16))); };
struct padded_end { double d; int32_t a; } __attribute__((aligned(8)));
APART int32_t takes_padded(struct padded s, int32_t k) { return s.a * 3 + (int32_t)s.d * 5 + k; }
APART int32_t takes_padded_more(struct padded_more s, int32_t k) { return s.a * 3 + s.b * 5 + k; }
APART int32_t takes_padded_end(struct padded_end s, int32_t k) { return s.a * 3 + (int32_t)s.d * 5 + k; }
int32_t (*volatile padded_taker)(struct padded, int32_t) = takes_padded;
int32_t (*volatile padded_more_taker)(struct padded_more, int32_t) = takes_padded_more;
int32_t (*volatile padded_end_taker)(struct padded_end, int32_t) = takes_padded_end;
//@ i32 passes_padded i32 i16 i32
int32_t passes_padded(int32_t a, int16_t d, int32_t k) { struct padded s = { a, d }; return padded_taker(s, k) + 1; }
//@ i32 passes_padded_more i32 i32 i32
int32_t passes_padded_more(int32_t a, int32_t b, int32_t k) { struct padded_more s = { a, b }; return padded_more_taker(s, k) + 1; }
//@ i32 passes_padded_end i32 i16 i32
int32_t passes_padded_end(int32_t a, int16_t d, int32_t k) { struct padded_end s = { d, a }; return padded_end_taker(s, k) + 1; }
