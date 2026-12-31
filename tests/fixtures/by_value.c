// Structures by value that a function goes through, by a loop or an index, for tools/roundtrip.py: see roundtrip.c for what the
// `//@` lines mean. Every type has a fixed width, so this file also suits 32-bit machines. There, a structure can start in registers
// and go on on the stack. With static functions, compilers choose the registers themselves.
#include <stdint.h>

typedef uint8_t u8; typedef uint32_t u32;
#define KEEP __attribute__((noinline))

#ifndef OUTSIDE
struct eight_words { int32_t w[8]; }; struct five_words { int32_t w[5]; }; struct eleven_bytes { u8 w[11]; };
static KEEP int32_t goes_up(struct eight_words s) { u32 t = 0; for (int i = 0; i < 8; i++) t = t * 2 + (u32)s.w[i]; return (int32_t)t; }
//@ i32 walks_up i32 i32
KEEP int32_t walks_up(int32_t a, int32_t b) { return goes_up((struct eight_words){ { a, 2, b, 4, 5, a, 7, b } }) ^ 1; }
static KEEP int32_t goes_down(int32_t a, struct eight_words s) { u32 t = (u32)a; for (int i = 7; i >= 0; i--) t = t * 2 + (u32)s.w[i]; return (int32_t)t; }
//@ i32 walks_down i32 i32
KEEP int32_t walks_down(int32_t a, int32_t b) { return goes_down(b, (struct eight_words){ { a, 2, b, 4, 5, a, 7, b } }) ^ 1; }
static KEEP int32_t picks(struct five_words s, u32 k) { return s.w[k % 5]; }
//@ i32 picks_word i32 u32
KEEP int32_t picks_word(int32_t a, u32 k) { return picks((struct five_words){ { a, 10, 20, 30, 40 } }, k) ^ 1; }
static KEEP int32_t changes(int32_t a, struct five_words s, u32 k) { s.w[k % 5] = a; return s.w[0] ^ s.w[2] * 3 ^ s.w[4] * 5; }
//@ i32 changes_word i32 u32
KEEP int32_t changes_word(int32_t a, u32 k) { return changes(a, (struct five_words){ { 1, 10, 20, 30, 40 } }, k) ^ 1; }
static KEEP int32_t looks(const int32_t *p, u32 k) { return p[k]; }
static KEEP int32_t gives(struct eight_words s, u32 k) { return looks(s.w, k & 7) + looks(s.w, 6); }
//@ i32 gives_words i32 u32
KEEP int32_t gives_words(int32_t a, u32 k) { return gives((struct eight_words){ { a, 2, 3, 4, 5, 6, 7, 8 } }, k) ^ 1; }
static KEEP int32_t mixes(struct eleven_bytes s, u32 n) { u32 t = 1; for (u32 i = 0; i < n % 11 + 1; i++) t = t * 3 + s.w[i]; return (int32_t)t; }
//@ i32 mixes_bytes i32 u32
KEEP int32_t mixes_bytes(int32_t a, u32 n) { struct eleven_bytes s = { { 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11 } }; s.w[a & 7] = (u8)a; return mixes(s, n) ^ 1; }

