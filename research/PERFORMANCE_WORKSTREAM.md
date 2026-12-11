# Performance-Workstream: Ziel 50 tok/s Decode (Stand 10.12.2026)

Ziel: mindestens 50 tok/s Decode auf Büro-Hardware im DACH-Raum, gestreckt 100; CPU, offline, ohne Qualitätsverlust, ohne Mehrkosten. Dieses Dokument trennt strikt: **gemessen** (Lauf-ID), **gerechnet** (Rechnung aus Messwerten), **Annahme** (Standardwert, nicht gemessen), **extern** (Hersteller, nicht VYVY).

## 1. Ausgangslage, belegt aus den Artefakten

| Größe | Wert | Art | Beleg |
|---|---|---|---|
| Bestes gemessenes Decode, LiteRT-LM, E2B, CPU | 41,8 tok/s (Zen 5, 2 Kerne, 2 Threads); 40,3–41,2 mit 4 Threads | gemessen | Lauf 48403398142 (same-vm-engines), PERFORMANCE_MATRIX.md:27 |
| Was diese Messung ist | `litert-lm benchmark`, Google-Datei, synthetischer Prompt 1024, Ausgabe 256, Spekulation aus | gemessen | same-vm-engines.yml:76 |
| Was sie **nicht** ist | kein Produktlauf, keine Qualitätsaussage, Python-Schnittstelle und eingeschränkte Dekodierung nicht enthalten | – | – |
| Beste **qualifizierte** Erzeugung des Produkts | 16,7 tok/s (llama.cpp, E2B, 2-Kern-VM, Kontext 4096) | gemessen | core/operating_profiles.json, Lauf 48288475411 |
| Gewichte je Token (LiteRT-Hauptgraph) | 0,778 GB (int2 384 MB, int4 352 MB, int8 41 MB, float 1 MB) | gerechnet | tools/benchmark/litert_active_bytes.py, HARDWARE_ROOFLINE.md:10 |
| STREAM Zen 5, 2 Kerne | 46,5 GB/s | gemessen | HARDWARE_ROOFLINE.md:32 |
| Prefill CPU im Produktweg | 100–260 tok/s | gemessen | PERFORMANCE_MATRIX.md, E-003 |
| LiteRT-LM bei Kontext 4096/8192 | tok/s und Spitzenspeicher **nicht belegt** | Lücke | – |
| Affinität, SMT an/aus, 3 und 6 und 8 Threads | **nicht belegt** | Lücke | – |
| GPU-Decode auf eigener Hardware | **nicht belegt** | Lücke | HARDWARE_COVERAGE_DACH.md |
| Akzeptanzrate der nativen Spekulation | **nicht belegt** (die Sonde misst Raten, keine Annahme) | Lücke | – |

Eine Inkonsistenz der Altdokumente bleibt offen und wird mit den neuen Läufen aufgelöst: PERFORMANCE_MATRIX.md:30 nennt 85–100 % der Bandbreite, HARDWARE_ROOFLINE.md:32 nennt 70–79 %.

## 2. Was die Rechnung sagt (Grenze, nicht Ziel)

Decode ist Speicherbandbreite geteilt durch Gewichte je Token. Mit 0,778 GB je Token:

| Ziel | nötige Gewichtsbandbreite | Anteil der STREAM-Bandbreite der Zen-5-VM (46,5 GB/s) |
|---|---|---|
| 41,8 tok/s (gemessen) | 32,5 GB/s | 70 % |
| 50 tok/s | 38,9 GB/s | 84 % |
| 100 tok/s | 77,8 GB/s | 167 % (auf dieser VM unmöglich) |
| theoretische Decke dieser VM | 46,5 GB/s | 59,8 tok/s bei 100 % Auslastung |

Folgerungen (gerechnet):

