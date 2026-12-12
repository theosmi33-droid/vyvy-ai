# Durchsatz der Entwicklungskette (seit 2026-12-09, aus den Laufprotokollen)

Läufe: 1000; gleichzeitig aktive Läufe: Spitze 15, Mittel 2.9 (Läufe, nicht Aufträge: Matrixaufträge laufen nebeneinander, die Laufzeit ist eine Untergrenze der Rechenzeit).

| Ablauf | Läufe | ohne Erfolg | Wartezeit p50 / p95 (s) | Laufzeit p50 / p95 (s) | Summe Laufzeit (min) |
|---|---:|---:|---:|---:|---:|
| Heartbeat | 22 | 21 | 0.0 / 0.0 | 10823.0 / 10831.0 | 3569.6 |
| One engine – LiteRT-LM writes, routes and extracts in process (native interface), four suites, isolation test | 62 | 1 | 0.0 / 0.0 | 2122.0 / 6129.0 | 2507.9 |
| Routing A/B on one VM – current path against the reused prompt start (prefix clone + static system) | 24 | 2 | 0.0 / 0.0 | 4168.0 / 9477.0 | 1694.4 |
| Base model qualification, stage 1 (one machine, one after the other) | 23 | 0 | 0.0 / 0.0 | 1943.0 / 3496.0 | 749.3 |
| Tests | 180 | 80 | 0.0 / 0.0 | 178.0 / 240.0 | 495.8 |
| Product start path with a real model (Linux runner) | 18 | 6 | 0.0 / 0.0 | 777.0 / 1543.0 | 252.5 |
| Reference C – the published E2B AVX2 CPU engine against llama.cpp on the same machine | 4 | 2 | 0.0 / 0.0 | 1797.0 / 7224.0 | 161.3 |
| research-worker T-431-bonsai2-4b-q2-0 c75983be1ee3 | 1 | 1 | 0.0 / 0.0 | 9022.0 / 9022.0 | 150.4 |
| Performance baseline – LiteRT-LM decode, prefill, threads, core placement, context, memory (same VM) | 2 | 1 | 0.0 / 0.0 | 6296.0 / 6296.0 | 106.0 |
| Protected data | 226 | 0 | 0.0 / 0.0 | 24.0 / 29.0 | 89.2 |
| Speculative decoding A/B (own model, official Gemma 4 assistant, n-gram families) | 4 | 1 | 0.0 / 0.0 | 1237.0 / 1676.0 | 74.4 |
| Vyvy quantisation (own pipeline, any registered original) [gemma-4-e4b-it-qat-unquantized] | 1 | 0 | 0.0 / 0.0 | 4223.0 / 4223.0 | 70.4 |
| Compute matrix – own models on free standard runners (CPU only) | 2 | 1 | 0.0 / 0.0 | 2745.0 / 2745.0 | 57.6 |
| LiteRT-LM as the writing engine – quality of the four suites (experiment, routing stays on llama.cpp) | 3 | 0 | 0.0 / 0.0 | 1059.0 / 1382.0 | 52.0 |
| Route determinism – same runner repeated, threads 2 and 4, x86 and ARM (the cases whose model decision changed between runs) | 2 | 0 | 0.0 / 0.0 | 1510.0 / 1510.0 | 50.3 |
| Bandwidth ladder – token generation of the own model on three CPU platforms | 2 | 2 | 0.0 / 0.0 | 1454.0 / 1454.0 | 48.3 |
| Granite 4.0 350M preflight – official GGUF in llama.cpp, then a small train, save, convert, quantize, load round trip (TR-002) | 5 | 2 | 0.0 / 0.0 | 474.0 / 697.0 | 43.3 |
| Backend A/B (product runtime against ik_llama.cpp, own model file, one VM, ABBA) | 2 | 0 | 0.0 / 0.0 | 1665.0 / 1665.0 | 42.9 |
| .github/workflows/export-preflight.yml | 4 | 0 | 0.0 / 0.0 | 621.0 / 801.0 | 41.7 |
| Same-VM engine comparison – llama.cpp against LiteRT-LM with Gemma 4 E2B (CPU, three repetitions) | 2 | 0 | 0.0 / 0.0 | 1413.0 / 1413.0 | 41.1 |
| Vyvy quantisation (own pipeline, any registered original) [gemma-4-e2b-it-qat-unquantized] | 1 | 0 | 0.0 / 0.0 | 2451.0 / 2451.0 | 40.9 |
| Phase 1 – baseline and physical limits (own E2B and E4B, CPU only) | 1 | 0 | 0.0 / 0.0 | 2322.0 / 2322.0 | 38.7 |
| LiteRT-LM on every free platform – Windows, macOS (Apple Silicon, Intel), Linux ARM – does it run, decode rate, prefix clone, hardware report | 2 | 0 | 0.0 / 0.0 | 1780.0 / 1780.0 | 36.5 |
| Collect | 23 | 0 | 0.0 / 0.0 | 83.0 / 102.0 | 31.9 |
| Reference D – bitnet.cpp (ternary 2B, AVX2 kernels) on a free x86 runner | 2 | 0 | 0.0 / 0.0 | 1017.0 / 1017.0 | 30.7 |
