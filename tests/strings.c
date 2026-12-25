// Texts of one letter and of none as arguments, for tools/roundtrip.py --readable: see roundtrip.c for what the
// `//@` lines mean. The linker puts such a text at the end of a longer one, where only the type of the parameter
// says that it is one.
#include <stdint.h>

#define KEEP __attribute__((noinline))

// These have names that other files see, so that a function which is checked alone finds them in the original.
KEEP long weigh(const char *s, long k) { long h = k; while (*s) h = h * 31 + *s++; return h; }
KEEP long weigh_some(const char *s, long n) { long h = 5; for (long i = 0; i < n; i++) h = h * 31 + s[i]; return h; }
KEEP long weigh_between(const char *from, const char *to) { long h = 7; while (from != to) h = h * 31 + *from++; return h; }

//@ i64 no_letter i64
long no_letter(long a) { return weigh("", a) * 3 + weigh("why", a + 1); }
//@ i64 one_letter i64
long one_letter(long a) { return weigh("?", a) * 5 + weigh("k", a + 2) - weigh(";", a); }
// "y" and "hy" are the end of "why", which another function has.
//@ i64 end_of_longer i64
long end_of_longer(long a) { return weigh("y", a) * 7 + a; }
//@ i64 two_letters i64
long two_letters(long a) { return weigh("hy", a * 3) - a; }
//@ i64 picks_short i32 i64
long picks_short(int a, long b) { return weigh(a & 1 ? "x" : "", b) + weigh(a & 2 ? "" : "no", b + 1); }
// Zeros inside: the callee reads four bytes of a text that seems to have one.
//@ i64 counted_text i64
long counted_text(long a) { return weigh_some("[\0-z", 4) + a; }
// The second address is the end of the first text, and the callee walks from one to the other.
//@ i64 to_the_end i64
long to_the_end(long a) { const char *word = "generated"; return weigh_between(word, word + 9) + a; }
