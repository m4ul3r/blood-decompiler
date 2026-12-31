/* What is on the register stack of the x87 unit where a function returns, where it calls another one and where
   two ways through it meet, for tools/roundtrip.py: see roundtrip.c for what the `//@` lines mean. Only a
   `_Complex long double` comes back in two registers, `st(0)` and `st(1)`. */
//@only x86-64
#define KEEP __attribute__((noinline))

typedef _Complex long double both_parts;

/* These are in the math library, and nothing here says what they return. */
long double cabsl(both_parts z);
long double cargl(both_parts z);
both_parts conjl(both_parts z);
both_parts cprojl(both_parts z);
both_parts csinhl(both_parts z);
long double asinhl(long double x);
long double expm1l(long double x);

#ifndef OUTSIDE
static KEEP both_parts join(long double a, long double b) { return __builtin_complex(a, b); }
static KEEP both_parts swap(both_parts z) { return __builtin_complex(__imag__ z, __real__ z); }
static KEEP both_parts multiply(both_parts a, both_parts b) { return __builtin_complex(__real__ a * __real__ b - __imag__ a * __imag__ b, __real__ a * __imag__ b + __imag__ a * __real__ b); }
/* One return has both parts from a call, one from another call with something to do after it, and one makes them. */
static KEEP both_parts choose(both_parts a, int k) { if (k & 1) return swap(a); if (k & 2) { both_parts z = multiply(a, a); return z; } return __builtin_complex(__real__ a + k, 0.5L - __imag__ a); }

//@ f64 product f64 f64
KEEP double product(double x, double y) { both_parts z = multiply(join(x, y), swap(join(y, x + 1))); return (double)(__real__ z * 2 + __imag__ z); }
//@ f64 chosen f64 f64 i32
KEEP double chosen(double x, double y, int k) { both_parts z = choose(join(x, y), k); return (double)(__real__ z - __imag__ z * 3); }
//@ f64 one_part f64 f64
KEEP double one_part(double x, double y) { return (double)(__imag__ swap(join(x, y)) + __real__ join(y, 2)); }
//@ f64 in_loop f64 f64 i32
KEEP double in_loop(double x, double y, int n) { both_parts z = join(x, y); for (int i = 0; i < (n & 7); i++) z = multiply(z, join(0.5L, i)); return (double)(__real__ z + __imag__ z); }

/* What the other library leaves on the register stack only shows in what happens after the call. */
//@ f64 mirrored f64 f64
KEEP double mirrored(double a, double b) { both_parts z = conjl(join(a, b)); return (double)(__real__ z * 2 + __imag__ z); }
//@ f64 projected f64 f64 i32
KEEP double projected(double a, double b, int k) { both_parts w = join(a, b), z = k & 1 ? cprojl(w) : swap(w); return (double)(__real__ z - __imag__ z); }
/* One way to the sum comes from a call, and the other one computes. */
//@ f64 either f64 f64 i32
KEEP double either(double a, double b, int k) { long double v = k & 1 ? cabsl(join(a, b)) : (long double)a * b; return (double)(v + 1); }
/* The code loads another number before it uses what the call left. */
//@ f64 scaled f64 f64 f64
KEEP double scaled(double a, double b, double c) { volatile long double by = c; return (double)(cabsl(join(a, b)) * by); }
//@ f64 angle_or f64 f64 i32
KEEP double angle_or(double a, double b, int k) { long double v; if (k & 1) v = cargl(join(a, b)); else if (k & 2) v = cabsl(join(b, a)) / 3; else v = (long double)a - b; return (double)(v * v); }

