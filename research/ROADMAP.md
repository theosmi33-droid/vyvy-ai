# Research roadmap (what exists, what is missing, in order)

Status words are literal: *done* = measured or running in the cloud with a result file; *built* = code and tests exist, no cloud result of
the real task yet; *missing* = not written. Updated with the commit that changes it. Order follows the master mission of 04.12.2026
(P0 to P8); within it, the next step is whatever unblocks the most.

## Research lane (P0 to P2)

| # | Item | Status | Next step |
|---|---|---|---|
| 1 | Permanent controller, queue, state, switches | done (proofs in `research/state.json` history) | keep |
| 2 | Cloud resource manager | built (`tools/cloud_resources.py`) | first real GPU task through it |
| 3 | Research GPU worker on Kaggle (`research-gpu.yml`), trainers `lora` and `micromoe` | built; first run waits for complete training data | runs when `train_coverage` passes |
| 4 | LoRA / rsLoRA / DoRA comparison (EXP-001..003) | queued (T-201..203, T-205 for the 0.5B) | result files, then a report |
| 5 | Colab path | notebooks prepared by the controller, started by a person | see `research/cloud/colab-terms.md` |
| 6 | Training data quality | report built; teacher-disagreement figure comes from T-302 | embedding variety run in the cloud |
| 7 | Development set v2 (280 sentences) | done: `data/devset_c2_v2.json`, complete, outside `data/holdout_*.json` (fingerprint unchanged) | comparisons only on one version |
| 8 | MicroMoE (`research/moe/micromoe.py`, `upcycle_moe.py`, EXP-007) | built; cloud self-test T-304 (run 47305027145): structure checks pass for `full` and `delta`, learning check passed for `full` only; training tasks T-301 (delta), T-306 (full) wait for the data gate | first dev-set number against T-205 |
| 9 | Decision-level distillation (`distill.py`, `distill_teacher.py`, EXP-012) | built; T-302 (7B teacher scores 40 sentences per intent, 0.5B MicroMoE follows them) waits for the data gate | teacher-label disagreement as a data-quality figure |
| 10 | Ternary / extreme compression (EXP-011, BitNet) | BitNet b1.58 file queued on CPU; training missing | result of T-103-bitnet decides whether llama.cpp here loads it |
| 11 | German general and reasoning benchmarks | missing | choose sets with a verified licence first |
| 12 | Runtime compatibility (Qwen3.5, Ministral 3, SmolLM3, Apertus) | cause measured: "Failed to load model" in llama-cpp-python 0.3.16; T-103 twins run the same files on 0.3.38 | decide from the twins; product runtime stays pinned until a regression-free bump is measured |

## VSAE: what Vyvy owns (P1, P3 to P8)

Nothing below is claimed beyond its status. Each module gets an interface, a test the cloud runs, and a measurement before it is called done.

| Module | Status | First slice |
|---|---|---|
| Runtime (`vsae/runtime`) | built: Backend protocol, GGUF header reader, compatibility probe (architecture and load result per file) | `LlamaCppPythonBackend` behind the protocol; the benchmark and the loop use it; then a native llama.cpp build as second backend |
| Documents / Tables (P3) | missing | versioned document schema with source references (page, cell, coordinates); deterministic spreadsheet calculation; PDF text without OCR first |
| Memory, Guard (P4) | missing | SQLite FTS5 store with tenant and role fields; the permission gate outside the model (default deny, tool allowlist, argument validation) |
| Audio, Vision (P5) | missing | whisper.cpp as an exchangeable backend, word error rate on synthetic German speech; Qwen3.5-0.8B as vision reference once the runtime loads it |
| Search (P6) | missing | provider interface, confidentiality gateway before any query leaves, no default provider |
| End-to-end office benchmark (P7) | missing | the invoice-PDF-to-email chain, every step scored on its own |
| Compression and CPU speed (P8) | partly done (imatrix IQ3 measured); own kernels missing | measure IQ3_M speed on the same runner as Q6_K |

Not measured and not claimed: 30 tokens per second on an office mini PC (cloud runners are not that device), any figure for the MicroMoE
on CPU (llama.cpp has no loader for it; an own backend is the prerequisite), any quality of a multimodal component.
