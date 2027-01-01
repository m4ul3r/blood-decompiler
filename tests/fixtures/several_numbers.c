// Tests for one of several numbers, which compilers turn into a difference, a mask or both.
#include <stdint.h>

//@ i32 in_range i32
int in_range(int x) { if (x >= 3 && x <= 10) return x * 5; return 2; }

//@ i32 out_of_range i32 i32*
int out_of_range(int x, int *p) { if (x < 7 || x > 900) { p[0] = x; p[1] += 3; } return p[1]; }

//@ i32 unsigned_range u32
int unsigned_range(unsigned x) { if (x >= 0x70000000u && x <= 0x90000000u) return 4; return x & 9; }

//@ i32 negative_range i32
int negative_range(int x) { if (x >= -20 && x <= -3) return 7; return x; }

//@ i32 around_zero i8
int around_zero(signed char x) { if (x >= -2 && x <= 2) return 11; return x; }

//@ i32 wide_range i64
int wide_range(int64_t x) { if (x >= 0x100000000 && x <= 0x100000f00) return 1; return (int)(x >> 20) ^ 5; }

//@ i32 small_range u8 i16
int small_range(unsigned char c, short n) { int r = 0; if (c >= 'a' && c <= 'z') r = 1; if (n > 40 && n < 50) r += 2; return r; }

//@ i32 upper_half u8
int upper_half(unsigned char c) { if (c >= 0x90 && c <= 0xc3) return 3; return c + 1; }

//@ i32 is_space i32
int is_space(int c) { return c == ' ' || c == '\t' || c == '\n' || c == '\r'; }

//@ i32 skip_spaces u8*
int skip_spaces(unsigned char *p) { int n = 0; while (n < 40 && (p[n] == ' ' || p[n] == '\t' || p[n] == '\n' || p[n] == ';')) n++; return n; }

//@ i32 is_vowel u8
int is_vowel(unsigned char c) { if (c == 'a' || c == 'e' || c == 'i' || c == 'o' || c == 'u') return 5; return 9; }

//@ i32 none_of i32 i32*
int none_of(int c, int *p) { if (c != 1 && c != 7 && c != 30 && c != 12 && c != 0) p[1] = c; return p[1] + p[2]; }

//@ i32 in_word i8
int in_word(char c) { return (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') || (c >= '0' && c <= '9') || c == '_'; }

//@ i32 yes_or_no i8 i32
int yes_or_no(char c, int n) { if (c == 'y' || c == 'Y') return n; if (c == 'n' || c == 'N') return -n; return 77; }

//@ i32 two_modes i32 i32
int two_modes(int mode, int n) { if (mode == 1 || mode == 5) return n / 3; if (mode != 0 && mode != 2) return n + mode; return n * mode; }

//@ i32 other_flags u32
int other_flags(unsigned flags) { if (flags & ~0x200u) return -1; return flags == 0x200u ? 6 : 8; }

//@ i32 counted_up u32 u32
int counted_up(unsigned n, unsigned m) { if (n + 1 < 30) return 3; if (n - m - 1 < 9) return 4; return n - 4 < m ? 5 : 6; }

//@ i32 among_cases u32 i32
int among_cases(unsigned kind, int n) { switch (kind) { case 3: case 5: case 9: case 17: case 18: case 19: return n * 7; default: return n - 1; } }
