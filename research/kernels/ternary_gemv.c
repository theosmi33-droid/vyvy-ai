/* Packed ternary matrix-vector product, the core step of one decoded token (BitNet b1.58 style weights -1, 0, +1; int8 activations).
 *
 * Layout: a row of `cols` weights (cols a multiple of 128) is stored in groups of 128 weights = 32 bytes. The byte i of a group holds the weights i, 32+i, 64+i and 96+i at
 * bits 0-1, 2-3, 4-5 and 6-7, as (weight + 1), so every value is 0, 1 or 2. Four weights per byte = 2 bits per weight, no scales here (a scale per row or block multiplies the
 * integer result afterwards). With u = w + 1: sum(w * x) = sum(u * x) - sum(x), which lets the unsigned-by-signed byte multiply of AVX2 do the work.
 *
 * Three functions, same results exactly: a plain scalar reference, the AVX2 kernel, and a float32 matrix-vector product as the speed baseline of an unpacked model.
 * Built by research/kernels/bench_ternary.py with gcc -O3 -mavx2 (the AVX2 function is compiled only when the target has it).
 */
#include <stdint.h>
#include <stddef.h>
#ifdef __AVX2__
#include <immintrin.h>
#endif

void ternary_gemv_ref(const uint8_t *packed, const int8_t *x, int rows, int cols, int32_t *out) {
    int groups = cols / 128;
    for (int r = 0; r < rows; r++) {
        const uint8_t *p = packed + (size_t)r * groups * 32;
        int32_t acc = 0;
        for (int g = 0; g < groups; g++)
            for (int i = 0; i < 32; i++) {
                uint8_t b = p[g * 32 + i];
                for (int k = 0; k < 4; k++) acc += (int32_t)(((b >> (2 * k)) & 3) - 1) * x[g * 128 + k * 32 + i];
            }
        out[r] = acc;
    }
}

int have_avx2(void) {
#ifdef __AVX2__
    return 1;
#else
    return 0;
#endif
}

#ifdef __AVX2__
void ternary_gemv_avx2(const uint8_t *packed, const int8_t *x, int rows, int cols, int32_t *out) {
    int groups = cols / 128;
    const __m256i mask = _mm256_set1_epi8(0x03), ones = _mm256_set1_epi16(1);
    int32_t sx = 0;
    for (int i = 0; i < cols; i++) sx += x[i];
    for (int r = 0; r < rows; r++) {
        const uint8_t *p = packed + (size_t)r * groups * 32;
        __m256i acc = _mm256_setzero_si256();
        for (int g = 0; g < groups; g++) {
            __m256i b = _mm256_loadu_si256((const __m256i *)(p + g * 32));
            const int8_t *xs = x + g * 128;
            __m256i w0 = _mm256_and_si256(b, mask);
            __m256i w1 = _mm256_and_si256(_mm256_srli_epi16(b, 2), mask);
            __m256i w2 = _mm256_and_si256(_mm256_srli_epi16(b, 4), mask);
            __m256i w3 = _mm256_and_si256(_mm256_srli_epi16(b, 6), mask);
            acc = _mm256_add_epi32(acc, _mm256_madd_epi16(_mm256_maddubs_epi16(w0, _mm256_loadu_si256((const __m256i *)(xs))), ones));
            acc = _mm256_add_epi32(acc, _mm256_madd_epi16(_mm256_maddubs_epi16(w1, _mm256_loadu_si256((const __m256i *)(xs + 32))), ones));
            acc = _mm256_add_epi32(acc, _mm256_madd_epi16(_mm256_maddubs_epi16(w2, _mm256_loadu_si256((const __m256i *)(xs + 64))), ones));
            acc = _mm256_add_epi32(acc, _mm256_madd_epi16(_mm256_maddubs_epi16(w3, _mm256_loadu_si256((const __m256i *)(xs + 96))), ones));
        }
        __m128i s = _mm_add_epi32(_mm256_castsi256_si128(acc), _mm256_extracti128_si256(acc, 1));
        s = _mm_add_epi32(s, _mm_shuffle_epi32(s, 0x4E));
        s = _mm_add_epi32(s, _mm_shuffle_epi32(s, 0xB1));
        out[r] = _mm_cvtsi128_si32(s) - sx;
    }
}
#endif

void f32_gemv(const float *w, const float *x, int rows, int cols, float *out) {
    for (int r = 0; r < rows; r++) {
        const float *p = w + (size_t)r * cols;
        float acc = 0.f;
        for (int c = 0; c < cols; c++) acc += p[c] * x[c];
        out[r] = acc;
    }
}
