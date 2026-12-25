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
