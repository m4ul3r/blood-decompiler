// Variables whose address goes somewhere, for tools/roundtrip.py --readable. What lies next to each other on the stack
// may or may not belong together, which is what these are about. See roundtrip.c for the `//@` lines.
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#define APART __attribute__((noinline))

struct point { int x, y; };
struct mixed { char tag; short size; int count; long total; char *name; };
struct request { long given; void *caller; long answer; };
struct nested { int before; struct point inside; int list[3]; int after; };

APART void set_one(int *p, int v) { *p = v; }
APART void set_two(int *p, int v) { p[0] = v; p[1] = v * 3; }
APART void set_byte(char *p, int v) { *p = (char)v; }
APART void set_long(long *p, long v) { *p = v ^ 5; }
APART void set_double(double *p, double v) { *p = v * 1.5; }
APART void set_text(char **p, char *v) { *p = v + (v[0] != 0); }
APART void set_through(int *p, int v) { set_one(p, v + 1); }
APART void set_second(int *p, int v) { set_one(p + 1, v); }
APART void set_count(int *p, int n, int v) { for (int i = 0; i < n; i++) p[i] = v + i; }
APART void set_point(struct point *p, int v) { p->x = v; p->y = -v; }
APART void set_mixed(struct mixed *m, int v) { m->tag = (char)v; m->size = (short)(v * 2); m->count = v + 7; m->total = v * 11L; m->name = 0; }
APART void swap(int *a, int *b) { int t = *a; *a = *b; *b = t; }
APART int sum_of(const int *p, int n) { int s = 0; for (int i = 0; i < n; i++) s = s * 3 + p[i]; return s; }
APART int down_to(int *p, int depth) { if (depth <= 0) return *p; *p += depth; return down_to(p, depth - 1); }
APART int points_at(struct nested *n) { return n->inside.x * 5 + n->list[1] - n->after; }
APART void answer(struct request *r) { r->answer = r->given * 2 + (r->caller != 0); }

