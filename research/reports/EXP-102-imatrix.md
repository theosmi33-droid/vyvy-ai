# EXP-102 imatrix: importance-matrix quantisation of the 1.5B (run 47283648700, research controller task T-102-imatrix-qwen2.5-1.5b)

245 development questions, untrained base (no adapter), route mode with grammar, hosted runner AMD EPYC 9V45, 4 threads.
Quantiser: bartowski/Qwen2.5-1.5B-Instruct-GGUF (third party, importance matrix, Apache-2.0 card). The standard ladder
(`EXP-102.md`) comes from the Qwen repository without importance matrix. 95 % intervals are Wilson intervals.

| File | MB | Accuracy | 95 % interval | Peak RAM GB | Generation t/s (this run only) |
|---|---:|---:|---|---:|---:|
| IQ2_M | 573 | 26.9 % | 21.7 to 32.9 | 0.75 | 25.3 |
| IQ3_XS | 698 | 46.5 % | 40.4 to 52.8 | 0.87 | 18.2 |
| IQ3_M | 741 | 56.7 % | 50.5 to 62.8 | 0.97 | 17.5 |
| IQ4_XS | 854 | 55.9 % | 49.6 to 62.0 | 1.02 | 38.4 |
| Q4_K_M (bartowski) | 940 | 53.5 % | 47.2 to 59.6 | 1.69 | 41.6 |
| Q5_K_M (bartowski) | 1073 | 56.7 % | 50.5 to 62.8 | 1.25 | 33.3 |

Against the standard ladder (Qwen repository, no importance matrix): Q2_K 718 MB 14.7 %, Q3_K_M 882 MB 43.7 %, Q4_K_M 1066 MB 49.8 %, Q6_K 1396 MB 57.1 %.

Reading, with its limits:

- At about 740 to 860 MB the importance-matrix files reach 56 to 57 %: IQ3_M (741 MB) matches the best standard file (Q6_K, 1396 MB, 57.1 %) at 53 % of its size, and beats the standard Q3_K_M (882 MB, 43.7 %) by 13 points at 16 % less size. The intervals overlap with Q6_K; the claim is "no loss visible at this sample size", not "equal".
- At 2 bit the loss stays large (IQ2_M 26.9 %, standard Q2_K 14.7 %): importance matrices reduce it, they do not remove it. Whether distillation or quantisation-aware training closes it is EXP-011 and the QAT experiments, not measured yet.
- The two Q4_K_M files differ by 3.7 points (bartowski 53.5 %, Qwen 49.8 %) with the same nominal type: part of any difference in this table is quantiser and sample noise, not the type. A claim needs the same quantiser for both sides or more repeats.
- Speed numbers are comparable inside this run only (one runner); IQ3 types are slower than IQ4_XS here.
- Untrained base and development set; no acceptance result, no product release, not measured on an office mini PC.
