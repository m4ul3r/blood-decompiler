#include <stddef.h>
#include <stdint.h>
#include <string.h>
#define KEEP __attribute__((noinline))

// A character destination can have just one explicit access, at the limit.
KEEP void copy_label(char *dst, const char *src) {
    if (strlen(src) > 47) return;
    strncpy(dst, src, 47);
    dst[47] = 0;
}

KEEP char *copy_alias(char *dst, const char *src) {
    char *p = dst;
    if (strlen(src) <= 23) {
        strncpy(p, src, 23);
        p[23] = 0;
    }
    return dst;
}

KEEP char *copy_slice(char *dst, const char *src, size_t n) {
    strncpy(dst, src, n);
    dst[n] = 0;
    return dst;
}

// Same terminating store, but the transfer takes arbitrary bytes.
KEEP void raw_copy(unsigned char *dst, const unsigned char *src) {
    memcpy(dst, src, 47);
    dst[47] = 0;
}

// Another member overlaps the apparent character storage.
union block { char label[48]; uint16_t words[24]; };
KEEP void mixed_copy(union block *dst, const char *src, uint16_t tag) {
    strncpy(dst->label, src, 47);
    dst->label[47] = 0;
    dst->words[3] = tag;
}

//@ i32 copy_result i32 i32
int copy_result(int seed, int take) {
    char dst[48], src[4];
    src[0] = (char)seed;
    src[1] = (char)0xff;
    src[2] = (char)0x80;
    src[3] = 0;
    copy_label(dst, src);
    int first = (unsigned char)dst[0] + (unsigned char)dst[47];
    char *alias = copy_alias(dst, src);
    char *slice = copy_slice(alias, src, (unsigned)take & 15);
    return first + (unsigned char)slice[1] + (unsigned char)slice[2] + slice[23];
}
