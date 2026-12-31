//@only arm32

// CLZ is defined even for zero. Keep the actual instruction instead of
// asking the compiler to choose how to implement the equality.
//@ u32 clz_empty u16*
unsigned clz_empty(volatile unsigned short *p) {
    unsigned count;
    __asm__("clz %0, %1" : "=r"(count) : "r"((unsigned)*p));
    return count >> 5;
}

//@ u32 clz_one u32
unsigned clz_one(unsigned x) {
    unsigned count;
    __asm__("clz %0, %1" : "=r"(count) : "r"(x - 1));
    return count >> 5;
}

//@ u32 clz_shared u32 u32*
unsigned clz_shared(unsigned x, unsigned *out) {
    unsigned count;
    __asm__("clz %0, %1" : "=r"(count) : "r"(x));
    *out = count;
    return count >> 5;
}

//@ u32 weave u32 u32
unsigned weave(unsigned bits, unsigned mode) {
    unsigned out = 0;
    for (unsigned i = 0; i < 16; ++i)
        if ((bits >> i) & 1u) out |= mode << (2*i);
    return out;
}

// Two reads before either loop, then two writes. The second loop can
// inherit the first index and advance a separate count by four.
//@ void fields u32* u32 u32
void fields(volatile unsigned *p, unsigned value, unsigned pins) {
    unsigned a = p[0], b = p[1];
    unsigned i = 0;
    for (; i < 8; ++i)
        if ((pins >> i) & 1u) a = (a & ~(15u << (4*i))) | (value << (4*i));
    for (; i < 16; ++i)
        if ((pins >> i) & 1u) b = (b & ~(15u << (4*(i-8)))) | (value << (4*(i-8)));
    p[0] = a;
    p[1] = b;
}

//@ void spread u32* u8 u16
void spread(volatile unsigned *p, unsigned char value, unsigned short pins) {
    unsigned a = p[0];
    for (unsigned short i = 8; i < 16; ++i)
        if ((pins >> i) & 1) a = (a & ~(15u << (4*(i-8)))) | ((unsigned)value << (4*(i-8)));
    p[0] = a;
}

// Exercise architectural shifts outside the domain of C's << and >>.
// The old carry is set even for a zero count; ADC observes the new one.
//@ u32 shifted_carry u32 u32
unsigned shifted_carry(unsigned x, unsigned count) {
    unsigned y;
    __asm__("cmp %1, %1\n\t"
            "asrs %0, %1, %2\n\t"
            "adc %0, %0, #0" : "=r"(y) : "r"(x), "r"(count) : "cc");
    return y;
}

// Exercise all 256 effective counts and the return to zero at 256,
// including sign fill of a negative number and far logical shifts.
//@ u32 shift_bytes u32
unsigned shift_bytes(unsigned x) {
    unsigned out = 0;
    for (unsigned i = 0; i <= 256; ++i) {
        unsigned a, b, c;
        __asm__ volatile("lsl %0, %3, %5\n\t"
                         "lsr %1, %3, %5\n\t"
                         "asr %2, %4, %5"
                         : "=&r"(a), "=&r"(b), "=r"(c)
                         : "r"(x), "r"(x | 0x80000000u), "r"(i));
        out = out * 33 + a + 3*b + 5*c;
    }
    return out;
}

// A bounded LSL, an unrelated LSR and the first far shift on exit.
//@ u32 shift_exit u32 u32
unsigned shift_exit(unsigned x, unsigned count) {
    unsigned out = 0, i = 0, y;
    for (; i < 32; ++i) {
        unsigned z;
        __asm__ volatile("lsl %0, %1, %2" : "=r"(y) : "r"(x), "r"(i));
        __asm__ volatile("lsr %0, %1, %2" : "=r"(z) : "r"(y), "r"(count));
        out += z;
    }
    __asm__ volatile("lsl %0, %1, %2" : "=r"(y) : "r"(x), "r"(i));
    return out ^ y;
}

// ASR and its carry are both live through the loop. Include count 32.
//@ u32 shift_inclusive u32
unsigned shift_inclusive(unsigned x) {
    unsigned out = 0;
    for (unsigned i = 0; i <= 32; ++i) {
        unsigned y;
        __asm__ volatile("cmp %1, %1\n\t"
                         "asrs %0, %1, %2\n\t"
                         "adc %0, %0, #0" : "=r"(y) : "r"(x), "r"(i) : "cc");
        out = out * 3 + y;
    }
    return out;
}
