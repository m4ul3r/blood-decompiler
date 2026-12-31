#include <stdint.h>

#if defined(__GNUC__) && !defined(__clang__)
#define KEEP __attribute__((noipa))
#else
#define KEEP __attribute__((noinline))
#endif

// The caller observes both the visit count and the old or new output word.
static KEEP int check(volatile uint32_t *trace, int status) {
    ++*trace;
    return status;
}

static KEEP int unpack(volatile uint32_t *trace, int status,
                       const volatile uint32_t *source, uint32_t *out) {
    int error = check(trace, status);
    if (error < 0) return error;
    if (out) *out = *source ^ 0xa561u;
    return 0;
}

// A speculative read on either the error or absent-output path would fault.
//@ i32 optional_word u32* i32 u32
KEEP int optional_word(uint32_t *p, int status, uint32_t enabled) {
    const uint32_t *source = status >= 0 && (enabled & 1) ? p + 1 : 0;
    return unpack(p, status, source, (enabled & 1) ? p + 2 : 0);
}

//@ i32 required_word u32* i32 u32
KEEP int required_word(uint32_t *p, int status, uint32_t enabled) {
    int error = check(p, status);
    if (error < 0) return error;
    uint32_t *out = (enabled & 1) ? p + 2 : 0;
    if (!out) return 23;
    *out = p[1];
    return 0;
}
