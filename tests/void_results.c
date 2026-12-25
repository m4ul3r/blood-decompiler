// Functions that end with a call, and what they return then, for tools/roundtrip.py: see roundtrip.c for what the
// `//@` lines mean.
#include <stdint.h>
#include <stdlib.h>

#define KEEP __attribute__((noinline))

// Nothing ever sets this, which no compiler can know.
volatile int32_t never_set;

// Does not return, but its type does not say so.
KEEP int32_t gives_up(int32_t code) { for (;;) { if (never_set == code) abort(); } }
KEEP int32_t gives_up_later(int32_t code) { return gives_up(code + 1); }

KEEP int32_t third(int32_t a) { return a / 3; }
KEEP void store_third(int32_t *to, int32_t a) { *to = a / 3; }
KEEP double halved(double x) { return x * 0.5; }

// One way out is a jump to a function that never comes back. The other one returns what a call left, which the
// function has looked at before.
//@ i32 passes_or_gives_up i32
KEEP int32_t passes_or_gives_up(int32_t a) {
    int32_t r = third(a);
    if (r < 0 && never_set) return gives_up(a);
    return r;
}

// The same with a function that only ends in a jump to such a function.
//@ i32 passes_or_gives_up_later i32
KEEP int32_t passes_or_gives_up_later(int32_t a) {
    int32_t r = third(a ^ 5);
    if (r > 9 && never_set) return gives_up_later(a);
    return r;
}

// Each way out ends with another call.
//@ i32 either_call i32
KEEP int32_t either_call(int32_t a) {
    if (a & 1) return third(a);
    return third(a + 7);
}

// It keeps the result on the stack for a moment.
//@ i32 stored_call i32
KEEP int32_t stored_call(int32_t a) {
    int32_t r = 0;
    if (a > 2) r = third(a);
    return r;
}

//@ i32 last_call i32
KEEP int32_t last_call(int32_t a) { return third(a * 5); }

// The last call returns nothing, and something is left over from before.
//@ void ends_without i32* i32
KEEP void ends_without(int32_t *to, int32_t a) {
    to[1] = third(a);
    store_third(to, a + 1);
}

// A number is left over in a function that returns nothing, and an array has the stack protector check the end.
//@ void leaves_number f64* f64
KEEP void leaves_number(double *to, double x) {
    volatile char spare[24];
    spare[0] = 1;
    to[0] = halved(x) + spare[0];
    to[1] = x * 3;
}

//@ f64 last_number f64
KEEP double last_number(double x) { return halved(x + 1); }