1. 50 tok/s verlangen auf der besten bisher gemessenen VM rund 19 % mehr als heute und 84 % der STREAM-Bandbreite. Das ist nicht ausgeschlossen, aber ohne Kernel- oder Bytegewinn eng. Mehrere Kernel-Hypothesen sind widerlegt (E-014 bis E-019); sie werden ohne neue Evidenz nicht wiederholt.
2. 100 tok/s sind ohne weniger Bytes je Token nicht erreichbar: weder durch Threads noch durch GPU, denn eine integrierte GPU teilt sich denselben Arbeitsspeicher.
3. **Annahme, nicht gemessen:** übliche Büro-PCs liegen bei Spitzenbandbreiten von etwa 25 GB/s (DDR4-3200 einkanalig) über 51 GB/s (DDR4-3200 zweikanalig) bis 77 GB/s (DDR5-4800 zweikanalig); real ist mit etwa 70–80 % davon zu rechnen. Daraus folgt eine Decke von rund 20 tok/s einkanalig und rund 50 tok/s zweikanalig DDR4. Für „Low Hardware im DACH-Raum“ heißt das: **50 tok/s sind bei reinem Decode eine Eigenschaft zweikanaliger Geräte der neueren Klasse**, auf einkanaligen Altgeräten (gemessen: i7-8700B 7,9 tok/s mit llama.cpp) nur durch weniger Bytes je Erzeugungsschritt. Dieser Punkt wird mit den Läufen dieses Workstreams anhand der gemessenen STREAM-Werte je VM geprüft, nicht angenommen.
4. Hebel, die Bytes je erzeugtem Token senken: gleichzeitige Erzeugung mehrerer Tokens (Spekulation, nativ in LiteRT-LM), kleinere aktive Gewichte (eigenes Forschungspaket „Modellkompression“, Auftrag war an dieser Stelle abgeschnitten und wird auf Rückfrage eingeordnet).

Für die **wahrgenommene** Wartezeit zählt der Prefill mehr als der Decode: der Routing-Aufruf liest rund 1580 Tokens Anweisung (6 bis 12 s bei 130–260 tok/s), der Klon einer aufgewärmten Vorlage senkte ihn auf 0,07 s (E-003, experimentell, nicht qualifiziert). Beide Kennzahlen werden getrennt gemessen.

## 3. Externe Vergleichswerte (Hersteller, **nicht** VYVY-Nachweise)

Gelesen am 10.12.2026 über ein Abrufwerkzeug mit Zusammenfassung (Zahlen mit Konfidenz mittel bis hoch): Modell `gemma-4-E2B-it.litertlm` (2583 MB), Kontext 2048, 1024 Prefill / 256 Decode, CPU mit 4 Threads. CPU Decode: Galaxy S26 Ultra 46,9; MacBook M4 41,6; Linux Arm 35,0; Lunar Lake 29,8; iPhone 17 Pro 25,0; Raspberry Pi 5 7,6. GPU Decode: M4 160,2; RTX 4090 143,4; iPhone 56,5; S26 Ultra 52,1; Lunar Lake 48,4; Jetson Orin Nano 24,2. Mit Spekulation auf dem S26 Ultra: GPU 51,5 auf 66,5–91,7 je Aufgabe; CPU 40,7 auf 36,3 (Code) bis 47,5 (Zusammenfassung). Die Herstellerseite nennt für E2B auf der CPU „may cause a slight slowdown“. Unsere 41,8 tok/s auf Zen 5 liegen damit im oberen Bereich der **veröffentlichten CPU-Werte**; ein CPU-Wert über 50 steht nirgends. E4B ist ein anderes Modell und wird nicht gleichgesetzt.

Version: GitHub-Release v0.20.2 (09.12.2026, Metal-Fix für Gemma 4 E2B, Windows-, Linux-, macOS-CLI); auf PyPI steht weiter 0.20.1. Ab 0.21.0 wird Python 3.11 verlangt.

## 4. Bewertung der Pfade (vor den Läufen)

