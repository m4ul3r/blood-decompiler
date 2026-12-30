#include <stdint.h>

#if defined(__GNUC__) && !defined(__clang__)
#define KEEP __attribute__((noipa))
#else
#define KEEP __attribute__((noinline))
#endif

// The caller's buffer records the number of visits, the old value and the reload.
static KEEP void replace(volatile uint32_t *p) {
    p[1]++;
    p[2] = p[0];
    p[0] ^= 0x459db731u;
}
static void (*volatile visit)(volatile uint32_t *) = replace;

//@ void visit_odd u32*
KEEP void visit_odd(volatile uint32_t *p) {
    if (p[0] & 1) {
        visit(p);
        p[3] = p[0];
        p[0] = 0;
    }
}

// A call in the test records how often it runs, including on the skip edge.
static KEEP uint32_t parity(volatile uint32_t *p) {
    p[4]++;
    return p[0] & 1;
}

//@ void visit_even u32*
KEEP void visit_even(volatile uint32_t *p) {
    if (!parity(p)) {
        replace(p);
        p[3] = p[0];
        p[0] = 0;
    }
}

//@ void early_skip u32*
KEEP void early_skip(volatile uint32_t *p) {
    if (p[0] & 1) return;
    replace(p);
    p[3] = p[0];
    p[0] = 0;
}

//@ void visit_then_cleanup u32*
KEEP void visit_then_cleanup(volatile uint32_t *p) {
    if (p[0] & 1) {
        replace(p);
        p[3] = p[0];
    }
    p[5] = p[0];
}

//@ u32 jump_to_clear u32* u32
KEEP uint32_t jump_to_clear(volatile uint32_t *p, uint32_t how) {
    if (how & 1) goto clear;
    if (p[0] & 1) {
        replace(p);
    clear:
        p[3] = p[0];
        p[0] = 0;
        return 53;
    }
    return 41;
}

// A speculative read or call on the disabled path would fault.
static KEEP void clear_when_enabled(volatile uint32_t *p, uint32_t enabled) {
    if (enabled) {
        replace(p);
        p[3] = p[0];
        p[0] = 0;
    }
}

//@ void absent_buffer u32* u32
KEEP void absent_buffer(volatile uint32_t *p, uint32_t enabled) {
    clear_when_enabled((enabled & 1) ? p : 0, enabled & 1);
}
