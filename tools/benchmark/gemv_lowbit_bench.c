// Isolated low-bit matrix-vector kernels (the decode step is one matrix-vector product per weight matrix): how many bytes per second can a plain, tight kernel read and multiply
// for int2, int4 and int8 weights, on this CPU, at 1, 2 and 4 threads? It gives the kernel-level ceiling next to which the decode rate of a runtime can be judged
// (hypothesis: a runtime far below it is software-limited, one at it is memory-limited). Own code, no third-party kernel: the weights are unsigned codes (int2: 0..3, int4: 0..15, int8: 0..127),
// the activation is int8; the product is exact integer arithmetic and every variant is compared with a scalar reference on a small case before it is timed.
//
// Packing (chosen for the kernel, not a model format): within a block of 64 bytes, byte j holds the weights j, 64+j, ... at the bit positions 0, B, 2B, ... (B = bits per weight), so that a mask and a shift
// give 64 weights that meet 64 consecutive activations. Rows of K weights; K is a multiple of 256.
//
// Build: gcc -O3 -march=native -pthread gemv_lowbit_bench.c -o gemv   (x86-64: AVX2 and, when the CPU has it, AVX-512 VNNI; aarch64: NEON sdot)
// Run:   ./gemv <megabytes of weights per variant> <threads> [repeat]    prints one JSON line per variant.
#define _GNU_SOURCE
#include <inttypes.h>
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#if defined(__x86_64__)
#include <immintrin.h>
#elif defined(__aarch64__)
#include <arm_neon.h>
#endif

enum { K = 4096 };

static double now(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return t.tv_sec + t.tv_nsec * 1e-9; }

static uint64_t rng_state = 88172645463325252ULL;
static uint8_t rnd8(void) { rng_state ^= rng_state << 13; rng_state ^= rng_state >> 7; rng_state ^= rng_state << 17; return (uint8_t)(rng_state >> 24); }

// ---------------------------------------------------------------- scalar reference (the definition of the packing)
static int32_t ref_row(const uint8_t *w, const int8_t *x, int bits) {
    int per = 8 / bits, mask = (1 << bits) - 1;
    int32_t acc = 0;
    for (int blk = 0; blk < K / (64 * per); blk++)
        for (int j = 0; j < 64; j++) {
            uint8_t b = w[blk * 64 + j];
            for (int s = 0; s < per; s++) acc += (int32_t)((b >> (s * bits)) & mask) * x[blk * 64 * per + s * 64 + j];
        }
    return acc;
}

