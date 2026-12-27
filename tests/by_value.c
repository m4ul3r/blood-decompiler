// Structures by value that a function goes through, by a loop or an index, for tools/roundtrip.py: see roundtrip.c for what the
// `//@` lines mean. Every type has a fixed width, so this file also suits 32-bit machines. There, a structure can start in registers
// and go on on the stack. With static functions, compilers choose the registers themselves.
#include <stdint.h>

typedef uint8_t u8; typedef uint32_t u32;
#define KEEP __attribute__((noinline))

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