// An index next to a constant counts from an address beside the structure, which can be one in the frame of the function. Loops can start
// or end there, too. The callers are in the same file, so they have to pass the whole structure.
static KEEP int32_t after(struct eight_words s, int32_t k) { return s.w[k + 1]; }
//@ i32 word_after i32 u32
KEEP int32_t word_after(int32_t a, u32 k) { return after((struct eight_words){ { a, 12, 3, 14, 5, 16, 7, 18 } }, (int32_t)(k % 7)) ^ 1; }
static KEEP int32_t before(int32_t k, struct eight_words s) { return s.w[k - 3]; }
//@ i32 word_before i32 u32
KEEP int32_t word_before(int32_t a, u32 k) { return before((int32_t)(k % 8) + 3, (struct eight_words){ { a, 12, 3, 14, 5, 16, 7, 18 } }) ^ 1; }
static KEEP int32_t from_end(struct eight_words s, int32_t k) { return s.w[7 - k] * 3 - s.w[k]; }
//@ i32 word_from_end i32 u32
KEEP int32_t word_from_end(int32_t a, u32 k) { return from_end((struct eight_words){ { a, 12, 3, 14, 5, 16, 7, 18 } }, (int32_t)(k % 8)) ^ 1; }
struct many_bytes { u8 w[20]; };
static KEEP int32_t byte_after(struct many_bytes s, int32_t k) { return s.w[k + 1] * 3 - s.w[k]; }
static KEEP int32_t bytes_down(struct many_bytes s) { u32 t = 1; for (int i = 19; i >= 0; i--) t = t * 3 + s.w[i]; return (int32_t)t; }
//@ i32 takes_bytes i32 u32
KEEP int32_t takes_bytes(int32_t a, u32 k) { struct many_bytes s; for (int i = 0; i < 20; i++) s.w[i] = (u8)(a + i * 7); return byte_after(s, (int32_t)(k % 19)) ^ bytes_down(s); }
static KEEP int32_t every_second(struct eight_words s) { u32 t = 1; for (int i = 1; i < 8; i += 2) t = t * 3 + (u32)s.w[i] - (u32)s.w[i - 1]; return (int32_t)t; }
static KEEP int32_t first_ones(int32_t n, struct eight_words s) { u32 t = 1; for (int i = n; i > 0; i--) t = t * 3 + (u32)s.w[i - 1]; return (int32_t)t; }
//@ i32 loops_beside i32 u32
KEEP int32_t loops_beside(int32_t a, u32 n) { struct eight_words s = { { a, 12, 3, 14, 5, 16, 7, 18 } }; return every_second(s) ^ first_ones((int32_t)(n % 9), s); }
// The function has an array of its own, which such an address can belong to as well.
static KEEP void fills(int32_t *p, int32_t n, int32_t by) { for (int32_t i = 0; i < n; i++) p[i] = i * by + 1; }
static KEEP int32_t beside(struct eight_words s, int32_t k) { int32_t own[8]; fills(own, 8, k); return s.w[k + 1] * 3 - own[7 - k] + own[k]; }
//@ i32 word_beside i32 u32
KEEP int32_t word_beside(int32_t a, u32 k) { return beside((struct eight_words){ { a, 12, 3, 14, 5, 16, 7, 18 } }, (int32_t)(k % 7)) ^ 1; }
// Without optimization, `before` has a register of its caller between the address that it counts from and the start of the structure.
//@wrong word_before arm32 gcc -O0.*
// Loops that start at the end of the structure, and one in another loop, so that its start moves. The callers are in another file.
KEEP int32_t last_place(struct eight_words s, int32_t x) { for (int i = 7; i >= 0; i--) if (s.w[i] == x) return i; return -1; }
struct ten_words { int32_t w[10]; };
KEEP int32_t nested(int32_t a, struct ten_words s) { u32 t = (u32)a; for (int q = 0; q < 3; q++) for (int i = q; i < 10; i++) t = t * 3 + (u32)s.w[i] * (u32)q; return (int32_t)t; }
// The first element arrives in r2:r3 on 32-bit ARM. Nothing in the function says how many follow on the stack.
struct wide_words { int64_t w[20]; };
KEEP int32_t low_word(int32_t k, struct wide_words s) { return (int32_t)s.w[k - 3]; }

// On i386 the address passed to gather could instead be that of a structure. The only
// visible call supplies one extra word, but the caller in another file supplies four.
#ifdef __i386__
#include <stdarg.h>
KEEP u32 gather(u32 n, va_list xs) {
    u32 sum = 1;
    for (u32 i = 0; i < n; i++) sum = sum * 3 + va_arg(xs, u32);
    return sum;
}
KEEP u32 relay(u32 n, u32 bias, ...) {
    va_list xs;
    va_start(xs, bias);
    u32 sum = gather(n, xs);
    va_end(xs);
    return bias + sum;
}
KEEP u32 short_user(u32 a) { return relay(1, a, 11u) + 1; }
#endif
#else
//@outside
struct eight_words { int32_t w[8]; };
struct ten_words { int32_t w[10]; };
int32_t last_place(struct eight_words s, int32_t x), nested(int32_t a, struct ten_words s);
//@ i32 finds_place i32 u32
int32_t finds_place(int32_t a, u32 k) { struct eight_words s = { { a, 12, 3, 14, 5, 16, 7, 18 } }; return last_place(s, s.w[k % 8]); }
//@ i32 runs_nested i32 i32
int32_t runs_nested(int32_t a, int32_t b) { return nested(b, (struct ten_words){ { a, 12, 3, 14, 5, 16, 7, 18, 9, 20 } }); }
struct wide_words { int64_t w[20]; };
int32_t low_word(int32_t k, struct wide_words s);
//@ i32 picks_low_word i32 u32
int32_t picks_low_word(int32_t a, u32 k) {
    struct wide_words s;
    for (int i = 0; i < 20; i++) s.w[i] = ((int64_t)(i + 1) << 32) | ((u32)a + 97u * i);
    return low_word((int32_t)(k % 20) + 3, s);
}
#ifdef __i386__
//@only i386
u32 relay(u32 n, u32 bias, ...);
//@ u32 longer_list u32 u32
u32 longer_list(u32 bias, u32 last) { return relay(4, bias, 11u, 23u, 37u, last); }
#endif
#endif
