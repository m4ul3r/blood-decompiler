// Functions that return a complex number, with callers that the decompiler does not get to see. O32 for MIPS has it in
// two registers for numbers, and everything else that is as large in memory.
#include <stdint.h>

typedef _Complex double number;
typedef _Complex float small;
#define PAIR(a, b) __builtin_complex((double)(a), (double)(b))
#define SMALL_PAIR(a, b) __builtin_complex((float)(a), (float)(b))

#ifndef OUTSIDE
__attribute__((noinline)) number twice_and_once(double x) { return PAIR(x * 2, x); }
__attribute__((noinline)) small small_twice_and_once(float x) { return SMALL_PAIR(x * 2, x); }
// The second part is still in its register when these return, but they have one number.
//@ f64 parts_apart f64
double parts_apart(double x) { number c = twice_and_once(x); return __real__ c - __imag__ c; }
//@ f64 second_part f64
double second_part(double x) { return __imag__ twice_and_once(x); }
//@ f32 small_parts_apart f32
float small_parts_apart(float x) { small c = small_twice_and_once(x); return __real__ c - __imag__ c; }
number turned(double x) { number c = twice_and_once(x); return PAIR(-__imag__ c, __real__ c); }
number handed_on(double x) { return twice_and_once(x + 1); }
number one_of_two(int32_t k, double x) { if (k > 3) return twice_and_once(x); return PAIR(x, k); }
number without_real(double x) { return PAIR(0, x); }
small small_without_real(float x) { return SMALL_PAIR(0, x); }
small small_without_imaginary(float x) { return SMALL_PAIR(x, 0); }
number added_up(double x, int32_t n) { number s = 0; for (n &= 7; n > 0; n--) s += twice_and_once(x + n); return s; }
#else
extern number twice_and_once(double), turned(double), handed_on(double), one_of_two(int32_t, double), without_real(double), added_up(double, int32_t);
extern small small_twice_and_once(float), small_without_real(float), small_without_imaginary(float);
#define USE(to, value) do { __typeof__(value) c = value; (to)[0] = __real__ c; (to)[1] = __imag__ c; } while (0)
//@outside
//@ void uses_twice_and_once i32 f64*
void uses_twice_and_once(int32_t a, double *to) { USE(to, twice_and_once(a)); }
//@ void uses_small_twice_and_once i32 f32*
void uses_small_twice_and_once(int32_t a, float *to) { USE(to, small_twice_and_once(a)); }
//@ void uses_turned i32 f64*
void uses_turned(int32_t a, double *to) { USE(to, turned(a)); }
//@ void uses_handed_on i32 f64*
void uses_handed_on(int32_t a, double *to) { USE(to, handed_on(a)); }
//@ void uses_one_of_two i32 i32 f64*
void uses_one_of_two(int32_t k, int32_t a, double *to) { USE(to, one_of_two(k, a)); }
//@ void uses_without_real i32 f64*
void uses_without_real(int32_t a, double *to) { USE(to, without_real(a)); }
//@ void uses_small_without_real i32 f32*
void uses_small_without_real(int32_t a, float *to) { USE(to, small_without_real(a)); }
//@ void uses_small_without_imaginary i32 f32*
void uses_small_without_imaginary(int32_t a, float *to) { USE(to, small_without_imaginary(a)); }
//@ void uses_added_up i32 i32 f64*
void uses_added_up(int32_t a, int32_t n, double *to) { USE(to, added_up(a, n)); }
#endif
