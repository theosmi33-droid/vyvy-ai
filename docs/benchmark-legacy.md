> Archivierte frühere Fassung der Übersichtsseite (Intent-Benchmark mit Qwen-2.5-Adaptern). Sie bleibt als Messbeleg erhalten; die aktuelle Beschreibung steht in der README.md.

# Vyvy AI

**Goal.** Two complete, self-owned German language models that run locally on office computers, as small neural mixture-of-experts (MoE) models with free text
generation, understanding of PDF, Excel and Word documents, speech, images and web search, with no mandatory proprietary AI service and full technical
control (weights, architecture, training, runtime are ours and modifiable).

| Class | AI memory | Target hardware | Speed target | Research goal |
|---|---|---|---|---|
| Vyvy AI 4GB | at most 4 GB | computers with 8 GB RAM | at least 30 tokens/s | 150+ tokens/s |
| Vyvy AI 8GB | at most 8 GB | computers with 12 to 16 GB RAM | at least 30 tokens/s | 100+ tokens/s |

The long-term research aim is native 1-bit and 1.58-bit weights (packed, with native kernels, effective bit count including scales and metadata reported).
The acceptance target is zero observed critical errors at high answer coverage. That is a measurement goal, not a claim: every report carries the error
rate with an upper confidence bound, and no model is called error-free. Low bit width is no success if German language quality is unusable.

## Where the work stands (07.12.2026)

Nothing below is a finished Vyvy product model yet. What exists, measured, and what does not:

| Area | State |
|---|---|
| Shipping today | LoRA adapters on Qwen 2.5 that turn German office requests into one fixed JSON action (see "What the shipped adapters do"). Measured on the holdout sets below. |
| Learning effect of our training | Development set, executor measurement, not independently confirmed: Qwen 2.5 0.5B 39.59 % to 67.35 %, 1.5B 55.51 % to 74.69 % on German office intents. |
| Own MoE (MicroMoE) | Sparse upcycling of a dense model into experts behind a router (own code, `research/moe/`). First real training run (T-301) is queued on Kaggle; no trained MicroMoE weights yet. |
| Base model: Qwen4 | Since 07.12.2026 Qwen4-35B-A3B (Apache-2.0) is the primary base of both classes: the Vyvy models are derived from its pretrained weights (reduction, reconstruction, distillation, compression), not trained from another family. Qwen4 itself (32.9 GB even at 4 bit) fits neither class. Imported shard by shard on GitHub runners, pinned to one revision; the first loadable reduction (4.80 B parameters, 16 of 256 experts, no n-gram module) loads and runs but produces no German text: kept as a negative reference. Next: activation-based expert selection, keeping the n-gram information, layer-wise reconstruction. |
| Native low bit | Fake-quantisation ladder, ternary packed kernel with exact parity and the GEMQ and Bonsai ideas as experiments. No native 1-bit model with usable German yet. |

Development line (decision of 07.12.2026): **Qwen4 is the primary base model** of Vyvy AI 4GB and Vyvy AI 8GB, taken over as far as possible through its real
pretrained weights. Order of work: secure a usable German language ability first (activation-based expert selection, keeping or replacing the n-gram module,
layer-wise reconstruction, distillation), then reduce step by step to 4, 3, 2, 1.58 and possibly 1 bit, each step only if German quality survives. Qwen 2.5
and Qwen 3.5 remain scientific references and possible intermediate teachers; the earlier results (data, holdouts, adapters, MicroMoE work, T-301) are kept. If
direct reduction of Qwen4 proves uneconomic, distillation into a smaller own architecture is the fallback. The state before this decision is archived on the
branch `lokal/archiv-vor-qwen4-2026-12-07`; nothing was deleted.

How the work is done: cloud only (GitHub Actions, Kaggle, interactive Colab), no paid resources, nothing runs on a personal computer. Model weights never enter
git: they live in private Kaggle storage and count as secured only after they were fetched again and every SHA-256 matched (`tools/model_store.py`,
`research/models/registry.json`). Decisions and measured results: `research/DECISIONS.md`; plan and queue: `research/ROADMAP.md`, `research/queue.json`.