//@ i32 one_value i32
int one_value(int v) { int a; set_one(&a, v); return a + 1; }
//@ i32 two_values i32 i32
int two_values(int v, int w) { int a, b; set_one(&a, v); set_one(&b, w); return a * 3 - b; }
//@ i32 pair_at_once i32
int pair_at_once(int v) { int a[2]; set_two(a, v); return a[0] ^ a[1]; }
//@ i32 pair_and_value i32 i32
int pair_and_value(int v, int w) { int a[2], b = w; set_two(a, v); set_one(&b, a[1] + b); return a[0] + b; }
//@ i32 through i32
int through(int v) { int a = 4, b = 5; set_through(&a, v); set_through(&b, a); return a * b; }
//@ i32 second_only i32
int second_only(int v) { int a[2] = {9, 8}; set_second(a, v); return a[0] * 100 + a[1]; }
//@ i32 swapped i32 i32
int swapped(int a, int b) { int x = a, y = b; if (a < b) swap(&x, &y); return x * 2 - y; }
//@ long widths i32 long
long widths(int v, long w) { char c; long l; int i; set_byte(&c, v); set_long(&l, w); set_one(&i, v); return c + l * 3 + i; }
//@ f64 numbers f64 i32
double numbers(double d, int v) { double x; int i; set_double(&x, d); set_one(&i, v); return x + i; }
//@ i32 text_result str
int text_result(char *s) { char *p; set_text(&p, s); return (int)(p - s) * 10 + *p; }
//@ i32 whole_structure i32
int whole_structure(int v) { struct point p; set_point(&p, v); return p.x * 7 + p.y; }
//@ i32 part_of_structure i32
int part_of_structure(int v) { struct point p = {1, 2}; set_one(&p.y, v); set_point(&p, p.y + p.x); set_one(&p.x, v); return p.x * 7 + p.y; }
//@ long mixed_structure i32
long mixed_structure(int v) { struct mixed m; set_mixed(&m, v); return m.tag + m.size * 3 + m.count * 5 + m.total + (m.name != 0); }
//@ i32 inner_structure i32
int inner_structure(int v) { struct nested n = {1, {2, 3}, {4, 5, 6}, 7}; set_point(&n.inside, v); set_count(n.list, 3, v); n.after = v & 9; return points_at(&n) + n.before; }
//@ i32 counted i32 i32
int counted(int v, int n) { int a[8] = {0}, b = 3; set_count(a, n & 7, v); set_one(&b, n); return sum_of(a, 8) + b; }
//@ i32 indexed i32 i32
int indexed(int v, int n) { int a[6], b[6]; for (int i = 0; i < 6; i++) { a[i] = v + i; b[i] = v - i; } set_one(&a[n & 3], 77); return sum_of(a, 6) * 2 + sum_of(b, 6); }
//@ i32 shifted_index i32
int shifted_index(int v) { int a[8]; a[0] = v; a[1] = v + 1; for (int i = 2; i < 8; i++) a[i] = a[i - 1] ^ (a[i - 2] * 3); return sum_of(a, 8); }
//@ i32 cleared i32
int cleared(int v) { struct nested n; memset(&n, 0, sizeof n); set_one(&n.inside.y, v); return points_at(&n) + n.inside.y; }
//@ i32 copied i32
int copied(int v) { int a[4] = {v, 2, 3, 4}, b[4]; memcpy(b, a, sizeof b); set_one(&b[2], v); return sum_of(b, 4) - sum_of(a, 4); }
//@ i32 recursive i32 i32
int recursive(int v, int n) { int a = v, b = 1; int r = down_to(&a, n & 7); return r + a * 2 + b; }
//@ long parsed i32
long parsed(int v) { char text[] = "12345x"; char *end; text[v & 3] = '0' + (v & 7); long n = strtol(text, &end, 10); return n * 8 + (end - text); }
//@ i32 calendar i32
int calendar(int v) { time_t t = v & 0xffffff; struct tm b; gmtime_r(&t, &b); return b.tm_year * 366 + b.tm_yday + b.tm_hour; }
//@ i32 loop_to_end i32
int loop_to_end(int v) { int a[5]; for (int *p = a; p != a + 5; p++) *p = v++; return sum_of(a, 5); }
//@ i32 chosen i32 i32
int chosen(int v, int w) { int a = 1, b = 2; int *p = v < w ? &a : &b; *p = v; return a * 10 + b; }
//@ i32 kept i32
int kept(int v) { int a = v, b = 6; int *list[2] = {&a, &b}; *list[v & 1] += 50; return a * 3 + b; }
//@ i32 bytes_of i32
int bytes_of(int v) { unsigned char b[4]; memcpy(b, &v, 4); return b[0] * 3 + b[1] * 5 + b[2] * 7 + b[3]; }

// Bytes that are only tested may be a `bool`, and so may variables that are only 0 or 1. Those that just look like it
// may not.
//@ i32 tested i8 i32
int tested(signed char c, int x) { return c ? x + 1 : x * 3; }
//@ i32 tested_late u8 i32 i32
int tested_late(unsigned char c, int x, int y) { for (int i = 0; i < (y & 7); i++) x = x * 5 + i; if (!c) return x; return x * y; }
//@ i32 either u8 u8 i32
int either(unsigned char a, unsigned char b, int x) { return (a | b) ? x : ~x; }
//@ i32 parity u8
int parity(unsigned char c) { return c & 1; }
//@ i32 toggled u8 i32
int toggled(unsigned char c, int x) { return (c ^ 1) ? x : 7; }
//@ i32 masked u8 i32
int masked(unsigned char c, int x) { return c & (x > 3); }
//@ i32 flagged str i32
int flagged(const char *s, int n) { char seen = 0; for (; *s; s++) if (*s % 5 == (n & 3)) seen = 1; return seen ? n : ~n; }
//@ i32 two_flags str
int two_flags(const char *s) { char up = 0, down = 0; for (; *s; s++) { if (*s > 'm') up = 1; else if (*s < 'g') down = 1; } return up * 2 + down; }
//@ i32 three_states str
int three_states(const char *s) { char state = 0; for (; *s; s++) { if (state == 0 && *s > 'm') state = 1; else if (state == 1 && *s < 'g') state = 2; } return state; }
APART int next_word(char **p) { char *s = *p; int n = 0; while (*s == ' ') s++; while (*s && *s != ' ') { s++; n++; } *p = s; return n; }
//@ i32 words str
int words(char *s) { char *at = s; int n = 0, len; while ((len = next_word(&at)) > 0) n = n * 3 + len; return n + (int)(at - s); }

