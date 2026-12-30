// The digits grow backwards. Keep the dividend negative for INT64_MIN.
#include <stdint.h>
#include <stdio.h>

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

// Compare the returned position as well as every byte of the buffer.
//@ i32 decimal_start u8* i64
int32_t decimal_start(char *out, int64_t n) {
    return (int32_t)(decimal_digits(out, n) - out);
}

//@ i32 zone_digits u8* i32
int32_t zone_digits(char *out, int32_t seconds) {
    int hours = seconds / 3600;
    int at = sprintf(out, "%c%02d", seconds < 0 ? '-' : '+', hours < 0 ? -hours : hours);
    int left = seconds % 3600;
    if (left) {
        unsigned rest = left < 0 ? -left : left;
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

#ifdef __SIZEOF_INT128__
// One less than the signed decimal multiplier: already different at 10.
//@ i64 almost_tenth i64
int64_t almost_tenth(int64_t n) {
    __int128 product = (__int128)n * INT64_C(0x6666666666666666);
    return (int64_t)(product >> 66) - (n >> 63);
}
#endif
