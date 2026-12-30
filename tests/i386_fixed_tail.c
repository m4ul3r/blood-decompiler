// The callers and consumers can also be compiled as separate translation
// units (-DONLY_CALLERS and -DONLY_CONSUMERS). Calling the same wrappers
// with -DREAD_TAIL makes a lost word observable at the final boundary.
#include <stdint.h>
#define KEEP __attribute__((noinline))

typedef uint32_t U;
struct quad { U first, second, third, last; };
U scalar_part(U, U);
U constant_part(U, U);
U record_part(struct quad);

#ifndef ONLY_CALLERS
KEEP U scalar_part(U a, U b) {
#ifdef READ_TAIL
    return 5 * a + 31 * b;
#else
    return 5 * a;
#endif
}
KEEP U constant_part(U a, U b) {
#ifdef READ_TAIL
    return 17 * a ^ b;
#else
    return 19;
#endif
}
KEEP U record_part(struct quad q) {
    U t = q.first + q.second * 3 + q.third * 11;
#ifdef READ_TAIL
    t ^= q.last * 29;
#endif
    return t;
}
#endif

#ifndef ONLY_CONSUMERS
//@ only i386
//@ u32 scalar_pair u32 u32
KEEP U scalar_pair(U a, U b) { return scalar_part(a, b); }
//@ u32 paired_relay u32 u32
KEEP U paired_relay(U a, U b) { return scalar_pair(a, b); }
//@ u32 second_word u32 u32
KEEP U second_word(U unused, U b) { return constant_part(1, b); }
//@ u32 second_relay u32 u32
KEEP U second_relay(U unused, U b) { return second_word(1, b); }
KEEP U record_copy(struct quad q) { return record_part(q); }
KEEP U record_fields(const struct quad *q) { return record_part(*q); }
//@ u32 record_words u32 u32 u32 u32
KEEP U record_words(U a, U b, U c, U d) { return record_copy((struct quad){a,b,c,d}); }
#endif