// Variables that change between two uses, for code that keeps them on the stack.
//@ i32 old_and_new i32 i32
int old_and_new(int x, int y) { int t = x; x = y; y = t + x; t = y - t; return x * 3 + y * 5 + t * 7; }
//@ i32 steps_inside i32* n
int steps_inside(int *p, int n) { int i = 0, s = 0; while (i < n) { s += p[i++] * 3; s ^= i; } return s * 2 + i; }
//@ i32 steps_back u8* n
int steps_back(uint8_t *p, int n) { int s = 0; while (n-- > 0) s = s * 5 + p[n]; return s + n; }
//@ i32 steps_or_not str i32
int steps_or_not(char *s, int k) { int n = 0; while (*s && n++ < (k & 15)) s++; return n * 100 + *s; }
//@ i32 copies_text u8* str
int copies_text(uint8_t *d, const char *s) { uint8_t *p = d; while (p - d < 15 && *s) *p++ = *s++ ^ 1; *p = 0; return p - d; }
//@ i32 wraps u8 i16
int wraps(uint8_t c, short k) { int n = 0; while (c++) { n++; k -= 700; } return n * 1000 + k + c; }
//@ i32 steps_a_flag i32
int steps_a_flag(int n) { _Bool seen = 0; int k = 0; for (n &= 15; n; n--) { if (seen++) k += n; else k -= n; } return k * 2 + seen; }
//@ i32 row_of_choices i32
int row_of_choices(int x) { int k = x < -9 ? 1 : x < 0 ? x * 2 : x == 7 ? 3 : x > 1000 ? 4 : x + 5; return k * 10 + (k > 3 ? k : 3); }
//@ i32 keeps_or_takes i32 i32
int keeps_or_takes(int a, int b) { int m = a; m = b & 1 ? m : b; m = a & 2 ? m + 1 : m; return m; }
//@ f64 chooses_numbers f64 f64 i32
double chooses_numbers(double x, double y, int k) { double m = x < y ? -x : y; float f = k & 1 ? 1.5f : (float)k; m = k & 2 ? m : m + f; return m * 2; }
//@ i32 either_and_both i32 i32
int either_and_both(int a, int b) { int r = a && b, q = a > 5 || b < 3; if (a && b) r += 4; if (!q || !b) r += 8; return r * 2 + q; }
//@ i32 leaves_early i32* n i32
int leaves_early(int *p, int n, int x) { int r = -1, i; for (i = 0; i < n; i++) { if (p[i] & 1) continue; if ((p[i] & 6) == (x & 6)) goto out; if (i > 9) break; r += p[i] & 15; } r = -r; out: return r * 16 + i; }
//@ i32 two_ends i32 i32
int two_ends(int a, int b) { int n = 0; do { a >>= 1; if (!(a & 3)) return n * 2; n++; } while (n < 20 && a != (b & 7)); return n + 100; }

