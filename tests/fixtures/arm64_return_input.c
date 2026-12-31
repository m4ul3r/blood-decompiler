// The high word of each result is read only outside this library.
//@only arm64
#include <stdint.h>

struct token { uint64_t tag; double value; };
#ifndef OUTSIDE
#define KEEP __attribute__((noinline))
KEEP struct token tagged(double value) { return (struct token){29, value}; }
KEEP struct token increment_tag(double value) {
    struct token result = tagged(value);
    result.tag += 61;
    return result;
}
KEEP struct token infinite_token(void) { return tagged(__builtin_inf()); }
KEEP struct token nan_token(void) { return tagged(__builtin_nan("")); }
KEEP struct token converted_token(const uint64_t *p) { return tagged((double)p[2]); }
#else
struct token increment_tag(double), infinite_token(void), nan_token(void), converted_token(const uint64_t *);
union payload { uint64_t bits; double value; };

//@outside
// Compare bit patterns, including NaNs and signed zero, rather than floating-point values.
//@ u64 read_incremented u64 u64*
uint64_t read_incremented(uint64_t bits, uint64_t *p) {
    struct token t = increment_tag((union payload){.bits = bits}.value);
    p[0] = (union payload){.value = t.value}.bits;
    return t.tag;
}
//@ void read_tokens u64*
void read_tokens(uint64_t *p) {
    struct token a = infinite_token(), b = nan_token(), c = converted_token(p);
    p[0] = a.tag;
    p[1] = (union payload){.value = a.value}.bits;
    p[2] = b.tag;
    p[3] = (union payload){.value = b.value}.bits;
    p[4] = c.tag;
    p[5] = (union payload){.value = c.value}.bits;
}
#endif
