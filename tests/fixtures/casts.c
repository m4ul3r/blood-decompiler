// Values that are narrower than the registers they are in, for tools/roundtrip.py. The readable output writes
// fewer casts for these than the code has narrow instructions. See roundtrip.c for what the `//@` lines mean.
#include <stdint.h>
#include <stdarg.h>
#include <stdio.h>

#define APART __attribute__((noinline))

// One bit of the low byte of a sum that is also used whole.
//@ long bit_of_sum long long i32
long bit_of_sum(long a, long b, int n) { long d = a - b + (long)n * 16 + 16; if (d & 0x10) return d >> 4; return d + 3; }
//@ long bits_of_sums long long long*
long bits_of_sums(long a, long b, long *out) { long s = a * 5 + b; long t = s - a + 7; out[0] = s; out[1] = t; return (s & 0x80 ? 3 : 5) + (t & 0x4000 ? 7 : 11) + ((unsigned char)s > (unsigned char)t); }
// The same where the whole sum goes around a loop: the narrow copy must not move the next value before the last use.
//@ long bytes_of_counter u8* long
long bytes_of_counter(unsigned char *out, long from) { long i = from; for (int k = 0; k < 9; k++) { out[k] = (unsigned char)(i * 3 + 1); i = i * 3 + 1; } return i; }

// Arithmetic below `int`, where only the last result is cut.
//@ i32 small_sums i32 i32 i32
int small_sums(int a, int b, int c) { signed char x = (signed char)(a * 16 + b - c + 16); short y = (short)(x * 300 - (short)b * 7 + c); unsigned char z = (unsigned char)(~(y ^ a) | (b & 0x55)); return x + (y >> 2) + z / 3 + ((signed char)(a + b) < (signed char)(c - 1)) + ((unsigned short)(a - b) > 40000); }
//@ i32 small_products i32 i32 i32
int small_products(int a, int b, int c) { unsigned short p = (unsigned short)((unsigned short)(a * b) * (unsigned short)(b * c + 1)); signed char q = (signed char)((signed char)(a + c) * (signed char)(b - 3)); return p % 1000 + (q << 3) + (unsigned char)(-(signed char)(p + q)); }
//@ long small_stores u8* i32 i32
long small_stores(unsigned char *out, int a, int b) { out[0] = (unsigned char)(a + b * 3 - 1); out[1] = (unsigned char)((a ^ b) + (a >> 3)); ((short *)out)[2] = (short)(a * b - 77); return (signed char)out[0] + ((short *)out)[2]; }

// The cut sum where C would look above its type: an index, the count of a shift, a number with a point, a division.
//@ long sums_in_use long long i32
long sums_in_use(long a, long b, int c) {
    static const short table[256] = { 5, -9, 300, 77, [100] = 41, [200] = -3000, [255] = 12 };
    unsigned char at = (unsigned char)((a + b) * 3 - c); signed char by = (signed char)((a ^ b) + c); short part = (short)(a * b * c + 9);
    return table[at] + (c << (by & 31)) + (long)((double)part * 0.5) + part / 7 + (by >> 3) + (at < part) + -by;
}
// The whole sum is on another path than the cut, and memory changes between the two.
//@ long sums_apart long* long i32
long sums_apart(long *p, long a, int c) {
    long r = 0, first = p[0];
    if (c & 1) { p[0] = a + 5; r = (signed char)(first * 5 + a - p[1]) >> 1; } else { r = first * 5 + a - p[1]; p[1] = r; }
    if (c & 2) r += (p[0] * 5 + a - p[1]) >> 7;
    return r + ((unsigned char)(first * 5 + a - p[1]) > 100) + (short)(p[0] * 5 + a - p[1]);
}

// The test of a loop cuts a sum from before it, and the loop changes what that was made of: a parameter, or memory.
//@ u32 cut_in_loop u32 u32 u8*
unsigned cut_in_loop(unsigned seed, unsigned key, unsigned char *p) {
    unsigned sum = seed * 5 + key * 3 + 7, c; int i = 300;
    *(unsigned *)(p + 16) = sum;
    do { seed = seed * 1103515245 + 12345; c = p[seed >> 28]; p[seed >> 28] = c ^ i; i--; } while (i != (unsigned char)sum);
    return c;
}
//@ i32 cut_of_memory long long u8*
int cut_of_memory(long x, long y, unsigned char *p) {
    long whole = p[0] * y + x * 3; int n = 0, s = 0;
    *(long *)(p + 16) = whole;
    do { p[n & 15] += 9; s += p[(n + 1) & 15]; n++; } while (n < 3 || ((signed char)whole > s && n < 40));
    return n;
}

