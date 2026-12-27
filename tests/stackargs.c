// What calls pass on the stack, and calls that pass nothing there although the callee looks, for
// tools/roundtrip.py: see roundtrip.c for what the `//@` lines mean.
#include <stdarg.h>
#include <stdint.h>
#include <string.h>

typedef uint8_t u8; typedef uint16_t u16; typedef uint32_t u32; typedef uint64_t u64;
#define KEEP __attribute__((noinline))

// A function that asks where its frame begins takes the address of its first argument on the stack, as one with
// a structure there does. None of its callers passes anything on the stack.
static KEEP long low_bits(const void *p, long a) { return ((u64)p & 7) * 1000 + a; }
static KEEP long frame_start(long a) { return low_bits(__builtin_dwarf_cfa(), a * 3 + 1); }
//@ long asks_for_frame long long
KEEP long asks_for_frame(long a, long b) { long first = frame_start(a); return first * 5 - frame_start(b ^ first); }
// The same from a caller that has variables on its stack, some of which it gives away.
static KEEP void fill(long *v, long a) { for (int i = 0; i < 6; i++) v[i] = a * (i + 2) + i; }
//@ long asks_with_locals long i32
KEEP long asks_with_locals(long a, int k) {
    long v[6];
    fill(v, a);
    long first = frame_start(v[k & 3]);
    v[(k >> 2) & 3] ^= first;
    fill(v + 2, first);
    return frame_start(v[1] + v[5]) + v[k & 3] * 7;
}
// And in a loop, with a call before it that does take words on the stack.
static KEEP long nine(long a, long b, long c, long d, long e, long f, long g, long h, long i) { return a - b * 2 + c * 3 - d * 5 + e * 7 - f * 11 + g * 13 - h * 17 + i * 19; }
//@ long asks_after_words long long i32
KEEP long asks_after_words(long a, long b, int n) {
    long sum = 0;
    for (int i = 0; i < (n & 7) + 1; i++) sum = sum * 3 + nine(a, b, i, sum, a ^ b, 6, a + i, b - i, sum ^ i) + frame_start(sum + i);
    return sum;
}

// Twelve arguments through a pointer: nothing says how many there are but what the caller stores.
static KEEP long twelve(long a, long b, long c, long d, long e, long f, long g, long h, long i, long j, long k, long l) {
    return a + b * 2 + c * 3 + d * 5 + e * 7 + f * 11 + g * 13 + h * 17 + i * 19 + j * 23 + k * 29 + l * 31;
}
static long (*volatile with_twelve)(long, long, long, long, long, long, long, long, long, long, long, long) = twelve;
//@ long many_through_pointer long long i32
KEEP long many_through_pointer(long a, long b, int k) { return with_twelve(a, b, k, a ^ b, a + b, a - b, a * 3, b * 5, k + 1, a ^ k, b ^ k, 12) + with_twelve(1, 2, 3, 4, 5, 6, b, a, k, 10, a, b); }
// The words for the call are stored on two paths that meet before it.
//@ long stored_before_branch long long i32
KEEP long stored_before_branch(long a, long b, int k) {
    long x = a, y = b;
    if (k & 1) { x = a * b; y = a - k; }
    return with_twelve(1, 2, 3, 4, 5, 6, k & 2 ? x : y, k & 4 ? y : a, x, y, x ^ y, k);
}