| Pfad | Stand | Nächster Beleg |
|---|---|---|
| CPU, Threads, Kernbelegung, Kontext 4096/8192 | Lücken, siehe oben | `perf-baseline.yml` (Lauf 48643295853): Threads 1–4 × frei/verteilt/Geschwister × Prompt 1024/3500/7500 × Kontext Standard/8192, Spitzenspeicher je Lauf |
| 6 und 8 Threads | mit kostenlosen Runnern (4 vCPU) **nicht messbar**: MISSING, braucht Büro-Hardware mit 6+ Kernen | Hardware des Eigentümers |
| SIMD | AVX2/VNNI/AVX-512 in Kernel-Tests widerlegt als Hebel auf Zen 5 (E-017); ARM DOTPROD/I8MM nur über die Runtime | Merkmalsliste je VM in `features.txt` |
| GPU (Intel, AMD, Apple, Vulkan, WebGPU) | LiteRT-LM nennt GPU für Linux, macOS, Windows; Python `Backend.GPU()`; welches Backend dahinter läuft (Vulkan oder Direct3D 12) ist widersprüchlich belegt; AMD unbelegt. **Kein kostenloser Runner hat eine GPU**: nicht messbar, wird nicht geschätzt | Hardware des Eigentümers; Mindestumfang: ein Gerät mit Intel- oder AMD-iGPU |
| Native Spekulation (MTP) | Option `enable_speculative_decoding`; Drafter steckt in der Modelldatei; eigene Messung (EPYC 9V74, 4 Threads): Extraktion +28 bis +39 %, Zusammenfassung +7 bis +22 %, Code +3 bis +7 %, E-Mail −6 bis −14 %, Umschreiben −12 bis ±0 % | Wiederholung auf Zen 5, Annahmerate, Qualitätsgleichheit je Aufgabenart; nie pauschal |
| Nativer Prefix-Prefill | E-005 BLOCKED (0.20.1 bindet ihn nicht); C-API kennt Klon und Prüfpunkt, die Python-Bindung ist unbelegt; 0.20.2 ist auf PyPI nicht veröffentlicht | Sonde bei jeder neuen Version; der Warm-up-Klon bleibt experimentell |

## 5. Regeln dieses Workstreams

- Kein Gewinn durch abgeschnittene Antworten, kürzeren Kontext oder schwächere Qualität: jede Konfiguration, die in den Produktweg soll, läuft durch clean 30/30, human 57/57, dach 10/10, lab 160/160, safety, office; Kontext 4096 und 8192 bleiben.
- Same-VM-A/B: ein Job misst alle Varianten nacheinander; ein Vergleich zwischen Jobs misst den Runner.
- Widerlegte Hypothesen (E-014 bis E-019, E-004, ik_llama.cpp als Decode-Hebel) werden nicht wiederholt.
- Keine GPU- oder Hardwarewerte ohne Gerät; fehlende Hostfunktionen und Geräte stehen als MISSING oder BLOCKED.


## 6. Messungen dieses Workstreams (Stand 11.12.2026, alle Cloud-VMs, alle Benchmark-Befehl mit synthetischem Prompt, kein Produktlauf)

Lauf 48643764003 (perf-baseline), je Konfiguration 3 Wiederholungen, dieselbe VM:

| VM | STREAM Triad | bester Decode | Bedingung |
|---|---|---|---|
| AMD EPYC 9V45 (Zen 5) | 52 GB/s (2 Threads) | **46,1 tok/s** | 2 Threads, Standardkontext, Prompt 1024 |
| Intel Xeon 6975P-C | 35 GB/s | 28,0 tok/s | 4 Threads, Prompt 1024 |
| Neoverse V3 (ARM) | 149 GB/s (4 Threads) | 28,2 tok/s | 4 Threads, skaliert linear (9,2 / 17,0 / 22,7 / 28,2) |

Auf Zen 5 (gemessen): Prompt 1024 / 3500 / 7500 gibt 46,1 / 40,0 / 33,8 tok/s. Mit zugewiesenem Kontext 8192 statt Standard sinkt der Decode von 46,1 auf 33,4 tok/s (−28 %): **der zugewiesene Kontext kostet Decode-Rate**, unabhängig von der Promptlänge. Kernbelegung: zwei Threads auf einem Kern (Geschwister-Threads) 25,2 tok/s, auf zwei Kernen 36,2; mehr als zwei Threads bringen auf Zen 5 nichts (Speicher gesättigt). Auf ARM ist der Decode rechengebunden, mehr Threads helfen (8 Threads sind mit 4-vCPU-Runnern nicht messbar).

Rechnung: 46,1 tok/s × 0,778 GB = 35,9 GB/s, das sind 69 % der STREAM-Bandbreite dieser VM. 50 tok/s verlangen 38,9 GB/s (75 %): erreichbar nur mit weniger Bytes je Token oder mehr Durchsatz je Byte, nicht mit mehr Threads.

## 7. Produktlatenz: zwei Engpässe nacheinander (gemessen)

