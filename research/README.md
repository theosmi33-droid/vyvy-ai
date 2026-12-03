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
