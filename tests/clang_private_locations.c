// The private callees take a pointer and a multiplier. Their public
// callers pass a different pointer on the second call.
//@only i386
struct Pair { long left, right; };

static __attribute__((noinline)) long weighted(const struct Pair *p, long k) {
    return p->left * k + p->right;
}

//@ i32 weight_both i32* i32
long weight_both(const struct Pair *x, long k) {
    return weighted(x, k) + weighted(x + 1, k);
}

static __attribute__((noinline)) double scaled(const double *p, long k) {
    return *p * k;
}

//@ f64 scale_both f64* i32
double scale_both(const double *x, long k) {
    return scaled(x, k) + scaled(x + 1, k);
}

static __attribute__((noinline)) long update(struct Pair *p, long k) {
    p->left += k;
    return p->left + p->right;
}

//@ i32 update_both i32* i32
long update_both(struct Pair *x, long k) {
    long first = update(x, k);
    return first - update(x + 1, k + 3);
}