// Arguments that the declaration of the callee cuts or widens.
APART int takes_small(short a, unsigned char b, int c) { return a * 3 + b - c; }
//@ i32 cut_arguments long long long
int cut_arguments(long a, long b, long c) { return takes_small((short)(a + b), (unsigned char)(b * 3), (int)(c >> 4)) + takes_small((short)a, (unsigned char)b, (int)c); }
#ifdef __SIZEOF_INT128__
//@ ulong turned ulong ulong i32
unsigned long turned(unsigned long a, unsigned long b, int n) { long x = (long)(a ^ b); unsigned low = (unsigned)(a + (unsigned long)n); return ((unsigned long)x << 13 | (unsigned long)x >> 51) + (low << 7 | low >> 25) + (unsigned long)(((unsigned __int128)(unsigned long)x * b) >> 64); }
#endif

// What a format of the C library reads as an `int`, behind the named parameters.
//@ i32 printed u8* i32 u32 long i8
int printed(char *out, int a, unsigned b, long c, signed char d) { return snprintf(out, 60, "%d %u %c %x %ld %hd %5d", a, b, (d & 31) + 64, (unsigned)c, c, (short)(a + 1), 77); }
// The same for a function of the program, of which nothing says what it reads.
APART long take(const char *format, ...) {
    va_list ap; va_start(ap, format); long s = 0;
    for (; *format; format++) {
        if (*format != '%') continue;
        format++;
        if (*format == 'l') { s = s * 31 + va_arg(ap, long); format++; }
        else if (*format == 'u' || *format == 'x') s = s * 31 + va_arg(ap, unsigned);
        else s = s * 31 + va_arg(ap, int);
    }
    va_end(ap);
    return s;
}
//@ long narrow_rest i32 u32 long i8
long narrow_rest(int a, unsigned b, long c, signed char d) { return take("%d %u %ld %c %x %d", a, b, c, d, (unsigned)c, 77) + take("%ld %d", (long)a, a + (int)c); }
// This one reads a word for `%d`, as no `printf` does. The caller widens its numbers for it, and an `int` in their
// place would leave the upper half of the register open.
APART long take_words(const char *format, ...) {
    va_list ap; va_start(ap, format); long s = 0;
    for (; *format; format++) if (*format == '%') s = s * 31 + va_arg(ap, long);
    va_end(ap);
    return s;
}
//@ long wide_rest i32 u32 long
long wide_rest(int a, unsigned b, long c) { return take_words("%d %d %d %d %d", (long)a, (long)b, c, (long)(a + 1), (long)(unsigned)(c >> 3)); }

// Numbers with their highest bit set, which the output writes as their bits. C reads `0x811c9dc5` as a number without a
// sign, so what depends on the sign needs a cast there: an order, a case, a division, and a wider parameter.
//@ i32 bits_in_order i32 i32 i64
int bits_in_order(int x, int y, long long z) {
    return (x < (int)0x811c9dc5) + (y <= (int)0x80000000) * 2 + (x > (int)0xfeedface) * 4 + (x == (int)0xdeadbeef) * 8 + (y != (int)0x9e3779b9) * 16
        + (z < (long long)0xcbf29ce484222325) * 32 + (z >= (long long)0x8000000000000003) * 64 + (z == (long long)0x9e3779b97f4a7c15) * 128;
}
// Each of the eight numbers is a case, or none.
//@ i32 bits_as_cases i32
int bits_as_cases(int x) {
    switch ((int)((x & 7) * 0x24924925u + 0x811c9dc5u)) {
    case (int)0x811c9dc5: return 11;
    case (int)0xa5aee6ea: return 12;
    case (int)0xca41300f: return 13;
    case (int)0xeed37934: return 14;
    case 0x1365c259: return 15;
    case 0x37f80b7e: return 16;
    case (int)0x811c9dc8: return 17;
    }
    return x;
}
APART long long takes_bits(int a, long long b, unsigned c) { return a / 3 + b / 5 + c / 7; }
//@ i64 passes_bits i32
long long passes_bits(int x) { return takes_bits((int)0x9e3779b9, (long long)0x9e3779b97f4a7c15, 0x811c9dc5u) + takes_bits(x, x, (unsigned)0xfeedface); }
//@ i64 bits_in_tables i32
long long bits_in_tables(int k) {
    static const int words[8] = { 0, 0x77073096, (int)0xee0e612c, (int)0x990951ba, 0x076dc419, 0x706af48f, (int)0xe963a535, (int)0x9e6495a3 };
    static const long long wide[4] = { 1, (long long)0x8000000000000000, (long long)0xcbf29ce484222325, -5 };
    return words[k & 7] / 16 + wide[(k >> 3) & 3] / 3;
}
