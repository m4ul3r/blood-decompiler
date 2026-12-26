// Functions for tools/roundtrip.py, which decompiles them, recompiles the result and compares the
// two on random inputs. A `//@` line gives a function's result and arguments:
//   i8..i64, u8..u64, f32, f64   a random number
//   n                            a small count that fits the buffers
//   i32*, u8*, ...               a buffer of random elements, compared afterwards
//   str                          a random NUL-terminated string in a writable buffer
//   text                         a result that points to a constant string
// After a line `//@only x86-64` come functions that other architectures cannot compile.
// A line `//@lost add x86-64 gcc -O[23]` says that the decompiled `add` is known to lose its result, or a part of
// it, in the builds that match. Such a function is no failure there, but it is one if that is all right again.
// A line `//@wrong` in the same form is for a function that is known to be wrong in another way.
// `long` and `ulong` have 32 bits where addresses do. What `#ifdef __SIZEOF_INT128__` encloses is for 64 bits only.
#include <stdint.h>
#include <stdlib.h>
#include <stdarg.h>
#include <stdio.h>
#include <string.h>

//@ i32 add i32 i32
int add(int a, int b) { return a + b; }
//@ long mix_widths i8 i16 i32 long
long mix_widths(signed char a, short b, int c, long d) { return a * 3 + b * 5 - c + (d >> 3); }
//@ u32 mix_unsigned u8 u16 u32
unsigned mix_unsigned(unsigned char a, unsigned short b, unsigned c) { return (a << 9) ^ (b >> 2) ^ (c + a * b); }
//@ i32 max3 i32 i32 i32
int max3(int a, int b, int c) { int m = a; if (b > m) m = b; if (c > m) m = c; return m; }
//@ i32 clamp i32 i32 i32
int clamp(int x, int lo, int hi) { if (x < lo) return lo; if (x > hi) return hi; return x; }
// Variables of the C library that are pointers.
//@ i32 picks_stream i32
int picks_stream(int a) { FILE *f = a & 1 ? stdout : stdin; return fileno(f) + (f != stderr) * 4; }
//@ i32 sign i32
int sign(int x) { return (x > 0) - (x < 0); }
//@ i32 absolute i32
int absolute(int x) { return x < 0 ? -x : x; }
//@ i32 in_range i32 i32 i32
int in_range(int x, int lo, int hi) { return x >= lo && x < hi; }
//@ i32 logic i32 i32 i32
int logic(int a, int b, int c) { if ((a > 5 && b < 3) || (c == 7 && a != b) || !(b & 1)) return a + 1; return c - b; }

//@ i32 div3 i32
int div3(int x) { return x / 3; }
//@ i32 div7 i32
int div7(int x) { return x / 7; }
//@ i32 div10 i32
int div10(int x) { return x / 10; }
//@ i32 div_pow2 i32
int div_pow2(int x) { return x / 8 + x % 16; }
//@ i32 mod10 i32
int mod10(int x) { return x % 10; }
//@ u32 udiv7 u32
unsigned udiv7(unsigned x) { return x / 7; }
//@ u32 udiv10 u32
unsigned udiv10(unsigned x) { return x / 10 + x % 10; }
//@ u32 udiv641 u32
unsigned udiv641(unsigned x) { return x / 641; }
//@ long ldiv10 long
long ldiv10(long x) { return x / 10; }
//@ long ldiv1000 long
long ldiv1000(long x) { return x / 1000 - x % 60; }
//@ ulong uldiv7 ulong
unsigned long uldiv7(unsigned long x) { return x / 7; }
//@ ulong uldiv10 ulong
unsigned long uldiv10(unsigned long x) { return x / 10; }
//@ i32 divide i32 i32
int divide(int a, int b) { return (b == 0 || b == -1) ? 0 : a / b + a % b; }
//@ ulong udivide ulong ulong
unsigned long udivide(unsigned long a, unsigned long b) { return b ? a / b ^ a % b : 0; }

