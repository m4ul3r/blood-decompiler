// Texts of one letter and of none as arguments, for tools/roundtrip.py --readable: see roundtrip.c for what the
// `//@` lines mean. The linker puts such a text at the end of a longer one, where only what the callee does says that it
// is one. The tables and places behind them look like texts, too.
#include <stdint.h>

#define KEEP __attribute__((noinline))

// These have names that other files see, so that a function which is checked alone finds them in the original.
KEEP int64_t weigh(const char *s, int64_t k) { int64_t h = k; while (*s) h = h * 31 + *s++; return h; }
KEEP int64_t weigh_some(const char *s, int64_t n) { int64_t h = 5; for (int64_t i = 0; i < n; i++) h = h * 31 + s[i]; return h; }
// Not the same as "ends at a zero": it goes on behind one.
KEEP int64_t weigh_zeros(const char *s, int64_t n) { int64_t h = 5; for (int64_t i = 0; i < n; i++) if (s[i] == 0) h = h * 31 + i; return h; }
KEEP const char *find_letter(const char *s, int64_t c) { while (*s) { if (*s == (char)c) return s; s++; } return 0; }
KEEP int same_letters(const char *a, const char *b) { while (*a == *b) { if (!*a) return 1; a++; b++; } return 0; }
KEEP int64_t weigh_between(const char *from, const char *to) { int64_t h = 7; while (from != to) h = h * 31 + *from++; return h; }

//@ i64 no_letter i64
int64_t no_letter(int64_t a) { return weigh("", a) * 3 + weigh("why", a + 1); }
//@ i64 one_letter i64
int64_t one_letter(int64_t a) { return weigh("?", a) * 5 + weigh("k", a + 2) - weigh(";", a); }
// "y" and "hy" are the end of "why", which another function has.
//@ i64 end_of_longer i64
int64_t end_of_longer(int64_t a) { return weigh("y", a) * 7 + a; }
//@ i64 two_letters i64
int64_t two_letters(int64_t a) { return weigh("hy", a * 3) - a; }
//@ i64 picks_short i32 i64
int64_t picks_short(int a, int64_t b) { return weigh(a & 1 ? "x" : "", b) + weigh(a & 2 ? "" : "no", b + 1); }
// Zeros inside: the callee reads four bytes of a text that seems to have one.
//@ i64 counted_text i64
int64_t counted_text(int64_t a) { return weigh_some("[\0-z", 4) + a; }
// The second address is the end of the first text, and the callee walks from one to the other: both have to be places.
//@ i64 to_the_end i64
int64_t to_the_end(int64_t a) { const char *word = "generated"; return weigh_between(word, word + 9) + a; }
//@ i64 same_as_short i64
int64_t same_as_short(int64_t a) { char text[3] = { 'n', a & 1 ? 'o' : 'u', 0 }; return same_letters(text, "no") * 3 + same_letters("no", text); }

// Tables. The first bytes of each one are a text, or a zero.
static const char digits[16] = "\0" "123456789abcdef";
KEEP char digit(const char *table, int64_t k) { return table[k]; }
//@ i64 digit_of i64
int64_t digit_of(int64_t k) { return digit(digits, k & 15); }
struct kind { char id; char name[7]; };
static const struct kind kinds[] = { { 0, "none" }, { 1, "file" }, { 2, "folder" }, { 3, "link" } };
KEEP int64_t find_kind(const struct kind *k, int64_t id) { for (int i = 0; i < 4; i++) if (k[i].id == id) return weigh(k[i].name, id); return -1; }
//@ i64 kind_of i64
int64_t kind_of(int64_t a) { return find_kind(kinds, a & 3); }
static const uint8_t ten[16] = { 10, 0, 0, 1 };
KEEP int same_bytes(const uint8_t *a, const uint8_t *b) { for (int i = 0; i < 16; i++) if (a[i] != b[i]) return 0; return 1; }
//@ i32 is_ten u8*
int is_ten(uint8_t *a) { a[0] = 10; a[1] = a[2] = 0; a[3] = 1; for (int i = 4; i < 16; i++) a[i] = 0; return same_bytes(a, ten); }
// The readable output of this one and of `to_the_end` is still wrong: three letters are a text whatever the callee does.
static const char gaps[8] = { 'a', 'b', 'c', 0, 'd', 0, 0, 'e' };
//@ i64 zeros_in_table i64
int64_t zeros_in_table(int64_t a) { return weigh_zeros(gaps, 8) + a; }
static const char sizes[4][8] = { "tiny", "small", "large", "huge" };
//@ i64 size_name i64
int64_t size_name(int64_t k) { return weigh(sizes[k & 3], k); }

// Where the letter is, not which one it is.
//@ i64 which_operator i64
int64_t which_operator(int64_t c) { const char *s = "+-"; const char *p = find_letter(s, (c & 1) ? '-' : c); return p ? p - s : -1; }
//@ i64 is_first i64
int64_t is_first(int64_t c) { const char *s = "+-"; return find_letter(s, (c & 1) ? '+' : c) == s; }
