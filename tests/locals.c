// Variables whose address goes somewhere, for tools/roundtrip.py --readable. What lies next to each other on the stack
// may or may not belong together, which is what these are about. See roundtrip.c for the `//@` lines.
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#define APART __attribute__((noinline))

struct point { int x, y; };
struct mixed { char tag; short size; int count; long total; char *name; };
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
//@ i64 widths i32 i64
long widths(int v, long w) { char c; long l; int i; set_byte(&c, v); set_long(&l, w); set_one(&i, v); return c + l * 3 + i; }
//@ f64 numbers f64 i32
double numbers(double d, int v) { double x; int i; set_double(&x, d); set_one(&i, v); return x + i; }
//@ i32 text_result str
int text_result(char *s) { char *p; set_text(&p, s); return (int)(p - s) * 10 + *p; }
//@ i32 whole_structure i32
int whole_structure(int v) { struct point p; set_point(&p, v); return p.x * 7 + p.y; }
//@ i32 part_of_structure i32
int part_of_structure(int v) { struct point p = {1, 2}; set_one(&p.y, v); set_point(&p, p.y + p.x); set_one(&p.x, v); return p.x * 7 + p.y; }
//@ i64 mixed_structure i32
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
//@ i64 parsed i32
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