// A structure of more than 16 bytes by value, through a pointer.
struct three { long a, b, c; };
struct five { long v[5]; };
struct forty { long v[40]; };
static KEEP long takes_three(struct three s, long k) { return s.a * 3 + s.b * 5 - s.c * 7 + k; }
static KEEP long takes_five(long k, struct five s, struct three t) { return k + s.v[0] + s.v[1] * 2 + s.v[2] * 3 + s.v[3] * 5 + s.v[4] * 7 - t.a - t.b * 11 - t.c * 13; }
static KEEP long takes_forty(struct forty s, long k) { return k + s.v[0] + s.v[1] * 3 + s.v[7] * 5 + s.v[19] * 7 + s.v[38] * 11 + s.v[39] * 13; }
static long (*volatile with_three)(struct three, long) = takes_three;
static long (*volatile with_five)(long, struct five, struct three) = takes_five;
static long (*volatile with_forty)(struct forty, long) = takes_forty;
//@ long three_words_by_value long long i32
KEEP long three_words_by_value(long a, long b, int k) { struct three s = { a, b, k }, t = { b ^ k, a + 1, a * b }; return with_three(s, k) * 3 + with_three(t, a); }
//@ long two_structures long* long
KEEP long two_structures(const long *p, long a) {
    struct five s;
    struct three t = { a, p[5], p[6] ^ a };
    memcpy(&s, p, sizeof s);
    s.v[2] += a;
    return with_five(a, s, t) + with_five(p[7], s, t);
}
//@ long forty_words_by_value long* long
KEEP long forty_words_by_value(const long *p, long a) {
    struct forty s;
    for (int i = 0; i < 40; i++) s.v[i] = p[i & 7] * (i + 1) + a;
    return with_forty(s, a) ^ with_forty(s, p[3]);
}

// Calls below an array whose size only shows when the function runs.
//@ long words_after_alloca long* i32 long
KEEP long words_after_alloca(const long *p, int n, long a) {
    int count = (n & 15) + 4;
    long *v = __builtin_alloca(count * sizeof *v);
    for (int i = 0; i < count; i++) v[i] = p[i & 7] + a * i;
    long sum = with_twelve(v[0], v[1], v[2], v[3], a, count, v[count - 1], v[count - 2], v[count - 3], a ^ v[1], 11, v[count - 4]);
    struct three s = { v[2], sum, v[count - 1] };
    return sum + with_three(s, v[1]);
}
// There, nothing says where the words for the call would be, so nothing shows that there are none.
//@ long asks_after_alloca long* i32 long
KEEP long asks_after_alloca(const long *p, int n, long a) {
    int count = (n & 15) + 2;
    long *v = __builtin_alloca(count * sizeof *v);
    for (int i = 0; i < count; i++) v[i] = p[i & 7] ^ (a + i);
    return frame_start(v[1]) + v[count - 1];
}
// The function only stores and loads at fixed places, so none of them shows where the array starts.
//@ long fixed_places i32 long
KEEP long fixed_places(int n, long a) {
    volatile long *v = __builtin_alloca(((n & 15) + 8) * 8);
    v[0] = a; v[1] = a * 3; v[2] = n; v[5] = a ^ n;
    long s = with_twelve(1, 2, 3, 4, 5, 6, 7, 8, a, n, a + n, a - n);
    return s + v[0] + v[1] * 2 + v[2] * 3 + v[5];
}
// The compiler stores a zero at the start of the array to make sure that the memory is there, and another one for the call.
//@ long zero_after_alloca i32 long
KEEP long zero_after_alloca(int n, long a) {
    int count = (n & 15) + 4;
    long *v = __builtin_alloca(count * sizeof *v);
    long s = with_twelve(count, a, 3, 4, 5, 6, 7, 8, 0, a, 0, n);
    for (int i = 0; i < count; i++) v[i] = s + i;
    return v[0] ^ v[count - 1];
}