1. **Prefill der Routing-Anweisung** (1555 statische Tokens je Aufruf): 87 bis 88 % der Modellzeit, Routing-Median 5,9 bis 12,1 s je nach CPU. Beseitigt durch den wiederverwendeten Prompt-Anfang: auf derselben VM −73 % (ARM N2) und −77 % (EPYC 7763), Lauf 48650705831 und 48650713264. Qualität des Pfads noch nicht qualifiziert.
2. **Eingeschränkte Dekodierung der Routenzeile**: mit Klon kostet ein warmer Routing-Aufruf noch 1,5 bis 1,8 s bis zum ersten Chunk, davon 1,46 bis 1,69 s die Einschränkung (freier Text mit demselben Prompt: 69 ms), nicht wiederverwendet (Lauf 48659787745). Umsetzung: freie Zeile mit Prüfung gegen dieselbe Grammatik und Rückfall (VYVY_ROUTE_FREE), Qualifizierung läuft.
3. Danach bleibt der dynamische Prefill (etwa 3 ms je Token) und der Decode (0,22 s für 5 Tokens).

## Umsetzungsstrategie und Schleife (Stand 11.12.2026, aus den Messungen E-075 bis E-078)

Prinzip: erst die Zeit streichen, die gar nicht Erzeugung ist, dann die Software­grenze der Erzeugung klären, erst danach Hardwareunterschiede. Jede Stufe hat ein Tor und eine Messung in der Cloud; was nicht reproduziert wird, bleibt aus.

| Stufe | Hebel | Stand | Beleg | Nächster Schritt |
|---|---|---|---|---|
| 1 | Routingzeit deterministischer Anfragen (88 % der Gesamtzeit im Standardpfad) | Klon plus freie Zeile −89 bis −90 % (0,7 bis 1,2 s), aber Büro 31–33/36: **nicht integrierbar** mit 0.20.1 | E-077, E-078 | Kleiner Router (TR-002, Apache-2.0) mit 60 statt 1555 Tokens Anweisung: gleicher Gewinn ohne Klonzustand; Tor clean 30/30, human 57/57, dach 10/10, lab 160/160 |
| 2 | Freie Routenzeile allein | Qualität gleich, Median −24 %, 54 % verworfen | E-077 | Verwerfungsgründe aus dem Profil auswerten; nur mit Stufe 1 kombinieren |
| 3 | Fehlende Fälle S08/S09 (Handlung ohne Gegenstand oder nicht unterstützt) | 6 von 95 rot auf x86 und ARM | E-076 | Externe Fälle (MASSIVE de-DE, CC-BY-4.0) als unabhängige Prüfmenge und für die Trainingsdaten des kleinen Routers, nicht als Wortliste |
| 4 | Dekodierrate der Python-Schnittstelle | **Softwaregrenze verworfen**: dieselbe VM, Python 41,7 gegen CLI 40–41 (Zen 5), 29,7 gegen 27,6 (Xeon), 31,5 gegen 27,3 (ARM); der Unterschied ist Hardware (Bandbreite), nicht Python | E-079, Lauf 48778607444 | Decode bleibt an die Bandbreite gebunden; Hebel sind weniger Bytes je Token (Format) oder weniger Tokens (Routing, Prefill) |
| 5 | Native Spekulation | Text gleich, aber nur Extraktion gewinnt (1,3–1,4); alte 59–85 tok/s nicht reproduziert | E-075 | Aus; höchstens aufgabenspezifisch (Extraktion, adaptiv) nach Qualitätslauf |
| 6 | Hardware der DACH-Büros (iGPU, 6+ Threads, ARM, Altgeräte) | Nur GitHub-VMs gemessen (4 vCPU) | HARDWARE_COVERAGE_DACH.md | Cloud kann Speicherbandbreite und Threadzahl simulieren, keine Geräte; reale Messungen bleiben Eigentümeraufgabe |

Schleife je Durchlauf: (1) Upstream lesen (Beobachtungsliste, Meldungen gegen eigene Befunde), (2) eine Hypothese mit Tor wählen, (3) in der Cloud messen (x86 und ARM, gleiche VM für A/B), (4) im Experimentbuch festhalten, (5) nur bei bestandenem Tor integrieren, sonst begründet verwerfen. Widerlegte Hypothesen (Klon mit anderer Aufwärmnachricht, Spekulation als Standard) werden ohne neue Evidenz nicht wiederholt.
