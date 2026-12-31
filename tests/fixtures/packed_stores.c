// Round trips compare the entire argument buffer, including untouched bytes on
// either side. Keep writes separate without inserting a machine instruction.
typedef unsigned char byte;
typedef struct __attribute__((packed, may_alias)) { unsigned v; } word;
typedef struct __attribute__((packed, may_alias)) { unsigned short v; } half;
#define W(off, x) (((word *)(p + (off)))->v = (x))
#define H(off, x) (((half *)(p + (off)))->v = (x))
#define NEXT() __asm__ volatile ("" ::: "memory")

//@ void suffix u8*
void suffix(byte *p) {
    W(3, 0x70697a2e); NEXT(); p[7] = 0;
}

//@ void entity u8*
void entity(byte *p) {
    W(2, 0x6f757126); NEXT(); W(5, 0x003b746f);
}

//@ void format_tail u8*
void format_tail(byte *p) {
    H(9, 0x0067); NEXT(); W(5, 0x30312e25);
}

// The overlapping byte differs; last writer wins, not highest address.
//@ void forward_overlap u8*
void forward_overlap(byte *p) {
    W(3, 0x78617473); NEXT(); W(6, 0x00217372);
}

//@ void reverse_overlap u8*
void reverse_overlap(byte *p) {
    W(6, 0x00217372); NEXT(); W(3, 0x78617473);
}

//@ void comment_end u8*
void comment_end(byte *p) {
    W(1, 0x622f2a61); NEXT(); p[5] = 0;
}

//@ void quotes u8*
void quotes(byte *p) {
    W(2, 0x625c2261); NEXT(); H(6, 0x0021);
}

//@ void unterminated u8*
void unterminated(byte *p) {
    W(1, 0x64616572); NEXT(); H(5, 0x656d);
}

//@ void gap u8*
void gap(byte *p) {
    W(2, 0x6574616c); NEXT(); p[7] = 0;
}

//@ void alias_write u8* u8*
void alias_write(byte *p, byte *q) {
    W(2, 0x6b6f6f6c); NEXT(); q[3] = 9; NEXT(); p[6] = 0;
}

//@ i32 intervening_read u8* u8*
int intervening_read(byte *p, const byte *q) {
    W(2, 0x64616572); NEXT(); int n = q[3]; NEXT(); p[6] = 0;
    return n;
}

//@ void different_paths u8* i32
void different_paths(byte *p, int choose) {
    if (choose) W(1, 0x74736574); else p[5] = 0;
}
