// A bit reader whose slow path can see and replace the running word.
#include <stdint.h>
#if defined(__GNUC__) && !defined(__clang__)
#define KEEP __attribute__((noipa))
#else
#define KEEP __attribute__((noinline))
#endif

struct reader {
    int available, part;
    uint16_t bits, replace;
    unsigned cursor, length;
    unsigned char bytes[16];
    unsigned calls;
    int replies[16];
    unsigned seen[16][5];
};

KEEP int supply(struct reader *r, int how) {
    unsigned k = r->calls++;
    if (k >= 16) return -1;
    r->seen[k][0] = r->bits;
    r->seen[k][1] = r->part;
    r->seen[k][2] = r->available;
    r->seen[k][3] = r->cursor;
    r->seen[k][4] = how;
    if (r->replace) r->bits = (uint16_t)(r->replace + 17 * k);
    return r->replies[k];
}

KEEP void take_bits(struct reader *r, int request) {
    unsigned word = (unsigned)r->bits << (request & 31);
    int left = r->available, part = r->part;
    if (request > left) {
        do {
            request -= left;
            word |= (unsigned)part << (request & 31);
            r->bits = (uint16_t)word;
            if (r->cursor < r->length) {
                part = r->bytes[r->cursor++];
                r->part = part;
            } else {
                part = supply(r, 1);
                r->part = part;
                if (part == -1) r->part = part = 0;
                word = r->bits;
            }
            r->available = left = 8;
        } while (request > left);
    }
    r->available = left - request;
    r->bits = (uint16_t)(word | ((unsigned)part >> ((left - request) & 31)));
}

// No refill helper here. A different width and a conditional early exit:
// the old number of available bits must survive the early exit.
//@ i32 stop_before_reset u8* i32 i32
KEEP int stop_before_reset(unsigned char *p, int n, int stop) {
    int left = 3, i = 0;
    n &= 63;
    if (n > left) {
        do {
            n -= left;
            if (i == (stop & 15)) break;
            p[i++] = (unsigned char)n;
            left = 5;
        } while (n > 5);
    }
    return (left - n) * 16 + i;
}

//@ i32 buffered_bits i32 i32
KEEP int buffered_bits(int n, int seed) {
    struct reader r = {0};
    r.available = seed & 7;
    r.part = seed & 255;
    r.bits = (uint16_t)seed;
    r.length = 2;
    r.bytes[0] = 0x80;
    r.bytes[1] = 0xff;
    r.replace = 0x3512;
    r.replies[0] = -1;
    take_bits(&r, n & 63);
    return r.bits + 65536 * r.available + 32 * r.part + (int)(r.cursor * 8 + r.calls);
}
