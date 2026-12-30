// The guard and the update use different bytes of the saved word.
//@ u32 guarded_byte u32*
unsigned guarded_byte(unsigned *p) {
    unsigned value = p[0];
    if (value & 0x40) return value;
    p[1] |= 0x400;
#if defined(__i386__) || defined(__x86_64__)
    __asm__ volatile("orb $0x40, %h0" : "+d"(value) : : "cc", "memory");
#else
    value |= 0x4000;
#endif
    p[0] = value;
    return value;
}

// Save the original byte and observe the sign of the byte result, not the word.
//@ u32 byte_sign u32 u32*
unsigned byte_sign(unsigned value, unsigned *out) {
    unsigned char sign;
    out[0] = (value >> 8) & 0xff;
#if defined(__i386__) || defined(__x86_64__)
    __asm__ volatile("orb $0x21, %h0; sets %1" : "+a"(value), "=c"(sign) : : "cc");
#else
    value |= 0x2100;
    sign = (value >> 15) & 1;
#endif
    out[1] = sign;
    return value;
}