//@ u32 rotate u32 u32
unsigned rotate(unsigned x, unsigned n) { n &= 31; return n ? (x << n) | (x >> (32 - n)) : x; }
//@ i32 shifts i32 i32
int shifts(int x, int n) { return (x << (n & 15)) + (x >> (n & 7)) + (int)((unsigned)x >> (n & 31)); }
//@ i32 popcount u32
int popcount(unsigned x) { int n = 0; while (x) { x &= x - 1; n++; } return n; }
//@ u32 reverse_bits u32
unsigned reverse_bits(unsigned x) { unsigned r = 0; for (int i = 0; i < 32; i++) { r = (r << 1) | (x & 1); x >>= 1; } return r; }
//@ i32 highest_bit ulong
int highest_bit(unsigned long x) { return x ? 63 - __builtin_clzl(x) : -1; }
//@ i32 lowest_bit u32
int lowest_bit(unsigned x) { return x ? __builtin_ctz(x) : -1; }
//@ u32 swap_bytes u32
unsigned swap_bytes(unsigned x) { return __builtin_bswap32(x) + 1; }
#ifdef __SIZEOF_INT128__
//@ ulong high_product ulong ulong
unsigned long high_product(unsigned long a, unsigned long b) { return ((unsigned __int128)a * b) >> 64; }
#endif
//@ long widen i32 i32
long widen(int a, int b) { return (long)a * b; }
//@ i32 bit_test u32 u32
int bit_test(unsigned x, unsigned n) { return (x >> (n & 31)) & 1 ? 5 : 9; }
#ifdef __SIZEOF_INT128__
//@ long carry_chain ulong ulong ulong
long carry_chain(unsigned long a, unsigned long b, unsigned long c) { unsigned __int128 s = (unsigned __int128)a + b; s += c; return (long)(s >> 64) + (long)s; }
#endif

//@ i32 sum_to n
int sum_to(int n) { int s = 0; for (int i = 0; i < n; i++) s += i; return s; }
//@ i32 sum_odd n
int sum_odd(int n) { int s = 0; for (int i = 0; i < n; i++) { if (i % 2 == 0) continue; if (i > 12) break; s += i; } return s; }
//@ i32 nested n n
int nested(int n, int m) { int t = 0; for (int i = 0; i < n; i++) for (int j = i; j < m; j++) t += i * j ^ (i + j); return t; }
//@ i32 do_while u32
int do_while(unsigned x) { int n = 0; do { n++; x /= 10; } while (x); return n; }
//@ u32 gcd u32 u32
unsigned gcd(unsigned a, unsigned b) { while (b) { unsigned t = a % b; a = b; b = t; } return a; }
//@ i32 collatz u8
int collatz(unsigned char start) { unsigned n = start + 1; int steps = 0; while (n != 1) { n = n % 2 ? 3 * n + 1 : n / 2; steps++; } return steps; }
//@ long fact n
long fact(int n) { return n <= 1 ? 1 : n * fact(n - 1); }
//@ i32 fib n
int fib(int n) { int a = 0, b = 1; while (n-- > 0) { int t = a + b; a = b; b = t; } return a; }
//@ i32 ackermann_like u8 u8
int ackermann_like(unsigned char m, unsigned char n) { m &= 1; n &= 15; if (m == 0) return n + 1; if (n == 0) return ackermann_like(m - 1, 1); return ackermann_like(m - 1, ackermann_like(m, n - 1)); }
//@ i32 is_prime u16
int is_prime(unsigned short x) { if (x < 2) return 0; for (unsigned d = 2; d * d <= x; d++) if (x % d == 0) return 0; return 1; }
//@ i32 find_exit i32* n i32
int find_exit(const int *a, int n, int limit) { int i; for (i = 0; i < n; i++) { if (a[i] > limit) return i; if (a[i] == -limit) break; } return -i; }
//@ i32 goto_cleanup i32 i32
int goto_cleanup(int a, int b) { int r = -1; if (a < 0) goto out; r = a * 2; if (b < 0) goto out; r += b; if (r & 1) r = -r; out: return r ^ 3; }

//@ i32 dense_switch i32
int dense_switch(int x) { switch (x & 15) { case 0: return 11; case 1: return x * 2; case 2: return 7 - x; case 3: x += 4; case 4: x *= 3; break; case 5: return 0; case 6: x ^= 21; break; case 7: return -x; default: x--; } return x + 100; }
//@ i32 sparse_switch u8
int sparse_switch(unsigned char c) { switch (c) { case 'a': return 1; case 'z': return 2; case '0': return 3; case 200: return 4; case 255: return 5; } return 0; }
//@ i32 char_class u8
int char_class(unsigned char c) { switch (c) { case ' ': case '\t': case '\n': return 1; case '0': case '1': case '2': case '3': case '4': case '5': case '6': case '7': case '8': case '9': return 2; case '+': case '-': case '*': case '/': return 3; default: return 0; } }
//@ i32 state_machine str
int state_machine(const char *s) { int st = 0, n = 0; for (; *s; s++) switch (st) { case 0: if (*s >= '0' && *s <= '9') { st = 1; n++; } else if (*s == 'x') st = 2; break; case 1: if (*s < '0' || *s > '9') st = 0; break; case 2: if (*s == 'y') { n += 100; st = 0; } break; } return n; }