// Parts of an array have uses of their own, and a loop goes through all of it.
//@ i32 fixed_parts i32 i32
int fixed_parts(int v, int n) {
    unsigned char x[64], y[64];
    for (int i = 0; i < 64; i++) { x[i] = (unsigned char)(v * i); y[i] = (unsigned char)(v + 3 * i); }
    for (int i = 0; i < (n & 63); i++) y[i] = x[i];
    return (memcmp(x, y, 4) == 0) + (memcmp(x + 40, y + 40, 8) > 0) * 2 + (memcmp(x + 48, y + 48, 7) < 0) * 4 + (memcmp(x + 56, y + 56, 2) <= 0) * 8;
}

// The address to return to is a value here, although the function also has to keep it for itself.
//@ long knows_its_caller long
long knows_its_caller(long v) { struct request r; r.given = v; r.caller = __builtin_return_address(0); answer(&r); return r.answer; }

// A pointer that is a variable itself and leads to the start of an array, whose elements are also used by name.
//@ i32 writes_first i32 i32
int writes_first(int a, int b) { int list[4] = {b, a, 5, 9}; int *p = list; *p = a * 7; return list[0] + list[1]; }
//@ i32 reads_first i32 i32
int reads_first(int a, int b) { int list[4] = {b, a, 5, 9}; int *p = list; return *p * 3 + list[1]; }
//@ i32 first_or_other i32 i32 i32*
int first_or_other(int a, int b, int *q) { int list[4] = {b, a, 5, 9}; int *p = q; if (a > 3) p = list; *p += b; return *p * 3 + list[0] - list[2]; }
//@ i64 first_wide i64 i64
int64_t first_wide(int64_t a, int64_t b) { int64_t list[3] = {a, b, 7}; int64_t *p = list; *p ^= b; list[1] += *p; return list[0] * 3 + list[1] + list[2]; }
//@ i32 two_arrays i32 i32
int two_arrays(int a, int b) { int x[2] = {a, 1}, y[2] = {b, 2}; int *p = x, *q = y; *p += 5; *q -= *p; return x[0] * 3 + y[0] * 5 + x[1] + y[1]; }

// Pointers into an array that go down from there.
//@ i64 steps_down_once i64 i64
int64_t steps_down_once(int64_t a, int64_t b) { int64_t x[2] = {b, a}; int64_t *p = x + 1; *--p ^= 5; for (int i = 0; i < 3; i++) *p += i; return x[1] * 7 + *p; }
//@ i32 looks_back i32 i32
int looks_back(int a, int b) { int x[3] = {a, b, 9}; int *p = &x[1]; return p[-1] * 3 + p[1] + x[1]; }
//@ i32 writes_backwards i32 i32
int writes_backwards(int a, int b) { int x[4] = {a, b, 3, 4}; int *p = &x[3]; *p-- = 7; *p-- = 8; return x[0] + x[1] * 2 + x[2] * 3 + x[3] * 5; }
//@ i32 back_by_index i32 i32
int back_by_index(int a, int b) { int x[4] = {a, b, 3, 4}; int *p = x + 3; p[-(a & 3)] = b * 3; p -= b & 3; *p += 9; return x[0] + x[1] * 2 + x[2] * 3 + x[3] * 5; }
//@ i32 back_in_structure i32 i32
int back_in_structure(int a, int b) { struct { int a, b, c; } s = {a, b, 7}; int *p = &s.b; *p = a * 3; p--; *p = b * 5; return s.a + s.b * 3 + s.c * 5; }

