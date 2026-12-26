// O32 controls for tools/roundtrip.py --arch mips and --arch mipsel.
#include <stdint.h>

//@only mips

// Use real trapping instructions. C's signed operators under -fwrapv would use the U variants.
//@ i32 checked_add i32 i32
int32_t checked_add(int32_t x, int32_t y) {
    int32_t result;
    __asm__ volatile ("add %0,%1,%2" : "=r"(result) : "r"(x), "r"(y));
    return result;
}

//@ i32 checked_addi i32
int32_t checked_addi(int32_t x) {
    int32_t result;
    __asm__ volatile ("addi %0,%1,-17" : "=r"(result) : "r"(x));
    return result;
}

//@ i32 checked_sub i32 i32
int32_t checked_sub(int32_t x, int32_t y) {
    int32_t result;
    __asm__ volatile ("sub %0,%1,%2" : "=r"(result) : "r"(x), "r"(y));
    return result;
}

// Each call must trap, leaving exactly one store. Even $zero cannot suppress the exception.
//@ void discard_add u32*
void discard_add(volatile uint32_t *p) {
    p[0] = 11;
    __asm__ volatile ("add $0,%0,%0" : : "r"(INT32_MIN) : "memory");
    p[1] = 12;
}

//@ void discard_addi u32*
void discard_addi(volatile uint32_t *p) {
    p[0] = 21;
    __asm__ volatile ("addi $0,%0,1" : : "r"(INT32_MAX) : "memory");
    p[1] = 22;
}

//@ void discard_sub u32*
void discard_sub(volatile uint32_t *p) {
    p[0] = 31;
    __asm__ volatile ("sub $0,$0,%0" : : "r"(INT32_MIN) : "memory");
    p[1] = 32;
}

//@ u32 wrapping_words u32 u32 u32*
uint32_t wrapping_words(uint32_t x, uint32_t y, uint32_t *p) {
    p[0] = x + y;
    p[1] = x - 17;
    return x - y;
}

// A pair skips a1 in registers and a word on the stack. The byte load selects a different
// part of the word in each byte order, and the pair in v0:v1 must agree in both halves.
//@ u64 aligned_pairs u32* u64 u32 u64
uint64_t aligned_pairs(uint32_t *p, uint64_t a, uint32_t b, uint64_t c) {
    uint8_t byte = ((uint8_t *)p)[1];
    p[1] = b ^ byte;
    return a ^ c;
}

//@ i32 narrow_stack i8 u16 i16 u8 i32 i32
int32_t narrow_stack(int8_t a, uint16_t b, int16_t c, uint8_t d, int32_t e, int32_t f) {
    return ((a + b) ^ (c - d)) + (e ^ f);
}
