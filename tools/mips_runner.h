// O32 calls for roundtrip.py. Share the description, arena and child isolation with arm_runner.c.
#include <setjmp.h>
#if _MIPS_SIM != _ABIO32 || !defined __mips_hard_float
#error The MIPS32 runner requires hard-float O32
#endif

// The first four argument words are in a0..a3. A doubleword starts at an even word,
// even if that skips a3. The compiler provides the 16-byte home area before the stack words.
static struct slot mips_slot(struct kind kind, size_t *whole, size_t *stack) {
    size_t width = kind.bits == 64 ? 8 : 4;
    if (width == 8) *whole = padded(*whole);
    if (*whole < 16) {
        *whole += width;
        return (struct slot){offsetof(struct registers, whole) + *whole - width, width};
    }
    if (width == 8) *stack = padded(*stack);
    *stack += width;
    return (struct slot){offsetof(struct registers, stack) + *stack - width, width};
}

// Up to two leading floating-point arguments use f12/f14 in place of their normal
// words. Name their types in the prototype and let the compiler supply those registers.
union core_words { uint32_t w[4]; uint64_t pair[2]; float s[4]; double d[2]; };
static unsigned leading_float(const struct function *f, unsigned i) {
    return i <= f->arguments && f->kinds[i].class == 'f' ? f->kinds[i].bits : 0;
}
#define O32_TYPES(...) __VA_ARGS__, EIGHT(uint64_t), EIGHT(uint64_t)
#define O32(T, types, ...) ((T (*)(types))function)(__VA_ARGS__, EIGHT_OF(r->stack, 0), EIGHT_OF(r->stack, 8))
#define CALL_AS(T) (first == 32 ? ( \
    second == 32 ? O32(T, O32_TYPES(float, float, uint64_t), a.s[0], a.s[1], a.pair[1]) : \
    second == 64 ? O32(T, O32_TYPES(float, double), a.s[0], a.d[1]) : \
                   O32(T, O32_TYPES(float, uint32_t, uint64_t), a.s[0], a.w[1], a.pair[1])) : \
    first == 64 ? ( \
    second == 32 ? O32(T, O32_TYPES(double, float, uint32_t), a.d[0], a.s[2], a.w[3]) : \
    second == 64 ? O32(T, O32_TYPES(double, double), a.d[0], a.d[1]) : \
                   O32(T, O32_TYPES(double, uint64_t), a.d[0], a.pair[1])) : \
                   O32(T, O32_TYPES(uint64_t, uint64_t), a.pair[0], a.pair[1]))

// An overflow is an observable outcome, not a reason to skip the input. Resume in
// the same child, so we can compare the stores that preceded the exception as well.
static sigjmp_buf overflow;
static void on_overflow(int sig) { siglongjmp(overflow, sig); }
