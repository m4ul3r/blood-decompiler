// Larger functions for tools/roundtrip.py: see roundtrip.c for what the `//@` lines mean.
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef uint8_t u8; typedef uint16_t u16; typedef uint32_t u32; typedef uint64_t u64;
#define KEEP __attribute__((noinline))

// SHA-256 of a short message.
static const u32 K[64] = {
    0x428a2f98,0x71374491,0xb5c0fbcf,0xe9b5dba5,0x3956c25b,0x59f111f1,0x923f82a4,0xab1c5ed5,0xd807aa98,0x12835b01,0x243185be,0x550c7dc3,0x72be5d74,0x80deb1fe,0x9bdc06a7,0xc19bf174,
    0xe49b69c1,0xefbe4786,0x0fc19dc6,0x240ca1cc,0x2de92c6f,0x4a7484aa,0x5cb0a9dc,0x76f988da,0x983e5152,0xa831c66d,0xb00327c8,0xbf597fc7,0xc6e00bf3,0xd5a79147,0x06ca6351,0x14292967,
    0x27b70a85,0x2e1b2138,0x4d2c6dfc,0x53380d13,0x650a7354,0x766a0abb,0x81c2c92e,0x92722c85,0xa2bfe8a1,0xa81a664b,0xc24b8b70,0xc76c51a3,0xd192e819,0xd6990624,0xf40e3585,0x106aa070,
    0x19a4c116,0x1e376c08,0x2748774c,0x34b0bcb5,0x391c0cb3,0x4ed8aa4a,0x5b9cca4f,0x682e6ff3,0x748f82ee,0x78a5636f,0x84c87814,0x8cc70208,0x90befffa,0xa4506ceb,0xbef9a3f7,0xc67178f2 };
#define ROR(x, n) ((x) >> (n) | (x) << (32 - (n)))
static KEEP void sha256_block(u32 h[8], const u8 *p) {
    u32 w[64], s[8];
    for (int i = 0; i < 16; i++) w[i] = (u32)p[i * 4] << 24 | p[i * 4 + 1] << 16 | p[i * 4 + 2] << 8 | p[i * 4 + 3];
    for (int i = 16; i < 64; i++) w[i] = w[i - 16] + (ROR(w[i - 15], 7) ^ ROR(w[i - 15], 18) ^ w[i - 15] >> 3) + w[i - 7] + (ROR(w[i - 2], 17) ^ ROR(w[i - 2], 19) ^ w[i - 2] >> 10);
    memcpy(s, h, 32);
    for (int i = 0; i < 64; i++) {
        u32 t1 = s[7] + (ROR(s[4], 6) ^ ROR(s[4], 11) ^ ROR(s[4], 25)) + ((s[4] & s[5]) ^ (~s[4] & s[6])) + K[i] + w[i];
        u32 t2 = (ROR(s[0], 2) ^ ROR(s[0], 13) ^ ROR(s[0], 22)) + ((s[0] & s[1]) ^ (s[0] & s[2]) ^ (s[1] & s[2]));
        for (int k = 7; k > 0; k--) s[k] = s[k - 1];
        s[4] += t1; s[0] = t1 + t2;
    }
    for (int i = 0; i < 8; i++) h[i] += s[i];
}
//@ void sha256 u8* u8* n
void sha256(u8 *out, const u8 *in, int n) {
    u32 h[8] = { 0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a, 0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19 };
    u8 block[64] = {0};
    memcpy(block, in, n); block[n] = 0x80; block[62] = n * 8 >> 8; block[63] = n * 8;
    sha256_block(h, block);
    for (int i = 0; i < 32; i++) out[i] = h[i / 4] >> (24 - i % 4 * 8);
}

