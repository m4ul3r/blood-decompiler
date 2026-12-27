// Functions that return a number which came through a pointer, after they have done something else with it or in
// between. Nothing says what such a call returns, so only what happens to the number shows that there is one. See
// roundtrip.c for what the `//@` lines mean.
#include <math.h>
#include <stdint.h>
#include <stdio.h>

#define KEEP __attribute__((noinline))

static KEEP double half(int64_t x) { return (double)(int16_t)x * 0.5 + 1; }
static KEEP float quarter(int64_t x) { return (float)(int16_t)x * 0.25f + 2; }
static double (*volatile some_half)(int64_t) = half;
static float (*volatile some_quarter)(int64_t) = quarter;

static double total;
static int64_t calls;
static KEEP void add(double x) { total += x; }
static KEEP void add_small(float x) { total += x; }
KEEP void add_twice(double x) { total += x * 2; }
KEEP void add_times(int64_t k, double x) { total += x * (double)k; }
static KEEP void add_if_odd(int64_t k, double x) { if (k & 1) total += x; }
static void (*volatile some_add)(double) = add_twice;

//@ f64 returned_and_added i64
double returned_and_added(int64_t x) { double r = some_half(x); add(r); return r; }
//@ f64 returned_and_added_twice i64
double returned_and_added_twice(int64_t x) { double r = some_half(x); add_twice(r); return r; }
//@wrong returned_small arm32 (gcc|clang) -O[123s].* #424
//@ f32 returned_small i64
float returned_small(int64_t x) { float r = some_quarter(x); add_small(r); return r; }
//@ f64 returned_behind_word i64
double returned_behind_word(int64_t x) { double r = some_half(x); add_times(x & 7, r); return r; }
//@ f64 returned_and_maybe_added i64
double returned_and_maybe_added(int64_t x) { double r = some_half(x); add_if_odd(x & 7, r); return r; }
//@ f64 returned_and_handed_on i64
double returned_and_handed_on(int64_t x) { double r = some_half(x); some_add(r); return r; }
//@ f64 returned_and_printed i64
double returned_and_printed(int64_t x) { char text[400]; double r = some_half(x); snprintf(text, sizeof text, "%d %s %.3f\n", (int)(x & 63), "a", r); calls += text[0]; return r; }
//@ f64 returned_and_tested i64
double returned_and_tested(int64_t x) { double r = some_half(x); if (isnan(r)) calls++; return r; }
//@ f64 returned_and_rounded i64
double returned_and_rounded(int64_t x) { double r = some_half(x); total = floor(r); return r; }
//@ f64 returned_and_stored i64 f64*
double returned_and_stored(int64_t x, double *to) { double r = some_half(x); *to = r; return r; }
//@ f64 returned_after_call i64
double returned_after_call(int64_t x) { double r = some_half(x); add(1.0); return r; }