// How far down a pointer goes in a loop. Not every comparison is its limit, and a step can go past it.
//@ i32 post_stop i32 i32
int post_stop(int a, int b) { int x[4] = {a, b, 3, 4}; int *p = x + 3, s = 0; while (p-- > x + 1) s = s * 3 + *p; *p += 5; return s + x[0] + x[1] * 3 + x[2] * 5 + x[3] * 7; }
//@ i32 do_down_mid i32 i32
int do_down_mid(int a, int b) { int x[4] = {a, b, 3, 4}; int *p = x + 3, s = 0; do { p--; s = s * 3 + *p; *p = s; } while (p >= x + 1); return s + x[0] + x[1] * 3; }
//@ i32 mid_test i32 i32
int mid_test(int a, int b) { int x[4] = {a, b, 3, 4}; int *p = x + 4, s = 0; for (int i = 0; i < 4; i++) { --p; if (p == x + 2) s += 5; *p += i; } return s + x[0] + x[1] * 3 + x[2] * 5 + x[3] * 7; }
//@ i32 counted_down i32 i32
int counted_down(int a, int b) { int x[4] = {a, b, 3, 4}; int *p = x + 3, n = 4, s = 0; while (n-- > 0) { if (p == &x[1]) s ^= 9; s = s * 3 + *p--; } return s + x[0] + x[2]; }
//@ i32 sentinel i32 i32
int sentinel(int a, int b) { int x[5] = {0, a | 1, b | 1, 4, 5}; int *p = x + 4, s = 0; while (*p) { if (p > x + 3) s++; s = s * 3 + *p; *p-- += 2; } return s + x[1] + x[2] * 3 + x[0]; }

// The comparison is with another variable, with a copy, or with a limit that something else changes.
__attribute__((noinline)) void lower(int **p, int n) { *p -= n; }
//@ i32 together_ne i32 i32
int together_ne(int a, int b) { int x[6] = {a, b, 3, 4, a ^ b, 6}, s = 0; int *p = x + 5, *q = x + 5; while (q != x + 3) { q -= 1; p -= 2; s = s * 3 + *p; *p += 5; } return s + x[0] + x[1] * 3 + x[2] * 5 + x[3] * 7 + x[4] * 9 + x[5] * 11; }
//@ i32 down_and_up i32 i32
int down_and_up(int a, int b) { int x[6] = {a, b, 3, 4, a ^ b, 6}, s = 0; int *p = x + 5; int k = a | 1; while (p > x + 1) { p -= 2; s = s * 3 + *p; *p += 5; if (k & 1) { p++; k >>= 1; k &= 0; } } return s + x[0] + x[1] * 3 + x[2] * 5 + x[3] * 7 + x[4] * 9 + x[5] * 11; }
//@ i32 moved_limit i32 i32
int moved_limit(int a, int b) { int x[6] = {a, b, 3, 4, a ^ b, 6}, s = 0; int *p = x + 5, *l = x + 2; lower(&l, 2); while (p > l) { --p; s = s * 3 + *p; *p += 5; } return s + x[0] + x[1] * 3 + x[2] * 5 + x[3] * 7 + x[4] * 9 + x[5] * 11; }
//@ i32 limit_in_loop i32 i32
int limit_in_loop(int a, int b) { int x[6] = {a, b, 3, 4, a ^ b, 6}, s = 0; int *p = x + 5, *l = x + 2; int n = 0; while (p > l) { --p; s = s * 3 + *p; *p += 5; if (n++ == 1) lower(&l, 2); } return s + x[0] + x[1] * 3 + x[2] * 5 + x[3] * 7 + x[4] * 9 + x[5] * 11; }

// The check of `std::string::append`: a number that is the distance of two pointers on one path.
APART char *fill_some(char *p, int n) { for (int i = 0; i < (n & 31); i++) *p++ = i; return p; }
//@ i64 checks_length i64 i32
int64_t checks_length(int64_t size, int n) { char room[64]; if (n & 1) size = fill_some(room, n) - room; return size + 0x8000000000000003ull < 2 ? -1 : size; }