/* Only one part has a use, but both have to come off the register stack, or it is full after a few calls. */
static both_parts (*volatile swap_by)(both_parts) = swap;
static long double (*volatile one_by[2])(long double) = {asinhl, expm1l};
//@ f64 real_by_pointer f64 f64
KEEP double real_by_pointer(double a, double b) { double sum = 0; for (int i = 0; i < 10; i++) sum += (double)__real__ swap_by(join(a + i, b)); return sum; }
//@ f64 real_of_import f64 f64
KEEP double real_of_import(double a, double b) { double sum = 0; for (int i = 0; i < 10; i++) sum += (double)__real__ csinhl(join(a, b + i)); return sum; }
//@ f64 ignored f64 f64
KEEP double ignored(double a, double b) { for (int i = 0; i < 10; i++) { swap_by(join(a, b)); one_by[i & 1](a); } return (double)((long double)a * b); }

/* Functions that only pass on what another one returns, and the arguments with it. */
static KEEP both_parts passes(both_parts z) { return cprojl(z); }
static KEEP both_parts passes_or(both_parts z, int k) { if (k & 1) return cprojl(z); if (k & 2) return passes(z); return __builtin_complex(__imag__ z, 2.0L); }
static KEEP long double passes_by(long double (*f)(long double), long double x) { return f(x); }
//@ f64 passed_or f64 f64 i32
KEEP double passed_or(double a, double b, int k) { both_parts z = passes_or(join(a, b), k); return (double)(__real__ z * 2 - __imag__ z); }
//@ f64 passed_by f64 i32
KEEP double passed_by(double a, int k) { return (double)passes_by(one_by[k & 1], a); }

/* A direction of rounding that is there for the functions called next. */
static KEEP void set_control(unsigned short word) { __asm__ volatile("fldcw %0" : : "m"(word)); }
static KEEP void toward_zero(void) { unsigned short word; __asm__ volatile("fnstcw %0" : "=m"(word)); word |= 0xc00; __asm__ volatile("fldcw %0" : : "m"(word)); }
static KEEP void divide(long double *to, double a, double b) { *to = (long double)a / b; }
//@ f64 rounded_down f64 f64
KEEP double rounded_down(double a, double b) { long double near, low; divide(&near, a, b); toward_zero(); divide(&low, a, b); set_control(0x37f); return (double)((near - low) / near * 0x1p64L); }

/* In a loop, `xmm0` can still count as an argument of the next call after one that returns a `long double`. */
static KEEP long double halve(long double x) { return x / 2 + 1; }
static KEEP long double repeat(long double x, int n, long double (*f)(long double)) { do x = f(x); while (--n > 0); return x; }
static KEEP long double sum(double x, int n, long double (*f)(long double)) { long double s = 0; for (int i = 0; i < n; i++) s += f(x + i); return s; }
//@ f64 repeated f64 i32
KEEP double repeated(double x, int n) { return (double)repeat(x, n & 15, halve); }
//@ f64 summed f64 i32
KEEP double summed(double x, int n) { return (double)sum(x, n & 15, halve); }

/* Callers that the decompiler does not get to see: only the functions themselves show that they return two parts. */
KEEP both_parts turned(double a, double b) { return __builtin_complex((long double)b * 3, -(long double)a); }
KEEP both_parts squared(both_parts z) { return multiply(z, z); }
KEEP both_parts first_or_turned(double a, double b, int k) { return k & 1 ? turned(a, b) : __builtin_complex((long double)a, (long double)b); }
KEEP long double length(double a, double b) { return cabsl(turned(a, b)) + 1; }

#else
//@outside
both_parts turned(double a, double b);
both_parts squared(both_parts z);
both_parts first_or_turned(double a, double b, int k);
long double length(double a, double b);

//@ f64 uses_turned f64 f64
double uses_turned(double a, double b) { both_parts z = turned(a, b); return (double)(__real__ z * 2 - __imag__ z); }
//@ f64 uses_squared f64 f64
double uses_squared(double a, double b) { both_parts z = squared(__builtin_complex((long double)a, (long double)b)); return (double)(__real__ z - __imag__ z / 3); }
//@ f64 uses_first_or_turned f64 f64 i32
double uses_first_or_turned(double a, double b, int k) { both_parts z = first_or_turned(a, b, k); return (double)(__real__ z + __imag__ z * 5); }
//@ f64 uses_length f64 f64
double uses_length(double a, double b) { return (double)length(a, b); }
#endif
