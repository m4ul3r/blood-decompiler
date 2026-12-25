// Values that a caller keeps in registers which a call may change, because the compiler saw the callee and
// knows that it leaves them alone (GCC's -fipa-ra), for tools/roundtrip.py: see roundtrip.c for what the
// `//@` lines mean.
#include <stdint.h>

typedef int64_t i64; typedef uint64_t u64;
#define KEEP __attribute__((noinline))

static i64 table[16];
static double numbers[4] = { 0.5, 1.25, -3.0, 7.0 };

// Writes a few registers only. `c ^ d` and `c - d` stay where they are across the call.
static KEEP i64 bump(i64 k) { return table[k & 15] += k; }
//@ i64 keeps_across_call i64 i64 i64 i64
KEEP i64 keeps_across_call(i64 a, i64 b, i64 c, i64 d) {
    i64 x = a * b + 3, y = c ^ d;
    i64 r = bump(a);
    return r + x * 7 + y + (c - d) * 5;
}

// The same through a function that only calls that one, twice.
static KEEP i64 bump_twice(i64 k) { return bump(k) + bump(k + 1); }
//@ i64 keeps_across_two i64 i64 i64 i64
KEEP i64 keeps_across_two(i64 a, i64 b, i64 c, i64 d) {
    i64 x = a * b + 3, y = c ^ d;
    i64 r = bump_twice(a);
    return r + x * 7 + y + (c - d) * 5;
}

// And through one that ends by jumping to it.
static KEEP i64 bump_next(i64 k) { return bump(k + 1); }
//@ i64 keeps_across_jump i64 i64 i64 i64
KEEP i64 keeps_across_jump(i64 a, i64 b, i64 c, i64 d) {
    i64 x = a * b + 3, y = c ^ d;
    i64 r = bump_next(a);
    return r + x * 7 + y + (c - d) * 5;
}

// A callee with a loop, and a caller that calls it in a loop of its own.
static KEEP i64 fold(const int32_t *p, i64 n) { i64 s = 0; for (i64 i = 0; i < n; i++) s = s * 31 + p[i]; return s; }
//@ i64 keeps_in_loop i32* i64 i64 i64
KEEP i64 keeps_in_loop(const int32_t *p, i64 a, i64 b, i64 c) {
    i64 s = 0;
    for (i64 i = 1; i < 5; i++) s += fold(p, i) * (a + i) ^ (b - c);
    return s + a * b - c;
}

// Two functions that call each other.
static KEEP i64 odd_steps(u64 n);
static KEEP i64 even_steps(u64 n) { return n == 0 ? 0 : 1 + odd_steps(n - 1); }
static KEEP i64 odd_steps(u64 n) { return n == 0 ? 0 : 2 + even_steps(n - 1); }
//@ i64 keeps_across_circle u64 i64 i64 i64
KEEP i64 keeps_across_circle(u64 n, i64 a, i64 b, i64 c) {
    i64 x = a * 5 - b, y = b ^ c;
    return even_steps(n & 15) * x + y - c;
}

// Numbers stay in vector registers.
static KEEP double scale(double v) { return v * 1.5; }
//@ f64 keeps_number f64 f64 f64
KEEP double keeps_number(double a, double b, double c) {
    double x = b * c;
    return scale(a) + x + b - c;
}

// A callee that returns nothing leaves the register for results alone, too.
static KEEP void count(i64 k) { table[k & 15]++; }
//@ i64 keeps_result i64 i64 i64
KEEP i64 keeps_result(i64 a, i64 b, i64 c) {
    i64 x = a * b - c;
    count(a);
    count(b);
    return x + table[c & 15];
}

// One that returns a number leaves the general registers alone, and the other way round.
static KEEP double pick(i64 k) { return numbers[k & 3]; }
static KEEP i64 near(double v) { table[3] += 1; return (i64)(v * 4.0) + table[3]; }
//@ f64 keeps_both_kinds i64 i64 f64 f64
KEEP double keeps_both_kinds(i64 a, i64 b, double v, double w) {
    i64 x = a * 3 + b;
    double y = v * w - 2.0;
    double p = pick(a);
    i64 q = near(v + p);
    return p * (double)x + y * (double)q + w - (double)b;
}

