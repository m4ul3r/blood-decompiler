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

#ifndef OUTSIDE
static KEEP both_parts join(long double a, long double b) { return __builtin_complex(a, b); }
static KEEP both_parts swap(both_parts z) { return __builtin_complex(__imag__ z, __real__ z); }
static KEEP both_parts times(both_parts a, both_parts b) { return __builtin_complex(__real__ a * __real__ b - __imag__ a * __imag__ b, __real__ a * __imag__ b + __imag__ a * __real__ b); }
/* One return has both parts from a call, one from another call with something to do after it, and one makes them. */
static KEEP both_parts choose(both_parts a, int k) { if (k & 1) return swap(a); if (k & 2) { both_parts z = times(a, a); return z; } return __builtin_complex(__real__ a + k, 0.5L - __imag__ a); }

//@ f64 product f64 f64
KEEP double product(double x, double y) { both_parts z = times(join(x, y), swap(join(y, x + 1))); return (double)(__real__ z * 2 + __imag__ z); }
//@ f64 chosen f64 f64 i32
KEEP double chosen(double x, double y, int k) { both_parts z = choose(join(x, y), k); return (double)(__real__ z - __imag__ z * 3); }
//@ f64 one_part f64 f64
KEEP double one_part(double x, double y) { return (double)(__imag__ swap(join(x, y)) + __real__ join(y, 2)); }
//@ f64 in_loop f64 f64 i32
KEEP double in_loop(double x, double y, int n) { both_parts z = join(x, y); for (int i = 0; i < (n & 7); i++) z = times(z, join(0.5L, i)); return (double)(__real__ z + __imag__ z); }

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

/* Callers that the decompiler does not get to see: only the functions themselves show that they return two parts. */
KEEP both_parts turned(double a, double b) { return __builtin_complex((long double)b * 3, -(long double)a); }
KEEP both_parts squared(both_parts z) { return times(z, z); }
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
