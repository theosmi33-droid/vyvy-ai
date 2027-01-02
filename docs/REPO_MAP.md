# Wegweiser: was gilt, was ist Vergleich, was ist Altbestand

Stand 15.12.2026. Dieses Dokument trennt im Repository, was **aktuell** gilt, was **Messung oder Referenz** ist und was **Altbestand** einer früheren Linie ist. Ein Test (`tests/test_repo_map.py`) hält es vollständig: jeder Ordner und jede Datei der obersten Ebene und jeder Arbeitsablauf steht hier genau einmal.

Die aktuelle Linie: modellunabhängiger Kern, eingefrorene Modellbasis bis zum internen Release Candidate am 31.12.2026 (Registry `core/model_registry.json`, Block `freeze`), eigene Quantisierung, Betriebsprofile, Produktstartweg mit Wächter. Der Stand der Freigabe steht in `core/release_readiness.json` (Bericht `research/reports/READINESS.md`), die Entscheidungen mit Messwerten in `research/DECISIONS.md` (neueste zuerst). Frühere Linie: LoRA-Adapter auf Qwen2.5 und der Intent-Benchmark; sie bleibt als Nachweis erhalten und wird nicht weiterentwickelt.

| Zustand | Bedeutung |
|---|---|
| **aktuell** | gilt für den Release Candidate; hier wird gearbeitet |
| **Messlauf** | misst eine Eigenschaft des aktuellen Produkts (Speicher, Zeit, Audio, Dokumente); aktuell nutzbar, ändert keine Entscheidung allein |
| **Forschung** | Vergleich oder Machbarkeit, abgeschlossen oder zurückgestellt; kein Teil der Auslieferung |
| **Altbestand** | Adapterlinie vor dem Freeze; unverändert gelassen, weil Tests, Arbeitsabläufe und Nachweise darauf verweisen |

## Oberste Ebene

