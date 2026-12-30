// The optional write comes after a distinct error, not on its path.
// A reader of an aliased word must see the correct side of the write.
#define KEEP __attribute__((noinline))

//@ i32 save_word i32 u32 u32*
KEEP int save_word(int status, unsigned word, unsigned *out) {
    if (status < 0) return -7;
    if (out) *out = __builtin_bswap32(word);
    return 0;
}

//@ i32 save_unless i32 u32 u32*
KEEP int save_unless(int skip, unsigned word, unsigned *out) {
    if (!skip) *out = word ^ 0x41424344u;
    return 17;
}

//@ u32 save_snapshot u32* u32* u32
KEEP unsigned save_snapshot(unsigned *from, unsigned *out, unsigned enable) {
    unsigned old = *from;
    if (enable) *out = old + 3;
    return old;
}

//@ u32 save_after u32* u32* u32
KEEP unsigned save_after(unsigned *from, unsigned *out, unsigned enable) {
    if (enable) *out = 111;
    return *from;
}

//@ i32 save_or_fail i32 u32*
KEEP int save_or_fail(int enable, unsigned *out) {
    if (!enable) return -5;
    *out = 23;
    return 0;
}

//@ u32 save_volatile u32* u32*
KEEP unsigned save_volatile(volatile unsigned *flag, unsigned *out) {
    if (*flag) *out = 0;
    return 31;
}

// A callback can change both the counter and the word to be returned.
typedef void (*notice)(unsigned *);
KEEP void maybe_notice(unsigned *p, notice cb) {
    if (cb) cb(p);
}

KEEP unsigned notice_after(unsigned *p, notice cb) {
    if (cb) cb(p);
    return *p;
}

static KEEP void count_notice(unsigned *p) { ++*p; }

//@ u32 notice_count u32* u32
KEEP unsigned notice_count(unsigned *p, unsigned present) {
    maybe_notice(p, present & 1 ? count_notice : 0);
    return *p;
}
