#include <stdint.h>
#include <stdio.h>

#ifdef __SIZEOF_INT128__
// The digits grow backwards. Leave INT64_MIN negative rather than negating it.
__attribute__((noinline)) char *decimal_digits(char *out, int64_t n) {
    char *p = out + 22;
    *p = 0;
    if (n < 0) {
        do {
            *--p = '0' - n % 10;
            n /= 10;
        } while (n);
        *--p = '-';
    } else {
        do {
            *--p = '0' + n % 10;
            n /= 10;
        } while (n);
    }
    return p;
}

// Compare the returned position as well as the digits and terminator.
//@ i32 decimal_start u8* i64
int32_t decimal_start(char *out, int64_t n) {
    return (int32_t)(decimal_digits(out, n) - out);
}

// All three signed guards lower to unsigned comparisons. Both remainder
// stores must remain live without making the inferred dividend unsigned.
//@ i32 signed_mixed_digits i64 u8* i64*
int32_t signed_mixed_digits(int64_t x, volatile uint8_t *out, volatile int64_t *whole) {
    if (x < 0 || x >= 100) out[32] = 1;
    if (x < 0 || x >= 1000) out[33] = 2;
    if (x < 0 || x >= 10000) out[34] = 3;
    int32_t i = 0;
    do {
        out[i] = x % 10;
        whole[i++] = x % 10;
        x /= 10;
    } while (x);
    return i;
}

//@ i32 decimal_zone u8* i32
int32_t decimal_zone(char *out, int32_t seconds) {
    int hours = seconds / 3600;
    int at = sprintf(out, "%c%02d", seconds < 0 ? '-' : '+', hours < 0 ? -hours : hours);
    int offset = seconds % 3600;
    if (offset) {
        unsigned rest = offset < 0 ? -offset : offset;
        unsigned minutes = rest / 60;
        out[at++] = ':';
        out[at++] = '0' + minutes / 10;
        out[at++] = '0' + minutes % 10;
        if (rest % 60) {
            out[at++] = ':';
            out[at++] = '0' + rest % 60 / 10;
            out[at++] = '0' + rest % 10;
        }
        out[at] = 0;
    }
    return at;
}

// This multiplier is one too small: at x == 10 the quotient is zero.
//@ i64 nearly_a_tenth i64
int64_t nearly_a_tenth(int64_t x) {
    __int128 product = (__int128)x * INT64_C(0x6666666666666666);
    return (int64_t)(product >> 66) - (x >> 63);
}
#endif