//@ i32 sum_array i32* n
int sum_array(const int *a, int n) { int s = 0; for (int i = 0; i < n; i++) s += a[i]; return s; }
//@ long sum_shorts i16* n
long sum_shorts(const short *a, int n) { long s = 0; for (int i = 0; i < n; i++) s += a[i]; return s; }
//@ i32 dot i32* i32* n
int dot(const int *a, const int *b, int n) { int s = 0; while (n--) s += a[n] * b[n]; return s; }
//@ void reverse i32* n
void reverse(int *a, int n) { for (int i = 0, j = n - 1; i < j; i++, j--) { int t = a[i]; a[i] = a[j]; a[j] = t; } }
//@ void bubble i32* n
void bubble(int *a, int n) { for (int i = 0; i < n; i++) for (int j = 0; j + 1 < n - i; j++) if (a[j] > a[j + 1]) { int t = a[j]; a[j] = a[j + 1]; a[j + 1] = t; } }
//@ void insertion long* n
void insertion(long *a, int n) { for (int i = 1; i < n; i++) { long key = a[i]; int j = i - 1; while (j >= 0 && a[j] > key) { a[j + 1] = a[j]; j--; } a[j + 1] = key; } }
//@ i32 binary_search i32* n i32
int binary_search(const int *a, int n, int x) { int lo = 0, hi = n - 1; while (lo <= hi) { int mid = lo + (hi - lo) / 2; if (a[mid] == x) return mid; if (a[mid] < x) lo = mid + 1; else hi = mid - 1; } return -1; }
//@ void prefix i32* n
void prefix(int *a, int n) { for (int i = 1; i < n; i++) a[i] += a[i - 1]; }
//@ void fill u8* n u8
void fill(unsigned char *p, int n, unsigned char v) { for (int i = 0; i < n; i++) p[i] = v + i; }
//@ void transpose i32*
void transpose(int m[4][4]) { for (int i = 0; i < 4; i++) for (int j = i + 1; j < 4; j++) { int t = m[i][j]; m[i][j] = m[j][i]; m[j][i] = t; } }

struct node { int key; short tag; long weight; unsigned char flags[4]; };
//@ long struct_fields u8*
long struct_fields(struct node *n) { n->key += 3; n->flags[2] ^= n->tag; if (n->weight < 0) n->weight = -n->weight; return n->weight + n->key + n->flags[1]; }
//@ long struct_array u8* n
long struct_array(struct node *a, int n) { long t = 0; n &= 7; for (int i = 0; i < n; i++) { t += a[i].weight * a[i].tag; a[i].key = i; } return t; }

//@ i32 length str
int length(const char *s) { const char *p = s; while (*p) p++; return p - s; }
//@ i32 count_char str i8
int count_char(const char *s, char c) { int n = 0; while (*s) { if (*s == c) n++; s++; } return n; }
//@ i32 compare str str
int compare(const char *a, const char *b) { while (*a && *a == *b) { a++; b++; } return *(unsigned char *)a - *(unsigned char *)b; }
//@ void upper str
void upper(char *s) { for (; *s; s++) if (*s >= 'a' && *s <= 'z') *s -= 32; }
//@ i32 parse_int str
int parse_int(const char *s) { int sign = 1, v = 0; while (*s == ' ') s++; if (*s == '-') { sign = -1; s++; } while (*s >= '0' && *s <= '9') v = v * 10 + (*s++ - '0'); return v * sign; }
//@ i32 format_int u8* u32
int format_int(char *out, unsigned v) { char tmp[12]; int n = 0, k = 0; do { tmp[n++] = '0' + v % 10; v /= 10; } while (v); while (n) out[k++] = tmp[--n]; out[k] = 0; return k; }
//@ i32 palindrome str
int palindrome(const char *s) { int n = strlen(s); for (int i = 0; i < n / 2; i++) if (s[i] != s[n - 1 - i]) return 0; return 1; }
//@ void hexdump u8* u8* n
void hexdump(char *out, const unsigned char *in, int n) { static const char digits[] = "0123456789abcdef"; n /= 3; for (int i = 0; i < n; i++) { *out++ = digits[in[i] >> 4]; *out++ = digits[in[i] & 15]; } *out = 0; }

