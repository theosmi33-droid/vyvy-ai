# Experimentbuch (Stand 10.12.2026)

Status: DISCOVERED, HYPOTHESIS, BENCHMARKING, QUALITY_PENDING, QUALIFIED, ACCEPTED, REJECTED, DEFERRED, BLOCKED. Zahlen und Quellen stehen in `research/EXTERNAL_INTELLIGENCE.md` (Abschnitt 2 und 3) und `research/PERFORMANCE_MATRIX.md`; Entscheidungen mit Begründung in `research/DECISIONS.md`. Hier nur der Zustand je Experiment.

| Experiment | Status | Hypothese → Ergebnis (Kurz) | Lauf / Befehl |
|---|---|---|---|
| Ein-Engine LiteRT-LM (Routing, Extraktion, Schreiben in einem Prozess) | QUALITY_PENDING | Qualität human 53/57, dach 9/10, lab 160/160, clean 30/30, 0 kritisch; Tor human 57/57 und dach 10/10 verfehlt (H06, H09, H17, D04 sind Modellentscheidungen des Container-Modells) | 48489491724 |
| Klon einer kalten Vorlage (B) | REJECTED | Anweisung blieb nicht im Zustand: 5,0 und 0,39 s im Wechsel | 48507296268 |
| Klon einer aufgewärmten Vorlage (C) | **Qualitätstor verfehlt, nur experimentell** | Erstes Wort 0,07 s (Median) gegen 5,1 s bei 1926 Tokens. Isolation und Geschwister-Konsistenz (Muster des Upstream-Issues 2991) bestanden: bei 771, 1926 und 3004 Anweisungstokens je 12 Klone mit genau einer Antwort, 0 Codewort-Treffer, Abbruch, parallele Klone, Fehlerpfad ohne Befund, Speicher +53 MB nach 40 Klonen. **Qualität mit Korrektur (Schema-Aufrufe frisch, Fehlerrückfall): clean 30/30, human 54/57, dach 9/10, lab 159/160, 0 kritisch.** Der Fall L02-000 kippt gegenüber der frischen Unterhaltung (160/160): die Aufwärmantwort „none“ steht im Verlauf der Vorlage und lenkt die erste Routenwahl auf „none“ (fresh: mail_summary, dann Rückfrage; Klon: none, dann Text-Antwort ohne Rückfragestatus). Das ist ein ungewollter Eingriff in die Semantik. Latenz (EPYC 9V45): Nachschlagen p50 1,61 s, Schreiben erstes Wort 1,23 s (Budget erfüllt), Rückfrage p50 3,05 s | 48508400657, 48511941351, 48513035638 |
| Nativer Präfix-Prefill beim Anlegen (D, `SetPrefillPrefaceOnInit`) | BLOCKED | Nur im C++-Header auf main; im Paket 0.20.1 gibt es keinen entsprechenden C-Aufruf (Symbolliste der Bibliothek geprüft), PyPI bietet keine neuere Fassung | `tools/benchmark/litert_native_probe.py` |
| Direkter Session-Prefill mit Checkpoint (E) | DEFERRED | Aufrufe `litert_lm_session_save_checkpoint` und `rewind_*` sind in der Bibliothek, aber nicht in den Python-Bindungen; die Session kennt keine eingeschränkte Dekodierung, unser Routing braucht sie | – |
| Neuere Upstream-Fassung mit Klon-Korrektur (F) | BLOCKED | Issue 2991 offen; Maintainer sieht die Ursache in der ctypes-Deklaration der älteren Fassung; PyPI-Stand 0.20.1; Geschwister-Konsistenz wird mit der Isolationsprobe geprüft | 48511941351 |
| Feste Systemnachricht (Katalog in die Nutzernachricht) | REJECTED | human 51/57, lab 148/160, kein Prefill-Gewinn | 48501786504 |
| Spekulation MTP in LiteRT-LM | QUALIFIED nur für Extraktion/Zusammenfassen | +28 bis +39 % Extraktion, −6 bis −14 % E-Mail-Antwort; auf Routing/Rückfrage nicht gemessen | `research/PERFORMANCE_MATRIX.md` |
| llama.cpp `draft-mtp` und `ngram-mod` auf x86 (E2B) | DISCOVERED | Messfall offen, keine CPU-Zahl extern | – |
| OpenVINO CPU | REJECTED (Geschwindigkeit) | 9,7 bis 9,9 tok/s gegen 25 bis 30; nur eine Einstellung geprüft; GPU/NPU nicht gemessen | 48502217858 |
| llama.cpp Quantisierungsleiter (Q2_K, Q3_K_S, IQ4_XS) | REJECTED | langsamer als Q4_0 | 48501657165 |
| llama.cpp-Profil mit eingefrorener Datei | ACCEPTED (Befund) | Kernel 80,7 % der Zyklen, an der Speichergrenze auf Zen 5 | 48507063658 |
| Eigener Kernel int2/int4 | DEFERRED | Voraussetzungen aus der Direktive nicht erfüllt (Lücke nur auf Xeon-VM, keine Zielhardware) | 48497234482, 48502108885 |
| Kopf-Screening der externen E2B-Engine | REJECTED | Greedy-only, bei 4-Bit-Kopf kein Bytegewinn | Abschnitt 3.1 der externen Erkenntnisse |
| T-MAC, BitNet-Kernel, llamafile, Threadpools | REJECTED | siehe externe Erkenntnisse | – |
| YNNPACK in LiteRT-LM | BLOCKED | im Paket 0.20.1 nicht eingebunden; Bazel-Schalter seit PR 4925 | 48496946194 |
| CPU-Klassifikator als alleiniger Router | REJECTED | 77 bis 82 % auf unbekanntem Wortlaut | `research/BOTTLENECK_ANALYSIS.md` |
| Kompakte Route plus Schnellweg | QUALITY_PENDING | Ausnahmen L21, H09-000 | `research/QUALITY_GATES.md` |
| Hardwareerkennung Windows, Klasse, Thread-Kalibrierung | ACCEPTED (Code, Tests) | `vyvy_core/hardware.py`, `vyvy_core/calibration.py`; Wirkung auf echter Hardware ungemessen | `tests/test_benchmark_tools.py` |
| Satzvorlagen-Vorstufe nach hassil-Muster | HYPOTHESIS | würde Anfragen ohne Modell lösen; Abdeckung der Engpass | – |
| Quantisierung int2/int3 des eingefrorenen Modells, andere Modellfamilien | DEFERRED | eigene Produktqualifizierung, nicht Teil dieser Runde | – |