// Compilers copy the end of such structures with a store that overlaps the one before.
struct cell { int v[7]; };
static KEEP long takes_cell(struct cell s, long k) { return s.v[0] + s.v[1] * 3L + s.v[3] * 5L + s.v[4] * 7L + s.v[6] * 11L + k; }
static long (*volatile with_cell)(struct cell, long) = takes_cell;
//@ long cell_by_value i32* long
KEEP long cell_by_value(const int *p, long a) { return with_cell(*(const struct cell *)p, a) ^ with_cell(*(const struct cell *)(p + 1), 5); }
struct odd { unsigned char v[23]; };
static KEEP long takes_odd(struct odd s, long k) { return s.v[0] + s.v[8] * 3 + s.v[15] * 5 + s.v[16] * 7 + s.v[21] * 11 + s.v[22] * 13 + k; }
static long (*volatile with_odd)(struct odd, long) = takes_odd;
//@ long odd_by_value u8* long
KEEP long odd_by_value(const unsigned char *p, long a) { return with_odd(*(const struct odd *)p, a) * 3 ^ with_odd(*(const struct odd *)(p + 7), 5); }
// The result goes on as it is, and no register for numbers is in use.
static KEEP long takes_both(struct three s, struct cell t, struct three u) { return s.a + s.c * 3 + t.v[0] * 5L + t.v[6] * 7L + u.a * 11 + u.c * 13; }
static long (*volatile with_both)(struct three, struct cell, struct three) = takes_both;
//@ long both_by_value long* long
KEEP long both_by_value(const long *p, long a) { struct three s = { a, p[1], p[2] ^ a }; return with_both(s, *(const struct cell *)(p + 3), s); }

// Two calls that take different sizes from the same place.
static KEEP long takes_long_last(long a, long b, long c, long d, long e, long f, long g, long h, long i) { return a + b * 2 + c * 3 + d * 5 + e * 7 + f * 11 + g * 13 + h * 17 + i * 19; }
static KEEP long takes_int_last(long a, long b, long c, long d, long e, long f, long g, long h, int i) { return a - b * 2 + c * 3 - d * 5 + e * 7 - f * 11 + g * 13 - h * 17 + i * 19L; }
static long (*volatile with_long_last)(long, long, long, long, long, long, long, long, long) = takes_long_last;
static long (*volatile with_int_last)(long, long, long, long, long, long, long, long, int) = takes_int_last;
//@ long sizes_in_one_place long i32
KEEP long sizes_in_one_place(long a, int b) { long first = with_long_last(a, b, 1, 2, 3, 4, 5, 6, a ^ b); return first ^ with_int_last(b, a, 1, 2, 3, 4, 5, 6, b); }

// Places that nothing is stored in: a member that is not set, and one that aligns what comes next.
static KEEP long takes_unset(struct three s, long k) { return s.a + s.c * 3 + k; }
static long (*volatile with_unset)(struct three, long) = takes_unset;
//@ long member_not_set long long
KEEP long member_not_set(long a, long b) { struct three s; s.a = a * 3; s.c = a ^ b; return with_unset(s, b) + 1; }
#ifdef __SIZEOF_INT128__
static KEEP long takes_aligned(long a, long b, long c, long d, long e, long f, long g, __int128 h, long i) { return a + b * 2 + c * 3 + d * 5 + e * 7 + f * 11 + g * 13 + (long)h * 17 + (long)(h >> 64) * 19 + i * 23; }
static long (*volatile with_aligned)(long, long, long, long, long, long, long, __int128, long) = takes_aligned;
//@ long aligned_on_stack long long
KEEP long aligned_on_stack(long a, long b) { return with_aligned(a, b, 3, 4, 5, 6, a ^ b, (__int128)a * b, b - a) + 1; }
#endif

// Clang copies these through a register that has the address of their place, which is part of the frame.
struct six { long v[6]; } __attribute__((aligned(16)));
static KEEP long takes_six(struct six s, long k, struct six t) { return s.v[0] + s.v[1] * 3 + s.v[5] * 5 + k * 7 + t.v[0] * 11 + t.v[4] * 13; }
static long (*volatile with_six)(struct six, long, struct six) = takes_six;
//@wrong six_by_value arm32 clang -O[23].* #459
//@ long six_by_value long* long
KEEP long six_by_value(const long *p, long a) {
    struct six s, t;
    for (int i = 0; i < 6; i++) { s.v[i] = p[i] ^ a; t.v[i] = p[i] + i; }
    long first = with_six(s, a, t);
    return first ^ with_six(t, first, s);
}
