# Research roadmap (what exists, what is missing, in order)

Status words are literal: *done* = measured or running in the cloud with a result file; *built* = code and tests exist, no cloud result yet;
*missing* = not written. Updated with the commit that changes it.

| # | Item | Status | Next step |
|---|---|---|---|
| 1 | Permanent controller, queue, state, switches | done (EXP-110 proofs in `research/state.json` history) | keep |
| 2 | Cloud resource manager | built (`tools/cloud_resources.py`) | first real GPU task through it |
| 3 | Research GPU worker on Kaggle (`research-gpu.yml`) | built; first run waits for complete training data | runs when `train_coverage` passes |
| 4 | LoRA / rsLoRA / DoRA comparison on one commit (EXP-001..003) | queued (T-201..203) | result files, then a report |
| 5 | Colab path | notebooks prepared by the controller, started by a person | see `research/cloud/colab-terms.md` |
| 6 | Training data quality report | built (`research/reports/DATA_QUALITY.md`, written by the controller) | teacher-answer error share and an embedding variety run |
| 7 | Development set 245 -> 280 | missing | new sentences in `data/devset_c2_v2.json`; the file name is outside `data/holdout_*.json`, so the loop fingerprint does not change; semantic check in the cloud |
| 8 | MicroMoE: sparse upcycling of the 0.5B (EXP-007) | missing: needs a trainer | `training/upcycle_moe.py`: copy the dense MLP into 4 to 8 experts, learnable top-2 router, load-balance loss, shared attention; evaluate with `--dev-eval` |
| 9 | Multi-teacher / sequence distillation (EXP-012) | missing: needs an accepted 7B adapter and a deterministic output check | after the loop decides the 7B round |
| 10 | Ternary / extreme compression (EXP-011, BitNet) | BitNet b1.58 file queued on CPU (T-101-bitnet-2b); training missing | result of T-101 decides whether llama.cpp here loads it |
| 11 | German general and reasoning benchmarks | missing | choose sets with a verified licence first |
