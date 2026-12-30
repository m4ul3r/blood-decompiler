// Use the library ABI, not the source spelling of a variable. Only invalid
// descriptors are used by the normal round trip; no output is sent anywhere.
#include <stdint.h>
#include <stddef.h>

#define KEEP __attribute__((noinline))
extern long write(int, const void *, size_t);
extern int sprintf(char *, const char *, ...);
extern int __sprintf_chk(char *, int, size_t, const char *, ...);
extern size_t strlen(const char *);

volatile int channel_a = -1, channel_b = -2;
volatile unsigned long amount = 7;
const char sample[] = "payload";
const char *volatile start_data = sample;
const char *volatile spelling = "item %u";
volatile unsigned passes;

KEEP void barrier(void) { ++passes; }

//@ i32 send_chunk u32
KEEP int send_chunk(unsigned k) {
    int port = channel_a;
    const char *data = start_data;
    size_t bytes = amount;
    barrier();
    long status = write(port, data, bytes);
    return status == (long)bytes ? 3 : (k == 5 ? (int)status : 9);
}

//@ i32 send_pair u32
KEEP int send_pair(unsigned k) {
    int a = channel_a, b = channel_b;
    barrier();
    long left = write(a, sample, 2);
    long right = write(b, sample, 3);
    return left == right ? (int)k : (int)right;
}

//@ i32 send_joined u32
KEEP int send_joined(unsigned k) {
    int target = k & 1 ? channel_a : channel_b;
    barrier();
    return (int)write(target, sample, 3);
}

//@ i32 render_value u32
KEEP int render_value(unsigned k) {
    const char *pattern = spelling;
    char out[32];
    size_t n = strlen(pattern);
    int len = k & 1 ? sprintf(out, pattern, k) : __sprintf_chk(out, 1, sizeof(out), pattern, k);
    return len + (int)n + out[0];
}
