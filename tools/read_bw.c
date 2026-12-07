/* Model-like memory benchmark: sequential read of a large array (what token generation does with the weights), summed with 256-bit loads, N threads.
 * Reports GB/s. One pass over the array reads every byte once; the array is much larger than the caches. Build: gcc -O3 -mavx2 -fopenmp read_bw.c -o read_bw
 * Usage: ./read_bw THREADS [MiB=2048] [REPS=8] */
#include <immintrin.h>
#include <omp.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>

int main(int argc, char **argv) {
    int threads = argc > 1 ? atoi(argv[1]) : 1;
    size_t mib = argc > 2 ? (size_t)atol(argv[2]) : 2048;
    int reps = argc > 3 ? atoi(argv[3]) : 8;
    size_t bytes = mib << 20, n = bytes / sizeof(__m256i);
    __m256i *a = aligned_alloc(64, bytes);
    if (!a) { fprintf(stderr, "alloc failed\n"); return 1; }
    omp_set_num_threads(threads);
    #pragma omp parallel for schedule(static)
    for (size_t i = 0; i < n; i++) a[i] = _mm256_set1_epi64x((long long)i);  /* first touch by the thread that reads it later */
    double best = 0, acc = 0;
    for (int r = 0; r < reps; r++) {
        double t0 = omp_get_wtime();
        __m256i total = _mm256_setzero_si256();
        #pragma omp parallel
        {
            __m256i s0 = _mm256_setzero_si256(), s1 = _mm256_setzero_si256(), s2 = _mm256_setzero_si256(), s3 = _mm256_setzero_si256();
            #pragma omp for schedule(static) nowait
            for (size_t i = 0; i < n - 3; i += 4) {
                s0 = _mm256_add_epi64(s0, _mm256_load_si256(a + i));
                s1 = _mm256_add_epi64(s1, _mm256_load_si256(a + i + 1));
                s2 = _mm256_add_epi64(s2, _mm256_load_si256(a + i + 2));
                s3 = _mm256_add_epi64(s3, _mm256_load_si256(a + i + 3));
            }
            __m256i s = _mm256_add_epi64(_mm256_add_epi64(s0, s1), _mm256_add_epi64(s2, s3));
            #pragma omp critical
            total = _mm256_add_epi64(total, s);
        }
        double dt = omp_get_wtime() - t0;
        uint64_t out[4]; memcpy(out, &total, sizeof out);
        acc += (double)(out[0] ^ out[1] ^ out[2] ^ out[3]);
        double gbs = bytes / dt / 1e9;
        if (gbs > best) best = gbs;
    }
    printf("{\"threads\": %d, \"mib\": %zu, \"best_read_gb_s\": %.2f, \"check\": %.0f}\n", threads, mib, best, acc);
    return 0;
}