// MD5's mixing functions, chosen in a loop.
//@ u32 md5ish u32* u32
u32 md5ish(const u32 *m, u32 seed) {
    static const u8 r[] = { 7, 12, 17, 22, 5, 9, 14, 20, 4, 11, 16, 23, 6, 10, 15, 21 };
    u32 a = seed, b = 0xefcdab89, c = 0x98badcfe, d = 0x10325476;
    for (int i = 0; i < 64; i++) {
        u32 f; int g;
        if (i < 16) { f = (b & c) | (~b & d); g = i; } else if (i < 32) { f = (d & b) | (~d & c); g = (5 * i + 1) % 16; }
        else if (i < 48) { f = b ^ c ^ d; g = (3 * i + 5) % 16; } else { f = c ^ (b | ~d); g = 7 * i % 16; }
        u32 t = d; d = c; c = b; u32 x = a + f + m[g] + i * 0x9e3779b9u; int s = r[i / 16 * 4 + i % 4]; b += x << s | x >> (32 - s); a = t;
    }
    return a ^ b ^ c ^ d;
}

// An LZ77 packer and its opposite.
static KEEP int lz_pack(const u8 *in, int n, u8 *out) {
    int o = 0;
    for (int i = 0; i < n;) {
        int best = 0, dist = 0;
        for (int d = 1; d <= i && d < 32; d++) { int len = 0; while (i + len < n && len < 7 && in[i + len] == in[i + len - d]) len++; if (len > best) { best = len; dist = d; } }
        if (best > 1) { out[o++] = 0x80 | dist << 3 >> 1; out[o++] = dist << 3 | best; i += best; } else { out[o++] = in[i++] & 0x7f; }
    }
    return o;
}
static KEEP int lz_unpack(const u8 *in, int n, u8 *out) {
    int o = 0;
    for (int i = 0; i < n;) { if (in[i] & 0x80) { int dist = in[i + 1] >> 3, len = in[i + 1] & 7; i += 2; while (len--) { out[o] = out[o - dist]; o++; } } else out[o++] = in[i++]; }
    return o;
}
//@ i32 lz_roundtrip u8* u8* n
int lz_roundtrip(u8 *out, u8 *in, int n) { u8 mid[256]; for (int i = 0; i < n; i++) in[i] &= 0x43; int m = lz_pack(in, n, mid); int k = lz_unpack(mid, m, out); return m * 1000 + k + (memcmp(in, out, k) ? 1 : 0); }

// A tokenizer and evaluator for arithmetic, by recursive descent.
struct parser { const char *p; int error, depth; };
static long expression(struct parser *s);
static KEEP long atom(struct parser *s) {
    while (*s->p == ' ') s->p++;
    if (*s->p == '-') { s->p++; return -atom(s); }
    if (*s->p == '(') { s->p++; if (++s->depth > 20) { s->error = 2; return 0; } long v = expression(s); if (*s->p == ')') s->p++; else s->error = 1; s->depth--; return v; }
    if (*s->p < '0' || *s->p > '9') { s->error = 1; return 0; }
    long v = 0; while (*s->p >= '0' && *s->p <= '9') v = v * 10 + (*s->p++ - '0');
    return v;
}
static KEEP long term(struct parser *s) {
    long v = atom(s);
    for (;;) { while (*s->p == ' ') s->p++; if (*s->p == '*') { s->p++; v *= atom(s); } else if (*s->p == '/') { s->p++; long d = atom(s); if (d == 0 || d == -1) { s->error = 3; return 0; } v /= d; } else return v; }
}
static KEEP long expression(struct parser *s) { long v = term(s); while (*s->p == '+' || *s->p == '-') { char op = *s->p++; long r = term(s); v = op == '+' ? v + r : v - r; } return v; }
//@ long evaluate str
long evaluate(const char *text) { struct parser s = { text, 0, 0 }; long v = expression(&s); return s.error ? -s.error : v; }
//@ long evaluate_fixed u8
long evaluate_fixed(u8 which) { static const char *const list[] = { "1+2*3", "(4-5)*-6", "100/7/2", "2*(3+4)*5-1", "((1))+", "9/0", "8 * 8 - 1", "-(-(3))" }; return evaluate(list[which & 7]); }