// An index with a large number in it: 1 << 62, and the lowest number of 64 bits, which is its own opposite.
APART uint64_t with_number(int i, uint64_t number) { return (uint64_t)(i & 15) + number; }
//@ i32 far_writes i32 i32
int far_writes(int i, int v) { volatile uint8_t b[16]; b[0] = v; b[5] = v + 1; b[15] = v + 2; b[with_number(i, 1ull << 62) - (1ull << 62)] = v + 9; return b[0] + b[5] * 2 + b[15] * 4; }
//@ i32 lowest_writes i32 i32
int lowest_writes(int i, int v) { volatile uint8_t b[16]; b[0] = v; b[5] = v + 1; b[15] = v + 2; b[with_number(i, 1ull << 63) - (1ull << 63)] = v + 9; return b[0] + b[5] * 2 + b[15] * 4; }
//@ i32 lowest_reads i32 i32
int lowest_reads(int i, int v) { uint8_t b[16], c[16]; for (int j = 0; j < 16; j++) { b[j] = j * v; c[j] = j ^ v; } uint64_t k = with_number(i & 14, 1ull << 63); return b[k - (1ull << 63)] + c[k - (1ull << 63) + 1 - (i & 1)] * 3; }
//@ i32 far_reads i32 i32
int far_reads(int i, int v) { char b[16]; fill_some(b, 16); b[v & 15] = v; return b[with_number(i, 1ull << 62) - (1ull << 62)]; }

// One value of a thousand steps, each of which needs the one before.
#define FOUR(x) x x x x
//@ u32 long_hash u8*
uint32_t long_hash(const uint8_t *p) { uint32_t h = 2166136261u; int k = 0; FOUR(FOUR(FOUR(FOUR(FOUR(h = (h ^ p[k & 15]) * 16777619u; k++;))))) return h; }

// Pointers that go down from the end of an array, which can be where the first argument on the stack would be.
//@ i32 down_to_start i32 i32
int down_to_start(int a, int b) { int x[4] = {a, b, 3, a ^ b}; int *p = x + 4, s = 0; while (p > x) s = s * 3 + *--p; return s + x[0] - x[3]; }
//@ i32 ge_stop i32 i32
int ge_stop(int a, int b) { int x[4] = {a, b, 3, 4}; int *p = x + 4; while (p >= x + 1) *--p += 7; return x[0] + x[1] * 3 + x[2] * 5 + x[3] * 7; }
//@ i32 two_step i32 i32
int two_step(int a, int b) { int x[6] = {a, b, 3, 4, a ^ b, 6}; int *p = x + 6, s = 0; while (p > x + 1) { p -= 2; s = s * 3 + *p; *p += 5; } return s + x[0] + x[1] * 3 + x[2] * 5 + x[4]; }
//@ i32 two_step_ge i32 i32
int two_step_ge(int a, int b) { int x[6] = {a, b, 3, 4, a ^ b, 6}; int *p = x + 6, s = 0; while (p >= x + 2) { p -= 2; s = s * 3 + *p; *p += 5; } return s + x[0] + x[1] * 3 + x[2] * 5 + x[4]; }
//@ i32 old_value i32 i32
int old_value(int a, int b) { int x[6] = {a, b, 3, 4, a ^ b, 6}, s = 0; int *p = x + 5, *q; do { q = p; --p; s = s * 3 + *p; *p += 5; } while (q > x + 1); return s + x[0] + x[1] * 3 + x[2] * 5 + x[3] * 7 + x[4] * 9 + x[5] * 11; }
//@ i32 old_break i32 i32
int old_break(int a, int b) { int x[6] = {a, b, 3, 4, a ^ b, 6}, s = 0; int *p = x + 5; for (;;) { int *q = p--; s = s * 3 + *p; *p += 5; if (q <= x + 1) break; } return s + x[0] + x[1] * 3 + x[2] * 5 + x[3] * 7 + x[4] * 9 + x[5] * 11; }
//@ i32 last_first i32 i32
int last_first(int a, int b) { volatile int x[4] = {a, b, 3, 4}; volatile int *p = x + 4; int s = 0; do { p--; s = s * 5 + *p; } while (p != x); return s; }
//@ i64 swaps i64* i32
int64_t swaps(int64_t *v, int n) { int64_t t[4] = {v[0], v[1], v[2], v[3]}; int64_t *a = t, *b = t + 4; while (a < b) { int64_t s = *a; *a++ = *--b; *b = s; } return t[0] * 3 + t[1] + t[(n & 3)] * 7; }
