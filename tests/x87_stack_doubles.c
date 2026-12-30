// Independent translation units can call these entries using the ordinary i386 ABI.
// The numbers and all integers after them still occupy the original stack words.
#define KEEP __attribute__((noinline))

#ifndef ONLY_CALLERS
KEEP double default_value(int *seen, int flag, double fallback) {
    volatile double saved = fallback;
    *seen = flag;
    return flag ? *seen : saved;
}

KEEP void set_three(double *dst, double x, double y, double z) {
    dst[0] = x;
    dst[1] = y;
    dst[2] = z;
}

//@only i386
//@ f64 separated_values f64 i32 f64 i32
KEEP double separated_values(double x, int scale, double y, int tail) {
    return (x * scale + y) - tail;
}

//@ f64 between_words i32 f64 i32
KEEP double between_words(int a, double y, int tail) {
    return y * a - tail;
}

//@ f64 adjacent_values f64 f64 i32
KEEP double adjacent_values(double x, double y, int tail) {
    return x * y + tail;
}

//@ f64 spilled_value f64 i32
KEEP double spilled_value(double x, int tail) {
    volatile double narrow = x + 0x1p53;
    return (narrow - 0x1p53) + tail;
}

//@ f64 extended_value f64 i32
KEEP double extended_value(double x, int tail) {
    return ((long double)x + 0x1p53L - 0x1p53L) + tail;
}

KEEP int callback_value(int (*send)(double), double x) {
    volatile double narrow = x;
    return send(narrow);
}
#endif

#ifndef ONLY_CONSUMERS
extern void set_three(double *, double, double, double);
KEEP void build_three(double *dst, const double *in) {
    set_three(dst, in[0] + 1.0, in[1] - 2.0, in[2] * 3.0);
}
KEEP void make_identity(double *dst) { set_three(dst, 1., 0., 0.); }
#endif