| Pfad | Zustand | Inhalt |
|---|---|---|
| `vyvy_core/` | aktuell | Engine: Router, Werkzeuge, Prüfschicht, Berechtigung, Wächter (`supervisor`, `os_guard`, `runtime_launcher`), Betriebsprofile; Oberfläche `web/`, Start im Windows-Paket `paketstart.py` mit Erststart-Fenster `einrichtung.py` und Speicher/Bericht `paketlage.py` |
| `core/` | aktuell | Daten statt Code: Registry, Betriebsprofile, Hardwareklassen, Messwerte, Reife- und Compliance-Register; `candidate_config.json` ist Altbestand (eingefrorene Konfiguration RC2 der Qwen-Phase, `tools/freeze.py verify` meldet seit den Änderungen der Engine Abweichungen; für den Release Candidate wird sie neu gebaut) |
| `tools/` | aktuell, gemischt | Qualifikation, Quantisierung, Echtläufe, Prüfer, Stückliste; `tools/service/` Abbild des Dienstes (Dockerfile, Einstieg, Netzprüfhaken), geprüft von `service-check.yml`, das geprüfte Abbild sichert `abbild_archiv.py` für die Abnahme; `testteile.py` teilt die öffentlichen Tests auf; Werkzeuge der Adapterlinie stehen darin weiter (siehe Arbeitsabläufe) |
| `tests/` | aktuell | Tests der Engine, der Werkzeuge und der Register; die breite Menge läuft nur auf GitHub |
| `docs/` | aktuell, gemischt | Verträge und Konzepte; `benchmark-legacy.md` ist Altbestand; `EXECUTOR_HANDOVER.md` ist die kurze gültige Übergabe (die frühere Fassung liegt unter `research/archive/`) |
| `research/` | aktuell, gemischt | `DECISIONS.md` (nur 10.12.2026 ff.; ältere Einträge: `archive/DECISIONS_2026-12-06_bis_2026-12-09.md`), `reports/`, `manifests/`, `provenance/`, `upstream/`, `sbom/`, `acceptance/` sind aktuell; `moe/`, `qwen4/`, `kernels/`, `notebooks/`, `archive/` sind Forschung oder Archiv |
| `.devcontainer/` | aktuell | privates Cloud-Labor (Codespace) für die Browseroberfläche `tools/cloud_lab.py`; Einrichtung `tools/lab_setup.sh`, Start `tools/lab_run.sh`; daneben `live/`: Live-Start des Dienstes `vyvy_core/dienst.py` mit kleinem öffentlichem CPU-Modell (`tools/live/`, `core/live_start.json`), Probierumgebung im kostenlosen Kontingent; der Modellserver kommt als gepinntes Release mit SHA-256-Prüfung (Start in Sekunden, Bau aus dem Quelltext nur mit `--bauen`); ein Test-Codespace wird nach dem Rauchtest gelöscht, nicht nur gestoppt |
| `.claude/` | aktuell | nur Sperrregeln für Sitzungen und Helfer (`settings.json` mit `tools/pfadgrenze.py`): versiegelte und blinde Prüfsätze, fremde Praxisunterlagen und andere Sitzungen; kein Betriebssystem-Schutz, wirkt nur, wo ausgecheckt |
| `.github/` | aktuell, gemischt | Arbeitsabläufe, nach Zustand aufgeteilt (unten) |
| `vsae/` | Forschung | Eigenbau-Bausteine (Laufzeit-Backend, Dokumente, Gedächtnis, Wächter, Audio); der aktuelle Produktstartweg nutzt sie nicht, Tests halten sie lauffähig |
| `training/` | Altbestand | LoRA-Training und synthetische Trainingssätze der Adapterlinie |
| `runner/` | Altbestand | Benchmark-Läufer und Bewertung der Adapterlinie |
| `schemas/` | Altbestand | Schemas von Adapter-Manifest und Katalog |
| `grammars/` | Altbestand | Ausgabegrammatiken (Intent-Slots) der Adapterlinie |
| `data/` | Altbestand | Trainings- und Hold-out-Sätze der Adapterlinie; die geschützten Abnahmesätze sind nie Trainings- oder Kalibrierdaten. Aktuell darin nur `vyvy_kontrasttests.jsonl` (Entwicklungssatz `kontrast`, Auftrag 18.12.2026) |
| `catalog.json` | Altbestand | Katalog der Adapter-Releases |
| `models.json` | Altbestand | Festgelegte Fremdmodelle und Umgebungen der Adapterlinie (die aktuellen stehen in `core/model_packs.json` und `core/operating_profiles.json`) |
| `requirements.txt` | aktuell | gepinnte Laufzeitpakete des Kerns |
| `README.md` | aktuell | Überblick |
| `CLAUDE.md` | aktuell | Arbeitsregeln für die Sitzungen |
| `CONTRIBUTING.md` | aktuell | Beitragsregeln |
| `LICENSE` | aktuell | Lizenz des Repositorys: AGPL-3.0-only, unveränderter Text der FSF |
| `NOTICE` | aktuell | Fremde Bestandteile und ihre Lizenzen |
| `.gitignore` | aktuell | Ausnahmen der Versionsverwaltung |
| `.gitattributes` | aktuell | Gleiche Zeilenenden auf allen Betriebssystemen; Belege bleiben byteweise unverändert |

## Arbeitsabläufe (`.github/workflows/`)

**Pausiert seit 19.12.2026 (No Billing):** Bot-Kette, beide Colab-Läufe, Windows-/Edge-Linie; Kopfzeile `PAUSIERT` mit Weg zurück, nichts gelöscht (`tests/test_pausiert.py`).

### aktuell
`tests.yml` · `model-qualify.yml` · `vyvy-quantize.yml` · `vyvy-adapter-train.yml` · `vyvy-adapter-result.yml` · `vyvy-adapter-gguf.yml` · `vyvy-adapter-ab.yml` · `vyvy-beta-windows.yml` · `product-check.yml` · `runtime-fault-injection.yml` · `acceptance.yml` · `quant-office.yml` · `office-next.yml` · `office-evaluate.yml` · `protected-data.yml` · `heartbeat.yml` · `upstream-history.yml` · `main-red-alert.yml`

