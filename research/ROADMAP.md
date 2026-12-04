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
| 8 | MicroMoE (`research/moe/micromoe.py`, `upcycle_moe.py`, `lean_loss.py`, EXP-007) | built; cloud self-test T-304 (run 47305027145): structure checks pass for `full` and `delta`, learning check passed for `full` only; run 47306849318 ended with "The runner has received a shutdown signal" (exit 143), cause not proven (stdout was buffered, no memory figure). The self-test now logs memory per check, writes its result file after each check and has three stages as separate tasks T-308 (structure: explicit top-k reference, sparse FLOPs, collapse, seeds, stability, lean loss), T-309 (learning), T-310 (distillation); training tasks T-301 (delta), T-306 (full) still wait for the data gate | read T-308..T-310, then T-304 on its release |
| 9 | Decision-level distillation (`distill.py`, `distill_teacher.py`, EXP-012) | built; T-302 (7B teacher scores 40 sentences per intent, 0.5B MicroMoE follows them) waits for the data gate | teacher-label disagreement as a data-quality figure |
| 10 | Ternary / extreme compression (EXP-011, BitNet) | BitNet b1.58 file queued on CPU; training missing | result of T-103-bitnet decides whether llama.cpp here loads it |
| 11 | German general and reasoning benchmarks | missing | choose sets with a verified licence first |
| 12 | Runtime compatibility (Qwen3.5, Ministral 3, SmolLM3, Apertus) | cause measured: "Failed to load model" in llama-cpp-python 0.3.16; on 0.3.38 (dev set v1, n=245, runner values): Ministral-3-3B Q4_K_M 79.6 %, Apertus-8B Q4_K_M 75.9 % (7.9 GB peak), SmolLM3-3B Q4_K_M 51.0 %, control Qwen2.5-1.5B Q6_K 54.7 % (57.1 % on 0.3.16). Qwen3.5-0.8B loads and its speed is measured, but the decision step failed in the benchmark's prefix reuse (hybrid memory, `llama_decode returned -1`); `research/bench_research.py` starts such models from empty memory, T-103-qwen3.5-0.8b-next-cachefix re-runs it | decide from the twins; product runtime stays pinned until a regression-free bump is measured |

## VSAE: what Vyvy owns (P1, P3 to P8)

Nothing below is claimed beyond its status. Each module gets an interface, a test the cloud runs, and a measurement before it is called done.

| Module | Status | First slice |
|---|---|---|
| Runtime (`vsae/runtime`) | built: Backend protocol, GGUF header reader, compatibility probe (architecture and load result per file) | `LlamaCppPythonBackend` behind the protocol; the benchmark and the loop use it; then a native llama.cpp build as second backend |
| Documents / Tables (P3) | built: schema 1 with source references (`vsae/documents`), input for txt, md, csv, docx, xlsx with archive and XML limits and for PDF text (pypdf, page and paragraph numbers, scanned pages marked `needs_ocr` instead of guessed, active content reported and never run; no OCR, tables or column layout yet), deterministic Decimal calculation per country (`vsae/tables`) | OCR for the marked pages (Tesseract or Docling behind the same interface), table and layout recognition, ODT, ODS, PPTX, EML, field extraction with plausibility checks, isolated document process |
| Memory (P4) | built: FTS5 store with tenant and role in the query, versions, deduplication, real deletion (`vsae/memory`) | semantic search with a German embedding model, hybrid ranking, context limits |
| Guard (P4) | built: action gate with default deny (an outgoing address proposed by the model or by content now always needs the user's confirmation, even for reading), taint rule `vsae/guard/taint.py` (once content the user did not type is in the model's context, everything the model proposes in that turn is untrusted; the model cannot clear it), tested with injected md, csv and docx against the real gate; effects, validated arguments, confined paths and hosts, bound confirmations, stop switch, audit chain (`vsae/guard`); process isolation `vsae/guard/isolate.py` (own session and process group, empty temporary directory, scrubbed environment, CPU, file, memory and wall-time limits, output cap; network denied by `unshare` on Linux where a user namespace exists and by `sandbox-exec` on macOS, where file writes are also confined to the temporary directory; what the system cannot enforce is named in `enforced`; no Windows) and documents read through it (`vsae/documents/isolated.py`) | injection test set beyond the 10 own sentences (the warning light `vsae/guard/injection.py` catches all 10 and flags none of 8 benign German office sentences, which says nothing about unseen attacks), file-system confinement on Linux (no mount namespace without privileges), Windows job objects, tamper-evident audit beyond the hash chain, tests for DNS rebinding, SSRF, race conditions of path checks |
| Audio, Vision (P5) | missing | whisper.cpp as an exchangeable backend, word error rate on synthetic German speech; Qwen3.5-0.8B as vision reference once the runtime loads it |
| Search (P6) | built: confidentiality gateway, provider interface without default, results marked untrusted, official sources first (`vsae/search`); first real provider `vsae/search/searxng.py` for a SearXNG instance the office runs or trusts (separate service over HTTP, AGPL not linked): exactly query, language and format are sent, no cookies or referrer, no redirects, https or private address only, response cap, only http(s) result URLs, results carry fetch time, domain, date and engines; tested against a real local HTTP server. No instance is running anywhere yet, so no search has been made | an instance to run it against (own container, DE/AT/CH engines), source and date assessment, comparison of conflicting sources, a second provider so no single backend is required |
| End-to-end office benchmark (P7) | missing | the invoice-PDF-to-email chain, every step scored on its own |
| Compression and CPU speed (P8) | partly done (imatrix IQ3 measured); own kernels missing | measure IQ3_M speed on the same runner as Q6_K |

Not measured and not claimed: 30 tokens per second on an office mini PC (cloud runners are not that device), any figure for the MicroMoE
on CPU (llama.cpp has no loader for it; an own backend is the prerequisite), any quality of a multimodal component.
