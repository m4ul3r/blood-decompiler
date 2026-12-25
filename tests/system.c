// Instructions that the decompiler has helpers for: system calls, atomic operations, and what the
// processor knows about itself. `roundtrip.py` runs these like the other tests.
//@only x86-64
#include <stdint.h>
#include <immintrin.h>

typedef uint8_t u8;
typedef uint32_t u32;
typedef uint64_t u64;
#define KEEP __attribute__((noinline))

static inline long call0(long n) { __asm__ volatile("syscall" : "+a"(n) : : "rcx", "r11", "memory"); return n; }
static inline long call1(long n, long a) { __asm__ volatile("syscall" : "+a"(n) : "D"(a) : "rcx", "r11", "memory"); return n; }
static inline long call3(long n, long a, long b, long c) { __asm__ volatile("syscall" : "+a"(n) : "D"(a), "S"(b), "d"(c) : "rcx", "r11", "memory"); return n; }
static inline long call6(long n, long a, long b, long c, long d, long e, long f) { register long r10 __asm__("r10") = d, r8 __asm__("r8") = e, r9 __asm__("r9") = f; __asm__ volatile("syscall" : "+a"(n) : "D"(a), "S"(b), "d"(c), "r"(r10), "r"(r8), "r"(r9) : "rcx", "r11", "memory"); return n; }

//@ i64 own_process i32
KEEP long own_process(int k) { long pid = call0(39); return pid > 0 ? pid * k : -1; }
//@ i64 system_name u8*
KEEP long system_name(u8 *out) { char name[390]; long r = call1(63, (long)name); for (int i = 0; i < 60; i++) out[i] = name[i]; return r; }
//@ i64 map_page i32 u8
KEEP long map_page(int k, u8 v) { u8 *p = (u8 *)call6(9, 0, 4096, 3, 0x22, -1, 0); if ((u64)p > -4096ul) return -1; p[k & 4095] = v; long sum = 0; for (int i = 0; i < 4096; i++) sum += p[i] * (i & 7); return sum + call3(11, (long)p, 4096, 0); }
//@ i64 bad_file i32 u8*
KEEP long bad_file(int k, u8 *p) { long r = call3(0, -1 - (k & 7), (long)p, 5); return r < 0 && r > -4096 ? -r : r; }
//@ i64 any_call u8 i64
KEEP long any_call(u8 k, long a) { static const u8 numbers[4] = { 39, 102, 104, 110 }; return call1(numbers[k & 3], a); }

//@ u64 counters u64* i32
KEEP u64 counters(u64 *p, int k) { u64 a = __atomic_fetch_add(&p[0], k, 5), b = __atomic_add_fetch(&p[1], 1, 5), c = __atomic_fetch_sub((u32 *)&p[2], k, 5); return a * 7 + b * 3 + c; }
//@ u32 bits u32* u8
KEEP u32 bits(u32 *p, u8 k) { u32 a = __atomic_fetch_or(&p[0], 1u << (k & 31), 5), b = __atomic_and_fetch(&p[1], ~(u32)k, 5), c = __atomic_fetch_xor(&p[2], k, 5); return (a >> (k & 31) & 1) + b * 5 + c; }
//@ i32 last_one i32*
KEEP int last_one(int *p) { return __atomic_sub_fetch(p, 1, 5) == 0 ? 100 : 5; }
//@ u64 swap u64* u64
KEEP u64 swap(u64 *p, u64 v) { return __atomic_exchange_n(p, v, 5) + __atomic_exchange_n((u8 *)&p[1], (u8)v, 5); }
//@ i32 compare_swap i32* i32 i32
KEEP int compare_swap(int *p, int old, int v) { int seen = old; int done = __atomic_compare_exchange_n(p, &seen, v, 0, 5, 5); return done * 1000 + seen; }
//@ u32 largest u32* u32
KEEP u32 largest(u32 *p, u32 v) { u32 now = *p; while (now < v && !__atomic_compare_exchange_n(p, &now, v, 0, 5, 5)) { } return *p; }
// Whether the old value was negative, for every size.
//@ i32 old_signs i32* i32
KEEP int old_signs(int *p, int v) {
    int r = __atomic_exchange_n(&p[0], v, 5) < 0 ? 1 : 0;
    if (__atomic_fetch_add((long *)&p[2], v, 5) < 0) r += 2;
    if (__atomic_exchange_n((short *)&p[4], v, 5) < 0) r += 4;
    if (__atomic_fetch_sub((signed char *)&p[5], v, 5) < v) r += 8;
    return __atomic_exchange_n((long *)&p[6], v, 5) < v ? r + 16 : r;
}
//@ i32 swap_pair u64* u64 u64
KEEP int swap_pair(u64 *raw, u64 a, u64 b) { u64 *p = (u64 *)(((u64)raw + 15) & ~15ul), low = p[0], high = b & 1 ? p[1] : b; u8 done; __asm__ volatile("lock cmpxchg16b %1\n\tsetz %0" : "=q"(done), "+m"(*(unsigned __int128 *)p), "+a"(low), "+d"(high) : "b"(a), "c"(b) : "cc", "memory"); return done + (int)(low ^ high); }
//@ i64 ordered i64* i64
KEEP long ordered(long *p, long v) { __atomic_store_n(&p[0], v, 5); __atomic_thread_fence(5); long r = p[1]; __asm__ volatile("lfence\n\tsfence\n\tmfence" : : : "memory"); return r + p[0]; }

