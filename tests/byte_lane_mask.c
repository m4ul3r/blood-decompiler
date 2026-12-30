//@ u32 set_lane u32
unsigned set_lane(unsigned word) {
#if defined(__i386__) || defined(__x86_64__)
    __asm__("orb $0x40, %h0" : "+a"(word) : : "cc");
#else
    word |= 0x4000u;
#endif
    return word;
}

// The guard tests the low byte. Update the other word before writing the saved value.
//@ u32 guarded_lane u32*
unsigned guarded_lane(unsigned *p) {
    unsigned word = p[0];
    if (word & 0x40) return word;
    p[1] |= 0x400;
#if defined(__i386__) || defined(__x86_64__)
    __asm__ volatile("orb $0x40, %h0" : "+a"(word) : : "cc", "memory");
#else
    word |= 0x4000u;
#endif
    p[0] = word;
    return word;
}

//@ u32 lane_and_sign u32 u32*
unsigned lane_and_sign(unsigned word, unsigned *out) {
#if defined(__i386__) || defined(__x86_64__)
    unsigned char sign;
    __asm__("orb $0x21, %h0; sets %1" : "+a"(word), "=qm"(sign) : : "cc");
    *out = sign;
#else
    word |= 0x2100u;
    *out = (word >> 15) & 1;
#endif
    return word;
}

static __attribute__((noinline)) void change_word(unsigned *p) { *p ^= 0x80005500u; }

// The byte comes from the second load, not from the saved word at the same address.
//@ u32 reload_lane u32*
unsigned reload_lane(unsigned *p) {
    unsigned before = *p;
    change_word(p);
    unsigned after = *p;
#if defined(__i386__) || defined(__x86_64__)
    __asm__("orb $0x40, %h0; movb %h0, %h1" : "+a"(after), "+d"(before) : : "cc");
    return before;
#else
    return (before & 0xffff00ffu) | ((after & 0xff00u) | 0x4000u);
#endif
}

//@only x86-64
#ifdef __x86_64__
//@ u64 wide_lane u64
unsigned long long wide_lane(unsigned long long word) {
    __asm__("orb $0x81, %h0" : "+a"(word) : : "cc");
    return word;
}
#endif
