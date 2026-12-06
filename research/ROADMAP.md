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
| Documents / Tables (P3) | built: schema 1 with source references (`vsae/documents`), input for txt, md, csv, docx, xlsx with archive and XML limits and for PDF text (pypdf, page and paragraph numbers, scanned pages marked `needs_ocr` instead of guessed, active content reported and never run; no OCR, tables or column layout yet), deterministic Decimal calculation per country (`vsae/tables`) | OCR is wired (`vsae/documents/ocr.py`: pdftoppm and Tesseract as separate programs behind interfaces, TSV to paragraphs with page, bounding box and confidence; cloud round trip T-320 on synthetic invoices not yet run), real scans, table and layout recognition, ODT, ODS, PPTX, EML, field extraction with plausibility checks, isolated document process |
| Memory (P4) | built: FTS5 store with tenant and role in the query, versions, deduplication, real deletion (`vsae/memory`); `vsae/memory/hybrid.py` adds a model-free hybrid search (any-word BM25 and character 3 to 5-gram similarity fused by reciprocal rank, context budget, same SQL conditions for tenant, role, version, deletion). Measured on a hand-written corpus of 24 passages and 36 German questions (this corpus only): every-word match 0.00 recall@3 (questions contain function words), any-word BM25 0.62, n-grams 0.88 (MRR 0.83), fused 0.88 (MRR 0.78) - the n-gram signal carries the gain and fusion does not beat it on this small set; paraphrases without a shared stem stay at 0.50 | a compact German embedding model as a third ranking (paraphrases), a reranker, the same test on real office documents, index of n-grams instead of computing them per query (fine for thousands of passages, not for millions) |
| Guard (P4) | built: action gate with default deny (an outgoing address proposed by the model or by content now always needs the user's confirmation, even for reading), taint rule `vsae/guard/taint.py` (once content the user did not type is in the model's context, everything the model proposes in that turn is untrusted; the model cannot clear it), tested with injected md, csv and docx against the real gate; effects, validated arguments, confined paths and hosts, bound confirmations, stop switch, audit chain (`vsae/guard`); process isolation `vsae/guard/isolate.py` (own session and process group, empty temporary directory, scrubbed environment, CPU, file, memory and wall-time limits, output cap; network denied by `unshare` on Linux where a user namespace exists and by `sandbox-exec` on macOS, where file writes are also confined to the temporary directory; what the system cannot enforce is named in `enforced`; no Windows) and documents read through it (`vsae/documents/isolated.py`) | injection test set beyond the 10 own sentences (the warning light `vsae/guard/injection.py` catches all 10 and flags none of 8 benign German office sentences, which says nothing about unseen attacks), file-system confinement on Linux (no mount namespace without privileges), Windows job objects, tamper-evident audit beyond the hash chain, tests for DNS rebinding, SSRF, race conditions of path checks |
| Audio (P5) | interface and yardstick built: `vsae/audio/asr.py` (Transcriber protocol, whisper.cpp command-line adapter run as a separate program, transcript to a schema-1 document with a time range per segment) and `vsae/audio/wer.py` (word error rate with German number words and digits treated as equal, number accuracy, term accuracy, real-time factor); tested with a stand-in program. No whisper.cpp binary, no model and no German test recordings exist here, so no WER or speed figure has been measured | whisper.cpp build in the cloud, small multilingual models, a German test set with licence-clear or synthetic speech (numbers, dates, names, terms), Vision: Qwen3.5-0.8B or Ministral as reference once the runtime loads them |
| Vision (P5) | missing | as above |
| Search (P6) | built: confidentiality gateway, provider interface without default, results marked untrusted, official sources first (`vsae/search`); first real provider `vsae/search/searxng.py` for a SearXNG instance the office runs or trusts (separate service over HTTP, AGPL not linked): exactly query, language and format are sent, no cookies or referrer, no redirects, https or private address only, response cap, only http(s) result URLs, results carry fetch time, domain, date and engines; tested against a real local HTTP server. No instance is running anywhere yet, so no search has been made | an instance to run it against (own container, DE/AT/CH engines), source and date assessment, comparison of conflicting sources, a second provider so no single backend is required |
| End-to-end office benchmark (P7) | first slice built: `vsae/office` (synthetic DE/AT/CH invoice PDFs and order sheets with six kinds of known deviations; rule-based reader, item-by-item comparison, VAT, IBAN and line-total checks, German mail draft with sources, taint and gate check). Scored per step in `vsae.office.bench`; on the synthetic family the rule-based baseline gets every step right (36 cases per seed, three seeds), which only shows the chain works end to end and gives the yardstick; the benchmark already found one real parser bug (an item name ending in a year was read as quantity and price). Not covered: real invoices, scans (OCR), the voice note, the company-document search, the web step, any language model in the chain | the same cases with a language model reading the PDF, harder layouts, scanned pages, step latency and RAM on the target device |
| Compression and CPU speed (P8) | partly done (imatrix IQ3 measured); own kernels missing | measure IQ3_M speed on the same runner as Q6_K |

Not measured and not claimed: 30 tokens per second on an office mini PC (cloud runners are not that device), any figure for the MicroMoE
on CPU (the exported file loads and matches PyTorch on a random tiny model, see M5; a trained model and its speed are missing), any quality of a multimodal component.

## DACH mode (P8)

`vsae/locale/dach.py`: deterministic checks of a finished German text for de-DE, de-AT and de-CH (language by stop words, Swiss 'ss' instead of 'ß', number style of the country, date and clock style, quotes from the source kept verbatim) and the formats to write numbers, money, dates and zone-aware times with. Tested with hand-written cases. It states no tax rate or legal rule: current figures come from a source with its date. Not built: enforcing these checks inside the answer loop, a check on mixed-language documents sentence by sentence, Austrian and Swiss business wording.

## Measured since the last update (cloud runners; development set v2, n = 280, unless stated; not an office PC, not an acceptance result)

| What | Result | Source |
|---|---|---|
| Ministral-3-3B IQ4_XS against Q4_K_M | 82.1 % against 81.1 %; paired difference +1.1 points, 95 % interval -1.5 to +3.6, McNemar p = 0.58: the two quantisations cannot be told apart on this set | T-313, T-314, `tools/research_predictions.py compare` |
| Ministral-3-3B IQ4_XS against Qwen2.5-1.5B Q6_K (pinned runtime) | 82.1 % against 57.1 %; difference -25.0 points (interval -30.6 to -19.4), p < 0.001 | T-314, T-316 |
| Qwen2.5-1.5B, candidate runtime 0.3.38 against product runtime 0.3.16 | 55.4 % against 57.1 %; 1 against 6 discordant questions, p = 0.125: no significant difference | T-315, T-316 |
| Qwen3.5-0.8B (hybrid memory), set v1, n = 245 | 40.4 % (Q4_K_M), 35.9 % (Q8_0) without any adaptation; generation 48.8 and 37.1 tokens/s on the runner. It is a speed candidate only after training; its untrained quality is not a candidate | T-103 cachefix |
| Decision rules, 120 questions of v2 | Ministral IQ4_XS: trie 82.5 %, summed log-probability 75.8 %, mean per token 39.2 %; Qwen2.5-1.5B Q6_K: 59.2 %, 60.0 %, 38.3 %. The greedy trie of the benchmark is never worse by more than the sum rule's length bias; the mean per token is wrong. The MicroMoE trainer's sum rule therefore reads lower than the benchmark would for the same model, and both numbers are reported, never mixed | T-318, T-319 |
| MicroMoE structure checks (random tiny decoder), `full` and `delta` | pass: layer equals the explicit top-k sum (error 6e-8), matmul work linear in top-k and independent of the expert count, seeds reproducible, memory-lean loss equals the reference (value 5e-7, gradient 1.4e-7 of the largest), gradients only in router and experts, base frozen, save and load exact, no dead experts at 4 experts top-2. Peak memory 452 MB of 16 GB | T-308, T-309 |
| MicroMoE distillation stage | ran to the end twice in 3 to 4 minutes at a peak of 1.98 GB: this stage is not the cause of the T-304 exit 143 (cause still unproven). One check failed by its own design (two losses from different random batches); replaced, rerun as T-324 | T-310 |
| GGUF export of the MicroMoE, architecture `llama` with experts, stock llama.cpp against PyTorch (float32, random tiny model, 4 cases: full and delta, all layers and every other layer) | loads in 0.3.16 and 0.3.38; largest logit difference 5.1e-4 absolute (0.09 % of the largest logit), same arg-max token at every position, in all four cases on both runtimes. No language measurement; the delta advantage is not kept in this file | T-311, T-312 |
| OCR round trip, 18 synthetic invoices (de-DE, de-AT, de-CH), clean renderings | every field and item exact, mean word confidence 94.1, 0.5 s per page. Best case only: no photograph, no skew, no stamp | T-320 |
| Native llama.cpp (commit 1579b025) against the Python wrapper, Qwen2.5-1.5B on a 4-thread runner | llama-bench Q6_K: 30.8 tokens/s generation; Q4_K_M: 39.1; wrapper values in the result files of the same run | T-321 |
| bitnet.cpp | setup stops in `setup_env.py` (`gen_code`, NotImplementedError) before any build: no measurement. Cause read in the source at the pinned commit: the kernel parameters are chosen from the NAME of the model directory, the worker passed `models`; repeated as T-328 with the directory `BitNet-b1.58-2B-4T` | T-322, T-328 |

