// Overwrites every register that can carry a result, for tools/roundtrip.py. It compiles decompiled code with
// -finstrument-functions, so each function calls this right before it returns, and then loads what its own type says
// that it returns. Whatever that type leaves out has this value for the caller, not what the calculation happened to
// leave there.
#include <stdint.h>

// No address, no small number and no "not a number", not even in a part of it.
#define VALUE 0xc5a3c5a3c5a3c5a3

#define HOOK __attribute__((no_instrument_function, visibility("hidden"))) void

HOOK __cyg_profile_func_enter(void *function, void *caller) { (void)function, (void)caller; }

HOOK __cyg_profile_func_exit(void *function, void *caller) {
    (void)function, (void)caller;
#if defined __x86_64__
    __asm__ volatile("movq %0, %%rax; movq %%rax, %%rdx; movq %%rax, %%xmm0; punpcklqdq %%xmm0, %%xmm0; movaps %%xmm0, %%xmm1"
                     :: "i"(VALUE) : "rax", "rdx", "xmm0", "xmm1");
#elif defined __i386__
    // The stack of the x87 unit is empty here. Who takes a result from it gets a "not a number".
    __asm__ volatile("movl %0, %%eax; movl %%eax, %%edx" :: "i"((uint32_t)VALUE) : "eax", "edx");
#elif defined __aarch64__
    // Structures of up to four numbers come back in v0 to v3.
    __asm__ volatile("mov x0, %0; mov x1, %0; dup v0.2d, %0; mov v1.16b, v0.16b; mov v2.16b, v0.16b; mov v3.16b, v0.16b"
                     :: "r"(VALUE) : "x0", "x1", "v0", "v1", "v2", "v3");
#elif defined __arm__ && defined __ARM_PCS_VFP
    __asm__ volatile("mov r0, %0; mov r1, %0; mov r2, %0; mov r3, %0; vmov d0, %0, %0; vmov d1, %0, %0; vmov d2, %0, %0; vmov d3, %0, %0"
                     :: "r"((uint32_t)VALUE) : "r0", "r1", "r2", "r3", "d0", "d1", "d2", "d3");
#elif defined __mips__ && defined __mips_hard_float
    // `ldc1` fills a pair of registers, however wide each of them is.
    uint64_t value = VALUE;
    __asm__ volatile("move $2, %0; move $3, %0; ldc1 $f0, %1; ldc1 $f2, %1" :: "r"((uint32_t)VALUE), "m"(value) : "$2", "$3", "$f0", "$f2");
#else
#error Which registers have results on this machine?
#endif
}
