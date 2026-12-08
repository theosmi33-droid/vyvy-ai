# Audit der eigenen Issues und Pull Requests

41 Issues (4 offen, 37 geschlossen), 0 Pull Requests. Ein geschlossenes Ticket gilt nicht als behobener Fehler; die Spalte Nachweis sagt, was bekannt ist.

Nachweis: {'automatisch': 12, 'informativ': 4, 'nachgewiesen': 3, 'ungeprüft': 13, 'veraltet': 9}. Offene Dubletten: 0. Geschlossen ohne Nachweis: [1, 2, 5, 6, 11, 17, 18, 19, 20, 21, 32, 34, 36]. Sicherheit: [39]. Leistung: [38, 40].

| # | Zustand | Klasse | Priorität | Zuständig | Nachweis | Dublette von | Titel |
|---|---|---|---|---|---|---|---|
| 1 | geschlossen | training_alert | P3 | Research Controller | ungeprüft | - | Kaggle training failed: theosmi/vyvy-train-qwen2-5-7b-instruct vyvy-7b-dfbcf1c51 |
| 2 | geschlossen | training_alert | P3 | Research Controller | ungeprüft | - | Kaggle training failed: theosmi/vyvy-train-qwen2-5-7b-instruct vyvy-7b-dc8c9fd56 |
| 3 | geschlossen | adapter_rejected | P3 | Research Controller | veraltet | - | Adapter rejected: Bench LoRA (run 42417127972) |
| 4 | geschlossen | process_alert | P3 | Release Gates | automatisch | - | Workflow failed: Data check (run 42585109153) |
| 5 | geschlossen | pipeline_defect | P2 | Research Controller | ungeprüft | - | Watch does not report adapters rejected by Bench LoRA runs the pipeline starts i |
| 6 | geschlossen | training_alert | P3 | Research Controller | ungeprüft | - | Colab training failed: colab/1.5b vyvy-1.5b-d84f55739 |
| 7 | geschlossen | adapter_rejected | P3 | Research Controller | veraltet | - | Adapter rejected: Bench LoRA (run 42656200936) |
| 8 | geschlossen | process_alert | P3 | Release Gates | automatisch | - | Holdout rotation due (blind v2 used for 8 decisions) |
| 9 | geschlossen | adapter_rejected | P3 | Research Controller | veraltet | - | Adapter rejected: Bench LoRA (run 43046797991) |
| 10 | offen | weekly_report | P4 | Research Controller | informativ | - | Weekly report 2026-W46 |
| 11 | geschlossen | training_alert | P3 | Research Controller | ungeprüft | - | Kaggle training failed: theosmi/vyvy-train-qwen2-5-7b-instruct vyvy-7b-da8e6fbea |
| 12 | geschlossen | loop_health | P3 | Research Controller | automatisch | - | Loop health: no_decision |
| 13 | geschlossen | adapter_rejected | P3 | Research Controller | veraltet | - | Adapter rejected: Bench LoRA (run 44775941499) |
| 14 | geschlossen | adapter_rejected | P3 | Research Controller | veraltet | - | Adapter rejected: Bench LoRA (run 44867036984) |
| 15 | geschlossen | adapter_rejected | P3 | Research Controller | veraltet | - | Remeasure rejected: vyvy-1.5b-d1e100e8d (run 44883560320) |
| 16 | geschlossen | adapter_rejected | P3 | Research Controller | veraltet | - | Adapter rejected: Bench LoRA (run 44883560320) |
| 17 | geschlossen | training_alert | P3 | Research Controller | ungeprüft | - | Colab training failed: colab/1.5b vyvy-1.5b-dcde29963 |
| 18 | geschlossen | training_alert | P3 | Research Controller | ungeprüft | - | Colab training failed: colab/1.5b vyvy-1.5b-dacd0f36f |
| 19 | geschlossen | training_alert | P3 | Research Controller | ungeprüft | - | Workflow failed: Train on Colab (run 44938711227) |
| 20 | geschlossen | training_alert | P3 | Research Controller | ungeprüft | - | Colab assigned no GPU: colab/1.5b |
| 21 | geschlossen | training_alert | P3 | Research Controller | ungeprüft | - | Workflow failed: Train on Colab (run 44941366392) |
| 22 | geschlossen | loop_health | P3 | Research Controller | automatisch | - | Loop health: chain_collect |
| 23 | offen | weekly_report | P4 | Research Controller | informativ | - | Weekly report 2026-W47 |
| 24 | geschlossen | loop_health | P3 | Research Controller | automatisch | - | Loop health: base_stuck |
| 25 | geschlossen | loop_health | P3 | Research Controller | automatisch | - | Loop health: chain_collect |
| 26 | geschlossen | loop_health | P3 | Research Controller | automatisch | - | Loop health: no_decision |
| 27 | geschlossen | loop_health | P3 | Research Controller | automatisch | - | Loop health: chain_collect |
| 28 | geschlossen | loop_health | P3 | Research Controller | automatisch | - | Loop health: chain_collect |
| 29 | geschlossen | loop_health | P3 | Research Controller | automatisch | - | Loop health: chain_heartbeat |
| 30 | geschlossen | loop_health | P3 | Research Controller | automatisch | - | Loop health: chain_collect |
| 31 | offen | weekly_report | P4 | Research Controller | informativ | - | Weekly report 2026-W48 |
| 32 | geschlossen | training_alert | P3 | Research Controller | ungeprüft | - | Kaggle training failed: theosmi/vyvy-synth-teacher vyvy-synth-2026-11-28 |
| 33 | geschlossen | adapter_rejected | P3 | Research Controller | veraltet | - | Adapter rejected: Bench LoRA (run 47282437032) |
| 34 | geschlossen | training_alert | P3 | Research Controller | ungeprüft | - | Kaggle training failed: theosmi/vyvy-synth-teacher vyvy-synth-2026-12-03-c00 |
| 35 | geschlossen | adapter_rejected | P3 | Research Controller | veraltet | - | Adapter rejected: Bench LoRA (run 47450475031) |
| 36 | geschlossen | training_alert | P3 | Research Controller | ungeprüft | - | Kaggle training failed: theosmi/vyvy-train-qwen2-5-7b-instruct vyvy-7b-d0649f228 |
| 37 | geschlossen | loop_health | P3 | Research Controller | automatisch | - | Loop health: base_stuck |
| 38 | geschlossen | upstream | P2 | Upstream Scout | nachgewiesen | - | Upstream: Server bug: cache reuse disabled for IMROPE models (Qwen3.5), full re- |
| 39 | geschlossen | upstream | P1 | Upstream Scout | nachgewiesen | - | Upstream: Heap buffer overflow in remote, unauthenticated request using diarize  |
| 40 | geschlossen | upstream | P2 | Upstream Scout | nachgewiesen | - | Upstream: perf(pdf): bound pages in flight in the threaded pipeline (docling-pro |
| 41 | offen | weekly_report | P4 | Research Controller | informativ | - | Weekly report 2026-W49 |