// A binary search tree in an array of nodes, then an in-order walk with a stack of its own.
struct tree { int key, left, right; };
//@ i32 tree_walk i32* i32* n
int tree_walk(int *out, const int *keys, int n) {
    struct tree t[32]; int count = 0;
    for (int i = 0; i < n; i++) {
        int *link = 0, at = count ? 0 : -1;
        while (at >= 0) { if (keys[i] == t[at].key) break; link = keys[i] < t[at].key ? &t[at].left : &t[at].right; at = *link; }
        if (at >= 0) continue;
        t[count].key = keys[i]; t[count].left = t[count].right = -1; if (link) *link = count; count++;
    }
    int stack[32], top = 0, at = count ? 0 : -1, k = 0;
    while (at >= 0 || top) { while (at >= 0) { stack[top++] = at; at = t[at].left; } at = stack[--top]; out[k++] = t[at].key; at = t[at].right; }
    return k;
}

// Strings: replace, split and join.
//@ i32 replace_all u8* str
int replace_all(char *out, const char *s) { char *o = out; while (*s) { if (s[0] == 'a' && s[1] == 'b') { *o++ = 'Q'; s += 2; } else if (*s == ' ') { *o++ = '_'; *o++ = '_'; s++; } else *o++ = *s++; } *o = 0; return o - out; }
//@ i32 split_words str
int split_words(char *s) { int words = 0, longest = 0; char *save = 0; for (char *w = strtok_r(s, " -", &save); w; w = strtok_r(0, " -", &save)) { int n = strlen(w); if (n > longest) longest = n; words++; } return words * 100 + longest; }
//@ i32 itoa_base u8* i32 u8
int itoa_base(char *out, int v, u8 base) { base = base % 35 + 2; char t[40]; int n = 0, neg = v < 0; u32 x = neg ? 0u - (u32)v : (u32)v; do { int d = x % base; t[n++] = d < 10 ? '0' + d : 'a' + d - 10; x /= base; } while (x); if (neg) t[n++] = '-'; for (int i = 0; i < n; i++) out[i] = t[n - 1 - i]; out[n] = 0; return n; }
//@ i32 wildcard str str
int wildcard(const char *p, const char *s) { const char *star = 0, *back = 0; while (*s) { if (*p == *s || *p == 'x') { p++; s++; } else if (*p == ' ') { star = p++; back = s; } else if (star) { p = star + 1; s = ++back; } else return 0; } while (*p == ' ') p++; return !*p; }

// Dynamic programming and graphs.
//@ i32 edit_distance str str
int edit_distance(const char *a, const char *b) { int row[41]; int n = strlen(b); if (n > 40) n = 40; for (int j = 0; j <= n; j++) row[j] = j; for (int i = 1; a[i - 1]; i++) { int prev = row[0]; row[0] = i; for (int j = 1; j <= n; j++) { int old = row[j], best = prev + (a[i - 1] != b[j - 1]); if (row[j] + 1 < best) best = row[j] + 1; if (row[j - 1] + 1 < best) best = row[j - 1] + 1; row[j] = best; prev = old; } } return row[n]; }
//@ i32 knapsack u8* u8* n
int knapsack(const u8 *weight, const u8 *value, int n) { int best[65] = {0}; for (int i = 0; i < n; i++) for (int c = 64; c >= (weight[i] & 31) + 1; c--) { int v = best[c - (weight[i] & 31) - 1] + value[i]; if (v > best[c]) best[c] = v; } return best[64]; }
//@ i32 floyd u8*
int floyd(const u8 *g) { int d[8][8]; for (int i = 0; i < 8; i++) for (int j = 0; j < 8; j++) d[i][j] = i == j ? 0 : g[i * 8 + j] ? g[i * 8 + j] : 1000; for (int k = 0; k < 8; k++) for (int i = 0; i < 8; i++) for (int j = 0; j < 8; j++) if (d[i][k] + d[k][j] < d[i][j]) d[i][j] = d[i][k] + d[k][j]; int s = 0; for (int i = 0; i < 8; i++) for (int j = 0; j < 8; j++) s = s * 3 + d[i][j]; return s; }
//@ i32 sieve u16
int sieve(u16 limit) { u8 mark[1024]; int n = limit & 1023, c = 0; memset(mark, 1, sizeof mark); for (int i = 2; i <= n; i++) if (mark[i]) { c++; for (int j = i * i; j <= n; j += i) mark[j] = 0; } return c; }
//@ void quicksort i32* n
void quicksort(int *a, int n) { while (n > 1) { int p = a[n / 2], i = 0, j = n - 1; while (i <= j) { while (a[i] < p) i++; while (a[j] > p) j--; if (i <= j) { int t = a[i]; a[i++] = a[j]; a[j--] = t; } } if (j + 1 < n - i) { quicksort(a, j + 1); a += i; n -= i; } else { quicksort(a + i, n - i); n = j + 1; } } }
//@ void heapsort long* n
void heapsort(long *a, int n) { for (int s = n / 2 - 1; s >= 0; s--) for (int r = s;;) { int c = 2 * r + 1; if (c >= n) break; if (c + 1 < n && a[c + 1] > a[c]) c++; if (a[r] >= a[c]) break; long t = a[r]; a[r] = a[c]; a[c] = t; r = c; } for (int e = n - 1; e > 0; e--) { long t = a[0]; a[0] = a[e]; a[e] = t; for (int r = 0;;) { int c = 2 * r + 1; if (c >= e) break; if (c + 1 < e && a[c + 1] > a[c]) c++; if (a[r] >= a[c]) break; t = a[r]; a[r] = a[c]; a[c] = t; r = c; } } }
//@ i32 queens u8
int queens(u8 k) { int n = k % 7 + 1, col[8], row = 0, found = 0; col[0] = -1; while (row >= 0) { int c = col[row] + 1, ok = 0; for (; c < n && !ok; c++) { ok = 1; for (int r = 0; r < row; r++) if (col[r] == c || col[r] - c == r - row || c - col[r] == r - row) { ok = 0; break; } } if (!ok) { row--; continue; } col[row] = c - 1; if (row == n - 1) found++; else col[++row] = -1; } return found; }

