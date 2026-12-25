// Functions for `roundtrip.py --readable` that need something of their library which changes from call to call. The
// decompiled function gets a second copy of the library, so that each version counts for itself.
#include <stdint.h>

static int64_t calls;

//@ i64 counts_calls i32
int64_t counts_calls(int32_t a) {
    calls += a & 7;
    return calls;
}

static __attribute__((noinline)) uint32_t next_number(void) {
    static uint32_t state = 1;
    state = state * 75 + 74;
    return state;
}

//@ u32 draws u32
uint32_t draws(uint32_t a) {
    return (next_number() >> 4) + a;
}

struct ring { uint32_t at; int32_t last[8]; };
static struct ring ring;

static __attribute__((noinline)) int32_t put(struct ring *r, int32_t value) {
    int32_t old = r->last[r->at & 7];
    r->last[r->at++ & 7] = value;
    return old;
}

//@ i32 remembers i32
int32_t remembers(int32_t a) {
    return put(&ring, a) - a;
}

static __thread int64_t total = 5;
__thread int32_t shown[4] = {1, 2, 3, 4};

//@ i64 adds_up i32
int64_t adds_up(int32_t a) {
    total += a;
    shown[a & 3] ^= a;
    return total + shown[(a + 1) & 3];
}
