/* Functions that compute with `long double`, for tools/roundtrip.py. They are about the x87 unit. */
//@only x86-64
#include <stdio.h>
#include <string.h>

#define KEEP __attribute__((noinline))

static KEEP long double mix(long double a, long double b, int k) { return k > 0 ? a * k - b : b / 3 + a; }
static KEEP long double pick(const long double *v, unsigned k) { return v[k % 5] * 0.5L; }
static KEEP void fill(long double *v, long double start, int n) { for (int i = 0; i < n; i++) v[i] = start * i - 7; }

//@ f64 polynomial f64 i32
KEEP double polynomial(double x, int n) { long double r = 1; for (int i = 0; i < (n & 15); i++) r = r * x + i * 0.1L; return (double)r; }
//@ i64 to_long f64 i32
KEEP long to_long(double x, int n) { long double v = (long double)x * n / 3.0L; return v > -1e17L && v < 1e17L ? (long)v : -1; }
//@ i32 to_int f64
KEEP int to_int(double x) { return x > -1e8 && x < 1e8 ? (int)((long double)x * 1.5L) : 7; }
//@ i16 to_short f64
KEEP short to_short(double x) { long double v = x; return v > -3000 && v < 3000 ? (short)(v * 10) : 3; }
//@ i32 compare f64 f64
KEEP int compare(double a, double b) { long double x = a, y = b; return (x < y) | (x == y) << 1 | (x > y) << 2 | (x != y) << 3 | (x >= y * 1.5L) << 4 | __builtin_isunordered(x, y) << 5; }
//@ u64 from_unsigned u64 f64
KEEP unsigned long from_unsigned(unsigned long a, double s) { long double v = a; v *= s; if (v < 0) v = -v; if (!(v < 1e18L)) v = 1e18L; return (unsigned long)v; }
//@ f64 root f64
KEEP double root(double x) { return (double)(__builtin_sqrtl(__builtin_fabsl((long double)x)) + 0.25L); }
//@ f64 pass f64 f64 i32
KEEP double pass(double a, double b, int k) { return (double)(mix(a, b, k) - mix(b, a, -k)); }
//@ f32 single f32 f32
KEEP float single(float a, float b) { long double v = a; v -= b; v /= 7; return (float)v; }
//@ f64 least f64 f64
KEEP double least(double a, double b) { long double x = a, y = b; long double m = x < y ? x : y; return (double)(m * 2 - 1); }
//@ f64 table f64 f64 u32
KEEP double table(double a, double b, unsigned k) { long double v[5]; fill(v, a, 5); v[k % 5] = b; long double sum = 0; for (int i = 0; i < 5; i++) sum += v[i]; return (double)(sum + pick(v, k + 1)); }
//@ i32 text f64 i32
KEEP int text(double a, int n) { char s[80]; snprintf(s, sizeof s, "%d %.6Lf %s %d %d %d", n, a > -1e9 && a < 1e9 ? (long double)a / 7 : 0.5L, "x", n + 1, n + 2, n + 3); int h = 0; for (char *p = s; *p; p++) h = h * 31 + *p; return h; }
//@ f64 alternate f64 i32
KEEP double alternate(double x, int n) { long double a = x, b = 1, c = 0.5L; for (int i = 0; i < (n & 7); i++) { long double t = a; a = b + c; b = c - t; c = t * 0.25L; } return (double)(a - b * c); }
//@ f64 reverse f64 i32
KEEP double reverse(double x, int n) { long double v = x; return (double)((n & 1 ? 10 - v : v - 10) + (n & 2 ? 100 / (v * v + 1) : v / 100)); }
//@ i64 both f64 i64
KEEP long both(double x, long n) { long double hi = x; hi = hi - (double)hi + n; return (long)(hi * 4); }

/* Instructions that compilers use for `fmodl`, `rintl`, `sinl` and the like when they may. */
#define ONE(x, code) ({ long double v_ = (x); __asm__(code : "+t"(v_)); v_; })
#define TWO(x, y, code) ({ long double v_ = (x); __asm__(code : "+t"(v_) : "u"((long double)(y))); v_; })
#define POP(x, y, code) ({ long double v_ = (x); __asm__(code : "+t"(v_) : "u"((long double)(y)) : "st(1)"); v_; })