## What the shipped adapters do

Today's shipped adapters are a local intent router for German office work. They understand
requests the way people actually phrase them, in regional dialect, everyday
speech or with typos, and turn each one into a structured action that an
application can carry out: show today's appointments, list overdue tasks,
create a task. They run on the user's own computer, without a cloud service and
without a graphics card. They do not chat and do not answer questions themselves;
they decide what is being asked and hand that decision over in a fixed format.
This is the first step toward the goal above, not the goal itself.

## What it does

- **German as it is spoken.** Low German, Rhineland, Bavarian, Swabian, Swiss
  German and colloquial phrasing are understood, not only standard German.
- **One fixed output format.** Every answer is a valid JSON object with
  `intent`, `timeframe`, `entity` and `confidence`. When the request is not
  covered, the answer is `unknown` instead of an invented action.
- **Fast on a CPU.** The benchmark allows 4 seconds per decision. On GitHub's
  CPU runners the median is 0.6–0.7 s for the 1.5B class and about 2.1 s for
  the 7B class; ordinary laptops with 2 to 4 cores are not measured yet.
- **Text today, voice and documents planned.** Vyvy reads typed requests.
  Dictated voice messages (local speech recognition) and, in the larger class,
  images and scanned documents are planned; this repository has no code for
  them yet.
- **Measured before release.** Every model version is checked against the
  public holdout set in this repository.

## Model classes

| Class | Memory budget | Target hardware | Base model | Weights in the benchmark |
|---|---|---|---|---|
| Vyvy AI 4GB | at most 4 GB | computers with 8 GB RAM | Qwen 2.5 1.5B Instruct | GGUF Q8_0 (Q4_K_M also pinned) |
| Vyvy AI 8GB | at most 8 GB | computers with 12–16 GB RAM | Qwen 2.5 7B Instruct | GGUF Q4_K_M |

The class name is an upper limit for planning, not a measurement: how much memory
a class really takes on an office computer (weights, adapter, context and the
runtime together) has not been measured yet. The files and their checksums are
pinned in `models.json`.

Both base models are released under Apache 2.0.

## Model catalog

`catalog.json` is the one list of models an application may offer, readable
without this repository (schema in `schemas/catalog.schema.json`). It is written
by `tools/build_catalog.py` from `models.json` and a snapshot of the releases,
never by hand, and refreshed after every benchmark decision.

- Each entry has exactly one state: `selectable` (accepted and signed by
  bench-lora), `accepted_unsigned`, `candidate`, `rejected` or `planned`. Only
  `selectable` may be offered, and only after `tools/verify_adapter.py` passed.
- The base model is listed as a third-party work, used unchanged, with its own
  licence; the adapter is Vyvy's, with the licence of its release.
- Each adapter names the output contract it was measured on (prompt, grammar,
  contract version); use it only with exactly that contract.
- Numbers appear only where they were measured, with the machine and the run;
  everything else says "not measured". No number carries over to other hardware.
- Platform numbers (schema 2, since 21.11.2026) are the median of the newest
  three successful runs per platform, with their spread and all three runs: one
  run on a shared runner is no number to promise to anyone.
- Peak memory is read differently per operating system and must not be compared
  across platforms: on Windows it is the peak working set including the
  memory-mapped pages of the model file; on macOS the maximum resident set,
  without memory on the graphics side (Metal). Use the value of the platform you
  install on.
- 14B and 32B are listed as planned: no files, no adapter, no measurement, no
  schedule.

## Benchmark

This repository contains the public benchmark every Vyvy AI model has to pass:
a holdout set of German office questions, the output grammar and a runner that
measures accuracy and latency on GitHub Actions.

### Contents