## Milestones (each task belongs to at least one; nothing is marked done without its evidence)

| M | Milestone | Status | Evidence or blocker | Tasks |
|---|---|---|---|---|
| M1 | Training data covers every intent (30 distinct lines each) | open: 9 of 24 by the teacher data; the deterministic file `data/train/vyvy_c2_det_v1.jsonl` (1440 lines, 15 intents) closes the count once it is in `main` and the Data check is green | `tools/train_coverage.py` in the cloud | T-201..T-205 wait on it |
| M2 | MicroMoE self-tests complete | structure and learning stages passed; distillation stage reran its check as T-324; T-304 (combined) unlocks 05.12.2026 09:32Z | result files EXP-007 | T-304, T-308, T-309, T-310, T-323, T-324 |
| M3 | First trained MicroMoE | not started (data gate) | none | T-205, T-301, T-306, T-302 |
| M4 | PyTorch inference of a trained MicroMoE | missing | none | after M3 |
| M5 | Mathematically verified GGUF export | partly: random tiny model matches within 5.1e-4 on two runtimes; a trained model with a real tokenizer, chat template and special tokens is missing; ten-token greedy generation is added to the check (T-330, T-331) | EXP-007 parity files | T-311, T-312 |
| M6 | Native compressed delta-MoE inference | missing (only the materialised reference exists) | none | design in this file below |
| M7 | Comparison against dense SLM and European references | partial: Ministral, Apertus, SmolLM3, EuroLLM (decision step fails), Qwen controls measured; the MicroMoE is missing | v1 and v2 result files, paired comparisons | T-101, T-103, T-313..T-319 |
| M8 | Progress towards 30 tokens/s | not measured on an office PC; runner values only (Qwen2.5-1.5B 25 to 30 tokens/s generation, Qwen3.5-0.8B 37 to 49, Ministral 9 to 18) | RUNTIME_MATRIX.md | T-321 |
| M9 | Local multimodal DACH office assistant | slices built: PDF, OCR, tables, invoice chain, memory, audio interface, DACH checks; vision and real audio missing | tests and EXP-013 | see VSAE table |
| M10 | Controlled web search and enforced security architecture | search provider and isolation built; no real search and no Linux or Windows isolation measured | tests only | see VSAE table |

## Cache control for hybrid and recurrent models

`vsae/runtime/llama_cpp_backend.py` knows four strategies and reads the runtime's answers (`cache_report()`, `probe_partial_removal()`): `partial` (drop the tail; the runtime's
reply decides, a refusal switches to `reprocess` for good and is counted), `reprocess` (reference: empty the memory, evaluate again), `snapshot` (save and restore the state after
the shared prefix, only on request), `auto` (partial for attention, reprocess for recurrent or hybrid). The cloud comparison with a full recomputation is EXP-014 (T-325 to T-327):
nothing here is claimed for real models before its result exists.

## Delta-MoE without losing the compression (design, not built)

Two model paths, kept apart. A: the materialised GGUF (compatibility reference, exists, F32 tested). B: the native Vyvy delta-MoE file: shared gate and up projections, one shared down
projection and a low-rank pair per expert; the expert output is down(h) + (h A_e) B_e, so the work per token is one shared MLP plus top-k rank-r products, and the file is the shared
weights plus k-independent low-rank factors. What B needs: a graph in an own runtime (ggml has `mul_mat_id` for selected experts, a factorised op is an addition to it, not a
rewrite), quantised shared weights and separately quantised factors, and a parity test against the PyTorch module on the same rank. An algebraic merge of experts is not allowed where a
nonlinearity sits between the factors; the merge into (down + A_e B_e) is exact only for the output side as written above, which is what path A already does.

## Teacher synthesis (loop-owned): status and cause of the stall, 04.12.2026

Read from the kernel logs inside the failure issues 32 and 34 and from the Kaggle status workflow, not assumed.

| Fact | Evidence |
|---|---|
| Two rounds (2026-11-28 and 2026-12-03-c00) of 736 Qwen requests each ended "with an error" with nothing kept | issues 32 and 34 |
| Both logs stop at 492 and 528 requests after 14386 and 14191 s, the 240-minute timeout of the kernel (`synth.yml`, `BUDGET` 240) | last log lines in the issues |
| Measured rate: 12 requests per 245 s, i.e. 736 requests need about 250 minutes for Qwen alone, plus Phi-4, model loading and the blind check | log lines of issue 34 |
| The script wrote its files only at the end, so each failure lost about 240 GPU minutes (954 of 1800 minutes of this week are used, no sentence added) | `training/synthesize.py` before 79c1f3a |
| Nothing hung: the kernel works until the limit | progress lines every 12 requests |
| Fix: time budget of 215 minutes, generation ends with 25 minutes for the blind check and writing, manifest says `time_boxed` | commit 79c1f3a, `tests/test_synth_timebox.py` |
| Open: whether the fix delivers in the cloud (the next round shows `requests_answered` and `time_boxed` in `synth_manifest.json`); the retry that started at 12:16 UTC runs the old script and was not touched | next round |
| Why the gate passed now: `data/train/vyvy_c2_det_v1.jsonl` (deterministic lines, see `reports/DATA_CHECK_c2_det_v1.md`), not the teacher | `tools/train_coverage.py` |

## Update 04.12.2026, evening

| What | State | Evidence |
|---|---|---|
| MicroMoE structure stage, rerun with the training setup for bf16 | all checks passed, bf16 forward finite for `full` and `delta`, collapse and gradient checks passed | T-323 |
| Cache strategies, attention model (Qwen2.5-1.5B Q6_K, runtime 0.3.38) | `partial` and `snapshot` give bit-identical choice scores to the full recomputation (largest difference 0.0, same best choice); 31 s against 230 s for the reference on this runner; the runtime answered the removal probe with yes | T-325 |
| Cache strategies, hybrid model (Qwen3.5-0.8B) | not yet run | T-326 |
| First GPU task refused at dispatch | cause: the controller workflow always dispatched `research-worker.yml`; fixed (the plan names the workflow), test added; the lease of T-205 expires without charging an attempt | run 47375468942, commit d7d0a9c |
| Teacher synthesis in work packages with a durable journal | built and tested without models (`training/synth_journal.py`, `tools/synth_salvage.py`); Collect asks Kaggle for the journal files of a failed kernel and reports what came back; what Kaggle keeps of a cut-off kernel is not yet known | tests only |
| Contract 2 sets lock | job `c2-sets-lock` in Data check; the first run writes the baseline as an artifact for review | not yet run |
| Diversity of the composed lines | 21 to 44 distinct skeletons per intent (frames with lead-in, tail and slots removed), the commonest skeleton at most 10 per cent of an intent's lines; narrower than teacher text, see the sidecar | `data/train/vyvy_c2_det_v1.json` |

## Update 04.12.2026, late evening