//@ f64 left f64 f64
KEEP double left(double a, double b) { long double v = a; unsigned short s; do __asm__("fprem\n\tfnstsw %1" : "+t"(v), "=a"(s) : "u"((long double)b)); while (s & 0x400); return (double)v; }
//@ f64 nearest f64 f64
KEEP double nearest(double a, double b) { long double v = a; unsigned short s; do __asm__("fprem1\n\tfnstsw %1" : "+t"(v), "=a"(s) : "u"((long double)b)); while (s & 0x400); return (double)v; }
//@ i32 quotient f64
KEEP int quotient(double a) { long double v = a > -1e6 && a < 1e6 ? a : 100; unsigned short s; do __asm__("fprem\n\tfnstsw %1" : "+t"(v), "=a"(s) : "u"(0.785L)); while (s & 0x400); return (s >> 6 & 4) | (s >> 13 & 2) | (s >> 9 & 1); }
//@ i32 kind f64
KEEP int kind(double x) { unsigned short s; __asm__("fxam\n\tfnstsw %0" : "=a"(s) : "t"((long double)x)); return s & 0x4700; }
//@ i32 sign f64
KEEP int sign(double x) { unsigned short s; __asm__("ftst\n\tfnstsw %0" : "=a"(s) : "t"((long double)x)); return s >> 8 & 0x45; }
//@ f64 whole f64
KEEP double whole(double x) { return (double)ONE(x, "frndint"); }
//@ f64 down f64
KEEP double down(double x) { unsigned short old, now; long double v = x; __asm__("fnstcw %0" : "=m"(old)); now = (old & ~0xc00) | 0x400; __asm__("fldcw %1\n\tfrndint\n\tfldcw %2" : "+t"(v) : "m"(now), "m"(old)); return (double)v; }
//@ f64 waves f64
KEEP double waves(double x) { return (double)(ONE(x, "fsin") * 2 + ONE(x, "fcos")); }
//@ f64 angle f64 f64
KEEP double angle(double y, double x) { return (double)POP(x, y, "fpatan"); }
//@ f64 logs f64
KEEP double logs(double x) { long double v = __builtin_fabsl((long double)x) + 1; return (double)(POP(v, 3, "fyl2x") + POP(1 / (v * 8), 2, "fyl2xp1")); }
//@ f64 powers f64 i32
KEEP double powers(double x, int n) { return (double)(TWO(x, n % 100, "fscale") + ONE(1.0L / (n % 9 + 11), "f2xm1")); }
//@ f64 parts f64
KEEP double parts(double x) { long double part, power; __asm__("fxtract" : "=t"(part), "=u"(power) : "0"((long double)x)); return (double)(part * 3 + power); }
//@ f64 constants i32
KEEP double constants(int k) { long double pi, l2e, l2t, lg2, ln2; __asm__("fldpi" : "=t"(pi)); __asm__("fldl2e" : "=t"(l2e)); __asm__("fldl2t" : "=t"(l2t)); __asm__("fldlg2" : "=t"(lg2)); __asm__("fldln2" : "=t"(ln2)); return (double)(k & 1 ? pi * l2e : k & 2 ? l2t - lg2 : ln2 + k); }

/* Lowers the precision of the unit around code that computes elsewhere, and puts it back. */
static KEEP unsigned short control(void) { unsigned short word; __asm__ volatile("fnstcw %0" : "=m"(word)); return word; }
static KEEP void set_control(unsigned short word) { __asm__ volatile("fldcw %0" : : "m"(word)); }
//@ f64 lowered f64 f64
KEEP double lowered(double a, double b) {
    unsigned short old = control(), low = (old & ~0x300) | 0x200;
    set_control(low);
    double r = a * b + 1;
    int same = control() == low;
    set_control(old);
    return same && control() == old ? r : -1;
}
