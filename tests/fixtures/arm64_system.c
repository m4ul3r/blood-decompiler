// What ARM64 has instructions of its own for: memory that threads share, system calls, and registers of the
// system. Compile it with `-mno-outline-atomics` and with `-march=armv8.1-a`, which make different code.
//@only arm64
#include <stdint.h>
#define KEEP __attribute__((noinline))
//@ i32 adds i32* i32
KEEP int adds(int *p, int v) { return __atomic_fetch_add(p, v, __ATOMIC_ACQ_REL) * 3 + *p; }
//@ i64 subs i64* i64
KEEP long subs(long *p, long v) { return __atomic_sub_fetch(p, v, __ATOMIC_SEQ_CST); }
//@ i32 swaps i32* i32
KEEP int swaps(int *p, int v) { return __atomic_exchange_n(p, v, __ATOMIC_ACQUIRE) - *p; }
//@ i32 compares i32* i32 i32
KEEP int compares(int *p, int e, int v) { int ok = __atomic_compare_exchange_n(p, &e, v, 0, __ATOMIC_ACQ_REL, __ATOMIC_ACQUIRE); return ok * 1000 + e; }
//@ i32 compares_same i32* i32
KEEP int compares_same(int *p, int v) { int e = *p; int ok = __atomic_compare_exchange_n(p, &e, v, 0, __ATOMIC_SEQ_CST, __ATOMIC_RELAXED); return ok * 1000 + *p; }
//@ i32 bits i32* i32
KEEP int bits(int *p, int v) { int a = __atomic_fetch_and(p, v | 0xff, __ATOMIC_RELAXED); int b = __atomic_fetch_or(p, v << 3, __ATOMIC_RELEASE); return a ^ __atomic_fetch_xor(p, 0x55, __ATOMIC_SEQ_CST) ^ b * 5; }
//@ i32 nands u8* i32
KEEP int nands(unsigned char *p, int v) { return __atomic_fetch_nand(p, v, __ATOMIC_SEQ_CST) + *p * 7; }
//@ i32 loads i32* i32
KEEP int loads(int *p, int v) { int a = __atomic_load_n(p, __ATOMIC_ACQUIRE); __atomic_store_n(p + 1, v, __ATOMIC_RELEASE); __atomic_thread_fence(__ATOMIC_SEQ_CST); return a + p[1]; }
//@ i64 short_adds i16* i32
KEEP long short_adds(short *p, int v) { return __atomic_add_fetch(p, v, __ATOMIC_ACQ_REL) * 7L + __atomic_fetch_sub(p, 3, __ATOMIC_RELAXED); }
//@ i32 flags i32* i32
KEEP int flags(int *p, int v) { char *f = (char *)p; int a = __atomic_test_and_set(f, __ATOMIC_ACQUIRE); if (v & 1) __atomic_clear(f, __ATOMIC_RELEASE); return a * 2 + *f; }
//@ i64 most i64* i64
KEEP long most(long *p, long v) { long old = __atomic_load_n(p, __ATOMIC_RELAXED); while (old < v && !__atomic_compare_exchange_n(p, &old, v, 1, __ATOMIC_SEQ_CST, __ATOMIC_RELAXED)); return old + *p; }
//@ i64 swap_pair i64* i64 i64
KEEP long swap_pair(long *q, long a, long b) { long p[2] __attribute__((aligned(16))) = { q[0], q[1] }; long low = a & 1 ? p[0] : a, high = p[1]; int failed; do { long x, y; __asm__ volatile("ldaxp %0, %1, [%2]" : "=&r"(x), "=&r"(y) : "r"(p)); if (x != low || y != high) { __asm__ volatile("clrex"); q[0] = x; return -1; } __asm__ volatile("stlxp %w0, %2, %3, [%1]" : "=&r"(failed) : "r"(p), "r"(a), "r"(b) : "memory"); } while (failed); return p[0] * 3 + p[1]; }
static inline long call0(long n) { register long x8 __asm__("x8") = n, x0 __asm__("x0"); __asm__ volatile("svc 0" : "=r"(x0) : "r"(x8) : "memory"); return x0; }
static inline long call1(long n, long a) { register long x8 __asm__("x8") = n, x0 __asm__("x0") = a; __asm__ volatile("svc 0" : "+r"(x0) : "r"(x8) : "memory"); return x0; }
static inline long call3(long n, long a, long b, long c) { register long x8 __asm__("x8") = n, x0 __asm__("x0") = a, x1 __asm__("x1") = b, x2 __asm__("x2") = c; __asm__ volatile("svc 0" : "+r"(x0) : "r"(x8), "r"(x1), "r"(x2) : "memory"); return x0; }
static inline long call6(long n, long a, long b, long c, long d, long e, long f) { register long x8 __asm__("x8") = n, x0 __asm__("x0") = a, x1 __asm__("x1") = b, x2 __asm__("x2") = c, x3 __asm__("x3") = d, x4 __asm__("x4") = e, x5 __asm__("x5") = f; __asm__ volatile("svc 0" : "+r"(x0) : "r"(x8), "r"(x1), "r"(x2), "r"(x3), "r"(x4), "r"(x5) : "memory"); return x0; }
//@ i64 own_process i32
KEEP long own_process(int k) { return call0(172) > 1 ? k * 3L : -1; }
//@ i64 map_page i32 u8
KEEP long map_page(int k, unsigned char v) { unsigned char *p = (unsigned char *)call6(222, 0, 8192, 3, 0x22, -1, 0); if ((unsigned long)p > -4096ul) return -1; p[k & 8191] = v; long r = p[k & 8191] + p[(k + 1) & 8191]; return r * 2 + call3(215, (long)p, 8192, 0); }
//@ i64 bad_file i32 u8*
KEEP long bad_file(int k, unsigned char *p) { long r = call3(63, 1000 + (k & 7), (long)p, 5); return r < 0 && r > -4096 ? -r : 0; }
//@ i64 wake_nobody i32*
KEEP long wake_nobody(int *p) { return call3(98, (long)p, 129, 1) * 5 + *p; }
//@ i64 any_call u8 i64
KEEP long any_call(unsigned char k, long a) { static const short numbers[] = { 23, 24, 25, 172 }; long n = numbers[k & 3]; long r = call1(n, 1000 + (a & 15)); return k & 1 && (k & 3) == 3 ? r > 0 : r; }
//@ i64 counters i32
KEEP long counters(int k) { unsigned long a, b, f, id; __asm__ volatile("isb\n\tmrs %0, cntvct_el0" : "=r"(a)); for (volatile int i = 0; i < 100; i++) { } __asm__ volatile("isb\n\tmrs %0, cntvct_el0\n\tmrs %1, cntfrq_el0\n\tmrs %2, dczid_el0" : "=r"(b), "=r"(f), "=r"(id)); return (b >= a) + (f > 0) * 2L + (id < 32) * 4 + k; }
//@ i64 rounding i32 u8
KEEP long rounding(int x, unsigned char k) { unsigned long old, now; __asm__ volatile("mrs %0, fpcr" : "=r"(old)); __asm__ volatile("msr fpcr, %0" : : "r"((old & ~0xc00000ul) | (k & 3ul) << 22)); __asm__ volatile("mrs %0, fpcr" : "=r"(now)); __asm__ volatile("msr fpcr, %0" : : "r"(old)); return x * 4L + (now >> 22 & 3); }
// Code that walks up the stack reads the return address from where a function keeps it, or from a copy.
struct record { long frame, back, out; };
static KEEP void reads_record(struct record *r, void *back, int k) { r->out = (r->back == (long)back) + k * 2L; }
static KEEP long has_way_back(const long *r, void *back) { return r[1] == (long)back; }
//@ i64 makes_record i32
KEEP long makes_record(int k) { struct record r; __asm__ volatile("stp x29, x30, [%0]" : : "r"(&r) : "memory"); reads_record(&r, __builtin_return_address(0), k); return r.out; }
//@ i64 shows_frame i32
KEEP long shows_frame(int k) { return has_way_back(__builtin_frame_address(0), __builtin_return_address(0)) * 5 + k; }