### Messlauf
`product-real-platforms.yml` · `virtual-office.yml` · `gguf-analysis.yml` · `product-lifecycle.yml` · `safety-cycle.yml` · `arm-profile.yml` · `spec-ab.yml` · `loadmode-bench.yml` · `engine-pair.yml` · `archive-to-private.yml` · `litert-export.yml` · `tokenizer-parity.yml` · `backend-ab.yml` · `audio-bench.yml` · `audio-safety.yml` · `ocr-bench.yml` · `vision-bench.yml` · `docling-mem.yml` · `cache-contamination.yml` · `context-bench.yml` · `memory-edge.yml` · `load-time.yml` · `hw-profile.yml` · `bandwidth-ladder.yml` · `compute-matrix.yml` · `phase1-baseline.yml` · `router-cascade.yml` · `ref-e2b-avx2.yml` · `litert-writer.yml` · `litert-onengine.yml` · `llama-quant-ladder.yml` · `llama-profile.yml` · `litert-lifecycle.yml` · `route-determinism.yml` · `same-vm-engines.yml` · `bench-windows.yml` · `bench-mac.yml` · `perf-baseline.yml` · `experiment-collect.yml` · `training-window.yml` · `tests-platform.yml` · `spec-qualify.yml` · `clone-isolation.yml` · `router-collect.yml` · `kaggle-kernel-log.yml` · `gate-sharded.yml` · `windows-server.yml` · `composed-bench.yml` · `windows-mixload.yml` · `mandanten-parallel.yml` · `messtag-abbild.yml` · `hardware-matrix.yml` · `last-und-browser.yml` · `freigabe-nachweis.yml` · `lxml-eigenbau.yml` · `lizenztexte.yml` · `tests-plattformen.yml` · `paket-windows.yml`

### Forschung
`model-compare.yml` · `quantize.yml` · `holdout-semantic.yml` · `model-store.yml` · `mirror.yml` · `kaggle-diag.yml` · `kaggle-verify.yml` · `acceptance-kit.yml` · `lab-probe.yml` · `lab-suite.yml` · `service-check.yml` · `multimodal-eval.yml` · `kaggle-status.yml` · `research-bench.yml` · `research-controller.yml` · `research-devset.yml` · `research-devset-extend.yml` · `research-gpu.yml` · `research-model.yml` · `research-speed.yml` · `research-tpu.yml` · `research-worker.yml`

### Altbestand
`bench.yml` · `bench-lora.yml` · `catalog.yml` · `collect.yml` · `colab-probe.yml` · `compare.yml` · `data-check.yml` · `loop-watch.yml` · `sealed-check.yml` · `sealed-eval.yml` · `synth.yml` · `train.yml` · `train-colab.yml` · `watch.yml`

## Außerhalb des Quelltexts

| Ort | Zustand | Hinweis |
|---|---|---|
| Branches `lokal/*` (23) | Altbestand | Zweige früherer Arbeitsstände; nichts davon ist `main`, gelöscht wird nichts ohne Entscheidung des Eigentümers |
| Releases `vyvy-1.5b-*` und `vyvy-7b-*` (14) und Tags | Altbestand | Adapter-Releases der früheren Linie (die meisten als „rejected“ gekennzeichnet; „Latest“ ist `vyvy-7b-d8c7e19e3` vom 22.11.2026); das aktuelle Produkt hat noch kein Release |
| Läufe und Artefakte | aktuell | Es gibt keine öffentlichen Gewichtsartefakte; die eingefrorene Datei entsteht je Auftrag über `.github/actions/frozen-weights`; Sicherung: `docs/private-archive/` |

## Regel für Neues

Neue Dateien kommen in den Ordner ihrer Linie. Ein neuer Ordner oder Arbeitsablauf bekommt hier einen Eintrag, sonst schlägt der Test fehl. Altbestand wird nicht verschoben, solange Tests, Arbeitsabläufe oder Nachweise auf seinen Pfad verweisen; er wird erst entfernt oder verschoben, wenn kein Verweis mehr besteht und der Eigentümer es entscheidet.

## Archivierte Arbeitsabläufe (`research/archive/workflows/`)

Reversibel verschoben (Eigentümerentscheid 15.12.2026), Einzelheiten und Rückweg je Datei in `research/archive/workflows/ARCHIVE_INDEX.json`; Wiederherstellung mit `python tools/workflow_archive.py restore <datei>`. Die Dateien selbst stehen im Archivordner.

Paket 1: litert-bytes, litert-maxtokens, litert-native, litert-offline, litert-platforms, litert-prefix, litert-profile, litert-profile2, ref-litert, mtp-native

Paket 2: belegbench, bonsai-bench, kernel-bench, lowhw-sim, openvino-compare, perf-matrix, perf-tasks, prefill-bench, size-compare, spec-bench

Paket 3: dataset-import, decode-gap, export-preflight, granite-preflight, r0-experiment, ref-bitnet, route-latency-split, router-screen, routing-ab, runtime-compare, synth-claude, train-clauses, w3-trace

Paket 4: bench-client, cache-repro, grammar-limits

Paket 5: router-train
