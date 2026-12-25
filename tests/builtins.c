// What compilers put in place of a call of the C library: copies, comparisons and searches of a known size. The round
// trip compiles with `-fno-builtin`, so these ask for them by name.
#include <stdint.h>
#include <stddef.h>
#define KEEP __attribute__((noinline))

//@ void copy_3 u8* u8*
KEEP void copy_3(uint8_t *to, const uint8_t *from) { __builtin_memcpy(to, from, 3); }
//@ void copy_31 u8* u8*
KEEP void copy_31(uint8_t *to, const uint8_t *from) { __builtin_memcpy(to, from, 31); }
//@ void copy_90 u8* u8*
KEEP void copy_90(uint8_t *to, const uint8_t *from) { __builtin_memcpy(to + 1, from + 2, 90); }
//@ void copy_n u8* u8* n
KEEP void copy_n(uint8_t *to, const uint8_t *from, int32_t n) { __builtin_memcpy(to, from, (size_t)n * 2); }
//@ void copy_words u32* u32* n
KEEP void copy_words(uint32_t *to, const uint32_t *from, int32_t n) { __builtin_memcpy(to + 1, from, (size_t)n * 4); to[0] = (uint32_t)n; }
//@ void move_up u8*
KEEP void move_up(uint8_t *p) { __builtin_memmove(p + 3, p, 16); }
//@ void move_n u8* n n
KEEP void move_n(uint8_t *p, int32_t at, int32_t n) { __builtin_memmove(p + at, p + 5, (size_t)n); }
//@ void clear_40 u8*
KEEP void clear_40(uint8_t *p) { __builtin_memset(p, 0, 40); }
//@ void fill_25 u8* u8
KEEP void fill_25(uint8_t *p, uint8_t value) { __builtin_memset(p, value, 25); }
//@ void fill_n u8* i32 n
KEEP void fill_n(uint8_t *p, int32_t value, int32_t n) { __builtin_memset(p + 2, value, (size_t)n); }
//@ i32 equal_4 u8* u8*
KEEP int32_t equal_4(const uint8_t *a, const uint8_t *b) { return __builtin_memcmp(a, b, 4) == 0; }
//@ i32 equal_16 u8* u8*
KEEP int32_t equal_16(const uint8_t *a, const uint8_t *b) { return __builtin_memcmp(a, b, 16) == 0 ? 5 : 9; }
//@ i32 order_8 u8* u8*
KEEP int32_t order_8(const uint8_t *a, const uint8_t *b) { int32_t c = __builtin_memcmp(a, b, 8); return (c > 0) - (c < 0); }
//@ i32 same_prefix u8* u8* n
KEEP int32_t same_prefix(const uint8_t *a, const uint8_t *b, int32_t n) { return __builtin_memcmp(a, b, (size_t)n) == 0; }
//@ i32 length str
KEEP int32_t length(const char *text) { return (int32_t)__builtin_strlen(text) * 3; }
//@ i32 is_word str
KEEP int32_t is_word(const char *text) { return __builtin_strcmp(text, "ab") == 0; }
//@ i32 starts str
KEEP int32_t starts(const char *text) { return __builtin_strncmp(text, "ab", 2) == 0; }
//@ i32 find str u8
KEEP int32_t find(const char *text, uint8_t letter) { const char *at = __builtin_strchr(text, letter | 1); return at ? (int32_t)(at - text) : -1; }
//@ void name_it u8* i32
KEEP void name_it(char *to, int32_t kind) { __builtin_strcpy(to, kind > 7 ? "a longer name" : "short"); }

struct point { int32_t x, y, z; int64_t weight; uint8_t tag[12]; };
//@ void swap_points i32* i32*
KEEP void swap_points(int32_t *a, int32_t *b) {
    struct point p;
    __builtin_memcpy(&p, a, sizeof p);
    __builtin_memcpy(a, b, sizeof p);
    p.weight += p.x;
    __builtin_memcpy(b, &p, sizeof p);
}
