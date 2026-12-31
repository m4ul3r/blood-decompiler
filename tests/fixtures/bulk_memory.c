// The count of a string instruction is in elements. Copy in increasing
// address order: on overlap a later load may see an earlier store.
typedef unsigned char byte;
typedef unsigned word;

//@ void move_bytes u8* u8* n
void move_bytes(byte *out, const byte *in, unsigned n) {
#if defined(__i386__) || defined(__x86_64__)
    __SIZE_TYPE__ left = n;
    __asm__ volatile ("rep movsb" : "+D"(out), "+S"(in), "+c"(left) : : "memory");
#else
    while (n--) *out++ = *in++;
#endif
}

//@ void move_five u32* u32*
void move_five(word *out, const word *in) {
#if defined(__i386__) || defined(__x86_64__)
    __SIZE_TYPE__ left = 5;
    __asm__ volatile ("rep movsl" : "+D"(out), "+S"(in), "+c"(left) : : "memory");
#else
    for (unsigned k = 0; k < 5; k++) out[k] = in[k];
#endif
}

//@ void clear_five u32*
void clear_five(word *out) {
#if defined(__i386__) || defined(__x86_64__)
    __SIZE_TYPE__ left = 5;
    __asm__ volatile ("rep stosl" : "+D"(out), "+c"(left) : "a"(0) : "memory");
#else
    for (unsigned k = 0; k < 5; k++) out[k] = 0;
#endif
}

//@ void write_five u32*
void write_five(word *out) {
#if defined(__i386__) || defined(__x86_64__)
    __SIZE_TYPE__ left = 5;
    __asm__ volatile ("rep stosl" : "+D"(out), "+c"(left) : "a"(0x0a0b0c0d) : "memory");
#else
    for (unsigned k = 0; k < 5; k++) out[k] = 0x0a0b0c0d;
#endif
}

//@ u32 order_between u32* u32*
word order_between(word *out, const word *in) {
    out[0] = out[1] = 0;
    word saved = *in;
    out[2] = out[3] = 0;
    return saved;
}