// A callee with a `switch` writes no more than its cases do.
static KEEP i64 choose(i64 k, i64 v) {
    switch (k & 7) {
    case 0: return v + 1;
    case 1: return v * 3;
    case 2: return v ^ 0x55;
    case 3: return -v;
    case 4: return v >> 3;
    case 5: return v << 2;
    case 6: return v & 0xff0;
    default: return table[v & 15];
    }
}
//@ i64 keeps_across_switch i64 i64 i64 i64
KEEP i64 keeps_across_switch(i64 a, i64 b, i64 c, i64 d) {
    i64 x = a * b + 3, y = c ^ d;
    i64 r = choose(a, b);
    return r + x * 7 + y + (c - d) * 5;
}

// All six arguments stay where they arrived, across four calls.
static KEEP void poke(i64 k) { table[k & 15] ^= k; }
//@ i64 keeps_many i64 i64 i64 i64 i64 i64
KEEP i64 keeps_many(i64 a, i64 b, i64 c, i64 d, i64 e, i64 f) {
    poke(a);
    poke(b + c);
    i64 s = a * 3 + b * 5 + c * 7 + d * 11 + e * 13 + f * 17;
    poke(d ^ e);
    poke(f);
    return s + table[a & 15] + (a ^ b ^ c ^ d ^ e ^ f);
}

// Both halves of a vector register.
typedef int32_t four __attribute__((vector_size(16)));
//@ i64 keeps_vector i32* i64
KEEP i64 keeps_vector(const int32_t *p, i64 k) {
    four a, b;
    __builtin_memcpy(&a, p, 16);
    __builtin_memcpy(&b, p + 4, 16);
    four c = a * b + a;
    i64 r = bump(k);
    four d = c ^ b;
    return r + d[0] + d[1] * 3 + d[2] * 5 + d[3] * 7;
}

// `--readable` compares one function at a time, with the rest of the original around it. It only takes a function that
// calls another one if the file exports that one, and it cannot share variables that change. So these callees are
// exported and change nothing. GCC still knows what they write, because no other library can replace them.
#define SEEN __attribute__((noinline, visibility("protected")))

SEEN i64 spread(i64 k) { return (k ^ 0x55) * 31 + 7; }
//@ i64 sees_across_call i64 i64 i64 i64
KEEP i64 sees_across_call(i64 a, i64 b, i64 c, i64 d) {
    i64 x = a * b + 3, y = c ^ d;
    i64 r = spread(a);
    return r + x * 7 + y + (c - d) * 5;
}

SEEN i64 spread_twice(i64 k) { return spread(k) + spread(k + 1); }
//@ i64 sees_across_two i64 i64 i64 i64
KEEP i64 sees_across_two(i64 a, i64 b, i64 c, i64 d) {
    i64 x = a * b + 3, y = c ^ d;
    i64 r = spread_twice(a);
    return r + x * 7 + y + (c - d) * 5;
}

SEEN i64 weigh(const int32_t *p, i64 n) { i64 s = 0; for (i64 i = 0; i < n; i++) s = s * 31 + p[i]; return s; }
//@ i64 sees_in_loop i32* i64 i64 i64
KEEP i64 sees_in_loop(const int32_t *p, i64 a, i64 b, i64 c) {
    i64 s = 0;
    for (i64 i = 1; i < 5; i++) s += weigh(p, i) * (a + i) ^ (b - c);
    return s + a * b - c;
}

SEEN i64 sort(i64 k, i64 v) {
    switch (k & 7) {
    case 0: return v + 1;
    case 1: return v * 3;
    case 2: return v ^ 0x55;
    case 3: return -v;
    case 4: return v >> 3;
    case 5: return v << 2;
    case 6: return v & 0xff0;
    default: return v * 7;
    }
}
//@ i64 sees_across_switch i64 i64 i64 i64
KEEP i64 sees_across_switch(i64 a, i64 b, i64 c, i64 d) {
    i64 x = a * b + 3, y = c ^ d;
    i64 r = sort(a, b);
    return r + x * 7 + y + (c - d) * 5;
}

SEEN double stretch(double v) { return v * 1.5; }
//@ f64 sees_number f64 f64 f64
KEEP double sees_number(double a, double b, double c) {
    double x = b * c;
    return stretch(a) + x + b - c;
}

