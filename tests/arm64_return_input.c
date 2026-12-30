// AAPCS64 returns both words in x0:x1; the only use of d0 is in x1.
//@only arm64
#include <stdint.h>
struct token { uint64_t kind; double value; };
union payload { uint64_t bits; double value; };
#ifndef OUTSIDE
#define KEEP __attribute__((noinline))
KEEP struct token tagged(double value) { return (struct token){29, value}; }
KEEP struct token infinite_token(void) { return tagged(__builtin_inf()); }
KEEP struct token nan_token(void) { return tagged(__builtin_nan("")); }
KEEP struct token converted_token(const uint64_t *input) { return tagged((double)input[2]); }
KEEP struct token choose_token(const uint64_t *input, int which) {
    struct token t = which ? tagged((double)input[1]) : tagged(-2.0);
    return t;
}
KEEP uint64_t just_kind(double x) { return tagged(x).kind + 1; }
#else
//@outside
struct token tagged(double);
struct token infinite_token(void);
struct token nan_token(void);
struct token converted_token(const uint64_t *);
struct token choose_token(const uint64_t *, int);
uint64_t just_kind(double);
// Compare the bits, not floating-point equality: different NaNs matter.
//@ u64 read_payload u64 u64*
uint64_t read_payload(uint64_t x, uint64_t *p) {
    struct token t = tagged((union payload){.bits=x}.value);
    p[0] = (union payload){.value=t.value}.bits;
    return t.kind;
}
//@ u64 read_constants u64*
uint64_t read_constants(uint64_t *p) {
    struct token a = infinite_token(), b = nan_token();
    p[0] = (union payload){.value=a.value}.bits;
    p[1] = (union payload){.value=b.value}.bits;
    return a.kind + b.kind;
}
//@ u64 read_conversion u64* i32
uint64_t read_conversion(uint64_t *p, int which) {
    struct token a = converted_token(p), b = choose_token(p, which);
    p[0] = (union payload){.value=a.value}.bits;
    p[1] = (union payload){.value=b.value}.bits;
    return a.kind + b.kind + just_kind((double)which);
}
#endif