//@ u32 djb2 str
unsigned djb2(const char *s) { unsigned h = 5381; int c; while ((c = (unsigned char)*s++)) h = h * 33 + c; return h; }
//@ ulong fnv1a u8* n
unsigned long fnv1a(const unsigned char *p, int n) { unsigned long h = 0xcbf29ce484222325UL; for (int i = 0; i < n; i++) { h ^= p[i]; h *= 0x100000001b3UL; } return h; }
//@ u32 crc32 u8* n
unsigned crc32(const unsigned char *p, int n) { unsigned c = ~0u; while (n--) { c ^= *p++; for (int k = 0; k < 8; k++) c = c & 1 ? (c >> 1) ^ 0xedb88320u : c >> 1; } return ~c; }
//@ u32 adler u8* n
unsigned adler(const unsigned char *p, int n) { unsigned a = 1, b = 0; for (int i = 0; i < n; i++) { a = (a + p[i]) % 65521; b = (b + a) % 65521; } return b << 16 | a; }
//@ ulong murmur_mix ulong
unsigned long murmur_mix(unsigned long k) { k ^= k >> 33; k *= 0xff51afd7ed558ccdUL; k ^= k >> 33; k *= 0xc4ceb9fe1a85ec53UL; k ^= k >> 33; return k; }
//@ u32 xorshift u32
unsigned xorshift(unsigned x) { x ^= x << 13; x ^= x >> 17; x ^= x << 5; return x; }
//@ void rc4ish u8* n
void rc4ish(unsigned char *d, int n) { unsigned char s[16]; for (int i = 0; i < 16; i++) s[i] = i * 7; int j = 0; for (int i = 0; i < n; i++) { j = (j + s[i & 15]) & 15; unsigned char t = s[i & 15]; s[i & 15] = s[j]; s[j] = t; d[i] ^= s[(s[i & 15] + s[j]) & 15]; } }
//@ i32 histogram u8* n
int histogram(const unsigned char *p, int n) { int count[8] = {0}; for (int i = 0; i < n; i++) count[p[i] & 7]++; int best = 0; for (int i = 1; i < 8; i++) if (count[i] > count[best]) best = i; return best * 100 + count[best]; }

//@ f64 average f64* n
double average(const double *a, int n) { double s = 0; for (int i = 0; i < n; i++) s += a[i]; return n ? s / n : 0; }
//@ f64 polynomial f64
double polynomial(double x) { return 3.5 * x * x - 2.25 * x + 0.125; }
//@ f64 fchoose f64 f64
double fchoose(double a, double b) { return a < b ? a * 2 : b - 1; }
//@ i32 to_int f64
int to_int(double x) { return x > 1e6 || x < -1e6 ? 0 : (int)x; }
//@ f32 fmix f32 i32
float fmix(float a, int b) { return a * 0.5f + b; }
//@ f64 newton f64
double newton(double x) { if (!(x > 0) || x > 1e10) return 0; double r = x; for (int i = 0; i < 20; i++) r = (r + x / r) * 0.5; return r; }
//@ f64 magnitude f64 f64
double magnitude(double x, double y) { double m = x < 0 ? -x : x; return __builtin_sqrt(m) + __builtin_fabs(y); }

static int apply(int (*f)(int), int x) { return f(x) + 1; }
//@ i32 call_pointer i32
int call_pointer(int x) { return apply(x & 1 ? sign : absolute, x); }
//@ i32 many_args i32 i32 i32 i32 i32 i32 i32 i32
int many_args(int a, int b, int c, int d, int e, int f, int g, int h) { return a - b + c * d - e + f * g ^ h; }
//@ i32 call_many i32 i32
int call_many(int a, int b) { return many_args(a, b, 1, 2, 3, 4, a + b, a - b) + many_args(b, a, 5, 6, 7, 8, 9, 10); }
//@ i32 out_param i32 i32
static void split(int x, int *hi, int *lo) { *hi = x >> 8; *lo = x & 255; }
int out_param(int a, int b) { int h, l; split(a, &h, &l); int s = h * 3 + l; split(b, &h, &l); return s - h + l; }

// Calls whose types only the call site shows.
#define KEEP __attribute__((noinline))
static KEEP double half(double x) { return x * 0.5; }
static KEEP double twice(double x) { return x + x; }
static KEEP float third(float x, int n) { return x / 3.0f + n; }
typedef double (*unary)(double);
typedef float (*mixed)(float, int);
//@ f64 float_pointer f64 i32
double float_pointer(double x, int which) { unary f = which & 1 ? half : twice; return f(x) + 1.0; }
//@ f32 single_pointer f32 i32
float single_pointer(float x, int n) { mixed volatile f = third; return f(x, n) * 2.0f; }
//@ f32 single_direct f32 i32
float single_direct(float x, int n) { return third(x, n) - third(x + 1.0f, 2); }
//@ f64 double_direct f64 f64
double double_direct(double x, double y) { return half(x) + twice(y); }

struct pair { long a, b; };
static KEEP struct pair make_pair(long x, long y) { struct pair p = { x + y, x - y }; return p; }
//@ long use_pair long long
long use_pair(long x, long y) { struct pair p = make_pair(x, y); return p.a * 3 + p.b; }
static KEEP int pull(int **p) { int v = **p; *p += 1; return v & 31; }
//@ i32 pull_until i32*
int pull_until(int *p) { int buffer[9], *q = buffer, c, sum = 0; for (int i = 0; i < 8; i++) buffer[i] = p[i]; buffer[8] = 0; while ((c = pull(&q)) != 0) sum = sum * 3 + c; return sum; }
//@ long pair_until u8 long
long pair_until(unsigned char n, long y) { long x = n, v, sum = 0; while ((v = make_pair(x, -3).a) > 0) { sum += v ^ y; x -= 7; } return sum + v; }
//@ i32 retry_switch u8* n
int retry_switch(unsigned char *p, int n) {
    int r = 0;
    for (int i = 0; i < n; i++) {
        switch (p[i] & 7) {
        case 0: if (r > 90) goto failed; r += 5; break;
        case 1: if (p[i] > 200) goto failed; r ^= 3; /* fall through */
        case 2: r += 1; break;
        case 5: if (i > 6) goto failed; p[i] = r; break;
        default: r += p[i] & 1; break;
        }
    }
    return r * 2;
failed:
    p[0] = 9;
    return -r;
}
struct wide { long a, b, c, d; };
static KEEP struct wide make_wide(int x) { struct wide w = { x, x * 2L, x * 3L, x * 4L }; return w; }
//@ long use_wide i32
long use_wide(int x) { struct wide w = make_wide(x); return w.a ^ w.b ^ (w.c - w.d); }

