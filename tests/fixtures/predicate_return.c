// A zero guard must skip the second operation, even when its return value
// would become false anyway. The caller compares the counter as well.
static __attribute__((noinline)) int observe(unsigned *count, int value) {
    *count += 1;
    return value;
}

//@ i32 guarded_observe u32* i32 i32
int guarded_observe(unsigned *count, int first, int second) {
    return first && observe(count, second);
}

//@ i32 eager_observe u32* i32 i32
int eager_observe(unsigned *count, int first, int second) {
    int observed = observe(count, second);
    return first && observed;
}

//@ i32 guarded_read i32* i32
int guarded_read(int *p, int use) {
    const volatile int *q = use ? p : 0;
    return q && *q < 0;
}

//@ i32 either_bit u32*
int either_bit(volatile unsigned *p) {
    return (*p & 1) || (*p & 8);
}

//@ i32 outside_interval f64 f64
int outside_interval(double x, double y) {
    return !(x < y && y < 8.0);
}

//@ i32 predicate_mask i32 i32
int predicate_mask(int a, int b) {
    if (a && b) return -1;
    return 0;
}