// Callees that leave through code which is not theirs, written by hand: no compiler lets a function run into the
// next one. Each hands back its first argument on the short way and goes on at `rest_...` on the other, which
// writes the second word of the result. Their callers come from the compiler and add up both words. Nothing shows
// what the second word is, so the output has to say that it does not know.
struct two { i64 first, second; };

#ifdef __x86_64__
//@only x86-64
// The last instruction is a conditional jump.
__asm__(".text\n.globl pick_a\n.type pick_a,@function\npick_a:\n mov %rdi,%rax\n test $1,%sil\n jne 2f\n1: ret\n"
        "2: test $2,%sil\n je 1b\n.size pick_a,.-pick_a\n"
        ".globl rest_a\n.type rest_a,@function\nrest_a:\n lea 7(%rdi),%rdx\n ret\n.size rest_a,.-rest_a\n");
struct two pick_a(i64 a, i64 k, i64 second);
//@ i64 runs_on_after_jump i64 i64 i64
KEEP i64 runs_on_after_jump(i64 a, i64 k, i64 c) { struct two t = pick_a(a, k, c * 3); return t.first + t.second; }

// The last instruction is a plain one.
__asm__(".text\n.globl pick_b\n.type pick_b,@function\npick_b:\n mov %rdi,%rax\n test $1,%sil\n jne 2f\n ret\n"
        "2: add $0,%rax\n.size pick_b,.-pick_b\n"
        ".globl rest_b\n.type rest_b,@function\nrest_b:\n lea 7(%rdi),%rdx\n ret\n.size rest_b,.-rest_b\n");
struct two pick_b(i64 a, i64 k, i64 second);
//@ i64 runs_on i64 i64 i64
KEEP i64 runs_on(i64 a, i64 k, i64 c) { struct two t = pick_b(a, k, c * 3); return t.first + t.second; }

// The last instruction is a call that comes back.
__asm__(".text\n.globl pick_c\n.type pick_c,@function\npick_c:\n mov %rdi,%rax\n test $1,%sil\n jne 2f\n ret\n"
        "2: push %rax\n call quiet_c\n.size pick_c,.-pick_c\n"
        ".globl rest_c\n.type rest_c,@function\nrest_c:\n pop %rax\n lea 7(%rax),%rdx\n ret\n.size rest_c,.-rest_c\n"
        ".globl quiet_c\n.type quiet_c,@function\nquiet_c:\n ret\n.size quiet_c,.-quiet_c\n");
struct two pick_c(i64 a, i64 k, i64 second);
//@ i64 runs_on_after_call i64 i64 i64
KEEP i64 runs_on_after_call(i64 a, i64 k, i64 c) { struct two t = pick_c(a, k, c * 3); return t.first + t.second; }

// A jump through a register to a place that only memory knows.
__asm__(".text\n.globl pick_j\n.type pick_j,@function\npick_j:\n mov %rdi,%rax\n test $1,%sil\n jne 2f\n ret\n"
        "2: push %rbx\n mov where_j(%rip),%rcx\n jmp *%rcx\n.size pick_j,.-pick_j\n"
        ".globl rest_j\n.type rest_j,@function\nrest_j:\n pop %rbx\n lea 7(%rdi),%rdx\n ret\n.size rest_j,.-rest_j\n"
        ".data\n.globl where_j\nwhere_j: .quad rest_j\n.text\n");
struct two pick_j(i64 a, i64 k, i64 second);
//@ i64 jumps_away i64 i64 i64
KEEP i64 jumps_away(i64 a, i64 k, i64 c) { struct two t = pick_j(a, k, c * 3); return t.first + t.second; }

// A table whose last entry starts another function, so that reading it stops there, although the check allows it.
__asm__(".text\n.globl rest_u\n.type rest_u,@function\nrest_u:\n lea 7(%rdi),%rdx\n ret\n.size rest_u,.-rest_u\n"
        ".globl pick_u\n.type pick_u,@function\npick_u:\n mov %rdi,%rax\n cmp $3,%rsi\n ja 1f\n lea table_u(%rip),%rcx\n"
        " movslq (%rcx,%rsi,4),%r8\n add %rcx,%r8\n jmp *%r8\n1: ret\n2: add $0,%rax\n ret\n3: add $0,%rax\n ret\n"
        ".size pick_u,.-pick_u\n"
        ".section .rodata\n.align 4\ntable_u: .long 1b-table_u, 2b-table_u, 3b-table_u, rest_u-table_u\n.text\n");
