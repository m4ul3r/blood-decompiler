// Keep a character address when its identity or the bytes after a NUL matter.
// The two writable arrays start alike, but writes to one must not change the other.
#include <stdint.h>
#include <stddef.h>

extern size_t strlen(const char *);

#define KEEP __attribute__((noinline))
#define LETTERS "prefix: \"quoted\"; path\\file\t*/ /*\n" \
    "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ" \
    "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ; end"

char working[] = LETTERS;
char second[] = LETTERS;
const char parent_text[] = "directory/";
const char original_text[] = LETTERS;
const char counted_bytes[] = "ab\0tail";
const uint32_t byte_table[] = { 0x00636261, 0, 0x414243, 0x1300 };
const char not_terminated[4] = { 'x', 'y', 'z', '!' };
const unsigned char bad_encoding[5] = { 'a', 'b', 0xf8, 'd', 0 };

KEEP uint32_t text_match(const char *a, const char *b, const char *end) {
    return (a == end) + 2u * (a != b) + 4u * (a[0] == b[0]) + 8u * (end[0] == 0);
}

KEEP const char *pick_suffix(uint32_t k) {
    return parent_text + (k & 1 ? sizeof(parent_text) - 2 : sizeof(parent_text) - 1);
}

KEEP uint32_t folded_bytes(const char *s, uint32_t n) {
    uint32_t out = 7;
    for (uint32_t i = 0; i < n; i++) out = 31 * out + (unsigned char)s[i];
    return out;
}

//@ u32 after_zero u32
KEEP uint32_t after_zero(uint32_t k) {
    return folded_bytes(counted_bytes, sizeof(counted_bytes)) + byte_table[k & 3] +
           folded_bytes(not_terminated, 4) + folded_bytes((const char *)bad_encoding, 5);
}

//@ u32 same_end u32
KEEP uint32_t same_end(uint32_t k) {
    const char *end = parent_text + sizeof(parent_text) - 1;
    return text_match(end, pick_suffix(k), end) + (uint32_t)(end - pick_suffix(k ^ 1));
}

//@ u32 update_text u32
KEEP uint32_t update_text(uint32_t k) {
    // A text-only reader stops at the new NUL. A counted reader still
    // sees everything behind it, and both references keep their identity.
    working[0] = k & 16 ? 0 : (char)('A' + (k & 15));
    return (uint32_t)strlen(working) + text_match(working, second, working) + folded_bytes(working, sizeof(working)) +
           folded_bytes(second, sizeof(second)) + folded_bytes(original_text, sizeof(original_text));
}
