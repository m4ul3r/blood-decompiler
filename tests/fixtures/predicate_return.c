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

// Several tests in a row, with calls and reads between them that only happen if the ones before let them.
//@ i32 row_of_tests u32* i32 i32
int row_of_tests(unsigned *count, int first, int second) {
    if (first) return 0;
    if (observe(count, second)) return 0;
    if (second == 1) return 1;
    return observe(count, first + 1) == 9;
}

//@ i32 one_of_three i32
int one_of_three(int x) { return x == 4 || x == 32 || x == 7; }

//@ i32 separate_returns i32
int separate_returns(int x) { if (x == 4) return 1; if (x == 32) return 1; return 0; }

//@ i32 reads_between i32* i32
int reads_between(int *p, int x) {
    int before = p[0];
    if (x & 1) return 0;
    if (p[1] == 0) return 1;
    return before == p[2];
}

//@ i32 changes_between i32* i32
int changes_between(int *p, int x) {
    int before = p[0];
    if (observe((unsigned *)p, x) == 3) return 0;
    if (before == 5) return 1;
    return p[0] == x;
}

//@ i32 known_result i32 i32
int known_result(int a, int b) {
    if (a) return 0;
    if (b == 1) return b;
    if (b != 9) return a;
    return 1;
}
