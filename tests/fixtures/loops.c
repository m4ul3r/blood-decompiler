// Loops for tools/roundtrip.py. None of them needs another function or data of the program, so that the
// readable output of each one also works on its own (--readable). See roundtrip.c for the `//@` lines.
#include <stdint.h>

//@ i32 sum_up i32* n
int sum_up(int *p, int n) { int s = 0; for (int i = 0; i < n; i++) s += p[i]; return s; }
//@ long sum_unsigned u32* n
long sum_unsigned(unsigned *p, unsigned n) { long s = 0; for (unsigned i = 0; i < (n & 15); i++) s += p[i]; return s; }
//@ i32 sum_any_count i32* i32
int sum_any_count(int *p, int n) { int s = 1; if (n > 15) n &= 15; for (int i = 0; i < n; i++) s = s * 3 + p[i]; return s; }
//@ void copy_bytes u8* u8* n
void copy_bytes(uint8_t *d, uint8_t *s, int n) { for (int i = 0; i < n; i++) d[i] = s[i] ^ 7; }
//@ void add_fixed i32* i32*
void add_fixed(int *a, int *b) { for (int i = 0; i < 16; i++) a[i] += b[i]; }
//@ void add_overlapping i32* n
void add_overlapping(int *a, int n) { int *b = a + 1; for (int i = 0; i < (n & 7); i++) b[i] = a[i] * 3 + b[i]; }
//@ i32 find_value i32* n i32
int find_value(int *p, int n, int x) { for (int i = 0; i < n; i++) if ((p[i] & 7) == (x & 7)) return i; return -1; }
//@ i32 find_last i32* n i32
int find_last(int *p, int n, int x) { for (int i = n - 1; i >= 0; i--) if ((p[i] & 3) == (x & 3)) return i; return -1; }
//@ i32 string_length str
int string_length(char *s) { int n = 0; while (s[n]) n++; return n; }
//@ i32 string_hash str
int string_hash(char *s) { int h = 7; while (*s) { h = h * 31 + *s; s++; } return h; }
//@ i32 skip_blanks str
int skip_blanks(char *s) { char *p = s; while (*p == ' ' || (*p >= 9 && *p < 14)) p++; return p - s; }
//@ i32 count_down i32 i32
int count_down(int n, int x) { int s = 0; n &= 63; while (n > 0) { s += x ^ n; n--; } return s; }
//@ i32 count_down_from i32* n
int count_down_from(int *p, int n) { int s = 0; for (int i = n; i > 0; i--) s = s * 5 + p[i - 1]; return s; }
//@ i32 bound_in_memory i32* i32
int bound_in_memory(int *p, int x) { p[0] &= 7; int s = 0; for (int i = 0; i < p[0]; i++) s += p[i + 1] ^ x; return s; }
//@ i32 bound_changes i32* i32
int bound_changes(int *p, int x) { p[0] = 6; int s = 0; for (int i = 0; i < p[0]; i++) { s += x; if (p[i + 1] & 1) p[0]--; } return s * 16 + p[0]; }
//@ i32 bound_unsigned_memory u32* u32
int bound_unsigned_memory(unsigned *p, unsigned x) { p[0] &= 7; int s = 0; for (unsigned i = 0; i < p[0]; i++) s += p[i + 1] * x; return s; }
//@ i32 matrix_sum i32* i32 i32
int matrix_sum(int *m, int r, int c) { int s = 0; r &= 3; c &= 3; for (int i = 0; i < r; i++) for (int j = 0; j < c; j++) s = s * 3 + m[i * c + j]; return s; }
//@ void transpose i32*
void transpose(int *m) { for (int i = 0; i < 4; i++) for (int j = 0; j < i; j++) { int t = m[i * 4 + j]; m[i * 4 + j] = m[j * 4 + i]; m[j * 4 + i] = t; } }
//@ void sort i32* n
void sort(int *p, int n) { for (int i = 1; i < (n & 15); i++) { int x = p[i], j = i - 1; while (j >= 0 && p[j] > x) { p[j + 1] = p[j]; j--; } p[j + 1] = x; } }
//@ i32 value_after_loop i32* n
int value_after_loop(int *p, int n) { int i; for (i = 0; i < (n & 15); i++) if (p[i] < 0) break; return i * 100 + (n & 15); }
//@ i32 last_index i32* n
int last_index(int *p, int n) { int i = 0, last = -1; while (i < (n & 15)) { last = p[i]; i += 2; } return last + i; }
//@ i32 pointer_walk i32* n
int pointer_walk(int *p, int n) { int s = 0; for (int *q = p, *e = p + (n & 15); q != e; q++) s ^= *q + s * 3; return s; }
//@ long pointer_after i32* n
long pointer_after(int *p, int n) { int *q = p, *e = p + (n & 15); while (q < e && *q > 0) q++; return q - p; }
//@ i32 do_while i32 i32
int do_while(int n, int x) { int i = 0; do { x = x * 5 + i; i++; } while (i < (n & 7)); return x; }
//@ i32 at_least_once u32
int at_least_once(unsigned x) { int n = 0; do { n++; x >>= 1; } while (x); return n; }
//@ i32 digits u32
int digits(unsigned x) { int n = 0; while (x) { x /= 10; n++; } return n; }
//@ i32 steps i32* n
int steps(int *p, int n) { int s = 0; for (int i = 0; i < (n & 15); i += 3) s += p[i]; return s; }
//@ i32 short_elements i16* n
int short_elements(short *p, int n) { int s = 0; for (int i = 0; i < n; i++) s += p[i] * i; return s; }
//@ long long_elements long* n
long long_elements(long *p, int n) { long s = 0; for (int i = 0; i < n; i++) s = (s ^ p[i]) * 3; return s; }
//@ f64 dot f64* f64* n
double dot(double *a, double *b, int n) { double r = 0; for (int i = 0; i < n; i++) r += a[i] * b[i]; return r; }
//@ void fill_backwards i32* n
void fill_backwards(int *p, int n) { int *e = p + (n & 15); while (e > p) { e--; *e = e - p; } }
//@ i32 two_exits i32* n i32
int two_exits(int *p, int n, int x) { int i = 0; while (i < (n & 15)) { if (p[i] == 0) return -7; if (((p[i] ^ x) & 15) == 0) break; i++; } return i; }
//@ i32 continues i32* n
int continues(int *p, int n) { int s = 0; for (int i = 0; i < (n & 15); i++) { if (p[i] & 1) continue; s += i; if (p[i] & 2) continue; s ^= p[i]; } return s; }
//@ i32 previous i32* n
int previous(int *p, int n) { int a = 1, b = 2; for (int i = 0; i < (n & 15); i++) { int t = a; a = b; b = t + p[i]; } return a * 7 + b; }
//@ i32 checks_first i32* i32
int checks_first(int *p, int n) { if (n <= 0) return -5; int s = 0; if (n > 12) n = 12; for (int i = 0; i < n; i++) s += p[i]; return s; }
//@ i32 zero_is_kept i32* n
int zero_is_kept(int *p, int n) { n &= 7; if (n == 0) return 99; int s = 0; do { s += p[--n]; } while (n != 0); return s; }
//@ i32 wide_counter u8* n
int wide_counter(uint8_t *p, int n) { unsigned long i; int s = 0; for (i = 0; i < (unsigned long)n; i++) s = s * 2 + p[i]; return s + (int)i; }
//@ i32 narrow_counter u8*
int narrow_counter(uint8_t *p) { int s = 0; for (uint8_t i = 0; i < 20; i++) s = s * 2 + p[i]; return s; }
//@ i32 stores_bound i32* i32
int stores_bound(int *p, int n) { p[15] = n & 7; for (int i = 0; i < p[15]; i++) p[i] = p[i + 1] + 1; return p[15]; }
//@ i32 powers u32 u32
int powers(unsigned b, unsigned e) { unsigned r = 1; for (e &= 31; e; e >>= 1) { if (e & 1) r *= b; b *= b; } return r; }
//@ i32 common_divisor u32 u32
int common_divisor(unsigned a, unsigned b) { while (b) { unsigned t = a % b; a = b; b = t; } return a; }
//@ i32 looks_twice i32* i32
int looks_twice(int *p, int x) { int v = x; for (int i = 0; i < 3; i++) for (int j = 0; j < 16; j++) v = v * 3 + p[j]; if (x > 5 || p[v & 15] == p[1]) return x; return -v; }
// Compilers have these test what they had before the last step, or set a value before the test that may replace it.
//@ void fill_down i32* i32 i32
void fill_down(int *p, int a, int b) { a &= 15; b &= 15; for (int i = b; i >= a; i--) p[i] = p[i] * 3 + i; }
//@ i32 fill_down_to i32* i32 i32
int fill_down_to(int *p, int a, int b) { int i; a &= 15; b &= 15; for (i = b; i >= a; i--) p[i] = p[i] * 3 + i; return i; }
//@ void walks_two u8* u8*
void walks_two(uint8_t *v, uint8_t *a) { for (int i = 0; i < 5; i++) { v[0] = a[0] & 3; v[1] = a[3]; v += 4; a += 4; } v[0] = 1; }
//@ i32 last_before i32* i32
int last_before(int *p, int x) { int i = 1; do { p[i] ^= x; i++; } while (i < 15 && (p[i] & 7)); return i * 3 + p[i - 1]; }
//@ i32 leaves_in_between i32* i32
int leaves_in_between(int *p, int n) { int i = 0, s = 0; n &= 15; while (1) { s = s * 3 + p[i]; if (i == n) break; i++; s ^= i; } return s - i; }
//@ i32 sets_first i32* i32
int sets_first(int *p, int s) { int n = 0; if (s & 1) { n = p[0] + 7; p[1] = s; } p[2] = n; return n * p[3]; }
//@ i32 sets_two_first i32* i32
int sets_two_first(int *p, int s) { int n = 3, m = s; if (s & 6) { m = p[0]; p[1] = n; n = m + p[4]; } p[2] = n; return m * p[3]; }
//@ i32 sets_in_a_row i32* i32
int sets_in_a_row(int *p, int s) { int n; if ((s & 3) == 1) { n = p[0]; p[1] = 9; } else if ((s & 3) == 2) { n = p[4]; p[5] = 8; } else n = 0; p[2] = n; return n * p[3]; }
//@ i64 equal_or_one i64 i64
int64_t equal_or_one(int64_t x, int64_t y) { return (x == 0 ? x : 1) + (y == 5 ? y + 2 : x) + (x == y + 124) + (x + y == x); }
