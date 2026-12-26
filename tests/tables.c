// Tables and places that begin like a text, for tools/roundtrip.py --readable: see roundtrip.c for what the `//@` lines
// mean. A literal in their place ends too early, or is another object. Strip the symbols, as they name the data.
#include <stdint.h>

#define KEEP __attribute__((noinline))

// These have names that other files see, so that a function which is checked alone finds them in the original.
KEEP int64_t weigh(const char *s, int64_t k) { int64_t h = k; while (*s) h = h * 31 + *s++; return h; }
KEEP const char *find_letter(const char *s, int64_t c) { while (*s) { if (*s == (char)c) return s; s++; } return 0; }

static const int ranges[] = { 'A' | 'B' << 8 | 'C' << 16, 0x500000, 0x600000, 0x700000, 0x800000, 0x900000 };
//@ i64 sum_ranges i64
int64_t sum_ranges(int64_t k) { int64_t h = k; const int *p = ranges + (k & 1); for (int i = 0; i < 5; i++) h = h * 31 + p[i]; return h; }
static const char names[4][8] = { "tiny", "small", "large", "huge" };
//@ i64 size_name i64
int64_t size_name(int64_t k) { return weigh(names[k & 3], 5); }
static const char list[] = "exclude\0exit\0filesystem\0task\0user";
static const unsigned char offsets[] = { 0, 8, 13, 24 };
//@ i64 list_name i64
int64_t list_name(int64_t k) { return weigh(list + offsets[k & 3], 7); }
// Where the letter is, not which one it is.
//@ i64 which_operator i64
int64_t which_operator(int64_t c) { const char *s = "+-*/"; const char *p = find_letter(s, (c & 1) ? '-' : c); return p ? p - s : -1; }
// The index has a limit here, so this one stays a text.
//@ i64 behind_letters i64
int64_t behind_letters(int64_t k) { return weigh("0123456789abcdef" + (k & 7), k); }