int is_odd(unsigned n);
//@ i32 is_even u8
KEEP int is_even(unsigned n) { n &= 63; return n == 0 ? 1 : is_odd(n - 1); }
KEEP int is_odd(unsigned n) { return n == 0 ? 0 : is_even(n - 1); }
static KEEP int walk_b(int depth, int a, int b, int c);
static KEEP int walk_a(int depth, int a, int b, int c) { if (depth <= 0) return a * 7 + b; return walk_b(depth - 1, b, c, a) + 1; }
static KEEP int walk_b(int depth, int a, int b, int c) { if (depth <= 0) return c - a; return walk_a(depth - 1, c, a, b) ^ b; }
//@ i32 mutual u8 i32 i32 i32
int mutual(unsigned char d, int a, int b, int c) { return walk_a(d & 7, a, b, c); }

typedef int (*combine)(int, int);
static KEEP int plus(int a, int b) { return a + b; }
static KEEP int minus(int a, int b) { return a - b; }
static KEEP int fold(const int *a, int n, combine f, int start) { for (int i = 0; i < n; i++) start = f(start, a[i]); return start; }
//@ i32 fold_either i32* n i32
int fold_either(const int *a, int n, int which) { return fold(a, n, which & 1 ? plus : minus, which); }
static combine const table[] = { plus, minus, max3 == 0 ? 0 : plus };
//@ i32 table_call i32 i32 u8
int table_call(int a, int b, unsigned char k) { return table[k % 3](a, b); }

static const int primes[] = { 2, 3, 5, 7, 11, 13, 17, 19 };
static const char *const names[] = { "zero", "one", "two", "three" };
//@ i32 lookup u32
int lookup(unsigned i) { return primes[i & 7] * (names[i & 3][0] - 'a'); }
static int counter = 3;
static int history[8];
//@ i32 globals i32
int globals(int x) { counter = x & 255; for (int i = 0; i < 8; i++) history[i] = counter * i; int s = 0; for (int i = 7; i >= 0; i--) s = s * 3 + history[i]; return s + counter; }

