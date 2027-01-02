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

// C leaves open whether it reads the rest of an expression before or after a call in it, but the machine code does not.
static int32_t seen, order = 1;
static volatile int32_t port;

static __attribute__((noinline)) int32_t change(int32_t by) {
    seen += by | 1;
    order = (int32_t)((uint32_t)order * 31u + (uint32_t)by);
    port = seen ^ by;
    return seen ^ 5;
}

static __attribute__((noinline)) int32_t change_at(int32_t *p) { return (*p)++; }
static __attribute__((noinline)) int32_t weigh(int32_t a, int32_t b, int32_t c) { return (int32_t)((uint32_t)a * 7u - (uint32_t)b * 3u + (uint32_t)c); }

//@ i32 reads_beside_calls i32 i32
int32_t reads_beside_calls(int32_t a, int32_t b) {
    int32_t first = weigh(seen, change(a), order);
    int32_t second = weigh(change(b), seen, a);
    return weigh(first, second, change(a) - order);
}

//@ i32 calls_beside_calls i32 i32
int32_t calls_beside_calls(int32_t a, int32_t b) { return weigh(change(a), change(b), change(change(a) - b)) + order; }

//@ i32 changes_a_local i32 i32
int32_t changes_a_local(int32_t a, int32_t b) {
    int32_t x = a;
    int32_t r = weigh(x, change_at(&x), b);
    return r + weigh(change_at(&x), x, b) * x;
}

//@ i32 reads_a_port i32 i32
int32_t reads_a_port(int32_t a, int32_t b) {
    int32_t r = weigh(port, change(a), port);
    return r + change(b) * port;
}

//@ i32 calls_in_conditions i32 i32
int32_t calls_in_conditions(int32_t a, int32_t b) {
    int32_t r = 0;
    if (change(a) > seen) r = 1;
    if (a > 0 && change(b) != seen) r += 2;
    for (int32_t i = 0; i < 4 && (change(i) & 7) != (seen & 3); i++) r = r * 3 + seen;
    return r;
}

//@ i32 reads_after_a_step i32 i32
int32_t reads_after_a_step(int32_t a, int32_t b) {
    register int32_t r = change(a++);
    r = weigh(a, r, b);
    register int32_t s = change(b--);
    return b * 5 < s ? r + b : r - s;
}

// What a loop goes on with is the result on the way out before it, too. On ARM64, each way has a `ret` of its own, so nothing joins
// the two in the register for results. The code also needs both for something else.
//@ i64 grows i64 i64*
int64_t grows(int64_t x, int64_t *mem) {
    int64_t v = x + 7;
    if (v & mem[0] & 1) { mem[1] = v; return v; }
    for (int32_t i = 0; i < 8; i++) { v += mem[i] & v; mem[i] = v; }
    return v;
}

// The same, and after the test the compiler goes on with what it has found to be equal.
//@ i64 grows_from_first i64 i64*
int64_t grows_from_first(int64_t x, int64_t *mem) {
    int64_t v = x + 7;
    if (v != mem[0]) { mem[1] = v; return v; }
    for (int32_t i = 0; i < 8; i++) { v += mem[i] & v; mem[i] = v; }
    return v;
}

// Here, a call does that, and the way out before the loop returns something else.
//@ i32 grows_by_calls i32 i32*
int32_t grows_by_calls(int32_t x, int32_t *mem) {
    int32_t left = (x & 7) - 2, s = 0;
    if (left <= 0) return left;
    do { s = weigh(s, mem[left], x); } while (--left);
    return s;
}

// Asked to, compilers clear all registers that callers do not expect to keep before a function returns, except for the one with the
// result. So there is one, although the only caller here does not look at it, and a call has left it there.
#if defined(__x86_64__) || defined(__aarch64__)
#define CLEARS __attribute__((noinline, zero_call_used_regs("all")))
#else
#define CLEARS __attribute__((noinline))
#endif

//@ i32 clears_the_rest i32 i32*
CLEARS int32_t clears_the_rest(int32_t x, int32_t *mem) {
    int32_t r = change(x);
    mem[1] = 7;
    return r;
}

// A zero can be the result. Then the code puts it there before the others are cleared, and not together with them.
//@ i32 clears_all_but_a_zero i32 i32*
CLEARS int32_t clears_all_but_a_zero(int32_t x, int32_t *mem) {
    if (x > 5) mem[1] = x; else mem[2] = change(x);
    return 0;
}

//@ void ignores_what_is_left i32 i32*
void ignores_what_is_left(int32_t x, int32_t *mem) {
    clears_the_rest(x, mem);
    clears_all_but_a_zero(x, mem + 4);
    mem[2] = 9;
}