struct two pick_u(i64 a, i64 k, i64 second);
//@ i64 short_table i64 i64 i64
KEEP i64 short_table(i64 a, i64 k, i64 c) { struct two t = pick_u(a, k & 7, c * 3); return t.first + t.second; }

// A table with an entry in code that no function has.
__asm__(".text\nlost_v:\n nop\nmore_v:\n lea 7(%rdi),%rdx\n ret\n"
        ".globl pick_v\n.type pick_v,@function\npick_v:\n mov %rdi,%rax\n cmp $3,%rsi\n ja 1f\n lea table_v(%rip),%rcx\n"
        " movslq (%rcx,%rsi,4),%r8\n add %rcx,%r8\n jmp *%r8\n1: ret\n2: add $0,%rax\n ret\n3: add $0,%rax\n ret\n"
        ".size pick_v,.-pick_v\n"
        ".section .rodata\n.align 4\ntable_v: .long 1b-table_v, 2b-table_v, 3b-table_v, more_v-table_v\n.text\n");
struct two pick_v(i64 a, i64 k, i64 second);
//@ i64 lost_case i64 i64 i64
KEEP i64 lost_case(i64 a, i64 k, i64 c) { struct two t = pick_v(a, k & 7, c * 3); return t.first + t.second; }
#endif

#ifdef __aarch64__
//@only arm64
// The last instruction is a conditional branch.
__asm__(".text\n.globl pick_a\n.type pick_a,%function\npick_a:\n tbnz x1,#0,2f\n1: ret\n"
        "2: tbz x1,#1,1b\n.size pick_a,.-pick_a\n"
        ".globl rest_a\n.type rest_a,%function\nrest_a:\n add x1,x0,#7\n ret\n.size rest_a,.-rest_a\n");
struct two pick_a(i64 a, i64 k);
//@ i64 runs_on_after_jump i64 i64
KEEP i64 runs_on_after_jump(i64 a, i64 k) { struct two t = pick_a(a, k); return t.first + t.second; }

// The last instruction is a plain one.
__asm__(".text\n.globl pick_b\n.type pick_b,%function\npick_b:\n tbnz x1,#0,2f\n ret\n"
        "2: add x0,x0,#0\n.size pick_b,.-pick_b\n"
        ".globl rest_b\n.type rest_b,%function\nrest_b:\n add x1,x0,#7\n ret\n.size rest_b,.-rest_b\n");
struct two pick_b(i64 a, i64 k);
//@ i64 runs_on i64 i64
KEEP i64 runs_on(i64 a, i64 k) { struct two t = pick_b(a, k); return t.first + t.second; }

// The last instruction is a call that comes back.
__asm__(".text\n.globl pick_c\n.type pick_c,%function\npick_c:\n tbnz x1,#0,2f\n ret\n"
        "2: stp x29,x30,[sp,#-16]!\n bl quiet_c\n.size pick_c,.-pick_c\n"
        ".globl rest_c\n.type rest_c,%function\nrest_c:\n ldp x29,x30,[sp],#16\n add x1,x0,#7\n ret\n.size rest_c,.-rest_c\n"
        ".globl quiet_c\n.type quiet_c,%function\nquiet_c:\n ret\n.size quiet_c,.-quiet_c\n");
struct two pick_c(i64 a, i64 k);
//@ i64 runs_on_after_call i64 i64
KEEP i64 runs_on_after_call(i64 a, i64 k) { struct two t = pick_c(a, k); return t.first + t.second; }

// A jump through a register to a place that only memory knows.
__asm__(".text\n.globl pick_j\n.type pick_j,%function\npick_j:\n tbnz x1,#0,2f\n ret\n"
        "2: sub sp,sp,#16\n adrp x9,where_j\n ldr x9,[x9,#:lo12:where_j]\n br x9\n.size pick_j,.-pick_j\n"
        ".globl rest_j\n.type rest_j,%function\nrest_j:\n add sp,sp,#16\n add x1,x0,#7\n ret\n.size rest_j,.-rest_j\n"
        ".data\n.globl where_j\n.align 3\nwhere_j: .quad rest_j\n.text\n");
struct two pick_j(i64 a, i64 k);
//@ i64 jumps_away i64 i64
KEEP i64 jumps_away(i64 a, i64 k) { struct two t = pick_j(a, k); return t.first + t.second; }
#endif