| What | State | Evidence |
|---|---|---|
| Contract 2 sets lock (`tools/check_c2_sets_leak.py`, job `c2-sets-lock`) | first cloud run: 92 pairs at 0.8 from 65 older training lines (contract 1 file 48 pairs, teacher files 21, retired blind v2 11, partner 6) and 6 from the composed file; against dev v1 (6), dev v2 (12), candidate pool (42), reserve (28), shadow (3), decision (1) | run 47376221299 |
| Quarantine of those lines | 62 older lines listed in `data/train/quarantine_c2_sets.json`, skipped by `train_lora.load_rows` (and with it the MicroMoE trainer and the teacher scoring), `train_coverage.counts`, `train_quality.analyse`; the files themselves are unchanged; the composed file has none (its generator now applies the lock's own pair test) | commit f1f1c0c; the cloud check of this state is open |
| Linux file confinement (Landlock) in the process isolation | written and wired (`vsae/guard/landlock.py`); the real effect shows in the Tests run on the Linux runner, locally (macOS) only the "not confined" statement was exercised; Windows still missing | commit 621d4e3 |
| Reference inference of a trained MicroMoE | `research/moe/reference_infer.py` written, not run (no trained weights, no torch here) | commit df26fae |
| Teacher synthesis | a new kernel was queued at 16:29 UTC with the time-boxed, journalled script; it occupies the Kaggle account until about 20:15 UTC, so the first research GPU task (T-205) waits for it | Kaggle status run 47376980288 |
| Where trained weights will live | the research GPU worker keeps only numbers on main; weights stay in the Kaggle kernel output of the task (`vyvy-research-*`). Export, reference inference and compression need a CPU task that fetches that output with the Kaggle credentials of the `kaggle` environment: to be written when the first weights exist | open |

## Update 05.12.2026, morning: from weights to answers (chain written, not yet run on real weights)

| What | State | Evidence |
|---|---|---|
| Teacher synthesis of 03.12 (first run of the time-boxed script) | came back: 410 of 882 requests answered inside 198 minutes (`time_boxed` true), 3016 sentences generated, 1247 kept by the checks, 1146 imported after the leak and semantic filters (0.85 cosine, 0.8 text) | commit bb75661, `data/train/vyvy_synth_ef8deff16_2026-12-03-c00.json` |
| Loop training | the loop started its own kernel `vyvy-train-qwen2-5-7b-instruct` at 00:02 UTC (630 minutes of training); it occupies the Kaggle account until about 11:00 UTC, so T-205 still waits (the research lane never takes the GPU while a kernel runs) | Train run 47451190856, Collect runs |
| Data check with the contract 2 sets lock on the quarantine commit | green | run 47378360389 |
| Model import | `tools/research_import.py`: finds the kernel of a training task in `research/results`, fetches the output with the official CLI, verifies (no pickle file, licence, pinned base, training files equal to the committed bytes and none an evaluation-set name, model specification, adapter base), answers 24 synthetic German preview questions with PyTorch (`research/preview/questions_de.json`; decision, free answer, routing, tokens per second). A check that cannot be made is `unchecked`, never `ok`. Unit tests only; no real kernel output has been imported yet | `tests/test_research_import.py` |
| Export and compression | `tools/research_export.py`: GGUF (architecture llama with experts) of a trained MicroMoE, parity against PyTorch on the preview prompts (a failing parity stops before any quantised file), llama.cpp's own quantiser for Q8_0, Q4_K_M, IQ4_XS, IQ3_M; every file then gets the table's measurement (development set, speed, memory) in the same run. LoRA adapters are imported but not exported by this tool | `tests/test_research_export.py` |
| Controller chain | new task kind `cpu_model` and worker `research-model.yml` (tools `model-base`, `model-import`, `model-export`; Kaggle credentials only in this worker). Queue: T-339 (untrained 0.5B on the preview questions, needs nothing), T-332 (import of T-205), T-333/T-334 (import and export of T-301), T-335/T-336 (T-306), T-337/T-338 (T-302). Each waits for its training task and starts by itself when that task is completed; nothing is stored by the workflow: every step fetches again and records whether Kaggle still has the output | `tests/test_research_controller.py` |
| Cloud Preview notebook | `research/notebooks/vyvy_cloud_preview.ipynb` (generated by `tools/build_preview_notebook.py`): loads the pinned base and optional trained weights, answers questions with real inference, shows decision, free answer, routing share, tokens per second and memory, and runs the deterministic invoice-against-order chain. Not run in Colab by me; the cells are checked for syntax only | `tests/test_preview_notebook.py` |
| Still open | first import of real weights; whether Kaggle keeps a kernel output (measured by the first import that fails); IQ3_M without an importance matrix may be refused by the quantiser; LoRA export; native delta runtime; the dashboard | |

First real measurement of the chain (05.12.2026, T-339, run 47494777966, GitHub-hosted CPU runner, PyTorch float32, untrained Qwen2.5-0.5B-Instruct at the pinned revision): on the 24 synthetic preview questions the decision matched the expectation of a person in 12 of 21 rated questions; the free German answers (greedy, 64 tokens) ran at a median of 11.6 tokens per second on that runner; none was empty; the content is weak (it says it has no access, makes up grammar such as "stehest"). This is a reference for what training has to change, not a benchmark: 21 questions, expectations written by a person, a runner and not an office mini PC.

Also written, not yet run: grounded document questions (T-340 to T-343), ablations of the routing (T-344 self-test, T-345 to T-347 on trained weights), the numpy specification of the native delta layer (T-348, `vsae/runtime/delta_moe.py`), the research dashboard (`research/reports/DASHBOARD.html`).

## Update 05.12.2026, noon: the two product classes (Nutzerauftrag Dual Model Family)

| What | State | Evidence |
|---|---|---|
| Specification of Vyvy AI 4GB (Edge, 8 GB RAM, KI budget 4 GB, start base Qwen2.5-1.5B) and Vyvy AI 8GB (Professional, 12 to 16 GB RAM, budget 8 GB, start base Qwen2.5-7B) | written down as targets and search spaces, not as measurements | `research/product_classes.json`; the dashboard shows both classes with their own runs |
| Dual pilot, one kernel, one T4 each | queued as T-360 (after T-301): lane 1 = 4GB pilot (1.5B, delta experts, 16 bit base), lane 2 = 8GB pilot (7B, frozen 4-bit base, delta experts, gradient checkpointing, batch 2 x 8); follow-ups T-361 to T-364 (import, export, ablation of the 4GB pilot; the 7B result is verified only, no CPU inference on a hosted runner). Never run | `research/queue.json` |
| VRAM check before each lane | `training/vram_check.py` estimates the VRAM from the model configuration and refuses a lane that cannot fit one T4 before the download. An estimate, not a measurement: the real peak comes from telemetry and is written next to it | `tests/test_vram_check.py` |
| 4-bit base and checkpointing in the MicroMoE trainer | `--load-4bit`, `--grad-checkpointing` in `research/moe/upcycle_moe.py`; never run on a GPU | |
| A defect found while preparing the GPU runs | the router and expert parts of a MicroMoE were created on the CPU and never moved: the first MicroMoE run on a GPU would have failed at its first forward. Fixed in `micromoe.MoEMLP`; the check on the meta device is T-349 (not yet run) | commit of 05.12.2026 |
| Not done | OLMoE as a fully open reference, per-class champions in the controller (the dashboard separates the classes by label, the controller still keeps one champion), a Cloud Preview that loads both classes, EuroEval and SuperGLEBer, Mistral-class competitors at 8B | |

## Update 05.12.2026, afternoon: the five risks of the dual pilot

| Risk | What was done | Still open |
|---|---|---|
| 1 The meta-device test is no GPU test | every MicroMoE lane now starts with a real GPU smoke test inside the trainer (`research/moe/cuda_smoke.py`, `--smoke`): devices, one GPU visible, dtypes, finite loss and gradients, trained parts change, frozen base bit-identical, checkpoint round trip, VRAM peak; the trained parts are restored afterwards; exit 3 before the budget is spent | never run on a GPU |
| 2 A dense 7B base stays expensive | the accounting by formula separates dense base, stored, trainable and active parameters and names the architecture class (A: dense base with routed low-rank experts, B: sparse upcycling of the feed-forward layers); dashboard table | class C (small shared core, compressed experts) and the reduction of the dense base are research, nothing built |
| 3 The 8GB class cannot be answered with on a runner | the lane answers the 24 German preview questions itself on its GPU right after training (`reference_infer.py --load-4bit --tolerant`, tokens/s labelled as GPU) | a CPU path for 7B (native delta runtime or a streaming export) is not built; a materialised 7B export would be about 17 GB |
| 4 Mostly intent classification | grounded document questions (T-350 to T-353, T-371) and the free answers of the preview; no free-text training data yet | German generation, reasoning and summary data, EuroEval, SuperGLEBer |
| 5 No champion per class | `state.champions` per product class (labels and their derived exports map to a class through the queue), each judged only against its own models; dashboard column | needs measured exports first |

OLMoE read at the sources (`research/reports/OLMOE.md`): 6.9 B total, 1.3 B active, Apache-2.0, weights, data, code and logs open, GGUF published, tagged English. Catalog entry `olmoe-1b-7b` (architecture reference), CPU measurements queued as T-370 and T-371. Number of experts and top-k of the released model were not on the pages read.

## Update 05.12.2026, evening: VYVY-Q4 (Qwen4 as technology reference)

| What | State | Evidence |
|---|---|---|
| Qwen4-35B-A3B model card read | Apache-2.0 tag, vocabulary 248,320, 256 experts (8 routed + 1 shared), 40 layers, hidden size 2048, one MTP layer (2 B parameters), 1,048,576 tokens of context; no statement on German | `research/catalog/models.json`, `research/reports/QWEN4.md` |
| Experiments VQ4-001 to VQ4-008 | registered with hypothesis, reference, abort criterion (EXP-120 to EXP-127); the combined one (EXP-127) depends on the single tests | `research/catalog/experiments.json` |
| VQ4-001 vocabulary pruning | `research/vocab_prune.py` builds pruned tokenizers (96K, 64K, 48K, 32K) from the real tokenizer and measures the cost on the synthetic German corpus; queued as T-380 (1.5B) and T-381 (7B); not run | `tests/test_vocab_prune.py` |
| VQ4-004 speculative decoding | `research/spec_decode.py`: prompt-lookup drafts against plain greedy decoding on German invoice questions (first token, decode speed, identical answers); queued as T-382 and T-383; not run | `tests/test_spec_decode.py` |
| Speed ambitions (80 to 150 and 60 to 100 tokens per second, first token under 500 ms) | written into `research/product_classes.json` as research goals; the floor of 30 stays the requirement | |
| Kaggle models from the German search | four pages read live (headers only), none is a competitor, licences not read | `research/reports/KAGGLE_MODELS.md` |
| Not started | VQ4-002 (n-gram memory), VQ4-003 (hybrid attention), VQ4-005 (mixed-precision search, needs trained experts), VQ4-006, VQ4-007, the German embedding model | first trained weights (T-301) come before all of them |

## Update 05.12.2026, evening: limits, reliability and what the stored predictions already say

| What | State | Evidence |
|---|---|---|
| T-304 (MicroMoE self-test) | passed, all 14 checks, `complete` true, run 47504870373; it proves the MicroMoE code on a tiny random decoder on a CPU, not language ability, not GPU training, not speed | `research/results/EXP-007_micromoe-selftest_47504870373.json` |
| Reliability Lab, first part | `research/reliability.py`: five outcomes per question (correct, wrong answer, justified refusal, unjustified refusal, invented answer where `unknown` was expected), exact Clopper-Pearson upper bound of the error rate, tests needed for a bound (2995 error-free tests for 0.1 per cent at 95 per cent, 299 for 1 per cent); dashboard table | `tests/test_reliability.py` |
| What the stored predictions of the untrained bases say (development set v2, 280 questions, 40 with `unknown` expected) | best row, Ministral 3B IQ4_XS: 28 wrong answers and 21 invented answers among 260 answered, error rate among answered 18.9 per cent (upper bound 23.3 per cent), only 19 of 40 refusals justified; Qwen2.5 1.5B Q6_K: 88 and 30, 44.0 per cent | `research/reports/DASHBOARD.html` |
| Capacity gap | T-302 now trains the same 0.5B student twice in one kernel, with the 7B and with the 1.5B as teacher; the gold-label run T-301 is the third arm | EXP-130 |
| Registered, not built | progressive reduction in the Minitron style (EXP-131), neural-symbolic split (EXP-133), score storage for calibration and selective prediction | |
| Latency | spec_decode reports P50, P95 and P99 of the answer time and P95 of the first token (nearest rank; with few questions P95 and P99 are the largest values) | `tests/test_spec_decode.py` |

## Update 05.12.2026, midday: idle audit (execution before further research)

| What | State | Evidence |
|---|---|---|
| Why the GPU stood idle | the product loop's 7B kernel (`vyvy-train-qwen2-5-7b-instruct`, Version 10, started 11:11 UTC, budget 600 min) held the only slot the gates allowed; T-205 was sent four seconds later and failed its gate; T-301 and T-302 waited with "a kernel of the account is running" | Kaggle page read live; run 47512984265 |
| Fix | Kaggle allows two batch GPU sessions per account (kaggle.com/general/105509): the research gate and the controller now ask for a free slot (`tools/kaggle_busy.py --slots`) instead of an empty account | `tests/test_kaggle_busy.py` |
| T-205 restarted beside the 7B | kernel `vyvy-research-9f4ffd53c9` pushed 12:03 UTC; Kaggle showed "Queued" for several minutes; whether the second session really starts is the open question of this change | run 47517571238 |
| Second lane | the controller calls itself again after a dispatch while the other lane is idle with eligible work; CPU lane filled this way with T-310 | `tools/idle_audit.py --eligible` |
| Idle audit | `tools/idle_audit.py` and the report section "Leerlaufkontrolle": one named state and reason per resource and per waiting task; productive and lost GPU minutes are not kept in the state and say "nicht gemessen" | `tests/test_idle_audit.py` |
| T-382, T-383 | failed (llama-cpp-python needs `logits_all` for the draft model); fixed, queued again as T-384, T-385 | run 47509752152 |
| Measured while the GPU waited | office questions on synthetic invoices (strict): Ministral 3B IQ4_XS 150/180, Qwen2.5 1.5B Q6_K 211/270, Qwen3.5 0.8B 196/270, Qwen2.5 0.5B Q8 170/270, OLMoE 1B-7B Q4_K_M 81/180; the sum of pieces (`pieces_total`) is wrong almost everywhere (0 to 3 of 30): a case for a calculator tool | `research/results/EXP-101_qa-*` |

## Update 05.12.2026, afternoon: Cloud-Orchestrator, first stage (measured, not assumed)

| What | State | Evidence |
|---|---|---|
| Kaggle quota, read with `quota_view` | GPU 736 of 1800 min used (12:27 UTC), **TPU 0 of 1200 min used**: a separate weekly TPU quota that no task used | `research/state.json` `cloud.kaggle.quota` |
| Batch sessions | plan value 2, **not confirmed**: at 12:27 UTC one kernel RUNNING (the loop's 7B), T-205's kernel QUEUED for more than 25 min; `observed_running_max` is 1 | `cloud.kaggle` |
| 7B loop vs own pilots | `research/control.json` `own_pilots_first`: no NEW product-loop Kaggle run while T-205, T-301, T-360 or T-302 waits; the running kernel is not touched (cancelling it needs the owner) | `tools/own_pilots_first.py`, `tests/test_own_pilots_first.py` |
| Monitoring without `gh` | `tools/gh_api.py`: `gh`, else REST, else UNKNOWN; a failing route falls through | `tests/test_gh_api.py` |
| Queue time is not run time | `research-gpu.yml` and `research-tpu.yml` count the run limit from RUNNING, the provider queue has its own limit of 240 and 180 min; a queued kernel holds its slot and is not dispatched twice | workflows |
| Third lane: TPU | `T-390-tpu-smoke` (EXP-140) via `research-tpu.yml`; pushed as `vyvy-research-tpu-f2bde56b`, the Kaggle page showed "Accelerator: None" while it ran; whether the session had a TPU is answered by `ran_on_tpu` in its result, not by this table | run 47520123516 |
| Colab | notebooks are prepared for every GPU task that waits for the GPU, with the task's own trainer; a second lane gets its own notebook; never started by the controller | `tests/test_research_tpu.py` |
| Not built | automatic fix of unknown software errors (the controller classifies and blocks, it does not repair code), a measured split of productive and lost GPU minutes, Colab as an unattended worker (not allowed) | |

## Update 05.12.2026, 13:00 UTC: why T-205 never left the queue

| What | State | Evidence |
|---|---|---|
| Observation | the research kernel stood at "Starting/Queued" for 47 minutes with one other GPU kernel running; a kernel without accelerator (T-390) started within seconds | Kaggle version history, run 47520123516 |
| Not the cause | the batch-session limit: exceeding it returns an error at push time, it does not queue; the announcement of 2019 (kaggle.com/general/105509) is old and says nothing about queues | push of T-205 succeeded with the 7B running |
| Cause as far as it can be known (13:10 UTC) | **Provider-side GPU capacity queue.** Kaggle's documentation says free GPU availability is limited and that in busy times a session waits in a queue (kaggle.com/docs/notebooks); open 2026 reports show T4 x2 commits that stay Queued for hours or days while CPU kernels start at once (forum 750694, 757624), also for users who set no accelerator flag. Nothing found in our code or settings produces it. Unproven and listed as a second candidate: a third-party report that the explicit machine shape queues longer than `enable_gpu` alone (AutoTuneNet PR 60); our next kernel without the shape (T-302, pushed 12:59) was still Queued after 5 minutes, so this is **not confirmed** | the explicit machine shape: the kernel metadata `machine_shape: NvidiaTeslaT4` and `--accelerator NvidiaTeslaT4` queue for hours, the same kernel with `enable_gpu` alone starts in seconds on the same T4 pair (AutoTuneNet PR 60, Kaggle forum 750694, reports of October and November 2026); additionally open Kaggle reports of GPU commits stuck in Queued (forum 757624) | pages read 05.12.2026 |
| Change | the shape is dropped anyway (harmless, the kernel still reports GPU T4 x2); research kernels no longer name a machine shape and are pushed without `--accelerator` (`write_metadata(machine_shape=False)`); the loop's own kernels are unchanged | `tests/test_research_gpu_job.py`, `tests/test_gpu_lock.py` |
| Action taken | the stuck session of T-205 (my own research kernel, Version 1) was cancelled in the Kaggle UI; the 7B kernel of the loop was not touched | Kaggle: "Version 1 was canceled" |
| What the next run must show | time from push to RUNNING in the workflow log, and the GPUs of the kernel in `telemetry.json` / `lanes.txt` (two T4 expected) | pending |
| TPU (T-390) | the smoke test ran on a CPU: `ran_on_tpu` false, JAX platform cpu, torch_xla missing; the Kaggle page said "Accelerator: None". A third-party report (Oct 2026) got a TPU with `enable_tpu` and `machine_shape: TpuV5E8` and waited 11 to 24 hours in the TPU queue, with exactly one batch TPU session per user; a queued TPU kernel cannot be cancelled, only deleted. A TPU kernel is therefore only worth queueing for runs longer than a GPU session or when the GPU quota is gone; no new TPU task is queued now | `research/results/EXP-140_tpu-smoke_47520123516.json` |
| Consequence | a GPU kernel can wait for hours: the queue place is scarce. Priorities now put the first own weights first: T-301 has priority 0 (delta and full MoE in one kernel), the dense reference is queued again as T-206 (T-205 was locked for 24 h after its kernel was cancelled by hand); a queued kernel is not cancelled and re-pushed without need, because that loses its place; the wait is bounded (240 min) and not counted as run time; CPU work and Colab notebooks continue meanwhile | `research/queue.json` |

## Update 05.12.2026, 15:30 UTC: a kernel in the provider's queue is no longer a failure of the task

| What | State | Evidence |
|---|---|---|
| Observation | T-301's kernel (`vyvy-research-9f79127e68`) stood QUEUED for 2 h 20 min while the loop's 7B kernel (Version 10, started about 11:10 UTC, budget 600 min) ran; three research kernels in a row did not start beside it, a CPU kernel did | Kaggle pages, `cloud.kaggle` |
| Defect found in our own code | the worker waited 240 min for the queue and then failed with a plain step failure: the attempt was charged, and the controller would have pushed the kernel again (losing its place) or locked the task, although the kernel was alive and the 7B ends only about 21:10 UTC | `research-gpu.yml`, `classify_failure` |
| Fix | the queue limit now writes the annotation `provider_queue`; the controller classes it `provider_queue` (no attempt charged, up to 8 cycles), marks the task, and does not count the task's own queued kernel against the two-slot gate; the next worker run finds the kernel by its slug (`vyvy-research-<sha256(task)[:10]>`), adopts it (no push, no gates of a new start) and waits on it | `tests/test_research_controller.py` (3 new tests) |
| Still open | whether Kaggle starts a second GPU kernel beside a running one at all (`observed_running_max` 1). If it does not, T-301 starts when the 7B ends; the cancel of the 7B stays with the owner | next kernel states |

## Update 05.12.2026, 21:20 UTC: T-301 reached RUNNING; three orchestration defects of our own found and fixed

| What | State | Evidence |
|---|---|---|
| T-301 kernel | `vyvy-research-9f79127e68` showed "Running for 267 s, GPU T4 x2" at 21:16 UTC after about 8 h in the provider's queue; at that moment the loop's 7B kernel was still listed running, so **two GPU sessions ran side by side** (`observed_running_max` 2). The earlier reading "one GPU session at a time" is therefore **wrong**; the queue was the provider's, its length not explainable from our side | Kaggle page, `cloud.kaggle` 21:15:54 |
| Defect 1 | a worker that waited out the queue limit was charged as a step failure (fix 85f06aa: class `provider_queue`, no charge, kernel adopted by slug) | `tests/test_research_controller.py` |
| Defect 2 | the controller counted the task's own queued kernel as a taken slot and never let the retry go (fix 682420b, f475b92: queued and running kernels of an open task without a lease are that task's own place) | same |
| Defect 3 | the loop's reserve of 700 min turned 561 free GPU minutes into "0 free" although `own_pilots_first` holds the loop back (fix b8579b4: no reserve kept while the pilots are held first) | same |
| Handover | a kernel that outlives the 6 h GitHub job is handed over after 330 min of the worker (`provider_queue`, no charge) and adopted by the next worker run | `research-gpu.yml` |
| Not yet shown | an adopted kernel collected end to end (T-301's numbers on main, the import tasks starting by themselves) | next runs |

## Update 06.12.2026, 10:30 UTC: why the GPU tasks failed, and the asynchronous hand-over

| What | State | Evidence |
|---|---|---|
| T-301 (run 47570289769, kernel `vyvy-research-9f79127e68` Version 1) | started 21:11 UTC, **failed after 349 s** with CUDA out of memory in `validation_accuracy` (full logits of all candidates, 6.69 GiB tried on a 14.56 GiB T4) | Kaggle log lines 25-52 |
| T-302 (kernel `vyvy-research-525e892179`) | failed after 2287 s at the same line | Kaggle log |
| T-206 (kernel `vyvy-research-420809ab1a`) | failed after 217 s: `KeyError 'Qwen/Qwen2.5-0.5B-Instruct'`, `train_lora.py` read only `models.json`; the pin lives in `research/catalog/base_revisions.json` (T-205 would have failed the same way) | Kaggle log |
| Fix | `logits_to_keep`, candidates in chunks of 8, both pin files read; `fixed_at` lifts the 24 h locks of T-301, T-302, T-206 | commits e255cd7, 1a1f3e2 |
| Static preflight | `tests/test_gpu_preflight_static.py` builds every real GPU task: scripts exist, flags are declared, bases pinned, kernel script compiles. It is no replacement for the CUDA smoke test in the kernel | 4 tests |
| Asynchronous hand-over | the GPU worker waits 25 min, writes `research/kernels/<task>.json` and ends; the controller follows the kernel by its provider state (QUEUED/RUNNING keep the lease, COMPLETE sends one collect worker with the same lease, FAILED is charged); Collect wakes the controller every beat while a hand-over is open | commit 437e3c6, `tests/test_research_controller.py` |
| Idle control | states PROVIDER_QUEUE, WAITING_FOR_ARTIFACT, FAILED added; observed kernel transitions kept as measurements; **not measured and said so**: avoidable idle minutes, productive and lost GPU minutes, time to the follow-up dispatch | `tools/idle_audit.py` |
| CPU noise removed | six CPU tasks with a measured outcome (architecture not in llama-cpp-python 0.3.16, bitnet needs bitnet.cpp) were restarted every 24 h and failed each time; disabled with the reason | commit 21d2819 |
| Seen in the cloud | while T-301 waits at Kaggle the CPU lane runs (`T-101-qwen3.5-0.8b`, run 47637728834); the product loop's new Kaggle run is held by `own_pilots_first` (Train run 47637688341: push step skipped) | runs |
| Not yet shown | a handed-over kernel followed to COMPLETE and collected; T-301 trained weights; the validation fix on the GPU | next runs |
| EuroEval / SuperGLEBer | **not integrated**: the documentation pages could not be read by the fetch tool (client-rendered), backends and local-model support are therefore unverified | this session |


## 06.12.2026 17:45 UTC – erste Vertrauenswerte, Stand der GPU-Warteschlange

- Gemessen (Cloud-Runner, 280 Fragen, nicht Büro-PC): Ministral 3B Q4_K_M, Läufe 47641882210: 80,7 % Absicht richtig, Fehlerrate unter den Beantworteten 20,5 % (obere Grenze 25,0 %), Kalibrierungsfehler 0,062, Abdeckung bei höchstens 5 % Fehlern 50 %. Qwen2.5 1.5B Q6_K, Lauf 47642931013: 56,1 % richtig, Fehlerrate 45,2 % (obere Grenze 50,4 %), Kalibrierungsfehler 0,200, Abdeckung bei höchstens 5 % Fehlern 0 %. Das Vertrauen des 1.5B taugt nicht zum Aussortieren; beim 3B ist es nutzbar, aber nicht ausreichend. Kein Beleg für Fehlerfreiheit.
- T-301: Kernel vyvy-research-9f79127e68 (Version vom 06.12. 13:05 UTC) steht bei Kaggle seit rund 4,5 h auf „Queued“, Übergabe läuft wie vorgesehen (Worker beendet, Lease beim Controller). Noch keine eigenen Gewichte.
- Fehler im Audit behoben: eine Lease über der Workerfrist wurde auch dann „STALE_LEASE“ genannt, wenn ein übergebener Kernel sie hält.


## 06.12.2026 18:25 UTC – Colab-Ausweichweg für T-301: Notebook fertig, Zuweisung durch die Automatik nicht erhalten

- Notebook `research/notebooks/T-301-micromoe-upcycling.ipynb` (Spur 1, Delta-Experten) und `…-lane2.ipynb` (Spur 2, volle Experten; eine Colab-Sitzung hat eine GPU) sind auf den Commit des Kaggle-Kernels gepinnt (f2dce0761b79), also derselbe Code mit Validierungsfix, dieselben Daten, dieselben Argumente. Zellen: GPU-Prüfung (Abbruch unter 14 GB), Klonen, Speicherabschätzung, Training mit CUDA-Smoke-Test, Telemetrie, Liste aller Ausgabedateien mit sha256, ein Ergebnispaket mit Prüfsumme, optionaler Download (auskommentiert). Kein Drive, keine Anmeldedaten, kein Hochladen.
- Gemessen in Colab (Konto des Eigentümers, Browser): das Notebook lädt, „Laufzeittyp ändern“ bietet T4 GPU (gewählt) und v5e-1 TPU an, A100, L4, H100, G4 und v6e-1 sind ausgegraut. Die Zuweisung selbst kam in der automatisierten Sitzung nicht zustande: `RuntimeService/CreateAssignment` blieb in zwei getrennten Versuchen (erster Tab etwa 30 min, zweiter über 4 min) auf „pending“, „Aktive Sitzungen“ zeigte „Keine aktiven Sitzungen“. Das ist kein Nachweis, dass Colab keine GPU hat, sondern dass die Zuweisung ohne Mensch am Bildschirm nicht durchlief (Colab verlangt dafür eine Browser-Prüfung). Keine Umgehung versucht.
- Folge: Kaggle-Kernel bleibt reserviert (Bedingung „Colab startbereit“ nicht erfüllt), kein doppelter Start. Ein Mensch startet das Notebook im eigenen Chrome: Link, Laufzeit > Laufzeittyp ändern > T4 GPU > Speichern, Verbinden, Laufzeit > Alle ausführen, Warnung „nicht von Google erstellt“ mit „Trotzdem ausführen“ bestätigen. Wenn Colab läuft und der Kaggle-Kernel dann noch wartet, wird der Kernel in der Kaggle-Oberfläche abgebrochen.
- Gebaut: der Controller erzeugt das gepinnte Notebook für jeden übergebenen Kernel, der bei Kaggle wartet; der Statusbericht enthält einen Wiederanlauf-Block (aktive Leases mit Kernel, nächste drei startbare Aufgaben, offene Fehler, Kontingent, Abnahmekriterien von T-301 und T-360).
- EuroEval: PyPI-Metadaten belegt (Version 18.5.1, MIT, Python ab 3.12, Kommandozeile mit --api-base, --served-model, --language, --task, --num-iterations laut Quelltext); eine Anbindung an einen lokalen llama.cpp-Server auf dem Runner ist plausibel, aber noch nicht gelaufen.


## 06.12.2026 19:10 UTC – erster echter GPU-Lauf von T-301 (Colab T4): Smoke-Test durchgefallen, Ursache und Korrektur

- Gemessen (Colab, Tesla T4, 15360 MiB, Treiber 580.82.07, Commit f2dce0761b79): Haltemengen-Prüfung ok (16706 Trainings-, 655 Haltesätze, kein Paar ab 0,8), 14979 Trainings- und 1665 Validierungssätze. Die dichte Basis Qwen2.5-0.5B erreicht auf der Entwicklungsmenge 0,3959 (Entscheidung wie im Benchmark). Parameter laut Formel: 498 499 456 gesamt, 496 287 616 aktiv je Token, 4 466 688 trainierbar, 12 MoE-Schichten, 4 Experten, Top-2, Router 43 008.
- Der Validierungsfix (Kandidaten in Gruppen zu 8, selektive Logits) hielt: die Basismessung lief ohne Speicherfehler bei 1859 MiB, brauchte aber rund 10 Minuten, weil der etwa 1000 Token lange Prompt für jede der 25 Absichten neu gerechnet wird.
- CUDA-Smoke-Test (research/moe/cuda_smoke.py) fiel durch: `OutOfMemoryError` im ersten Trainingsschritt, Batch 8 × 997 Positionen, 13,70 GiB belegt, 2,26 GiB zusätzlich verlangt; Spitze 14405 MiB. Ursache: die volle Verlustfunktion (T-301 hatte `loss` nicht gesetzt) baut die Logits aller Positionen (8 × 997 × 151 936 Einträge) mit Kopie und Gradient in Float32. Die Schätzung `training/vram_check.py` sagte 4,98 GB und „passt“, weil sie keinen Logit-Term hatte und mit 512 statt etwa 1000 Positionen rechnete. Der Kaggle-Kernel mit demselben Code wäre nach der Warteschlange an derselben Stelle gescheitert.
- Korrektur (Commit ebdce04): Schätzung zählt die Logits der gewählten Verlustart (12 Byte je Position und Vokabeleintrag, aus dieser Messung) und rechnet mit 1024 Positionen; T-301, T-302 und T-355 rechnen mit dem selektiven Verlust (gleicher Wert, keine Logits-Tensoren), T-360 Spur 1 mit Batch 4 × 4 statt 8 × 2 (die Schätzung sagte 15,8 GB). Neuer statischer Test: jede MicroMoE-Spur der Queue passt nach der kalibrierten Schätzung auf eine T4. T-301 Spur 2 (volle Experten) liegt bei 14,37 von 14,5 GB: knapp, die Messung entscheidet.
- Kaggle-Kernel `vyvy-research-9f79127e68` (alter Code) in der Kaggle-Oberfläche abgebrochen („Version 2 was canceled“), nach über 5,5 h Warteschlange, mit Freigabe des Eigentümers; die Lease wurde über `research/external.json` freigegeben, T-301 gilt als „external“ (Colab), der Controller startete danach T-206 auf der freien Spur.
- Offen, nicht gebaut: Prefix-Cache in `validation_accuracy` (ein Prompt-Durchlauf statt 25, etwa 25-mal weniger Rechnung je Messung); braucht einen Paritätstest mit torch auf der CPU, den es lokal nicht gibt.

## 06.12.2026 19:30 UTC – T-301 Spur 1: dritter Colab-Lauf, CUDA-Smoke-Test bestanden, Training läuft

- Zweiter Lauf (selektiver Verlust, Batch 8 × 2, Commit ebdce04): Smoke-Test fiel wieder durch, diesmal im zweiten Schritt (13,93 GiB belegt, Verlust 0,1739 endlich, Gradienten endlich); die Aktivierungen waren etwa doppelt so groß wie geschätzt (gemessen rund 78 statt 34 Byte je Token, Hidden-Einheit und Schicht).
- Dritter Lauf (Commit d054786952cf: Schätzung mit 80 Byte kalibriert, T-301 Spur 1 Batch 4 × 4, gleiche wirksame Batchgröße 16): CUDA-Smoke-Test bestanden um 19:23 UTC. Verlust 0,2135, Gradienten endlich, 24 von 36 Tensoren mit Gradient (die Prüfung „die meisten“ gilt), Optimierer ändert alle 36 trainierten Tensoren, Basis unverändert, Prüfpunkt exakt, Verlust läuft nicht weg. Spitze reserviert 7,91 GB, belegt 7,65 GB, geschätzt 9,18 GB (Verhältnis 1,16, „Schätzung zu niedrig“: nein). Training läuft seit etwa 19:24 UTC auf der GPU (Auslastung 95 %, 8405 MiB), Zeitgrenze 90 Minuten.
- Prefix-Cache der Validierung: auf der Colab-VM mit echtem torch gegen die Referenz geprüft, 5 von 5 Tests bestanden (Abweichung unter 1e-3, gleiche Entscheidung, auch beim Zusammenfall der Tokens an der Prompt-Grenze). Auf `main` seit 0090e60; der laufende Lauf nutzt ihn nicht (Pin d054786), spätere Läufe sparen etwa 20 Minuten je Training.
- Offen: Ergebnis von Spur 1 (val_accuracy, dev_accuracy gegen 0,3959 der dichten Basis), Spur 2 (volle Experten, Batch 2 × 8) braucht eine zweite Sitzung oder denselben Lauf danach.

## 06.12.2026 19:55 UTC – Anbieterübergreifende Checkpoints und Stand der drei Pfade

- Gebaut (Commits 4fcfb4c, a7a94e5): `research/moe/checkpointing.py` und die Verdrahtung in `research/moe/upcycle_moe.py` (`--checkpoint-dir`, `--checkpoint-minutes` mit Vorgabe 8, `--no-resume`, `--keep-checkpoints`). Gesichert wird alles auf der CPU, ohne Geräte- oder Anbieterbezug: trainierbare Tensoren (Router, Experten) und beste Gewichte als safetensors; Optimizer, Scheduler, Loss-Scaler, Schritt, Epoche, Position in der Epoche, Zufallszustände (CPU und CUDA), Startzustand der Datenmischung, Historie und bereits verbrauchte Zeit in einer Tensor-Datei, die mit `weights_only` geladen wird (kein Code aus der Datei). `checkpoint.json` führt sha256 und Größe jeder Datei und die Identität des Laufs (Basis, Revision, Einstellungen, Hash der Trainingsdaten). Schreiben: in einen temporären Ordner, umbenennen, zurücklesen und prüfen, erst dann werden ältere gelöscht. Ein Checkpoint eines anderen Laufs wird nie wiederaufgenommen (Abbruch mit Nennung der abweichenden Felder); ein beschädigter wird übersprungen. Das Intervall wächst auf das Zwanzigfache der Speicherdauer, damit eine Spur mit Gigabyte Zustand nicht überwiegend speichert. Nach einem fertigen Lauf werden die Checkpoints entfernt (Ergebnis sind Gewichte und Manifest).
- Nachweis (Colab-VM, echtes torch, CPU, Mini-MicroMoE in float32): ein unterbrochener und wiederaufgenommener Lauf endet bei denselben Gewichten (größte Abweichung unter 1e-6) und derselben Historie wie der ununterbrochene Lauf, für Delta- und volle Experten und bei Unterbrechung mitten in der Epoche, am letzten Schritt der Epoche und an der Epochengrenze; dazu: fremde Identität wird verweigert, ein gekipptes Bit wird erkannt, ein alter Stand fällt erst nach dem geprüften neuen. 9 von 9 Tests. Nicht belegt: Wiederaufnahme eines echten 0,5B-Laufs auf der GPU, Wechsel zwischen Kaggle und Colab, bitgleiche Ergebnisse auf verschiedener Hardware.
- Speicherort: Kaggle `$OUT/ckpt` (Teil der Kernel-Ausgabe), Colab `VYVY_CKPT_DIR`, Vorgabe `/content/ckpt` auf der VM (überlebt das Ende der Sitzung nicht); ein selbst eingehängtes Google Drive ist ein optionaler Ordner und keine Abhängigkeit, ich hänge es nicht ein (Anmeldung). Der laufende Colab-Lauf (Pin d054786) hat noch keine Checkpoints und wurde nicht neu gestartet.
- Stand: Colab T-301 Spur 1 läuft (19:49 UTC: 98 % Auslastung, 8489 MiB, Prozess lebt, die Colab-VM überlebte das Schließen des Browser-Tabs); Kaggle T-206 RUNNING; GitHub Actions: Controller und CPU-Aufgaben. Kaggle-Wochenkontingent 1405 von 1800 Minuten verbraucht vor Abzug der laufenden T-206.

## 06.12.2026 20:25 UTC – Richtung Low-Bit-MoE: was gebaut ist, was gemessen ist, was fehlt

- Quellen geprüft (Titel, Tagung, Zusammenfassung gelesen): BitNet b1.58 (arXiv 2402.17764, erreichbar); BiLLM, ICML 2024, PMLR v235; GEMQ, ICML 2026, PMLR v306: globale lineare Optimierung der Expertenbitbreiten aus Quantisierungsfehler und Expertenwichtigkeit, danach Router-Feintuning, in ein fortschreitendes Verfahren eingebettet. Nicht geprüft: die Parameterzahl von Qwen4 (55,5 Mrd.) und die Zielgeschwindigkeiten von 60 bis 150 Token/s; das sind keine Messungen dieses Repositorys.
- Gebaut (Commit 59152f0): `research/moe/lowbit.py` (Rundung int8, int4, int3, int2, ternär nach BitNet-b1.58-Absmean, binär; effektive Bits mit Skalen und Masken; globale Zuteilung der Bits über alle Experten nach Routing-Anteil mal Rundungsfehler im Sinne von GEMQ), `research/moe/lowbit_ladder.py` (misst Bereiche „nur Experten“, „alle Feed-Forward-Gewichte“, „alle linearen Gewichte der Schichten“ mit Genauigkeit, 95-%-Intervall, Bits und Größe des ganzen Modells), `tools/research_lowbit.py`, Workflow-Tool `model-lowbit`, Aufgaben T-410 (nach T-301) und T-411 (nach T-360, 4GB-Pilot). 5 Tests auf der Colab-VM bestanden. Nicht gebaut: Router-Feintuning nach der Rundung, quantisierungsbewusstes Training, native binäre und ternäre CPU-Kernels, Qwen4-Bausteine (Hybrid-Attention, PLE, Multi-Token-Prediction, gemeinsamer Experte).
- Grenzen, offen ausgesprochen: Die Rundung ist Fake-Quantisierung, sie misst Qualität bei einem Bitbudget und keine Geschwindigkeit. `billm_like` ist nicht BiLLM (kein Hessian, keine gesuchte Bruchstelle); es zahlt seine Maske ehrlich und liegt deshalb über 2 Bit, die 1,08 Bit der Arbeit sind nicht reproduziert. Die Delta-Experten sind in dieser Architektur nur etwa 4,5 von 498 Mio. Parametern; der Speicher steckt im geteilten dichten Teil, deshalb die Bereiche „Feed-Forward“ und „linear“.
- Bereits gemessen (GitHub-Runner mit 4 vCPU, kein Büro-PC): bitnet.cpp, ternäres BitNet 2B, 34,8 Token/s Erzeugung (Lauf 47383874724); Qwen2.5-1.5B Q4_K_M nativ 38 bis 39 Token/s, Q6_K 27 bis 31 Token/s (EXP-102); Ministral 3B Q4_K_M 14,3 Token/s bei 80,7 % Treffern und Fehlerrate 20,5 % unter den Beantworteten. Der Qualitätsabstand zwischen einem 3B-Modell und den 1,5B-Modellen und die 30-Token/s-Grenze liegen damit in Reichweite eines 1,5B-Kerns, nicht eines 3B.
- Berichtigung 20:50 UTC: Die Aussage „um 20:19 UTC noch keine Epochenzeile“ war falsch, meine Abfrage hatte die Epochenzeile nicht gefunden. Gemessen im Lauf: Epoche 1 abgeschlossen (937 Schritte, Trainingsverlust 0,0642, Validierungsverlust 0,0456), Epoche 2 an der Zeitgrenze von 90 Minuten bei Schritt 1251 beendet (Trainingsverlust 0,03684, Validierungsverlust 0,04356). Das sind 1,33 der 3 geplanten Epochen; kein vollständiges Training. Nach dem Training rechnet der Lauf (alter Code ohne Prefix-Cache) die Validierung über 1665 Sätze und die Entwicklungsmenge, rund eine Stunde; Gewichte und Manifest werden erst danach geschrieben, der Lauf hat keine Checkpoints (Pin vor deren Einbau).

## 06.12.2026 21:05 UTC – Low-Bit-Strang: erste echte Kernel-Messung, Ladder und GEMQ-Stufen, Trainings-Effizienz

- Gemessen (Colab-VM, Intel Xeon 2,0 GHz mit AVX2 und AVX-512F, ein Thread, gleichzeitig lief das Training auf der VM, die Zahlen sind deshalb Obergrenzen der Störung): gepackter ternärer Matrix-Vektor-Kern, 2,0 Bit je Gewicht (ohne Skalen), `research/kernels/ternary_gemv.c` mit `bench_ternary.py`. **Parität: der AVX2-Kern und die skalare Referenz liefern für alle fünf Formen exakt das ganzzahlige Ergebnis von NumPy.** Geschwindigkeit gegen eine vektorisierte float32-Baseline (kompiliert mit -ffast-math; meine erste Baseline ohne dieses Flag war unfair langsam und ergab einen aufgeblähten Faktor 31, verworfen): 4864×896: 191 µs gegen 974 µs (5,1-fach), 896×4864: 5,6-fach, 2048×2048: 5,4-fach, 8960×1536: 8,7-fach, 1536×8960: 9,5-fach; gelesene Gewichtsbytes 5,7 bis 7,3 GB/s. Speicher: 8-fach weniger Gewichtsbytes als float32. Nicht gemessen: ein ganzes Modell, Aktivierungsquantisierung, Skalen, mehrere Threads, Attention. Daraus folgt kein Token/s-Wert. Grobe Größenordnung zur Einordnung, keine Messung: 494 Mio. Gewichte zu 2 Bit sind rund 124 MB je Token; bei etwa 6 GB/s und einem Thread wären das rund 20 ms nur für das Lesen der Gewichte.
- Gebaut und auf der Colab-VM mit echtem torch/gcc getestet: `research/moe/lowbit_ladder.py` mit den Bereichen Experten, gemeinsame Gewichte, Feed-Forward, Attention, Embedding/Ausgabematrix, Router, alle linearen, alles (6 Tests); `research/moe/gemq_router.py` (progressive Zuteilung, jede Stufe neu gemessene Wichtigkeit, Runden aus den Originalgewichten, Router-Feintuning, Wiederherstellung; 3 Tests) und `research/moe/gemq_run.py` für echte Gewichte auf GPU oder CPU. Es ist eine vereinfachte GEMQ-artige Fassung, keine Reproduktion; das Referenzrepository wurde nicht ausgeführt. Der Lauf auf echten Gewichten steht aus, bis T-301 Gewichte hat.
- Trainings-Effizienz: `upcycle_moe.py` schreibt jetzt Fortschrittszeilen je 50 Schritte (reale Token/s, Padding-Anteil), kann vor dem Training die Phasen und die teuersten Operatoren von vier echten Mikro-Batches profilieren (`--profile-steps`, Vorgabe in den Kernel- und Notebook-Befehlen: 4) und schreibt eine Token-Statistik mit dem Anteil des allen Sätzen gemeinsamen Prompts ins Manifest. Aus den Prompt-Längen von `runner/bench.py` ergibt sich als Schätzung (Zeichen durch 4, nicht mit dem Tokenizer gezählt): der ausführliche Prompt hat rund 910 Token, ein Satz mit Antwort insgesamt rund 1000; also rund 90 % jeder Trainingssequenz ist derselbe Text und wird in jedem Schritt für jeden Satz neu gerechnet. Das ist die wahrscheinliche Hauptursache der langen Epoche und wird mit dem Profil des nächsten Laufs gemessen, nicht angenommen. Kandidaten danach: kürzerer Prompt (kompakt: rund 520 Token), gemeinsamer Prompt-Durchlauf je Schritt (nähert den Gradienten an und braucht einen Vergleichslauf), dynamisches Padding.
- Kaggle: T-206 läuft seit etwa 19:01 UTC (RUNNING); Wochenkontingent 1487,6 von 1800 Minuten verbraucht, rund 312 verbleibend vor Abzug von T-206; T-360 braucht etwa 120 Minuten.

## 06.12.2026 21:30 UTC – Befund T-206: Kaggle-Kernel nach genau 2 h abgebrochen, Ursache bei uns

- Kaggle-Protokoll von `vyvy-research-420809ab1a`, Version 3: „canceled after 7212.6s (timeout exceeded)“, Exit 137. Unsere eigene Grenze: `kaggle kernels push --timeout (Budget + 60) × 60`, bei Budget 60 also 7200 s. Beide Spuren (LoRA und rsLoRA) stoppten wie vorgesehen nach 60 Minuten Training (Schritt 297 und 284 von 2811, Verlust 0,0556 und 0,0667 bei Epoche 0,3), danach rechnete der alte Code die Abschlussvalidierung über 1665 Sätze × 25 Kandidaten ohne Prefix-Cache und lief in die Grenze. Gemessen verbrauchte der Lauf rund 110 GPU-Minuten des Kontingents und lieferte kein Manifest, keine Dev-Genauigkeit (Kernel-Ausgabe 282 MB: gespeicherte Adapter möglich, nicht abgeholt). Dieselbe Falle hätte T-301 auf Kaggle getroffen.
- Behoben ist die Ursache (Prefix-Cache der Validierung, `main` seit 0090e60, gilt für jeden neuen Pin); T-206 läuft als Wiederholung neu. Vorher gemessen in diesem Lauf: dichte Basis 0,3959; OOM bei Batch 8 und Rückfall auf Batch 1 × 16 (je Schritt rund 10 s, 2811 Schritte = 7,7 Stunden Gesamtbedarf bei 3 Epochen: das 60-Minuten-Budget reicht für 0,3 Epochen, nicht für ein vollständiges Training).
- Kontingent: 1491,7 von 1800 Minuten verbraucht, 308 verbleibend; T-360 braucht etwa 120, die Wiederholung von T-206 etwa 90. T-302 (P2) hängt deshalb jetzt an T-360 und läuft nur, wenn danach Kontingent übrig ist; der bereits eingestellte Kernel von T-302 steht noch bei Kaggle und wird bei einem Abbruch regulär als Fehlversuch verbucht.
