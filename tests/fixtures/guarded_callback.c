#include <stdint.h>

#if defined(__GNUC__) && !defined(__clang__)
#define KEEP __attribute__((noipa))
#else
#define KEEP __attribute__((noinline))
#endif

typedef void (*notice)(volatile uint32_t *, uint32_t);

static KEEP void record(volatile uint32_t *p, uint32_t before) {
    p[1]++;
    p[2] = before;
    p[3] ^= 0x1357u;
}

static notice volatile hooks[] = { 0, record };

//@ void notify_if_set u32* u32
KEEP void notify_if_set(volatile uint32_t *p, uint32_t enabled) {
    p[3]++;
    notice cb = hooks[enabled & 1];
    if (cb) cb(p, p[3]);
}

//@ void skip_missing u32* u32
KEEP void skip_missing(volatile uint32_t *p, uint32_t enabled) {
    notice cb = hooks[enabled & 1];
    if (!cb) return;
    cb(p, p[3]);
}

//@ u32 notify_status u32* u32
KEEP uint32_t notify_status(volatile uint32_t *p, uint32_t enabled) {
    notice cb = hooks[enabled & 1];
    if (!cb) return 13;
    cb(p, p[3]);
    return p[3];
}
