// Cryptography as programs use it: whole rounds with the instructions that ARM64 has for it.
//@only arm64
#include <arm_neon.h>
#include <stdint.h>
typedef uint8_t u8; typedef uint32_t u32; typedef uint64_t u64;
#define AES __attribute__((target("+aes")))
#define SHA2 __attribute__((target("+sha2")))
#define SHA3 __attribute__((target("arch=armv8.2-a+sha3")))
#define SM4 __attribute__((target("arch=armv8.2-a+sm4")))

// Buffers have 96 bytes, which is enough for 6 blocks or keys.
//@ void aes_encrypt u8* u8* n
AES void aes_encrypt(u8 *to, const u8 *keys, int n) { uint8x16_t v = vld1q_u8(to); for (int i = 0; i < n; i++) v = vaesmcq_u8(vaeseq_u8(v, vld1q_u8(keys + i % 5 * 16))); vst1q_u8(to, veorq_u8(vaeseq_u8(v, vld1q_u8(keys)), vld1q_u8(keys + 80))); }
//@ void aes_cbc_decrypt u8* u8* u8*
AES void aes_cbc_decrypt(u8 *data, const u8 *keys, u8 *iv) { uint8x16_t last = vld1q_u8(iv); for (int b = 0; b < 6; b++) { uint8x16_t in = vld1q_u8(data + b * 16), v = in; for (int i = 5; i > 1; i--) v = vaesimcq_u8(vaesdq_u8(v, vld1q_u8(keys + i * 16))); v = veorq_u8(vaesdq_u8(v, vld1q_u8(keys + 16)), vld1q_u8(keys)); vst1q_u8(data + b * 16, veorq_u8(v, last)); last = in; } vst1q_u8(iv, last); }
//@ void aes_counter u8* u8* u32 n
AES void aes_counter(u8 *data, const u8 *keys, u32 start, int n) { uint32x4_t c = vld1q_u32((const u32 *)keys); for (int b = 0; b + 4 <= n; b += 4) { uint8x16_t v = vreinterpretq_u8_u32(vsetq_lane_u32(__builtin_bswap32(start + b), c, 3)); for (int i = 0; i < 4; i++) v = vaesmcq_u8(vaeseq_u8(v, vld1q_u8(keys + i * 16))); v = vaeseq_u8(v, vld1q_u8(keys + 64)); vst1q_u8(data + b * 4, veorq_u8(v, vld1q_u8(data + b * 4))); } }
//@ void aes_key u8* u32
AES void aes_key(u8 *keys, u32 round) { uint32x4_t k = vld1q_u32((u32 *)keys); for (int i = 1; i < 6; i++) { u32 last = vgetq_lane_u32(k, 3); uint8x16_t s = vaeseq_u8(vreinterpretq_u8_u32(vdupq_n_u32(last)), vdupq_n_u8(0)); u32 t = vgetq_lane_u32(vreinterpretq_u32_u8(s), 0); t = (t >> 8 | t << 24) ^ round << i; uint32x4_t z = vdupq_n_u32(0); k = veorq_u32(k, vextq_u32(z, k, 3)); k = veorq_u32(k, vextq_u32(z, k, 2)); k = veorq_u32(k, vdupq_n_u32(t)); vst1q_u32((u32 *)(keys + i * 16), k); } }
//@ void hash_of_gcm u8* u8* n
AES void hash_of_gcm(u8 *x, const u8 *data, int n) {
    poly64x2_t h = vreinterpretq_p64_u8(vld1q_u8(data));
    uint8x16_t v = vld1q_u8(x);
    for (int i = 0; i < n; i++) {
        poly64x2_t a = vreinterpretq_p64_u8(veorq_u8(v, vld1q_u8(data + i % 6 * 16)));
        uint8x16_t low = vreinterpretq_u8_p128(vmull_p64(vgetq_lane_p64(a, 0), vgetq_lane_p64(h, 0))), high = vreinterpretq_u8_p128(vmull_high_p64(a, h));
        uint8x16_t middle = vreinterpretq_u8_p128(vmull_p64(vgetq_lane_p64(a, 0) ^ vgetq_lane_p64(a, 1), vgetq_lane_p64(h, 0) ^ vgetq_lane_p64(h, 1)));
        middle = veorq_u8(middle, veorq_u8(low, high));
        uint8x16_t z = vdupq_n_u8(0);
        low = veorq_u8(low, vextq_u8(z, middle, 8));
        high = veorq_u8(high, vextq_u8(middle, z, 8));
        uint8x16_t fold = vreinterpretq_u8_p128(vmull_p64(vgetq_lane_p64(vreinterpretq_p64_u8(high), 0), 0x87));
        v = veorq_u8(veorq_u8(low, fold), vrbitq_u8(high));
    }
    vst1q_u8(x, v);
}
//@ void sha1_rounds u32* u32*
SHA2 void sha1_rounds(u32 *state, const u32 *data) {
    uint32x4_t abcd = vld1q_u32(state), w[4] = { vld1q_u32(data), vld1q_u32(data + 4), vld1q_u32(data + 8), vld1q_u32(data + 12) };
    u32 e = state[4];
    for (int i = 0; i < 20; i++) {
        uint32x4_t t = vaddq_u32(w[0], vdupq_n_u32(i < 5 ? 0x5a827999 : i < 10 ? 0x6ed9eba1 : i < 15 ? 0x8f1bbcdc : 0xca62c1d6)), next = vsha1su1q_u32(vsha1su0q_u32(w[0], w[1], w[2]), w[3]);
        u32 f = vsha1h_u32(vgetq_lane_u32(abcd, 0));
        abcd = i < 5 ? vsha1cq_u32(abcd, e, t) : i < 10 || i >= 15 ? vsha1pq_u32(abcd, e, t) : vsha1mq_u32(abcd, e, t);
        e = f; w[0] = w[1]; w[1] = w[2]; w[2] = w[3]; w[3] = next;
    }
    vst1q_u32(state, vaddq_u32(abcd, vld1q_u32(state))); state[4] += e;
}
//@ void sha256_rounds u32* u32* u32*
SHA2 void sha256_rounds(u32 *state, const u32 *data, const u32 *k) {
    uint32x4_t a = vld1q_u32(state), b = vld1q_u32(state + 4), w[4] = { vld1q_u32(data), vld1q_u32(data + 4), vld1q_u32(data + 8), vld1q_u32(data + 12) };
    for (int i = 0; i < 16; i++) { uint32x4_t t = vaddq_u32(w[i & 3], vld1q_u32(k + i)), old = a; a = vsha256hq_u32(a, b, t); b = vsha256h2q_u32(b, old, t); w[i & 3] = vsha256su1q_u32(vsha256su0q_u32(w[i & 3], w[(i + 1) & 3]), w[(i + 2) & 3], w[(i + 3) & 3]); }
    vst1q_u32(state, vaddq_u32(a, vld1q_u32(state))); vst1q_u32(state + 4, vaddq_u32(b, vld1q_u32(state + 4)));
}
//@ void sha512_rounds u64* u64* u64*
SHA3 void sha512_rounds(u64 *state, const u64 *data, const u64 *k) {
    uint64x2_t ab = vld1q_u64(state), cd = vld1q_u64(state + 2), ef = vld1q_u64(state + 4), gh = vld1q_u64(state + 6), w[8];
    for (int i = 0; i < 8; i++) w[i] = vld1q_u64(data + 2 * i);
    for (int i = 0; i < 40; i++) {
        uint64x2_t t = vaddq_u64(w[i & 7], vld1q_u64(k + i)), sum = vaddq_u64(vextq_u64(t, t, 1), gh);
        uint64x2_t x = vsha512hq_u64(sum, vextq_u64(ef, gh, 1), vextq_u64(cd, ef, 1));
        gh = ef; ef = vaddq_u64(cd, x); cd = ab; ab = vsha512h2q_u64(x, vextq_u64(ab, cd, 1), ab);
        w[i & 7] = vsha512su1q_u64(vsha512su0q_u64(w[i & 7], w[(i + 1) & 7]), w[(i + 7) & 7], vextq_u64(w[(i + 4) & 7], w[(i + 5) & 7], 1));
    }
    vst1q_u64(state, ab); vst1q_u64(state + 2, cd); vst1q_u64(state + 4, ef); vst1q_u64(state + 6, gh);
}
//@ void keccak_steps u64* n
SHA3 void keccak_steps(u64 *a, int n) {
    for (int round = 0; round < n; round++) {
        uint64x2_t c[5], d[5];
        for (int x = 0; x < 5; x++) c[x] = veor3q_u64(vld1q_u64(a + x), vld1q_u64(a + x + 5), veor3q_u64(vld1q_u64(a + x + 10), vld1q_u64(a + x + 15), vld1q_u64(a + x + 20)));
        for (int x = 0; x < 5; x++) d[x] = vrax1q_u64(c[(x + 4) % 5], c[(x + 1) % 5]);
        for (int y = 0; y < 5; y++) { uint64x2_t r[5]; for (int x = 0; x < 5; x++) r[x] = vxarq_u64(vld1q_u64(a + 5 * y + x), d[x], 27); for (int x = 0; x < 5; x++) vst1q_lane_u64(a + 5 * y + x, vbcaxq_u64(r[x], r[(x + 2) % 5], r[(x + 1) % 5]), 0); }
    }
}
//@ void sm4_rounds u32* u32*
SM4 void sm4_rounds(u32 *data, const u32 *key) { uint32x4_t k = vld1q_u32(key), v = vld1q_u32(data); for (int i = 0; i < 8; i++) { k = vsm4ekeyq_u32(k, vld1q_u32(key + 4 + i)); v = vsm4eq_u32(v, k); } vst1q_u32(data, vrev64q_u32(vextq_u32(v, v, 2))); }