#if defined(__x86_64__)
// ---------------------------------------------------------------- AVX2 (maddubs + madd), 256-bit: 32 bytes per step, so a 64-byte block is two halves
__attribute__((target("avx2"))) static inline __attribute__((always_inline)) int32_t row_avx2_impl(const uint8_t *w, const int8_t *x, const int bits) {
    int per = 8 / bits;
    __m256i m = _mm256_set1_epi8((char)((1 << bits) - 1)), ones = _mm256_set1_epi16(1), acc0 = _mm256_setzero_si256(), acc1 = _mm256_setzero_si256();
    for (int blk = 0; blk < K / (64 * per); blk++)
        for (int half = 0; half < 2; half++) {
            __m256i b = _mm256_loadu_si256((const __m256i *)(w + blk * 64 + half * 32));
            for (int s = 0; s < per; s++) {
                __m256i code = _mm256_and_si256(s ? _mm256_srli_epi16(b, s * bits) : b, m);
                __m256i a = _mm256_loadu_si256((const __m256i *)(x + blk * 64 * per + s * 64 + half * 32));
                __m256i p = _mm256_madd_epi16(_mm256_maddubs_epi16(code, a), ones);
                if (s & 1) acc1 = _mm256_add_epi32(acc1, p); else acc0 = _mm256_add_epi32(acc0, p);
            }
        }
    __m256i t = _mm256_add_epi32(acc0, acc1);
    __m128i h = _mm_add_epi32(_mm256_castsi256_si128(t), _mm256_extracti128_si256(t, 1));
    h = _mm_add_epi32(h, _mm_shuffle_epi32(h, 0x4E)); h = _mm_add_epi32(h, _mm_shuffle_epi32(h, 0xB1));
    return _mm_cvtsi128_si32(h);
}
__attribute__((target("avx2"))) static int32_t row_avx2_2(const uint8_t *w, const int8_t *x, int bits) { (void)bits; return row_avx2_impl(w, x, 2); }
__attribute__((target("avx2"))) static int32_t row_avx2_4(const uint8_t *w, const int8_t *x, int bits) { (void)bits; return row_avx2_impl(w, x, 4); }
__attribute__((target("avx2"))) static int32_t row_avx2_8(const uint8_t *w, const int8_t *x, int bits) { (void)bits; return row_avx2_impl(w, x, 8); }
// ---------------------------------------------------------------- AVX-512 VNNI (vpdpbusd), 512-bit: one 64-byte block per load
__attribute__((target("avx512f,avx512bw,avx512vnni"))) static inline __attribute__((always_inline)) int32_t row_vnni_impl(const uint8_t *w, const int8_t *x, const int bits) {
    int per = 8 / bits;
    __m512i m = _mm512_set1_epi8((char)((1 << bits) - 1)), acc0 = _mm512_setzero_si512(), acc1 = _mm512_setzero_si512();
    for (int blk = 0; blk < K / (64 * per); blk++) {
        __m512i b = _mm512_loadu_si512((const void *)(w + blk * 64));
        for (int s = 0; s < per; s++) {
            __m512i code = _mm512_and_si512(s ? _mm512_srli_epi16(b, s * bits) : b, m);
            __m512i a = _mm512_loadu_si512((const void *)(x + blk * 64 * per + s * 64));
            if (s & 1) acc1 = _mm512_dpbusd_epi32(acc1, code, a); else acc0 = _mm512_dpbusd_epi32(acc0, code, a);
        }
    }
    return _mm512_reduce_add_epi32(_mm512_add_epi32(acc0, acc1));
}
__attribute__((target("avx512f,avx512bw,avx512vnni"))) static int32_t row_vnni_2(const uint8_t *w, const int8_t *x, int bits) { (void)bits; return row_vnni_impl(w, x, 2); }
__attribute__((target("avx512f,avx512bw,avx512vnni"))) static int32_t row_vnni_4(const uint8_t *w, const int8_t *x, int bits) { (void)bits; return row_vnni_impl(w, x, 4); }
__attribute__((target("avx512f,avx512bw,avx512vnni"))) static int32_t row_vnni_8(const uint8_t *w, const int8_t *x, int bits) { (void)bits; return row_vnni_impl(w, x, 8); }
#if defined(__GNUC__) && __GNUC__ >= 12 && !defined(NO_AVXVNNI)
// ---------------------------------------------------------------- AVX-VNNI (VEX-coded vpdpbusd on 256-bit registers: Intel from the 12th generation without AVX-512, Zen 5)
#define HAVE_AVXVNNI 1
__attribute__((target("avx2,avxvnni"))) static inline __attribute__((always_inline)) int32_t row_avxvnni_impl(const uint8_t *w, const int8_t *x, const int bits) {
    int per = 8 / bits;
    __m256i m = _mm256_set1_epi8((char)((1 << bits) - 1)), acc0 = _mm256_setzero_si256(), acc1 = _mm256_setzero_si256();
    for (int blk = 0; blk < K / (64 * per); blk++)
        for (int half = 0; half < 2; half++) {
            __m256i b = _mm256_loadu_si256((const __m256i *)(w + blk * 64 + half * 32));
            for (int s = 0; s < per; s++) {
                __m256i code = _mm256_and_si256(s ? _mm256_srli_epi16(b, s * bits) : b, m);
                __m256i a = _mm256_loadu_si256((const __m256i *)(x + blk * 64 * per + s * 64 + half * 32));
                if (s & 1) acc1 = _mm256_dpbusd_avx_epi32(acc1, code, a); else acc0 = _mm256_dpbusd_avx_epi32(acc0, code, a);
            }
        }
    __m256i t = _mm256_add_epi32(acc0, acc1);
    __m128i h = _mm_add_epi32(_mm256_castsi256_si128(t), _mm256_extracti128_si256(t, 1));
    h = _mm_add_epi32(h, _mm_shuffle_epi32(h, 0x4E)); h = _mm_add_epi32(h, _mm_shuffle_epi32(h, 0xB1));
    return _mm_cvtsi128_si32(h);
}
__attribute__((target("avx2,avxvnni"))) static int32_t row_avxvnni_2(const uint8_t *w, const int8_t *x, int bits) { (void)bits; return row_avxvnni_impl(w, x, 2); }
__attribute__((target("avx2,avxvnni"))) static int32_t row_avxvnni_4(const uint8_t *w, const int8_t *x, int bits) { (void)bits; return row_avxvnni_impl(w, x, 4); }
__attribute__((target("avx2,avxvnni"))) static int32_t row_avxvnni_8(const uint8_t *w, const int8_t *x, int bits) { (void)bits; return row_avxvnni_impl(w, x, 8); }
#endif
#elif defined(__aarch64__)
// ---------------------------------------------------------------- NEON sdot (signed codes 0..max fit in int8)
static inline __attribute__((always_inline)) int32_t row_neon_impl(const uint8_t *w, const int8_t *x, const int bits) {
    int per = 8 / bits;
    uint8x16_t m = vdupq_n_u8((uint8_t)((1 << bits) - 1));
    int32x4_t acc0 = vdupq_n_s32(0), acc1 = vdupq_n_s32(0);
    for (int blk = 0; blk < K / (64 * per); blk++)
        for (int q = 0; q < 4; q++) {
            uint8x16_t b = vld1q_u8(w + blk * 64 + q * 16);
            for (int s = 0; s < per; s++) {
                uint8x16_t code = vandq_u8(vshlq_u8(b, vdupq_n_s8((int8_t)-(s * bits))), m);
                int8x16_t a = vld1q_s8(x + blk * 64 * per + s * 64 + q * 16);
                if (s & 1) acc1 = vdotq_s32(acc1, vreinterpretq_s8_u8(code), a); else acc0 = vdotq_s32(acc0, vreinterpretq_s8_u8(code), a);
            }
        }
    return vaddvq_s32(vaddq_s32(acc0, acc1));
}
static int32_t row_neon_2(const uint8_t *w, const int8_t *x, int bits) { (void)bits; return row_neon_impl(w, x, 2); }
static int32_t row_neon_4(const uint8_t *w, const int8_t *x, int bits) { (void)bits; return row_neon_impl(w, x, 4); }
static int32_t row_neon_8(const uint8_t *w, const int8_t *x, int bits) { (void)bits; return row_neon_impl(w, x, 8); }
#endif