// Numbers.
//@ u64 mulmod u64 u64 u32
u64 mulmod(u64 a, u64 b, u32 m) { u64 r = 0, n = m | 1; a %= n; while (b) { if (b & 1) r = (r + a) % n; a = a * 2 % n; b >>= 1; } return r; }
//@ long isqrt u64
long isqrt(u64 x) { u64 r = 0, bit = 1ULL << 62; while (bit > x) bit >>= 2; while (bit) { if (x >= r + bit) { x -= r + bit; r = (r >> 1) + bit; } else r >>= 1; bit >>= 2; } return r; }
//@ u32 float_bits f32
u32 float_bits(float f) { u32 u; memcpy(&u, &f, 4); int e = (u >> 23 & 255) - 127; return e < 0 ? 0 : e > 30 ? ~0u : ((u & 0x7fffff) | 0x800000) >> (23 - (e > 23 ? 23 : e)); }
//@ f64 horner f64* n f64
double horner(const double *c, int n, double x) { double r = 0; x = x / 1e6; while (n-- > 0) r = r * x + c[n]; return r; }
//@ f64 variance f64* n
double variance(const double *a, int n) { double m = 0, s = 0; for (int i = 0; i < n; i++) { double d = a[i] - m; m += d / (i + 1); s += d * (a[i] - m); } return n > 1 ? s / (n - 1) : 0; }
//@ i32 rounding f64 f32
int rounding(double d, float f) { if (!(d > -1e6 && d < 1e6 && f > -1e6f && f < 1e6f)) return 0; return (int)(d + (d < 0 ? -0.5 : 0.5)) * 3 + (int)f; }
//@ u64 pack_fields u8 u16 u32 u8
u64 pack_fields(u8 a, u16 b, u32 c, u8 d) { return (u64)a << 56 | (u64)b << 40 | (u64)(c & 0xffffff) << 8 | (d ^ 0x5a); }
//@ i32 saturate i32 i32
int saturate(int a, int b) { int s; if (__builtin_add_overflow(a, b, &s)) return a < 0 ? INT32_MIN : INT32_MAX; if (__builtin_mul_overflow(s, 3, &s)) return 7; return s; }
//@ i16 narrow_math i16 i16 i8
short narrow_math(short a, short b, signed char c) { short s = a + b; s = s * c; s >>= 3; s ^= (u8)c; return s - (short)(a > b); }
//@ u8 crc8 u8* n
u8 crc8(const u8 *p, int n) { u8 c = 0xff; for (int i = 0; i < n; i++) { c ^= p[i]; for (int k = 0; k < 8; k++) c = c & 0x80 ? c << 1 ^ 0x31 : c << 1; } return c; }
//@ i32 day_of_year u16 u8 u8
int day_of_year(u16 y, u8 m, u8 d) { static const short before[2][13] = { { 0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334, 365 }, { 0, 31, 60, 91, 121, 152, 182, 213, 244, 274, 305, 335, 366 } }; int leap = (y % 4 == 0 && y % 100 != 0) || y % 400 == 0; return before[leap][m % 12] + d % 31; }

