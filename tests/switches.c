// `switch` statements for tools/roundtrip.py that compilers turn into comparisons, and some `if`s that look like them.
// See roundtrip.c for the `//@` lines.
#include <stdint.h>

//@ i32 by_sign i32
int by_sign(int x) { switch (x) { case -1: return 7; case 0: return 9; default: return x * 2; } }
//@ i32 letters i8 i32
int letters(signed char c, int n) { switch (c) { case 'a': case 'b': case 'c': n += 1; break; case 'z': n *= 3; case 'y': n ^= 5; break; case -3: n -= 9; default: n += 4; } return n * 2 + c; }
//@ i32 all_letters i8
int all_letters(signed char c) { switch (c & 127) { case 'x': case 'X': return 16; case 'o': case 'O': return 8; case 'b': case 'B': return 2; case 0: return 0; case '\n': return 1; } return 10; }
//@ i64 wide_numbers u64
uint64_t wide_numbers(uint64_t x) { switch (x & 0xff00000000000003) { case 0xff00000000000000: return 1; case 0x100000000000001: return 2; case 3: return 3; case 0: return 4; } return x; }
//@ i32 by_mask u32 i32
int by_mask(unsigned x, int y) { switch (x & 31) { case 0: case 3: case 7: case 10: case 12: case 14: case 15: case 16: case 19: return 11; case 1: case 2: case 4: case 5: case 8: case 11: return 13; case 6: case 9: case 13: return !y; } return 17; }
//@ i32 in_a_loop i32 i32
int in_a_loop(int x, int n) { int s = 0; for (n &= 31; n; n--) { switch (x & 7) { case 1: x--; continue; case 2: x -= 2; break; case 6: return s; case 5: s += 3; } x = x * 5 + n; s ^= x; } return s + x; }
//@ i32 ends_of_short i16
int ends_of_short(int16_t x) { switch (x) { case -32768: return 1; case 32767: return 2; case -1: return 3; case 0: return 4; } return x >> 3; }
//@ i32 ends_of_unsigned u16
int ends_of_unsigned(uint16_t x) { switch (x) { case 0x7fff: return 1; case 0x8000: return 2; case 0xffff: return 3; case 0: return 4; } return x >> 3; }
//@ i32 ranges u8 i32
int ranges(uint8_t x, int y) { switch (x) { case 10: case 11: case 12: case 13: y += 100; break; case 200: case 201: case 202: y -= 3; break; case 255: y = -y; break; case 0: y = 1; } return y; }
//@ i32 two_levels i32 i32
int two_levels(int a, int b) { switch (a & 3) { case 0: switch (b & 15) { case 9: return 1; case 2: return 2; case 5: break; default: a++; } break; case 2: a += b; break; case 3: b = 4; } return a * 7 + b; }
//@ i32 changes_itself i32
int changes_itself(int x) { x &= 15; switch (x) { case 1: x = 5; case 5: x += 2; break; case 9: x = 1; break; case 12: x = x * x; } switch (x) { case 7: return 70; case 144: return 90; case 1: return 11; } return x; }
//@ i32 default_in_between i32 i32
int default_in_between(int x, int y) { switch (x & 63) { case 3: y++; break; case 17: y += 2; default: y *= 2; break; case 40: y -= 5; break; } return y; }
//@ i32 not_the_same i32 i32
int not_the_same(int x, int y) { x &= 3; if (x == 1) y += 3; else if (x == 2 && y > 5) y *= 2; else if (x == 3) y = -y; return y; }
//@ i32 one_after_another i32 i32
int one_after_another(int x, int y) { x &= 3; if (x == 1) x = 2; if (x == 2) x = 3; if (x == 3) y ^= 21; if (x == 0) y--; return y * 4 + x; }
//@ i32 by_ranges i32
int by_ranges(int c) { c &= 127; if (c >= '0' && c <= '9') return c - '0'; if (c >= 'a' && c <= 'f') return c - 'a' + 10; if (c >= 'A' && c <= 'F') return c - 'A' + 10; return -1; }
//@ i32 bits_are_no_cases u32 u32
int bits_are_no_cases(unsigned x, unsigned y) { int n = 0; for (x &= 1023; x; x >>= 1) { if (x & 1) n += y; else if (x == 2) n ^= 6; y *= 3; } return n; }

// A compiler subtracts the smallest case before the loop and at its end.
//@ i32 text_loop i32* i32
int text_loop(int *p, int n) {
    const unsigned char *s = (const unsigned char *)p; int r = 0;
    for (int i = 0; i < 24; i++) switch (s[i]) {
    case 'a': r += 1; break; case 'b': r ^= 7; break; case 'c': r *= 3; break; case 'd': r -= n; break; case 'e': r = -r; break;
    case 'g': return r; case 'k': r += p[1]; break; case 0: r++; break; case 200: r += 5; break; default: r += 2; }
    return r;
}
//@ i32 signed_text_loop i32* i32
int signed_text_loop(int *p, int n) {
    const signed char *s = (const signed char *)p; int r = 0; int i = 0;
    while (1) { switch (s[i]) {
    case -3: r += 1; break; case -2: r ^= 7; break; case -1: r *= 3; break; case 0: r -= n; break; case 1: r = -r; break;
    case 2: return r; case 4: r += p[1]; break; case 6: r++; break; default: r += 2; }
    if (++i >= 24) break; }
    return r;
}
//@ i32 word_loop i32* i32
int word_loop(int *p, int n) {
    int r = 0; int i = 0;
    while (1) { switch (p[i]) {
    case 100: r += 1; break; case 101: r ^= 7; break; case 102: r *= 3; break; case 103: r -= n; break; case 104: r = -r; break;
    case 105: return r; case 107: r += p[1]; break; case 109: r++; break; }
    if (++i >= 8) break; }
    return r;
}
//@ i32 wide_loop i32* i32
int wide_loop(int *p, int n) {
    int64_t x = p[0]; int r = 0;
    for (int i = 0; i < 9; i++) { switch (x) {
    case 10: r += 1; x = p[1]; break; case 11: r ^= 7; x = p[2]; break; case 12: r *= 3; x = n; break; case 13: r -= n; x = p[i & 7]; break; case 14: r = -r; x = 17; break;
    case 15: return r; case 17: r += p[1]; x = p[3] + 1; break; case 19: r++; break; default: r += x; x = p[(x + i) & 7]; } }
    return r;
}
//@ i32 state_loop i32* i32
int state_loop(int *p, int n) {
    int s = n; int r = 0;
    for (int i = 0; i < 12; i++) switch (s) {
    case 3: r += 1; s = p[i & 7]; break; case 4: r ^= 7; s = 5; break; case 5: r *= 3; s = 8; break; case 6: r -= n; s = 3; break; case 7: r = -r; s = 4; break;
    case 8: r += p[1]; s = r & 7; break; default: s = p[2] & 7; }
    return r;
}

// Clang leaves the entry of the table in the register for the upper half of a result. Far from 0, that is a read in front of the table.
//@ i32 far_cases i32 i32
int far_cases(int k, int x) {
    switch (k & 7 | 0x30000) {
    case 0x30000: return x * 3; case 0x30001: return x ^ 5; case 0x30002: return x - 7; case 0x30003: return x * 9; case 0x30004: return x + 11; }
    return x;
}
//@ i64 wide_cases i32 i64 i64*
int64_t wide_cases(int k, int64_t x, const int64_t *p) {
    switch (k & 7) { case 0: return x * 3; case 1: return k; case 2: return p[k & 3]; case 3: return x >> 9; case 4: return -5; case 5: return x; }
    return p[1] ^ x;
}