#define PICK(f, b) ((b) == 2 ? f##_2 : (b) == 4 ? f##_4 : f##_8)  /* the bit width is a compile-time constant inside each kernel: a run-time shift count made the 256-bit int2 kernels slow on some CPUs */
typedef int32_t (*row_fn)(const uint8_t *, const int8_t *, int);

typedef struct { const uint8_t *w; const int8_t *x; int bits; row_fn fn; size_t row_bytes; size_t r0, r1; int32_t sink; } Job;

static void *worker(void *p) {
    Job *j = (Job *)p;
    int32_t s = 0;
    for (size_t r = j->r0; r < j->r1; r++) s += j->fn(j->w + r * j->row_bytes, j->x, j->bits);
    j->sink = s;
    return NULL;
}

static double run(const uint8_t *w, const int8_t *x, int bits, row_fn fn, size_t rows, int threads, int repeat, int32_t *check) {
    size_t row_bytes = (size_t)K * bits / 8;
    double best = 1e9;
    for (int it = 0; it < repeat + 1; it++) {
        pthread_t th[64]; Job jobs[64];
        double t0 = now();
        for (int t = 0; t < threads; t++) {
            jobs[t] = (Job){w, x, bits, fn, row_bytes, rows * t / threads, rows * (t + 1) / threads, 0};
            pthread_create(&th[t], NULL, worker, &jobs[t]);
        }
        int32_t s = 0;
        for (int t = 0; t < threads; t++) { pthread_join(th[t], NULL); s += jobs[t].sink; }
        double dt = now() - t0;
        *check = s;
        if (it > 0 && dt < best) best = dt;  // the first pass pages the buffer in
    }
    return best;
}

static double read_only(const uint8_t *w, size_t bytes, int threads, int repeat);
typedef struct { const uint8_t *w; size_t n; uint64_t sink; } RJob;
static void *rworker(void *p) {
    RJob *j = (RJob *)p; uint64_t s = 0;
    const uint64_t *q = (const uint64_t *)j->w;
    for (size_t i = 0; i < j->n / 8; i += 8) s += q[i] + q[i + 1] + q[i + 2] + q[i + 3] + q[i + 4] + q[i + 5] + q[i + 6] + q[i + 7];
    j->sink = s; return NULL;
}
static double read_only(const uint8_t *w, size_t bytes, int threads, int repeat) {
    double best = 1e9;
    for (int it = 0; it < repeat + 1; it++) {
        pthread_t th[64]; RJob jobs[64];
        double t0 = now();
        for (int t = 0; t < threads; t++) { jobs[t] = (RJob){w + bytes / threads * t, bytes / threads, 0}; pthread_create(&th[t], NULL, rworker, &jobs[t]); }
        for (int t = 0; t < threads; t++) pthread_join(th[t], NULL);
        double dt = now() - t0;
        if (it > 0 && dt < best) best = dt;
    }
    return best;
}

