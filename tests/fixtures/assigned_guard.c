#include <stdint.h>

#if defined(__GNUC__) && !defined(__clang__)
#define KEEP __attribute__((noipa))
#else
#define KEEP __attribute__((noinline))
#endif

// The caller owns the pool. Count even failed requests; record the last
// request and the contents of the allocation at release in separate words.
static KEEP uint32_t *acquire(uint32_t *pool, uint32_t n) {
    pool[1]++;
    pool[2] = n;
    return pool[0] & 1 ? pool + 4 : 0;
}

static KEEP void release(uint32_t *pool, uint32_t *p) {
    pool[3] = p[0] + p[1];
    p[0] = p[1] = 0;
}

//@ u32 fill_slot u32* u32
KEEP uint32_t fill_slot(uint32_t *pool, uint32_t size) {
    uint32_t *p;
    size &= 15;
    if (!size) return 1;
    if (size < 8 && (p = acquire(pool, size * 2 + 1)) != 0) {
        p[0] = size;
        p[1] = p[0] + 9;
        if (pool[0] & 2) {
            release(pool, p);
            return 0;
        }
        return p[1];
    }
    return 0;
}

static KEEP uint32_t ticket(uint32_t *log) {
    log[1]++;
    return log[0];
}

// For a nonzero multiple of 256 the call runs but its byte result is zero.
//@ u32 byte_ticket u32* u32
KEEP uint32_t byte_ticket(uint32_t *log, uint32_t enabled) {
    uint8_t b;
    if ((enabled & 1) && (b = ticket(log)) != 0) {
        log[2] = b;
        return b;
    }
    return 0;
}
