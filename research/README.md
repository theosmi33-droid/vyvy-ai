> **Hinweis (09.12.2026):** Dieser Text beschreibt die Forschungslinie der Adapterzeit. Aktuell gelten die Regeln der Registry, der Betriebsprofile und `research/DECISIONS.md`; welcher Teil von `research/` aktuell oder Forschung ist, steht in `docs/REPO_MAP.md`.

# Vyvy research lab

Everything that is not the product loop: which small model, which architecture, which
compression. Nothing here changes the shipped adapters or `catalog.json`; a research
candidate reaches the product only through the same acceptance as every adapter
(bench-lora on the acceptance sets, then the user's decision).

- `catalog/techniques.json` every technique and its single state
  (`tested_improved`, `tested_no_gain`, `incompatible`, `blocked`, `not_tested`).
  A state other than `not_tested` needs a `result_ref`; nothing is silently dropped.
- `catalog/experiments.json` hypothesis, reference model, resources, abort criteria, result.
- `catalog/models.json` candidates, their roles and the state of their licence check.
  A figure counts only after its licence status and its source are checked.
- `reports/` human readable reports. Measurements live in `results/` as JSON.

`python tools/research_catalog.py --summary` checks the catalogs (also run by the tests).

## Rules

1. Training and every measurement run in the cloud: GPU only on Kaggle, CPU on GitHub Actions.
   Nothing on a personal computer.
2. A cloud runner is not an office mini PC. Every speed number says which runner and CPU it
   comes from; the target speed on a real mini PC stays "not measured" until it is measured there.
3. Development decisions use the development set (`data/holdout_dev_c2.json`); the decision and
   shadow sets are for acceptance only. A result on a set the research has tuned on is
   internal, not independent.
4. Published figures are marked as published and never mixed into our own tables.
5. No model is integrated or used as a teacher before its licence text has been read and
   recorded in `catalog/models.json`.
6. No synthetic or real data from customers. Only synthetic training data as in `data/train/README.md`.

## The permanent controller (since 04.12.2026)

The research does not depend on a session. `tools/research_controller.py` is one step of a state machine; GitHub Actions
runs it again and again.

| File | Who writes it | What it is |
|---|---|---|
| `research/control.json` | a person only | `stop` (nothing new starts), `pause_cpu`, `pause_gpu`, `loop_gpu_reserve_min` |
| `research/queue.json` | a person or the executor | tasks with priority P0 to P6, models (licence gate), dependencies, resources |
| `research/state.json` | the controller only | champion, lease, per-task state, GPU ledger, restart point, last error, development tasks |
| `research/reports/STATUS.md` | the controller | queue, Pareto front, blockers, open development tasks (a report is never a stop signal) |

How it keeps going: the **Heartbeat** (every 3 hours) starts `research-controller.yml`; the **worker** (`research-worker.yml`) starts it
again when it ends (a push by `GITHUB_TOKEN` would not); a person can start it by hand. Two starts at once are serialised by the
concurrency group, and the second one sees the first one's lease.

One step: settle the lease of the last worker run (result found: done; failure: back-off, after `max_attempts` locked for 24 hours and a
development task recorded, the queue goes on; cancelled: restart point recorded, retry), pick the next runnable task, write the claim
into the state, **commit it**, and only then dispatch the worker. The worker refuses to run without exactly that lease in the state on
`main` and refuses a lease that an older run already holds, so a duplicate dispatch does nothing.

Resources: a GPU task needs a known Kaggle quota above the share the product loop keeps (`loop_gpu_reserve_min`, while the loop may still
start a round), no running kernel and no `pause_gpu`; otherwise the controller passes over it and takes the next CPU task. There is no
research GPU worker yet, so GPU tasks of the catalog are `blocked` with that reason and recorded as a development task. Colab is not
touched by the research lane.

The product loop keeps its own lock (`tools/loop_guard.py`, `data/loop_state.json`). The controller reads it, never writes it, and a held
loop does not stop the research. **A research champion is not a product release**: it needs bench-lora on the acceptance sets and the user's decision.

Switches: set `"stop": true` in `research/control.json` and start the controller (or wait for the next beat): the run that is going
is collected, nothing new starts. Set it back to `false` to go on.