int main(int argc, char **argv) {
    size_t mb = argc > 1 ? (size_t)atol(argv[1]) : 512;
    int threads = argc > 2 ? atoi(argv[2]) : 1, repeat = argc > 3 ? atoi(argv[3]) : 4;
    int8_t *x = aligned_alloc(64, K * 2);
    for (int i = 0; i < K * 2; i++) x[i] = (int8_t)((int)(rnd8() % 255) - 127);
    struct { const char *name; int bits; row_fn fn; int needs; } vars[12]; int nv = 0;
#if defined(__x86_64__)
    __builtin_cpu_init();
    if (__builtin_cpu_supports("avx2")) for (int b = 2; b <= 8; b *= 2) { if (b == 4 || b == 2 || b == 8) vars[nv++] = (typeof(vars[0])){b == 2 ? "int2_avx2" : b == 4 ? "int4_avx2" : "int8_avx2", b, PICK(row_avx2, b), 0}; }
    if (__builtin_cpu_supports("avx512vnni") && __builtin_cpu_supports("avx512bw")) for (int b = 2; b <= 8; b *= 2) { vars[nv++] = (typeof(vars[0])){b == 2 ? "int2_vnni" : b == 4 ? "int4_vnni" : "int8_vnni", b, PICK(row_vnni, b), 0}; }
#if defined(HAVE_AVXVNNI)
    if (__builtin_cpu_supports("avxvnni")) for (int b = 2; b <= 8; b *= 2) { vars[nv++] = (typeof(vars[0])){b == 2 ? "int2_avxvnni" : b == 4 ? "int4_avxvnni" : "int8_avxvnni", b, PICK(row_avxvnni, b), 0}; }
#endif
#elif defined(__aarch64__)
    for (int b = 2; b <= 8; b *= 2) vars[nv++] = (typeof(vars[0])){b == 2 ? "int2_sdot" : b == 4 ? "int4_sdot" : "int8_sdot", b, PICK(row_neon, b), 0};
#endif
    size_t bytes = mb << 20;
    uint8_t *buf = aligned_alloc(64, bytes);
    for (size_t i = 0; i < bytes; i++) buf[i] = rnd8();
    printf("{\"kind\":\"read_only\",\"threads\":%d,\"mb\":%zu,\"gb_s\":%.2f}\n", threads, mb, bytes / read_only(buf, bytes, threads, repeat) / 1e9);
    for (int v = 0; v < nv; v++) {
        int bits = vars[v].bits;
        // int8 weights stay below 128 so that the signed-by-unsigned AVX2 products cannot saturate
        if (bits == 8) for (size_t i = 0; i < bytes; i++) buf[i] &= 0x7F;
        size_t row_bytes = (size_t)K * bits / 8, rows = bytes / row_bytes;
        int32_t small_ref = 0, small_got = 0, junk = 0;
        for (int r = 0; r < 16; r++) { small_ref += ref_row(buf + r * row_bytes, x, bits); small_got += vars[v].fn(buf + r * row_bytes, x, bits); }
        if (small_ref != small_got) { printf("{\"kind\":\"variant\",\"name\":\"%s\",\"error\":\"differs from the scalar reference\",\"ref\":%d,\"got\":%d}\n", vars[v].name, small_ref, small_got); continue; }
        double dt = run(buf, x, bits, vars[v].fn, rows, threads, repeat, &junk);
        printf("{\"kind\":\"variant\",\"name\":\"%s\",\"bits\":%d,\"threads\":%d,\"mb\":%zu,\"seconds\":%.5f,\"gb_s\":%.2f,\"gweights_s\":%.2f,\"checked\":true}\n", vars[v].name, bits, threads, mb, dt, bytes / dt / 1e9, bytes * 8.0 / bits / dt / 1e9);
        if (bits == 8) for (size_t i = 0; i < bytes; i++) buf[i] = rnd8();
    }
    return 0;
}
