// Loops for tools/roundtrip.py that the compiler gives a test at their end and a copy of it in front of them, and what comes with that:
// a copy of the code after them, results that only a round gives, and more than one end. See roundtrip.c for the `//@` lines.
#include <stdint.h>

__attribute__((noinline)) int mix(int a, int b) { return a * 31 + (b ^ (b >> 3)); }
__attribute__((noinline)) void touch(int *p, int x) { p[0] = p[0] * 5 + x; }

struct entry { int key, value; };
const struct entry entries[8] = {{3, 30}, {5, 50}, {9, 90}, {4, 41}, {7, 77}, {0, 0}, {1, 1}, {2, 2}};
int wanted = 4, amount = 6, numbers[8] = {3, 1, 4, 1, 5, 9, 2, 6};

//@ i32 until_equal i32* i32
int until_equal(int *p, int to) { int n = 0; p[0] &= 15; to &= 15; while (p[0] != to) { p[0] = (p[0] + 1) & 15; n++; } return n; }
//@ i32 last_result i32* i32
int last_result(int *p, int n) { int r = -5; p[0] &= 7; while (p[0] > (n & 3)) { r = mix(p[0], n); p[0]--; } return r; }
//@ i32 last_sum i32* i32
int last_sum(int *p, int n) { int r = n; p[0] &= 7; while (p[0] != 0) { r = mix(p[0], n) + 2; p[0]--; } return r * 3; }
//@ void clear_after i32* i32
void clear_after(int *p, int x) { p[0] &= 7; for (int i = 0; i < p[0]; i++) touch(p + 1 + i, x); p[0] = 0; }
//@ i32 call_after i32* i32
int call_after(int *p, int x) { p[0] &= 7; for (int i = 0; i < p[0]; i++) touch(p + 1 + i, x); return mix(p[0], x); }
//@ i32 from_to i32*
int from_to(int *p) { int a = p[0] & 15, b = p[1] & 15, s = 1; while (a < b) { s = s * 3 + p[a]; a++; } return s; }
//@ i32 from_to_unsigned u32*
int from_to_unsigned(unsigned *p) { unsigned a = p[0] & 15, b = p[1] & 15, s = 1; while (a < b) { s = s * 3 + p[a]; a++; } return s; }
//@ i32 down_to i32*
int down_to(int *p) { int a = p[0] & 15, b = (p[1] & 15) - 3, s = 1; while (a > b) { s = s * 3 + p[a & 15]; a--; } return s; }
//@ i32 find_entry i32
int find_entry(int x) { const struct entry *e = entries; while (e->key) { if (e->key == wanted) return e->value ^ x; e++; } return -1; }
//@ i32 sum_numbers i32
int sum_numbers(int x) { int s = x; for (int i = 0; i < amount; i++) s += numbers[i] * x; return s; }
//@ i32 find_key i32* i32
int find_key(int *p, int key) { p[14] = 0; while (p[0] != 0) { if ((p[1] & 7) == (key & 7)) return p[0]; p += 2; } return 0; }
//@ i32 find_place i32* i32
int find_place(int *p, int key) { int n = 0; p[15] = 0; while (p[n] != 0) { if ((p[n] & 7) == (key & 7)) return n; n++; } return -1; }
//@ i32 stops_at str i32
int stops_at(char *s, int c) { int n = *s; c &= 0x7f; while (n != 0 && n != c) n = *++s; return n; }
//@ i32 escapes str
int escapes(char *s) { int n = 0; while (*s) { if ((*s & 7) == 3 && s[1]) { n = mix(n, s[1]); s += 2; } else { n = n * 3 + *s; s++; } } return n; }
//@ i32 three_ends str
int three_ends(char *s) { int n = 1; while (*s) { switch (*s & 7) { case 1: n = mix(n, *s); s++; break; case 2: n++; if (s[1]) s++; s++; break; default: n += *s; s++; } } return n; }
//@ i32 linked i32* i32
int linked(int *p, int at) { int s = 0; for (int i = at & 15; i; i = p[i] & (i - 1)) { if (p[i] & 16) s = mix(s, i); } return s; }
//@ i32 linked_arms i32* i32
int linked_arms(int *p, int at) { int s = 0; for (int i = at & 15; i; i = p[i] & (i - 1)) { if (p[i] & 16) { s = mix(s, i); p[i] ^= 3; } else s -= p[i]; } return s; }
//@ i32 last_linked i32* i32
int last_linked(int *p, int at) { int i = at & 15; if (!i) return -1; while (p[i] & (i - 1)) i = p[i] & (i - 1); return i; }
//@ i32 before_last i32* i32
int before_last(int *p, int at) { int last = 100; for (int i = at & 15; i; i = p[i] & (i - 1)) last = i; return last; }
//@ i32 written_between i32* i32
int written_between(int *p, int x) { int *q = p + (x & 1), s = 0, n; p[0] &= 7; n = p[0]; q[0] = x & 7; if (n > 0) { do { s = mix(s, p[0]); p[0]--; n = p[0]; } while (n > 0); } return s; }
//@ i32 written_last i32* i32
int written_last(int *p, int x) { int *q = p + (x & 1), s = 0; p[0] &= 7; q[1] &= 7; while (p[0] > 0) { s = mix(s, p[0]); p[0]--; q[1]++; if (q[1] > 20) break; } return s; }
//@ i32 read_in_front i32* i32
int read_in_front(int *p, int n) { int s = 0; n &= 7; if (n == 0) return 9; int last = p[n]; for (int i = 0; i < n; i++) s = mix(s, last + p[i]); return s; }
//@ i32 other_result i32* i32
int other_result(int *p, int n) { int s = 0; n &= 7; if (n == 0) return 7; for (int i = 0; i < n; i++) s += mix(p[i], i); return s; }
//@ i32 in_rows i32* i32
int in_rows(int *p, int n) { int s = 0; for (int r = 0; r < (n & 3); r++) { int i = p[r] & 15; while (i) { if (p[i] & 1) { s = mix(s, i); i = p[i] & (i - 1); } else { s++; i--; } } s ^= r; } return s; }
// A variable that only some rounds change. Compilers make one instruction of the test and the change.
//@ i32 last_odd i32* i32
int last_odd(int *p, int n) { int last = 0; for (int i = 0; i < (n & 7); i++) { int r = mix(p[i], i); if (r & 1) last = r; } return last; }
//@ i32 largest i32* i32
int largest(int *p, int n) { int most = 0; for (int i = 0; i < (n & 7); i++) { int r = mix(p[i], i); if (r > most) most = r; } return most; }
//@ i32 was_there i32* i32
int was_there(int *p, int n) { int k = 3; for (int i = 0; i < (n & 7); i++) { if (mix(p[i], i) % 3 == 0) k = 9; touch(p + 8 + i, k); } return k; }
//@ i32 unless_odd i32* i32
int unless_odd(int *p, int n) { int last = n; for (int i = 0; i < (n & 7); i++) { int r = mix(p[i], last); last = r & 1 ? last : r + i; } return last; }
// Without a round, these return what they were given, and not what the last round starts with.
//@ i32 mixed_or_same i32* i32
int mixed_or_same(int *p, int n) { int s = 0, i = n & 7; if (i <= 0) return n; do { i--; s ^= i; p[i + 1] += s; } while (i != 0); return s; }
//@ u32 summed_or_same i32* i32
unsigned summed_or_same(int *p, int n) { int s = 0, l = n & 7; unsigned char i = 0; if (l <= 0) return n; do { s ^= i; s += p[i]; i++; } while (i < l); p[2] = s; return s; }
//@ i32 summed_or_number i32* i32
int summed_or_number(int *p, int n) { int s = 0, i = n & 7; if (i == 0) return 99; do { s = mix(s, p[--i]); } while (i != 0); return s; }
