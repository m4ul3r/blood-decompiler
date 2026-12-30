// Byte stores with different widths for tools/roundtrip.py. Each has room on both sides.
typedef unsigned char byte;
typedef struct __attribute__((packed, may_alias)) { unsigned v; } word;
typedef struct __attribute__((packed, may_alias)) { unsigned short v; } half;
#define W(p,k,x) (((word *)((p)+(k)))->v = (x))
#define H(p,k,x) (((half *)((p)+(k)))->v = (x))
// Keep the stores separate even where the first and the last overlap.
#define NEXT() __asm__ volatile ("" ::: "memory")

// The second write replaces 'x', not just a second copy of the same byte.
//@ void overwritten_letter u8*
void overwritten_letter(byte *p) {
    W(p, 3, 0x78617473); NEXT(); W(p, 6, 0x00217372);
}

//@ void reverse_words u8*
void reverse_words(byte *p) {
    H(p, 9, 0x0067); NEXT(); W(p, 5, 0x30312e25);
}

//@ void signed_place u8*
void signed_place(byte *p) {
    byte *q = p + 8;
    W(q, -5, 0x70697a2e); NEXT(); q[-1] = 0;
}

//@ void escaped_text u8*
void escaped_text(byte *p) {
    W(p, 1, 0x625c2261); NEXT(); H(p, 5, 0x0021);
}

//@ void closes_comment u8*
void closes_comment(byte *p) {
    W(p, 2, 0x622f2a61); NEXT(); p[6] = 0;
}

//@ void short_bytes u8*
void short_bytes(byte *p) {
    W(p, 2, 0x64616572); NEXT(); H(p, 6, 0x656d);
}

//@ void word_with_gap u8*
void word_with_gap(byte *p) {
    W(p, 4, 0x6574616c); NEXT(); p[9] = 0;
}

//@ void flag_bytes u8*
void flag_bytes(byte *p) {
    W(p, 3, 0x80000005); NEXT(); p[7] = 0;
}

//@ void mixed_nul u8*
void mixed_nul(byte *p) {
    W(p, 1, 0x65620061); NEXT(); H(p, 5, 0x0021);
}

//@ i32 intermediate_read u8* u8*
int intermediate_read(byte *p, const byte *other) {
    W(p, 2, 0x64616572); NEXT(); int n = other[3]; NEXT(); p[6] = 0;
    return n;
}

//@ void may_alias u8* u8*
void may_alias(byte *p, byte *q) {
    W(p, 2, 0x6b6f6f6c); NEXT(); q[4] = 9; NEXT(); p[6] = 0;
}

//@ void branches u8* i32
void branches(byte *p, int choose) {
    if (choose) W(p, 1, 0x74736574); else p[5] = 0;
}

//@ void one_turn u8* i32
void one_turn(byte *p, int n) {
    for (int k = 0; k < (n & 3); k++) { W(p, 1, 0x74736574); NEXT(); }
    p[5] = 0;
}