//@ i32 clock_runs i32
KEEP int clock_runs(int k) { u32 core; u64 a = __builtin_ia32_rdtsc(); for (volatile int i = 0; i < 100; i++) { } u64 b = __builtin_ia32_rdtscp(&core); return b > a && core < 65536 ? k : -1; }
//@ u32 rounding u8
KEEP u32 rounding(u8 k) { u32 old = __builtin_ia32_stmxcsr(); __builtin_ia32_ldmxcsr((old & ~0x6000u) | (k & 3) << 13); u32 now = __builtin_ia32_stmxcsr(); __builtin_ia32_ldmxcsr(old); return now & 0x7fc0; }
//@ i32 has_random i32
KEEP int has_random(int k) { u64 v; u8 has_one; __asm__ volatile("rdrand %0\n\tsetc %1" : "=r"(v), "=q"(has_one) : : "cc"); return has_one ? k : (int)v; }
//@ i32 flushed u8* u8
KEEP int flushed(u8 *p, u8 k) { p[k & 63] ^= k; __asm__ volatile("clflush %0" : "+m"(p[k & 63])); return p[k & 63]; }

// The mask for the gather is made once, before the loop.
//@ i32 gathered i32* i32*
KEEP __attribute__((target("avx2"))) int gathered(int *out, const int *base) { __m256i low = _mm256_set1_epi32(15); for (long i = 0; i < 16; i += 8) { __m256i at = _mm256_and_si256(_mm256_loadu_si256((const __m256i *)(base + i)), low); _mm256_storeu_si256((__m256i *)(out + i), _mm256_i32gather_epi32(base, at, 4)); } return out[3]; }
// `lea` leaves the segment out.
//@ i64 beside_segment i32
KEEP long beside_segment(int k) { static const int three[3] = { 7, 21, 63 }; const int *p; __asm__("lea %%fs:%1, %0" : "=r"(p) : "m"(three)); return p[(unsigned)k % 3] + (long)k; }
// Variables that each thread has its own copy of, which a library finds in several ways.
static __thread long total = 5;
__thread int shared_numbers[4] = { 1, 2, 3, 4 };
static __thread u8 zeros[100];
static __thread long early __attribute__((tls_model("initial-exec"))) = 11;
// Each thread starts with addresses, which the loader fills in.
static KEEP long compute_pi(long k) { return 314159 + k; }
static const char letters[] = "relocated";
struct cache { long uses; long (*compute)(long); const char *text; };
static __thread struct cache cache = { 0, compute_pi, letters + 2 };
KEEP void set_cache(long (*compute)(long)) { cache.compute = compute; cache.text++; }
//@ i64 uses_cache i32
KEEP long uses_cache(int k) { return cache.compute(k) * 3 + cache.text[k & 3] + (cache.uses++ & 0); }
//@ i64 per_thread i32 i64
KEEP long per_thread(int k, long a) { total += a; shared_numbers[k & 3] ^= k; zeros[k & 63]++; return total * 3 + shared_numbers[(k + 1) & 3] + zeros[k & 63]; }
//@ i64 per_thread_early i64
KEEP long per_thread_early(long a) { early = early * 3 + a; return early; }
//@ u64 per_thread_place i32
KEEP u64 per_thread_place(int k) { u8 *volatile p = &zeros[k & 63]; *p += 3; return *p + p[1]; }

// `enter` in place of the usual three instructions, also with the frames of two enclosing functions.
//@ i64 entered i64 i64
long entered(long a, long b); __asm__(".text\n.globl entered\n.type entered,@function\nentered:\n enter $32, $0\n mov %rdi, -8(%rbp)\n mov %rsi, (%rsp)\n mov 24(%rsp), %rax\n lea (%rax,%rax,2), %rax\n sub -32(%rbp), %rax\n leave\n ret\n.size entered,.-entered\n");
//@ i64 entered_deep i64 i64
long entered_deep(long a, long b); __asm__(".text\n.globl entered_deep\n.type entered_deep,@function\nentered_deep:\n push %rbp\n mov %rsp, %rbp\n push %rdi\n push %rsi\n enter $16, $3\n mov -8(%rbp), %rax\n mov -16(%rbp), %rcx\n lea (%rax,%rcx,4), %rax\n mov -24(%rbp), %rcx\n sub %rbp, %rcx\n add %rcx, %rax\n mov %rdi, (%rsp)\n add 40(%rsp), %rax\n sub 40(%rsp), %rax\n add -40(%rbp), %rax\n leave\n pop %rsi\n pop %rdi\n pop %rbp\n ret\n.size entered_deep,.-entered_deep\n");