union bits { double d; unsigned long u; unsigned char b[8]; };
//@ ulong type_pun f64
unsigned long type_pun(double d) { union bits x; x.d = d; x.b[0] ^= 1; return x.u >> 3; }
struct flags { unsigned a : 3, b : 5, c : 10, d : 14; };
//@ u32 bitfields u32 u32
unsigned bitfields(unsigned raw, unsigned v) { struct flags f; memcpy(&f, &raw, 4); f.b = v; f.c += f.a; return f.a + f.b * 8 + f.c * 256u + f.d; }
//@ long big_locals i32
long big_locals(int x) { long t[40]; for (int i = 0; i < 40; i++) t[i] = (long)i * x; long s = 0; for (int i = 0; i < 40; i += 3) s ^= t[i]; return s; }
//@ i32 vla n i32
int vla(int n, int x) { int t[n + 1]; for (int i = 0; i <= n; i++) t[i] = x + i; int s = 0; for (int i = 0; i <= n; i++) s = s * 5 + t[n - i]; return s; }
// All updates touch the same word. Check the old values as well as the final one, including an
// update whose result is unused but whose effect must occur exactly once on the selected path.
//@ u32 ordered_updates u32* u32
unsigned ordered_updates(unsigned *p, unsigned x) {
    unsigned before = __atomic_fetch_add(p, 1, __ATOMIC_RELAXED);
    if (x & 1) __atomic_fetch_add(p, 2, __ATOMIC_RELAXED);
    unsigned middle = __atomic_exchange_n(p, x, __ATOMIC_RELAXED);
    __atomic_fetch_add(p, 3, __ATOMIC_RELAXED);
    p[1] = before;
    return middle;
}
// Derive both arguments from one buffer: the harness supplies separate copies even for equal inputs.
static KEEP unsigned change_byte(unsigned *word, unsigned char *byte) {
    unsigned before = *word;
    *byte ^= 0x5a;
    return before ^ *word;
}
//@ u32 byte_alias u32* u8
unsigned byte_alias(unsigned *p, unsigned char k) { return change_byte(p, (unsigned char *)&p[(k >> 2) & 1] + (k & 3)); }
// Unlike memmove, forward iteration can read an earlier iteration's output.
static KEEP void copy_forward(unsigned char *to, const unsigned char *from, int n) {
    for (int i = 0; i < n; i++) to[i] = from[i] + 1;
}
//@ void overlap u8* n u8
void overlap(unsigned char *p, int n, unsigned char k) {
    unsigned char *q = p + (k & 3);
    if (k & 4) copy_forward(q, p, n);
    else copy_forward(p, q, n);
}
//@ i32 memory_calls u8* u8* n
int memory_calls(unsigned char *a, unsigned char *b, int n) { unsigned char t[32]; memset(t, 7, sizeof t); t[31] = 0; memcpy(t, a, n); memmove(b, t, n); return memcmp(a, b, 24) < 0 ? -1 : t[n] + strlen((char *)t + 27) ; }
//@ i32 printing u8* i32 f64 str
int printing(char *out, int i, double d, const char *s) { return snprintf(out, 90, "%d|%.3f|%s|%c|%lx", i, d, s, 'a' + (i & 15), (long)i * i); }
//@ i32 sorting i32* n
static KEEP int by_value(const void *a, const void *b) { int x = *(const int *)a, y = *(const int *)b; return (x > y) - (x < y); }
int sorting(int *a, int n) { qsort(a, n, sizeof *a, by_value); return n ? a[0] ^ a[n - 1] : 0; }
struct list { struct list *next; int value; };
//@ i32 linked i32* n
int linked(const int *a, int n) { struct list *head = 0; for (int i = 0; i < n; i++) { struct list *l = malloc(sizeof *l); l->value = a[i]; l->next = head; head = l; } int s = 0; while (head) { struct list *l = head; s = s * 31 + l->value; head = l->next; free(l); } return s; }
//@ i32 interpreter u8* n
int interpreter(const unsigned char *code, int n) { int stack[16], top = 0, pc = 0; stack[0] = 1; while (pc < n) { unsigned char op = code[pc++]; switch (op & 7) { case 0: if (top < 15) { stack[top + 1] = op >> 3; top++; } break; case 1: if (top) { stack[top - 1] += stack[top]; top--; } break; case 2: if (top) { stack[top - 1] *= stack[top]; top--; } break; case 3: stack[top] = -stack[top]; break; case 4: if (stack[top] & 1) pc += op >> 6; break; case 5: stack[top] ^= op; break; case 6: if (top < 15) { stack[top + 1] = stack[top]; top++; } break; default: return stack[top] - pc; } } return stack[top] + top; }
//@ u32 sha_round u32 u32 u32 u32
unsigned sha_round(unsigned a, unsigned e, unsigned f, unsigned g) { unsigned s1 = (e >> 6 | e << 26) ^ (e >> 11 | e << 21) ^ (e >> 25 | e << 7); unsigned ch = (e & f) ^ (~e & g); unsigned s0 = (a >> 2 | a << 30) ^ (a >> 13 | a << 19) ^ (a >> 22 | a << 10); return s1 + ch + s0 + 0x428a2f98; }
//@ i32 base64 u8* u8* n
int base64(char *out, const unsigned char *in, int n) { static const char t[] = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"; int k = 0, i; for (i = 0; i + 2 < n; i += 3) { out[k++] = t[in[i] >> 2]; out[k++] = t[(in[i] & 3) << 4 | in[i + 1] >> 4]; out[k++] = t[(in[i + 1] & 15) << 2 | in[i + 2] >> 6]; out[k++] = t[in[i + 2] & 63]; } if (i < n) { out[k++] = t[in[i] >> 2]; if (i + 1 == n) { out[k++] = t[(in[i] & 3) << 4]; out[k++] = '='; } else { out[k++] = t[(in[i] & 3) << 4 | in[i + 1] >> 4]; out[k++] = t[(in[i + 1] & 15) << 2]; } out[k++] = '='; } return k; }
//@ i32 utf8 u8* n
int utf8(const unsigned char *s, int n) { int good = 0; for (int i = 0; i < n;) { int len = s[i] < 0x80 ? 1 : (s[i] >> 5) == 6 ? 2 : (s[i] >> 4) == 14 ? 3 : (s[i] >> 3) == 30 ? 4 : 0; if (!len || i + len > n) { i++; continue; } int ok = 1; for (int k = 1; k < len; k++) if ((s[i + k] & 0xc0) != 0x80) { ok = 0; break; } good += ok; i += len; } return good; }
//@ void matrix f64* f64* f64*
void matrix(double *r, const double *a, const double *b) { for (int i = 0; i < 4; i++) for (int j = 0; j < 4; j++) { double s = 0; for (int k = 0; k < 4; k++) s += a[i * 4 + k] * b[k * 4 + j]; r[i * 4 + j] = s; } }
//@ long long_conversions f64 f32 long
long long_conversions(double d, float f, long l) { if (!(d > -1e9 && d < 1e9)) return 0; if (!(f > -1e9f && f < 1e9f)) return 1; return (long)d + (long)f + (long)((double)l * 0.25) + (int)((float)(int)l * 0.5f); }
//@ f64 unsigned_conversion ulong u32
double unsigned_conversion(unsigned long a, unsigned b) { return (double)a + (double)b; }
//@ i32 float_classify f64
int float_classify(double x) { if (x != x) return 1; if (x == 0) return 2; if (x >= 1 && x <= 2) return 3; return x < 0 ? 4 : 5; }

// Variable arguments, and structures passed by value.
static KEEP int add_all(int count, ...) { va_list ap; va_start(ap, count); int s = 0; for (int i = 0; i < count; i++) s = s * 3 + va_arg(ap, int); va_end(ap); return s; }
//@ i32 call_variadic i32 i32 i32
int call_variadic(int a, int b, int c) { return add_all(8, a, b, c, a + b, b - c, 7, a * 2, b * 3) + add_all(2, c, a); }
static KEEP double mix_all(const char *kinds, ...) { va_list ap; va_start(ap, kinds); double s = 0; for (; *kinds; kinds++) if (*kinds == 'd') s += va_arg(ap, double); else s = s * 2 - va_arg(ap, int); va_end(ap); return s; }
//@wrong call_mixed arm32 gcc -O[2s] -marm
//@ f64 call_mixed f64 i32 f64
double call_mixed(double x, int n, double y) { return mix_all("dididddddddd", x, n, y, 3, x, y, 1.0, 2.0, 3.0, y, x, 0.5); }
static KEEP int log_to(char *out, const char *format, ...) { va_list ap; va_start(ap, format); int n = vsnprintf(out, 60, format, ap); va_end(ap); return n + 1; }
//@ i32 logging u8* i32 f64
int logging(char *out, int v, double d) { return log_to(out, "%d/%.2f/%s", v, d, v & 1 ? "odd" : "even"); }
// The list is part of a structure that starts out as zeros, or has the place of an earlier variable, and of a later one.
static KEEP int log_zeroed(char *out, const char *format, ...) { struct { long sum; va_list ap; int n; } s = { 0 }; va_start(s.ap, format); s.n = vsnprintf(out, 60, format, s.ap); va_end(s.ap); return s.n + s.sum; }
static KEEP long mix_words(long *p) { long r = p[0] * 3 + p[1] * 5 + p[2]; p[0] = p[1] = p[2] = p[3] = 1; return r; }
static KEEP long log_reused(char *out, const char *format, ...) {
    long r;
    { long v[4] = { out[0], 2, 3, 4 }; r = mix_words(v); }
    { va_list ap; va_start(ap, format); r += vsnprintf(out, 60, format, ap); va_end(ap); }
    { long v[4] = { r, out[1], 3, 4 }; r += mix_words(v); }
    return r;
}
//@ i32 logging_zeroed u8* i32 f64
int logging_zeroed(char *out, int v, double d) { return log_zeroed(out, "%d/%.2f/%s", v, d, v & 1 ? "odd" : "even"); }
//@ long logging_reused u8* i32 f64
long logging_reused(char *out, int v, double d) { return log_reused(out, "%d/%.2f/%s", v, d, v & 1 ? "odd" : "even"); }
// On x86-64 only one integer register remains. The whole pair goes on the stack and the
// promoted byte still fits the register. The float is promoted independently.
static KEEP int unpack_pair(long *words, double *number, ...) {
    va_list ap;
    va_start(ap, number);
    for (int i = 0; i < 3; i++) words[i] = va_arg(ap, long);
    struct pair p = va_arg(ap, struct pair);
    words[3] = p.a;
    words[4] = p.b;
    int tail = va_arg(ap, int);
    *number = va_arg(ap, double);
    va_end(ap);
    return tail;
}
//@wrong variadic_pair arm32 clang -O[1s]
//@ i32 variadic_pair long* f64* i8 f32
int variadic_pair(long *words, double *number, signed char tail, float f) {
    return unpack_pair(words, number, words[4], words[3], words[0], (struct pair){ words[1], words[2] }, tail, f);
}
static KEEP long take_wide(struct wide w, int k) { long p[] = { w.a, w.b, w.c, w.d }; return p[k & 3] * 2 + w.d; }
//@ long pass_wide i32 u8
long pass_wide(int x, unsigned char k) { return take_wide(make_wide(x), k); }
static KEEP long take_pair(struct pair p, int k) { return k & 1 ? p.a : p.b * 3; }
//@ long pass_pair long long u8
long pass_pair(long x, long y, unsigned char k) { return take_pair(make_pair(x, y), k); }
struct vec { double x, y; };
static KEEP struct vec turn(struct vec v) { struct vec r = { -v.y, v.x }; return r; }
//@ f64 vectors f64 f64
double vectors(double x, double y) { struct vec v = { x, y }; v = turn(v); return v.x * 3 + v.y; }
#ifdef __SIZEOF_INT128__
static KEEP unsigned __int128 wide_square(unsigned long x) { return (unsigned __int128)x * x + 1; }
//@ ulong int128 ulong
unsigned long int128(unsigned long x) { unsigned __int128 v = wide_square(x); return (unsigned long)(v >> 64) ^ (unsigned long)v; }
#endif

// Results that point to data of the program.
//@ text version
const char *version(void) { return "1.2.3-test"; }
// More numbers than there are registers for them, so that some come on the stack.
//@ f64 many_numbers f64 f64 f64 f64 f64 f64 f64 f64 f64 f32 i32 f64
double many_numbers(double a, double b, double c, double d, double e, double f, double g, double h, double i, float j, int n, double k) {
    for (int q = 0; q < (n & 7); q++) { i = i * 1.5 + a; j += 2; }
    return i + j * b + c + d + e + f + g + h + k;
}
//@ f32 late_number f64 f64 f64 f64 f64 f64 f64 f64 f32 i32* i32 i32 i32 i32 i32 i32 f32 i16
float late_number(double a, double b, double c, double d, double e, double f, double g, double h, float i, int *p, int n1, int n2, int n3, int n4, int n5, int n6, float j, short n7) { *p = i > 0; return n6 > 3 ? i : j + n7; }

//@ text describe_code i32
const char *describe_code(int code) { switch (code & 7) { case 0: return "ok"; case 1: return "end of stream"; case 2: return "need dictionary"; case 5: return "buffer error"; default: return names[code >> 3 & 3]; } }
//@ text either_name i32
const char *either_name(int x) { return x > 10 ? "large" : "small"; }
static const char messages[4][12] = { "first", "second", "third", "fourth" };
//@ text message u8
const char *message(unsigned char k) { return messages[k & 3] + (k >> 7); }

//@only x86-64
#ifdef __x86_64__
#include <immintrin.h>
//@ u64 carryless u64 u64 u8
__attribute__((target("pclmul,sse4.1"))) uint64_t carryless(uint64_t a, uint64_t b, uint8_t k) {
    __m128i x = _mm_set_epi64x(a ^ 0x9e3779b97f4a7c15, a), y = _mm_set_epi64x(b + k, b);
    __m128i r = _mm_xor_si128(_mm_xor_si128(_mm_clmulepi64_si128(x, y, 0x00), _mm_clmulepi64_si128(x, y, 0x11)), _mm_xor_si128(_mm_clmulepi64_si128(x, y, 0x01), _mm_clmulepi64_si128(x, y, 0x10)));
    return _mm_cvtsi128_si64(r) + 3 * _mm_extract_epi64(r, 1);
}
//@ u64 aligned u8* u8
__attribute__((target("ssse3"))) uint64_t aligned(const uint8_t *p, uint8_t k) {
    __m128i a = _mm_loadu_si128((const __m128i *)p), b = _mm_loadu_si128((const __m128i *)(p + 16)), r;
    switch (k & 7) {
    case 0: r = _mm_alignr_epi8(a, b, 1); break;
    case 1: r = _mm_alignr_epi8(a, b, 5); break;
    case 2: r = _mm_alignr_epi8(b, a, 8); break;
    case 3: r = _mm_alignr_epi8(a, b, 11); break;
    case 4: r = _mm_alignr_epi8(b, a, 16); break;
    case 5: r = _mm_alignr_epi8(a, b, 19); break;
    case 6: r = _mm_alignr_epi8(a, b, 24); break;
    default: r = _mm_alignr_epi8(a, b, 31); break;
    }
    return _mm_cvtsi128_si64(r) ^ (_mm_cvtsi128_si64(_mm_srli_si128(r, 8)) * 5);
}
//@ u64 low_bits u64 u8 u32
__attribute__((target("bmi,bmi2"))) uint64_t low_bits(uint64_t a, uint8_t k, uint32_t b) {
    unsigned long long high; uint64_t low = _mulx_u64(a, b | 1, &high);
    return _bzhi_u64(a, k) + 3 * _bzhi_u32(b, k) + _blsr_u64(a) - _blsi_u32(b) + _blsmsk_u64(a) + _andn_u64(b, a) + high + low * 7 + (_blsr_u64(a) ? 11 : 0) + (_blsi_u32(b) == b ? 5 : 0);
}
//@ i32 features
__attribute__((noinline)) int features(void) { unsigned a = 1, b, c = 0, d; __asm__("cpuid" : "+a"(a), "=b"(b), "+c"(c), "=d"(d)); return (a ^ c ^ d) + 1; }
#endif
