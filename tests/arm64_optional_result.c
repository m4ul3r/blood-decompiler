// A caller saves the allocated result across a free on one path and tail-calls on the other.
#include <stdint.h>
#include <stdlib.h>
#define KEEP __attribute__((noinline))

static KEEP unsigned char *make_byte(unsigned char value) {
    unsigned char *p = malloc(1);
    if (p) *p = value;
    return p;
}

static KEEP unsigned char *forward_byte(unsigned char value, void *temporary) {
    if (!temporary) return make_byte(value);
    unsigned char *p = make_byte(value);
    free(temporary);
    return p;
}

//@ i32 take_byte u8 i32
int take_byte(unsigned char value, int allocate) {
    unsigned char *p = forward_byte(value, allocate ? malloc(1) : NULL);
    if (!p) return -1;
    int got = *p;
    free(p);
    return got;
}

static KEEP void set_word(uint32_t *dst, uint32_t value) { *dst = value; }
static KEEP void forward_store(uint32_t *dst, uint32_t value) {
    if (*dst) set_word(dst, value);
    else set_word(dst, value + 1);
}

//@ u32 after_store u32* u32
uint32_t after_store(uint32_t *dst, uint32_t value) {
    forward_store(dst, value);
    return *dst ^ 0x01234567u;
}

static KEEP uint32_t write_count(uint32_t *dst, uint32_t n) {
    if (!dst) abort();
    *dst = n + 1;
    return *dst;
}

static KEEP uint32_t forward_count(uint32_t *dst, uint32_t n) {
    return write_count(dst, n ^ 0x81234567u);
}

//@ u64 use_count u32* u32
uint64_t use_count(uint32_t *dst, uint32_t n) {
    uint32_t result = forward_count(dst, n);
    return ((uint64_t)result << 32) | *dst;
}

//@ u32 discard_count u32* u32
uint32_t discard_count(uint32_t *dst, uint32_t n) {
    forward_count(dst, n);
    return n + 5;
}
