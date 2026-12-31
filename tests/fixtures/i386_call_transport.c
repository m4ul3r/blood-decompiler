// Four outgoing words are not the local values kept across the call.
//@only i386
#if defined(__i386__)
typedef unsigned char byte;
extern void *__memcpy_chk(void *, const void *, unsigned, unsigned);
extern unsigned mbrtowc(int *, const char *, unsigned, void *);

//@ u32 copy_and_use_length u8* u8* u32
unsigned copy_and_use_length(byte *dest, const byte *src, unsigned choose) {
    byte buffer[32];
    byte *p = buffer + ((choose & 1) ? 4 : 0);
    __asm__ ("" : "+r"(p));
    unsigned length = (buffer + 12) - p;
    volatile unsigned saved = length;
    __memcpy_chk(dest, src, length, 32);
    dest[saved] = 0;
    return dest[0] + saved;
}

//@ u32 read_one_character u8* u8* u32
unsigned read_one_character(byte *dest, const byte *src, unsigned choose) {
    byte buffer[32];
    byte *p = buffer + ((choose & 1) ? 4 : 0);
    __asm__ ("" : "+r"(p));
    unsigned state[2] = {0, 0};
    int wc = 0;
    unsigned n = mbrtowc(&wc, (const char *)src, (buffer + 12) - p, state);
    if (n <= 12) dest[0] = (byte)wc;
    return n;
}
#endif
