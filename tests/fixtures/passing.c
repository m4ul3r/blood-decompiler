// Functions that only jump to one of another library, for tools/roundtrip.py: see roundtrip.c for what the `//@` lines
// mean. The other library is that of the complex functions, whose prototypes the decompiler does not know. So nothing
// shows what these functions take and return, but whatever it is has to get there and back.
#include <stdint.h>

#define KEEP __attribute__((noinline))
#define BOTH(type, a, b) __builtin_complex((type)(a), (type)(b))

#ifndef OUTSIDE
// Compilers only make a jump of such a call if they optimize.
#if defined(__x86_64__)
#define PASS(name, to) __asm__(".pushsection .text\n.globl " #name "\n.type " #name ", @function\n" #name ":\nendbr64\njmp " #to "@PLT\n.size " #name ", . - " #name "\n.popsection");
#elif defined(__aarch64__)
#define PASS(name, to) __asm__(".pushsection .text\n.balign 4\n.globl " #name "\n.type " #name ", %function\n" #name ":\nb " #to "\n.size " #name ", . - " #name "\n.popsection");
#elif defined(__thumb__)
#define PASS(name, to) __asm__(".pushsection .text\n.syntax unified\n.thumb\n.balign 4\n.globl " #name "\n.type " #name ", %function\n.thumb_func\n" #name ":\nb.w " #to "\n.size " #name ", . - " #name "\n.popsection");
#else
#define PASS(name, to) __asm__(".pushsection .text\n.syntax unified\n.arm\n.balign 4\n.globl " #name "\n.type " #name ", %function\n" #name ":\nb " #to "\n.size " #name ", . - " #name "\n.popsection");
#endif
PASS(pass_long, cexpl)
PASS(pass_two_long, cpowl)
PASS(pass_numbers, csqrt)
PASS(pass_small, csqrtf)
PASS(pass_size, cabs)
// One of them can go to the next, or be reached through its address.
PASS(pass_twice, pass_numbers)
extern _Complex double pass_numbers(_Complex double), pass_twice(_Complex double);
extern double pass_size(_Complex double);
static _Complex double (*volatile const passes[2])(_Complex double) = { pass_numbers, pass_twice };
KEEP void *pass_in_table(int64_t k) { return (void *)passes[k & 1]; }
KEEP void *address_of_pass(void) { return (void *)pass_size; }

// Calls in the same library are calls of the other function, too.
//@ f64 calls_size f64 f64
KEEP double calls_size(double a, double b) { return pass_size(BOTH(double, b, a)) * 3; }
//@ f64 calls_twice f64 f64
KEEP double calls_twice(double a, double b) { _Complex double z = pass_twice(BOTH(double, b * 2, a)); return __real__ z - __imag__ z; }

#else
//@outside
extern _Complex long double pass_long(_Complex long double), pass_two_long(_Complex long double, _Complex long double);
extern _Complex double pass_numbers(_Complex double), pass_twice(_Complex double);
extern _Complex float pass_small(_Complex float);
extern double pass_size(_Complex double);
extern void *pass_in_table(int64_t), *address_of_pass(void);

//@ f64 check_long i8 i8
double check_long(int8_t a, int8_t b) { _Complex long double z = pass_long(BOTH(long double, a * 0.125L, b * 0.5L)); return __real__ z + __imag__ z * 3; }
//@ f64 check_two_long i8 i8
double check_two_long(int8_t a, int8_t b) { _Complex long double z = pass_two_long(BOTH(long double, a * 0.125L, 2), BOTH(long double, 1.5L, b * 0.0625L)); return __real__ z + __imag__ z * 3; }
//@ f64 check_numbers i32 i32
double check_numbers(int32_t a, int32_t b) { _Complex double z = pass_numbers(BOTH(double, a, b)), y = pass_twice(BOTH(double, b, 7)); return __real__ z + __imag__ z * 3 + __real__ y * 5 + __imag__ y * 7; }
//@ f64 check_small i16 i16
double check_small(int16_t a, int16_t b) { _Complex float z = pass_small(BOTH(float, a, b)); return __real__ z + __imag__ z * 3; }
//@ f64 check_size i32 i32
double check_size(int32_t a, int32_t b) { return pass_size(BOTH(double, a, b)); }
//@ f64 check_address i32 i32
double check_address(int32_t a, int32_t b) {
    _Complex double z = ((_Complex double (*)(_Complex double))pass_in_table(a))(BOTH(double, b, a));
    return __real__ z + __imag__ z * 3 + ((double (*)(_Complex double))address_of_pass())(z);
}
#endif
