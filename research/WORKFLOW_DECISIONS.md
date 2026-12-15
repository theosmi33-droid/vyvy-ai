# Entscheidungsliste der Workflows (erzeugt aus `research/workflow_inventory.json`, nichts bewegt)

94 Workflows. Keep: 89, deaktivieren: 4, archivieren: 1, zusammenführen: 0.

## archive

| Workflow | Zweck | Letzter Lauf | Begründung | Rückweg |
|---|---|---|---|---|
| `kaggle-kernel-log.yml` | Read-only: `kaggle kernels status` and the tail of the log of the kernel (kaggle kernels o | 2026-12-12 | Einmalmessung oder Altbestand; letzter Lauf 2026-12-12; keine Aufrufer, Auslöser, Warteschlange oder Tests | git mv zurück nach .github/workflows und `gh workflow enable` |

## disable

| Workflow | Zweck | Letzter Lauf | Begründung | Rückweg |
|---|---|---|---|---|
| `arm-profile.yml` | Second CPU architecture in the cloud (P1): the free GitHub ARM64 runner (public repository | 2026-12-08 | Einmalmessung oder Altbestand; letzter Lauf 2026-12-08; Tests nennen die Datei (tests/test_workflow_archive.py): erst Test anpassen, dann archivieren | `gh workflow enable` |
| `colab-probe.yml` | Checks that a GitHub runner can drive Colab without a browser: the official Colab CLI (pin | 2026-11-08 | Einmalmessung oder Altbestand; letzter Lauf 2026-11-08; Tests nennen die Datei (tests/test_gpu_lock.py, tests/test_workflow_archive.py): erst Test anpassen, dann archivieren | `gh workflow enable` |
| `kaggle-status.yml` | Shows the Kaggle side on demand: the latest kernels with their run status and the GPU quot | 2026-12-11 | Ergebnis in E-086; letzter Lauf 2026-12-11; Tests nennen die Datei (tests/test_workflow_archive.py): erst Test anpassen, dann archivieren | `gh workflow enable` |
| `router-train.yml` | Mission 50, phase 4. Mode `push`: the quota of the free GPU is checked (tools/quota_guard. | 2026-12-12 | Ergebnis in E-093, E-094, E-095; letzter Lauf 2026-12-12; Tests nennen die Datei (tests/test_training_collect.py, tests/test_training_scheduler.py): erst Test anpassen, dann archivieren | `gh workflow enable` |

