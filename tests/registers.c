// Functions written by hand that get something in registers which C has no argument for. `roundtrip.py` runs their callers
// like the other tests.
//@only x86-64
#include <stdint.h>
typedef int64_t i64;
#define KEEP __attribute__((noinline))

// Two stubs that put a number into `al` and go on in the same code, as in GMP.
__asm__(".text\n.type shared_k,@function\nshared_k:\n movzbl %al,%eax\n lea 3(%rax,%rax,4),%rax\n imul %rdi,%rax\n xor %rsi,%rax\n ret\n.size shared_k,.-shared_k\n"
        ".globl first_k\n.type first_k,@function\nfirst_k:\n mov $2,%al\n jmp shared_k\n.size first_k,.-first_k\n"
        ".globl second_k\n.type second_k,@function\nsecond_k:\n mov $9,%al\n jmp shared_k\n.size second_k,.-second_k\n");
i64 first_k(i64 a, i64 b), second_k(i64 a, i64 b);
//@ i64 through_stubs i64 i64
KEEP i64 through_stubs(i64 a, i64 b) { return first_k(a, b) * 3 + second_k(b, a); }

// A call through r11 hidden behind a retpoline, and a return that also replaces a return address.
__asm__(".text\n.type apply_r,@function\napply_r:\n lea (%rdi,%rsi,4),%rax\n ret\n.size apply_r,.-apply_r\n"
        ".type via_r,@function\nvia_r:\n call 2f\n1: pause\n lfence\n jmp 1b\n2: mov %r11,(%rsp)\n ret\n.size via_r,.-via_r\n"
        ".globl through_r\n.type through_r,@function\nthrough_r:\n sub $8,%rsp\n lea apply_r(%rip),%r11\n call via_r\n add $8,%rsp\n"
        " add $3,%rax\n call 2f\n1: pause\n lfence\n jmp 1b\n2: lea 8(%rsp),%rsp\n ret\n.size through_r,.-through_r\n");
//@ i64 through_r i64 i64
i64 through_r(i64 a, i64 b);

// Operands in `rax`, `rbx`, `r10` and `r12`, and the results in memory, as in the Montgomery code of OpenSSL.
__asm__(".text\n.type help_m,@function\nhelp_m:\n imul %r10,%rax\n add %r12,%rax\n mov %rax,(%rdi)\n mov 8(%rbx),%rax\n sub %r12,%rax\n mov %rax,8(%rdi)\n ret\n.size help_m,.-help_m\n"
        ".globl multiply_m\n.type multiply_m,@function\nmultiply_m:\n push %rbx\n push %r12\n mov %rdx,%rbx\n mov (%rbx),%rax\n mov (%rsi),%r10\n mov 8(%rsi),%r12\n call help_m\n pop %r12\n pop %rbx\n ret\n.size multiply_m,.-multiply_m\n");
void multiply_m(i64 *out, const i64 *a, const i64 *b);
//@ i64 with_operands i64* i64*
KEEP i64 with_operands(i64 *a, i64 *b) { i64 out[2] = {0, 0}; multiply_m(out, a, b); return out[0] * 5 + out[1]; }

// A sum that goes on with what the caller has in `r11`, which a loop reads.
__asm__(".text\n.type sum_s,@function\nsum_s:\n1: add (%rdi),%r11\n add $8,%rdi\n dec %rsi\n jne 1b\n mov %r11,%rax\n ret\n.size sum_s,.-sum_s\n"
        ".globl sum_from\n.type sum_from,@function\nsum_from:\n mov %rdx,%r11\n and $3,%esi\n inc %rsi\n jmp sum_s\n.size sum_from,.-sum_from\n");
i64 sum_from(const i64 *p, i64 n, i64 start);
//@ i64 on_top_of i64* i64 i64
KEEP i64 on_top_of(const i64 *p, i64 n, i64 start) { return sum_from(p, n, start * 3) ^ n; }

// Here, `r10` only has a use where two paths meet. A caller shows that this is no variable that one of them leaves unset.
__asm__(".text\n.type join_j,@function\njoin_j:\n test %rsi,%rsi\n je 1f\n mov %rsi,%r10\n1: lea (%r10,%rdi),%rax\n ret\n.size join_j,.-join_j\n"
        ".globl join_with\n.type join_with,@function\njoin_with:\n mov $77,%r10d\n jmp join_j\n.size join_with,.-join_with\n");
i64 join_with(i64 a, i64 b);
//@ i64 by_join i64 i64
KEEP i64 by_join(i64 a, i64 b) { return join_with(a, b & 1) + join_with(b, 0) * 3; }

// It stores registers of its callers, like `setjmp` and garbage collectors. What `scan` returns does not depend on them.
__asm__(".text\n.globl save_regs\n.type save_regs,@function\nsave_regs:\n mov %rbx,(%rdi)\n mov %rbp,8(%rdi)\n mov %r12,16(%rdi)\n mov %r13,24(%rdi)\n mov %r14,32(%rdi)\n mov %r15,40(%rdi)\n ret\n.size save_regs,.-save_regs\n");
void save_regs(i64 *);
static KEEP i64 scan(i64 n) { i64 r[7]; r[6] = n * 3; save_regs(r); return r[6] + 1; }
//@ i64 above_scan i64
KEEP i64 above_scan(i64 n) { return n > 5 ? scan(n) * 2 : n; }

// The functions of GCC inside of others find the variables of those through `r10`. Clang has none.
//@ i64 sum_with i64* i64 i64
#ifdef __clang__
KEEP i64 sum_with(i64 *p, i64 n, i64 k) { i64 t = 0; for (i64 i = 0; i < (n & 15); i++) t += p[i] * k; return t; }
#else
KEEP i64 sum_with(i64 *p, i64 n, i64 k) { i64 t = 0; KEEP void add(i64 v) { t += v * k; } for (i64 i = 0; i < (n & 15); i++) add(p[i]); return t; }
#endif
