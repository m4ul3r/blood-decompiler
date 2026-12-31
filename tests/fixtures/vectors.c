// Functions that take and return whole vector registers, or only numbers that look like that, for tools/roundtrip.py: see
// roundtrip.c for what the `//@` lines mean. The callers are in a library of their own, which the decompiler does not get
// to see, so only the function itself shows that the upper half matters.
//@only x86-64
#include <emmintrin.h>
#include <stdint.h>

#define KEEP __attribute__((noinline))

struct four_small { float a, b, c, d; };

#ifndef OUTSIDE
KEEP __m128i sums(__m128i a, __m128i b) { return _mm_add_epi32(a, b); }
KEEP __m128 products(__m128 a, __m128 b) { return _mm_mul_ps(a, b); }
KEEP __m128d halves(__m128d a) { return _mm_mul_pd(a, _mm_set1_pd(0.5)); }
KEEP __m128i mixed(__m128i a, double x, __m128 b) { return _mm_xor_si128(_mm_add_epi32(a, _mm_castps_si128(b)), _mm_castpd_si128(_mm_set1_pd(x))); }
KEEP __m128i loaded(const __m128i *from) { return _mm_loadu_si128(from); }
KEEP __m128d twice(double x) { return _mm_set1_pd(x); }
KEEP __m128d constants(void) { return _mm_setr_pd(1.5, -2.5); }
KEEP __m128d lower_from(__m128d a, __m128d b) { return _mm_move_sd(a, b); }
KEEP __m128i without_upper(__m128i a) { return _mm_move_epi64(a); }
KEEP __m128i one_lane(__m128i a, int x) { return _mm_insert_epi16(a, x, 2); }
KEEP __m128i chosen(__m128i a, __m128i b, int k) { if (k & 1) return a; return k & 2 ? _mm_sub_epi16(a, b) : _mm_slli_epi64(b, 3); }
KEEP int last_lane(__m128i a) { return _mm_extract_epi16(a, 7); }
KEEP double magnitude(double x) { return x < 0 ? -x : __builtin_fabs(x + 1); }
KEEP __m128d flipped(__m128d a) { return _mm_xor_pd(a, _mm_set1_pd(-0.0)); }
KEEP __m128d through_other(__m128d a, __m128d b) { return flipped(_mm_add_pd(a, b)); }
KEEP struct four_small four_sums(struct four_small x, struct four_small y) { return (struct four_small){ x.a + y.a, x.b + y.b, x.c + y.c, x.d + y.d }; }
#else
//@outside
__m128i sums(__m128i a, __m128i b);
__m128 products(__m128 a, __m128 b);
__m128d halves(__m128d a);
__m128i mixed(__m128i a, double x, __m128 b);
__m128i loaded(const __m128i *from);
__m128d twice(double x);
__m128d constants(void);
__m128d lower_from(__m128d a, __m128d b);
__m128i without_upper(__m128i a);
__m128i one_lane(__m128i a, int x);
__m128i chosen(__m128i a, __m128i b, int k);
int last_lane(__m128i a);
double magnitude(double x);
__m128d through_other(__m128d a, __m128d b);
struct four_small four_sums(struct four_small x, struct four_small y);

static int64_t both(__m128i v) { int64_t w[2]; _mm_storeu_si128((__m128i *)w, v); return w[0] ^ (w[1] * 31); }
static __m128i pair(int64_t a, int64_t b) { return _mm_set_epi64x(b, a); }

//@ i64 uses_sums i64 i64
int64_t uses_sums(int64_t a, int64_t b) { return both(sums(pair(a, b), pair(b, a + 1))); }
//@ i64 uses_products i32 i32
int64_t uses_products(int a, int b) { return both(_mm_castps_si128(products(_mm_cvtepi32_ps(pair(a, b)), _mm_cvtepi32_ps(pair(b, a))))); }
//@ i64 uses_halves i32 i32
int64_t uses_halves(int a, int b) { return both(_mm_castpd_si128(halves(_mm_setr_pd(a, b)))); }
//@ i64 uses_mixed i64 i64 i32
int64_t uses_mixed(int64_t a, int64_t b, int x) { return both(mixed(pair(a, b), x, _mm_castsi128_ps(pair(b, a)))); }
//@ i64 uses_loaded i64 i64
int64_t uses_loaded(int64_t a, int64_t b) { int64_t w[2] = { a, b }; return both(loaded((const __m128i *)w)); }
//@ i64 uses_twice i32
int64_t uses_twice(int a) { return both(_mm_castpd_si128(twice(a))); }
//@ i64 uses_constants
int64_t uses_constants(void) { return both(_mm_castpd_si128(constants())); }
//@ i64 uses_lower_from i64 i64
int64_t uses_lower_from(int64_t a, int64_t b) { return both(_mm_castpd_si128(lower_from(_mm_castsi128_pd(pair(a, b)), _mm_castsi128_pd(pair(b, a))))); }
//@ i64 uses_without_upper i64 i64
int64_t uses_without_upper(int64_t a, int64_t b) { return both(without_upper(pair(a, b))); }
//@ i64 uses_one_lane i64 i64 i32
int64_t uses_one_lane(int64_t a, int64_t b, int x) { return both(one_lane(pair(a, b), x)); }
//@ i64 uses_chosen i64 i64 i32
int64_t uses_chosen(int64_t a, int64_t b, int k) { return both(chosen(pair(a, b), pair(b, a), k)); }
//@ i32 uses_last_lane i64 i64
int uses_last_lane(int64_t a, int64_t b) { return last_lane(pair(a, b)); }
//@ f64 uses_magnitude f64
double uses_magnitude(double x) { return magnitude(x); }
//@ i64 uses_through_other i32 i32
int64_t uses_through_other(int a, int b) { return both(_mm_castpd_si128(through_other(_mm_setr_pd(a, b), _mm_setr_pd(b, 3)))); }
//@ i64 uses_four_sums i32 i32
int64_t uses_four_sums(int a, int b) { struct four_small s = four_sums((struct four_small){ a, b, 1, 2 }, (struct four_small){ b, 3, a, b }); return both(_mm_castps_si128(_mm_setr_ps(s.a, s.b, s.c, s.d))); }
#endif