// State kept in memory that is shared between calls, and callbacks with a context.
struct ring { u32 head, tail; u8 data[16]; };
static KEEP int ring_push(struct ring *r, u8 v) { if (r->head - r->tail == 16) return 0; r->data[r->head++ & 15] = v; return 1; }
static KEEP int ring_pop(struct ring *r) { return r->head == r->tail ? -1 : r->data[r->tail++ & 15]; }
//@ i32 ring_buffer u8* n
int ring_buffer(const u8 *ops, int n) { struct ring r = {0}; int s = 0; for (int i = 0; i < n; i++) if (ops[i] & 1) s += ring_push(&r, ops[i]); else s = s * 7 + ring_pop(&r); return s ^ (r.head << 8) ^ r.tail; }
typedef int (*visit)(void *ctx, int value);
struct total { long sum; int seen, limit; };
static KEEP int add_up(void *ctx, int v) { struct total *t = ctx; t->sum += v; return ++t->seen < t->limit; }
static KEEP int each(const int *a, int n, visit f, void *ctx) { int i; for (i = 0; i < n; i++) if (!f(ctx, a[i])) break; return i; }
//@ long with_context i32* n u8
long with_context(const int *a, int n, u8 limit) { struct total t = { 0, 0, limit & 15 }; int i = each(a, n, add_up, &t); return t.sum * 10 + i + t.seen; }
struct shape { int kind; union { struct { int w, h; } box; struct { short r; } disc; double raw; } u; };
static KEEP long area(const struct shape *s) { switch (s->kind) { case 0: return (long)s->u.box.w * s->u.box.h; case 1: return 3L * s->u.disc.r * s->u.disc.r; case 2: return s->u.raw > 0 ? 1 : 2; } return -1; }
//@ long shapes i32 i32 u8
long shapes(int a, int b, u8 k) { struct shape s; s.kind = k & 3; if (s.kind == 1) s.u.disc.r = a; else { s.u.box.w = a; s.u.box.h = b; } return area(&s); }
//@ i32 string_builder u8* n i32
int string_builder(char *out, int n, int v) { int k = 0; for (int i = 0; i < n && k < 70; i++) k += sprintf(out + k, i & 1 ? "%d," : "%x;", v + i); return k; }
//@ i32 allocate n u8
int allocate(int n, u8 v) { int **rows = malloc((n + 1) * sizeof *rows); if (!rows) return -1; for (int i = 0; i <= n; i++) { rows[i] = calloc(i + 1, sizeof **rows); for (int j = 0; j <= i; j++) rows[i][j] = j == 0 || j == i ? v : rows[i - 1][j - 1] + rows[i - 1][j]; } int s = 0; for (int j = 0; j <= n; j++) s = s * 3 + rows[n][j]; for (int i = 0; i <= n; i++) free(rows[i]); free(rows); return s; }

// A name with the place that handles it, found by binary search.
//@ i32 labels_by_name i32
int labels_by_name(int k) {
    static const struct { const char *name; const void *at; } table[] = {
        { "add", &&add }, { "and", &&and }, { "or", &&or }, { "sub", &&sub }, { "xor", &&xor },
    };
    static const char *const words[] = { "sub", "add", "none", "xor", "or", "and", "zero" };
    const char *word = words[(u32)k % 7];
    int low = 0, high = 5, a = k & 1023, b = k >> 10;
    while (low < high) {
        int middle = (low + high) / 2, order = strcmp(word, table[middle].name);
        if (order == 0) goto *table[middle].at;
        if (order < 0) high = middle; else low = middle + 1;
    }
    return -1;
add: return a + b;
and: return a & b;
or: return a | b;
sub: return a - b;
xor: return a ^ b;
}
