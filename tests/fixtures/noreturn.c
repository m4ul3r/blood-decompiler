// Callees that could be taken to never come back although they do: functions of the program with the name of one
// that ends the program in the C library, and code that runs into the function behind it. And callers of functions
// that really do not come back.
#include <stdint.h>
typedef int64_t i64;
#define KEEP __attribute__((noinline))
void abort(void) __attribute__((noreturn));
void exit(int) __attribute__((noreturn));

// What the program's own functions count. The C library has functions with their names, which neither version may call.
static i64 errors;

KEEP void err(int code, const char *message) { errors += code + message[0]; }
//@ i64 after_err i64 i64
KEEP i64 after_err(i64 a, i64 b) {
    if (a < 0) { err(1, "negative"); a = errors - a; }
    return a * 3 + b;
}

KEEP void errx(int code, const char *message) { errors ^= code * message[1]; }
//@ i64 after_errx i64 i64
KEEP i64 after_errx(i64 a, i64 b) {
    for (i64 i = 0; i < (b & 3); i++) errx((int)i + 2, "again");
    return errors + a;
}

KEEP i64 pthread_exit(i64 a) { return errors + (a ^ 0x55); }
//@ i64 after_thread i64 i64
KEEP i64 after_thread(i64 a, i64 b) { return a < b ? pthread_exit(a) * 7 - b : b - errors; }

// `error(status, ...)` of the C library ends the program if `status` is not 0.
KEEP void error(int status, i64 *where) { errors += status; *where += errors; }
//@ i64 after_error i64 i64*
KEEP i64 after_error(i64 a, i64 *where) {
    error(2, where);
    return where[0] * a + where[1] - errors;
}

// One symbol that runs into the next, as hand-written libraries have it: `add_slow` goes on in `add_fast`, and
// `twice_more` in `twice`, with filler between them that belongs to neither.
#if defined(__x86_64__)
__asm__(".text\n.globl add_slow\n.type add_slow,%function\nadd_slow:\n lea 1(%rdi),%rdi\n.size add_slow,.-add_slow\n"
        ".globl add_fast\n.type add_fast,%function\nadd_fast:\n lea (%rdi,%rsi),%rax\n ret\n.size add_fast,.-add_fast\n"
        ".globl twice_more\n.type twice_more,%function\ntwice_more:\n add %rsi,%rdi\n.size twice_more,.-twice_more\n .p2align 5\n"
        ".globl twice\n.type twice,%function\ntwice:\n lea (%rdi,%rdi),%rax\n ret\n.size twice,.-twice\n");
#elif defined(__aarch64__)
__asm__(".text\n.globl add_slow\n.type add_slow,%function\nadd_slow:\n add x0, x0, #1\n.size add_slow,.-add_slow\n"
        ".globl add_fast\n.type add_fast,%function\nadd_fast:\n add x0, x0, x1\n ret\n.size add_fast,.-add_fast\n"
        ".globl twice_more\n.type twice_more,%function\ntwice_more:\n add x0, x0, x1\n.size twice_more,.-twice_more\n .p2align 5\n"
        ".globl twice\n.type twice,%function\ntwice:\n add x0, x0, x0\n ret\n.size twice,.-twice\n");
#elif defined(__arm__)
#ifdef __thumb__
#define MODE ".thumb\n"
#else
#define MODE ".arm\n"
#endif
__asm__(".text\n.syntax unified\n.p2align 2\n" MODE ".globl add_slow\n.type add_slow,%function\nadd_slow:\n adds r0, r0, #1\n adc r1, r1, #0\n.size add_slow,.-add_slow\n"
        ".globl add_fast\n.type add_fast,%function\nadd_fast:\n adds r0, r0, r2\n adc r1, r1, r3\n bx lr\n.size add_fast,.-add_fast\n .p2align 2\n"
        ".globl twice_more\n.type twice_more,%function\ntwice_more:\n adds r0, r0, r2\n adc r1, r1, r3\n.size twice_more,.-twice_more\n .p2align 5\n"
        ".globl twice\n.type twice,%function\ntwice:\n adds r0, r0, r0\n adc r1, r1, r1\n bx lr\n.size twice,.-twice\n");
#else
KEEP i64 add_fast(i64 a, i64 b) { return a + b; }
KEEP i64 add_slow(i64 a, i64 b) { return add_fast(a + 1, b); }
KEEP i64 twice(i64 a) { return a + a; }
KEEP i64 twice_more(i64 a, i64 b) { return twice(a + b); }
#endif
i64 add_slow(i64 a, i64 b);
i64 add_fast(i64 a, i64 b);
i64 twice(i64 a);
i64 twice_more(i64 a, i64 b);
//@ i64 uses_slow i64 i64 i64
KEEP i64 uses_slow(i64 a, i64 b, i64 c) { return add_slow(a, b) * 3 + c; }
//@ i64 uses_fast i64 i64 i64
KEEP i64 uses_fast(i64 a, i64 b, i64 c) { return add_fast(a, b) * 3 + c; }

//@ i64 uses_twice i64 i64 i64
KEEP i64 uses_twice(i64 a, i64 b, i64 c) { return twice_more(a, b) * 5 - twice(c); }

// What really ends the program still does: the C library's functions, and one of the program that only calls them.
//@ i64 after_abort i64 i64
KEEP i64 after_abort(i64 a, i64 b) {
    if (a == b + 1 && b == 0x1234567) abort();
    return a * 5 - b;
}
//@ i64 after_exit i64 i64
KEEP i64 after_exit(i64 a, i64 b) {
    i64 sum = 0;
    for (i64 i = 0; i < (a & 7); i++) { if (b == 0x7654321 + i && a == 3) exit(3); sum += b ^ i; }
    return sum;
}
KEEP void fail(i64 code) { errors = code; abort(); }
//@ i64 after_fail i64 i64
KEEP i64 after_fail(i64 a, i64 b) {
    if (a == 0x2345678 && b == a) fail(a);
    return (a ^ b) + 9;
}

// The failure path can be a tail jump. The normal paths keep the result even though they test it.
volatile int32_t never_set;
KEEP int32_t gives_up(int32_t code) { for (;;) { if (never_set == code) abort(); } }
KEEP int32_t third(int32_t a) { return a / 3; }
//@ i32 checked_third i32
KEEP int32_t checked_third(int32_t a) {
    int32_t r = third(a);
    if (r < 0 && never_set) return gives_up(a);
    return r;
}

//@only arm32
#ifdef __arm__
// Unlike checked_third, this caller really needs the original upper half in r1.
KEEP uint64_t give_up_pair(int32_t code) { return gives_up(code); }
//@ u64 checked_half u64
KEEP uint64_t checked_half(uint64_t a) {
    int32_t r = third((int32_t)a);
    if (r < 0 && never_set) return give_up_pair((int32_t)a);
    return (a & (UINT64_MAX << 32)) | (uint32_t)r;
}
#endif