| Path | Purpose |
|---|---|
| `data/holdout_benchmarks.json` | 60 synthetic German office questions in two sets, one expected intent each |
| `grammars/slots.gbnf` | Output contract: `intent`, `timeframe`, `entity`, `confidence` |
| `runner/bench.py` | Stateless benchmark runner (llama-cpp-python) |
| `.github/workflows/bench.yml` | Manual GitHub Actions run on `ubuntu-latest` |
| `data/holdout_blind_v3.json` | Blind holdout v3: 235 questions, 23 to 30 per intent; decides adapter acceptance since 11.11.2026 |
| `data/holdout_blind_v4.json` | Blind holdout v4: 270 questions, 30 per intent, four independent writers plus a blind second assignment; shadow set (can only veto) |
| `data/holdout_blind_v2.json` | Blind holdout v2: 270 questions, decided 8 adapters until 11.11.2026; reported for information |
| `data/holdout_blind_v1.json` | Blind holdout v1: 90 questions, reported for information |
| `data/train/` | Training data, one JSON object per line (see its README) |
| `tools/check_holdout_leak.py` | Holdout lock: rejects training sentences close to a holdout sentence |
| `.github/workflows/data-check.yml` | Runs the holdout lock on every change below `data/` |
| `.github/workflows/compare.yml` | Both classes and a reference in one job on the same machine |
| `tools/compare_results.py` | One table over several `results.json` |
| `.github/workflows/bench-lora.yml` | A trained adapter against its base model, one job; accepts or rejects it |
| `tools/compare_adapter.py` | Statistical acceptance rule (exact McNemar test, net gain, per-intent tolerance, no loss on `unknown`) |
| `tools/previous_adapter.py` | Finds the current default adapter (newest accepted) per base model |
| `tools/kaggle_watchdog.py` | Watches a Kaggle run, fetches the adapter or diagnoses the failure |
| `models.json` | Fixed Hugging Face commit and SHA-256 of every model file used |
| `tools/fetch_model.py` | Downloads a model exactly as pinned in `models.json` and verifies it |
| `tools/license_files.py` | Adds the base model's Apache 2.0 license and a NOTICE to every adapter release |
| `.github/workflows/mirror.yml` | Keeps a private Kaggle copy of every pinned model file |
| `tools/convert_adapter.py` | Converts a trained adapter to GGUF on a CPU runner |
| `tools/quota_guard.py` | Pauses training before the weekly Kaggle GPU quota runs out |
| `training/` | Trains a LoRA adapter and exports it as GGUF (see its README) |
| `.github/workflows/train.yml` | Trains an adapter on a hosted GPU, publishes it as a release and benchmarks it |
| `tools/build_train_data.py` | Builds the training data from hand-written core sentences |
| `tools/build_unknown_hard.py` | Builds 528 hard `unknown` negatives (phrases, fragments, private requests, other people's calendars, everyday dialect questions with a time word and a place) and 80 contrast pairs about the user's own calendar with the same persons |
| `.github/workflows/bench-mac.yml` | Benchmark on Apple Silicon with Metal, both classes with and without their default adapter |
| `.github/workflows/collect.yml` | Every 20 min: collects finished Kaggle runs and starts the next missing one |
| `tools/collect.py` | Collect logic: publish candidates, report failures, schedule |
| `tools/plan_train.py` | Sweep, time budget and adapter name of a training run |
| `tools/kaggle_busy.py` | Lists running kernels of the Kaggle account |
| `tools/kaggle_status.py` | Read-only table of recent kernels and their status (workflow "Kaggle status") |
| `tools/kaggle_job.py` | Writes the training job for the hosted GPU from a fixed commit |

### Output contract

```json
{"intent": "tasks_overdue", "timeframe": null, "entity": null, "confidence": 0.8}
```

Intents: `appointments_today`, `appointments_tomorrow`, `tasks_open`,
`tasks_overdue`, `emails_unread`, `daily_agenda`, `create_appointment`,
`create_task`, `unknown`. The grammar makes `unknown` always available, so the
model has a legal way out instead of inventing an intent.

### Scoring

A prediction is correct only if the output parses, the intent matches, and the
model's own `confidence` is at least `--min-confidence` (default 0.5). The
report gives two numbers:

- **Accuracy (intent):** right intent, regardless of speed.
- **Within timeout:** right intent and at most `--timeout` seconds (default 4,
  or `VYVY_SLOT_TIMEOUT_S`).

Per intent it lists both plus the number of timeouts. Every miss shows what the
model returned (`invalid`, `low confidence (…)` or the wrong intent), its time
and whether it ran over the limit.

The timing table splits each question into prompt processing, generation and
the rest (sampling, grammar, overhead), with token counts and generation speed,
taken from llama.cpp's own counters. `results.json` holds these values for every
question.

### Modes

- `--mode generate` (default): the model writes the full JSON object under the
  GBNF grammar, one token at a time.
- `--mode classify`: one forward pass over prompt and question, no generation.
  The prompt lists one letter per intent (A–I); the intent is the letter with
  the highest logit, and `confidence` is the softmax over those letters only.
  `timeframe` and `entity` stay empty in this mode. The run stops if a letter
  is not a single token of the model's tokenizer.

- `--mode route`: the same prompt as `generate`, with the answer prefilled up
  to `{"intent": `. The intent names form a token tree; the model is run only at
  its branch points (for example after `appointments_` or `tasks_`), forced
  tokens in between are evaluated together. This picks the intent greedy
  decoding under the grammar would pick, without writing the rest of the
  object. `confidence` is the probability of the chosen path; `timeframe` and
  `entity` stay empty.

All modes use the same dataset and report.

### Prompts

Two system prompts, chosen by model size (`--prompt auto`, the default):
`compact` for 1.5B (short definitions, three examples) and `detailed` for 7B
(explicit boundaries, six examples). Longer definitions improved 7B and made
1.5B worse, so 1.5B is never measured or trained on the detailed prompt.
Reports and adapter manifests name the prompt they used.

Latency is measured on the machine that runs the benchmark. Accuracy transfers
to other hardware; milliseconds do not.

### Dataset

All questions are hand-written and synthetic. They contain no real persons,
companies or customer data. The current sets cover four read intents
(`appointments_today`, `tasks_open`, `tasks_overdue`, `emails_unread`) in
Low German, Rhineland, Bavarian, Swabian, Swiss German and other regional
variants.

The intent definitions in the prompt were sharpened once after looking at
errors on this holdout set (what is "on today", open vs. overdue tasks), so it
serves as the development holdout. A second set, `holdout_blind_v1.json` (90
questions, 10 per intent), was written in one pass by an independent agent that
knew only the intent definitions, not the code, prompts, training data or any
errors. A third set, `holdout_blind_v2.json` (270 questions, 30 per intent), was
written the same way by four independent agents with different focuses
(southern German and phone typing, northern and western German and dictation,
workplace variety and German as a second language, less common phrasings);
sentences close to training data or the other sets were removed. v2 decided
eight adapters until 11.11.2026; then the sets rotated: v3 (235 questions,
written the same way on 07.11.2026) decides from now on, and v4 (270 questions,
30 per intent, four independent writers, every sentence also assigned blind by a
fifth one) is the shadow set that can only veto. v2 is reported for information.

### Accepting an adapter

On few questions per intent a zero-tolerance rule measures noise: one
borderline sentence decides. The rule therefore compares baseline and adapter
question by question. With b questions the adapter fixed and c it broke, it is
accepted only if

1. the exact one-sided McNemar test on these discordant pairs gives p < 0.05,
2. b ≥ 2c,
3. no intent loses more than max(1, ⌊5 % of its questions⌋) net, and
4. no question of `unknown` gets worse (a wrong action instead of "I don't know"
   is never acceptable).

### Before an application uses an adapter

A GGUF file from anywhere else than this repository's releases must not be
loaded. bench-lora signs, for every adapter it measures, which run of this
repository measured exactly that file and its manifest (GitHub artifact
attestation, Sigstore). An application takes an adapter only if all four hold:

1. The release is accepted: its title is the bare tag, not "(candidate)" or
   "(rejected)", and `adapter_manifest.json` says `"status": "accepted"`.
2. The file is the measured one: its SHA-256 equals `adapter_sha256` in
   `adapter_manifest.json`.
3. The signature holds and comes from bench-lora on `main`:

   ```sh
   gh attestation verify vyvy-1.5b-dXXXXXXXX.gguf --repo theosmi33-droid/vyvy-ai \
     --signer-workflow theosmi33-droid/vyvy-ai/.github/workflows/bench-lora.yml \
     --source-ref refs/heads/main
   gh attestation verify adapter_manifest.json --repo theosmi33-droid/vyvy-ai \
     --signer-workflow theosmi33-droid/vyvy-ai/.github/workflows/bench-lora.yml \
     --source-ref refs/heads/main
   ```

   Without network, `gh attestation download` stores the bundle beforehand and
   `gh attestation verify --bundle` checks it later.
4. The base model matches `measured_with` in `adapter_manifest.json` (file and
   SHA-256): an adapter is only measured on that base.

A signature alone never means "accepted": bench-lora signs every adapter it
measures, rejected ones too, so the signature only says which run measured
which file. Acceptance is step 1 - the bare release title and the signed
`adapter_manifest.json` with `"status": "accepted"` - and all four steps must hold.

Adapters decided before bench-lora signed (up to and including
`vyvy-1.5b-d1e100e8d`, the default of 07.11.2026) carry no attestation and
cannot pass step 3 until they are measured again under today's rule
(bench-lora with the input `remeasure`, accepted releases only); otherwise the
next accepted adapter replaces them.

### Run locally

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt

# Without a model: grammar check and mock inference
python runner/bench.py --dry-run

# With a model
python -c "from huggingface_hub import hf_hub_download; hf_hub_download('Qwen/Qwen2.5-1.5B-Instruct-GGUF', 'qwen2.5-1.5b-instruct-q4_k_m.gguf', local_dir='models')"
python runner/bench.py --model models/qwen2.5-1.5b-instruct-q4_k_m.gguf
# or: VYVY_MODEL_PATH=models/qwen2.5-1.5b-instruct-q4_k_m.gguf python runner/bench.py
```

### Run on GitHub Actions

Runners differ in CPU from run to run, so milliseconds from separate runs are
not comparable. Every report names its CPU. **Compare** starts by
itself when the runner, the grammar, the holdout set or the dependencies change
on `main`, and can be started by hand under Actions → **Compare**: 1.5B `route`, 7B `route` and a 7B `generate` reference
run one after the other in the same job and end with one table.

Actions → **Benchmark** → *Run workflow*, pick a model and a mode. To measure a
fine-tuned version, enter the release tag of this repository that holds its LoRA
adapter (one `*.gguf`); the adapter is applied on top of the base model, which
is still downloaded unchanged from Hugging Face. Locally: `--lora path/to/adapter.gguf`. The report appears as
the job summary; raw numbers are attached as the `results-…` artifact. Models
are downloaded from Hugging Face during the job, from the commit pinned in
`models.json`, and checked against their SHA-256; they are never stored in this
repository. Each model keeps its own license (see its Hugging Face page).

## License

Vyvy AI is source-available, not open source in the sense of the Open Source
Initiative. Under the PolyForm Noncommercial License 1.0.0 in LICENSE you may
read, use, change and share the code, the data and the adapters free of charge
for noncommercial purposes, as long as LICENSE and its `Required Notice:` lines
go with every copy. Commercial use needs a separate written agreement with the
copyright holder. The base models and packages keep their own licenses, and the
copyright holder reserves text and data mining for machine learning; see NOTICE.

Adapters released up to and including `vyvy-1.5b-da8577af3` (11.11.2026), the
current default `vyvy-1.5b-d1e100e8d` among them, were published under the Apache
License 2.0, as their NOTICE.txt says; that grant stays valid for those files.
Adapters released after it are licensed under the PolyForm Noncommercial License
1.0.0, with the base model's Apache license text and notices included.
