# Wahl der Inferenzengine für ressourcenarme Hardware (Entscheidungsvorlage, Stand 14.12.2026)

**Status:** Vorlage, keine Entscheidung. Die eingefrorenen Dateien (Gemma 4 E2B und E4B, `q40-ple-q3`) und die Referenz llama.cpp (Commit 8387d233) bleiben unverändert. Ein Wechsel braucht den Beleg unten, die Eigentümerfreigabe und die unabhängige Abnahme. Keine Low-Hardware-Garantie; 30 tok/s bleiben Produktziel, 80 tok/s Forschungsziel.

## Was gemessen ist (Cloud-VM, nur CPU, Vergleich je Zeile in derselben VM)

Lauf 48403398142 (`same-vm-engines.yml`), E2B, 4 Threads, Decode in tok/s. Die Dateien sind drei Behälter derselben QAT-int4-Basis (Google-GGUF, eigene `q40-ple-q3`, Google-`.litertlm`): das ist ein Vergleich der Engines, keine Qualitätsaussage zur LiteRT-Datei.

| VM | llama.cpp (eigene Datei) | LiteRT-LM | Faktor | Prefill llama.cpp / LiteRT-LM |
|---|---:|---:|---:|---:|
| Xeon 6975P-C | 17,8 | 28,0 | 1,57 | 438 / 372 |
| Xeon 8370C | 14,0 | 17,5 | 1,24 | 180 / 269 |
| EPYC 9V45 (Zen 5) | 24,3 | 40,3 bis 41,8 | 1,65 | 382 / 590 |
| ARM Neoverse V3 | 20,9 | 28,3 | 1,27 | 121 / 244 |

- Die eigene Datei decodiert so schnell wie Googles Q4_0-Datei (1 bis 6 %): die Eigenquantisierung kostet kein Tempo (E-084, Matrix).
- Der Decode ist bandbreitengebunden (E-079): 41,8 tok/s liegen bei 85 bis 100 % der gemessenen Bandbreite der VM. Mehr kommt nur aus weniger Bytes je Token oder mehr Tokens je Lesevorgang.
- Spekulation bringt auf CPU keinen Nettogewinn: llama.cpp MTP E2B −24 %, E4B −8,5 %; LiteRT-eigene Spekulation nur bei Extraktion bis 1,38-fach, sonst 0,70 bis 0,88 (E-075, E-126).
- llama.cpp im Modus `-lm none`: gleiche Geschwindigkeit, 1 bis 2 GB weniger Speicher (E-124, E-125).
- Andere Kerne im Vergleich (Lauf 47808187598, Qwen3.5-4B): ik_llama.cpp 8,9 tok/s gegen 8,9 (llama.cpp) und 11,3 (Fork); kein belegter Vorteil, Rückportierung nicht reproduziert. Auf Gemma bisher nicht gemessen (Flag-Unverträglichkeit, Lauf 48364037952).
- OpenVINO-CPU: Entscheidungsregel 1,2-fach klar verfehlt, nur eine Einstellung geprüft (E-014).
- Qualität LiteRT-LM als Schreibengine bei llama.cpp als Router: clean 30/30, human 56 bis 57/57, dach 10/10, lab 159/160 (QUALITY_GATES). Als Ein-Engine zunächst verfehlt (E-001), nach Motorkorrekturen auf x86 und ARM erreicht (E-039 bis E-057).

## Was fehlt, bevor ein Wechsel empfohlen werden darf

| Lücke | Warum sie zählt | Weg (alle in der Cloud, 0 €) |
|---|---|---|
| Gesamtspeicherspitze von LiteRT-LM gegen llama.cpp `-lm none`, gemessen mit derselben Messgröße (PSS) | Das Gate ist Speicher (Edge 4000 MB, Professional 8000 MB, 10 % Reserve); ein Tempogewinn mit größerer Spitze ist kein Gewinn | Ablauf `litert-profile.yml` mit PSS und `memory_breakdown` neben `loadmode-bench.yml` auf derselben VM, ABBA |
| E4B im selben Vergleich (bisher nur E2B) | Professional ist ein eigenes Budget | `same-vm-engines.yml` mit E4B-Dateien beider Engines |
| Kalter und warmer Start, Dauerbetrieb, mehrere Runden, kontrolliertes Beenden | Produktbetrieb, nicht Benchmark | `litert-lifecycle.yml` (Exit 139 war geklärt, E-043/E-044), `runtime-fault-injection.yml`, mehrstündiger Lauf |
| Windows, macOS, ARM mit denselben Aufgaben | Plattformvertrag | `litert-platforms.yml` (E-013, E-038 liefen); Intel-Mac hat kein Paket, dort bleibt llama.cpp |
| Strukturierte Werkzeugausgabe unter LiteRT-LM | Werkzeugwahl ohne Grammatik ist ein Qualitätsrisiko; eingeschränkte Dekodierung nur über LLGuidance mit Fehlerbild „Failed to commit token“ auf Klonen (E-051) | Suite `ambig` und Werkzeugfälle auf beiden Engines |
| Eigene Gewichte im LiteRT-Format | Heute läuft LiteRT nur mit Googles Datei; das Produkt hängt an `q40-ple-q3` (Freeze) | Exportprüfung unten, nur Machbarkeit, nichts veröffentlicht |
| Produktstartweg und Betriebsauskunft für LiteRT | `Runtime` und `runtime_report` sind engine-neutral, der Startweg ist heute llama-server | Adapter hinter `vyvy_core/runtime_manager.py`, ohne neue Fähigkeit nach außen |
| Büro-Referenzhardware (DDR4, 2 Kanäle) | Alle Zahlen sind Cloud-VMs mit wechselnder CPU | Blocker beim Eigentümer: physische Hardware oder Community-Messpaket |

## Upstream-Lage, gelesen am 14.12.2026 (offizielle Seiten, nur Lesen; Angaben des Herstellers, nicht gemessen)

| Frage | Befund der Seite | Folge für Vyvy |
|---|---|---|
| Export aus Safetensors | Paket `litert-torch`, Befehl `export_hf`; Gemma 4 als Textarchitektur gelistet, E2B nur als Modellkennung im Beispiel, **E4B nicht ausdrücklich genannt**; lokaler Safetensors-Pfad als Eingabe möglich | Machbar zu prüfen, Version UNBELEGT (festhalten beim ersten Versuch) |
| Quantisierung beim Export | Vorgabe `dynamic_wi8_afp32` (Gewichte int8 je Kanal); eigenes Rezept per `--quantization_recipe` (JSON) | **int4, gemischte Quantisierung und externe PLE-Einbettungen sind auf der Seite nicht belegt**: ein Rezept mit `q40-ple-q3`-Entsprechung ist nicht zugesagt, die Gleichsetzung unterbleibt |
| QAT-Gewichte, eigene angepasste Gewichte | nicht ausgesagt; lokale Safetensors werden gelesen | offen, Prüfung mit den Original-Gewichten, die auch die GGUF-Erzeugung nutzt |
| Chat-Template, Tokenizer | Das Jinja-Template des Transformers-Modells kann bei Gemma 4 mit LiteRT-LM unverträglich sein (`use_jinja_template`, `jinja_chat_template_override`); Einbettung des Tokenizers UNBELEGT | Vorlage bytegleich zur GGUF-Seite zu prüfen, bevor Qualität verglichen wird |
| Reproduzierbarkeit | keine Aussage | eigene Wiederholung nötig (zweimal exportieren, Prüfsumme) |
| OpenAI-Server | `litert-lm serve`, Port 9379, **Vorgabe `--host 0.0.0.0`** (für Vyvy nur `127.0.0.1`); belegt sind `/v1/models`, `/v1/chat/completions` (Streaming genannt, Aktivierung UNBELEGT), `/v1/embeddings`; **Werkzeugaufrufe, `response_format`/JSON-Schema, Parallelität, geordnetes Beenden: UNBELEGT** | Der Server trägt die strukturierte Ausgabe nicht belegt; die eingeschränkte Dekodierung (Regex, JSON) steht nur in der nativen Schnittstelle des Pakets (E-051). Der Ein-Engine-Weg bleibt deshalb im Prozess (`vyvy_core/litert_engine.py`) |
| Herstellerzahlen CPU, E2B | Linux Arm: Prefill 260, Decode 35 tok/s, Spitze 1628 MB; macOS M4: 901/42, 736 MB; Windows Intel Lunar Lake: 435/30, 3505 MB; Raspberry Pi 5: 133/8, 1546 MB | Zum Vergleich, nicht übertragbar (andere Geräte, Threadzahl UNBELEGT) |
| Herstellerzahlen CPU, E4B | Windows Intel Lunar Lake: Decode 17 tok/s, **Spitze 9372 MB**; Linux Arm 18 tok/s, 3139 MB; M4 Max 27 tok/s, 890 MB | Die Windows-Spitze liegt über dem Budget von 8000 MB: auf Windows ist LiteRT-LM bei E4B bis zur eigenen Messung nicht zulässig (vermutlich zählt die Seite Zusatzspeicher mit; Messgröße UNBELEGT) |
| MTP | CPU bis 1,5-fach auf mobilen CPUs; E2B bei freier Eingabe teils leicht langsamer | deckt sich mit E-075 und E-126: nur aufgabenabhängig, nicht als Standard |
| Plattformen | x86 wird auf der Seite nicht ausdrücklich genannt (Windows-Messung mit Intel Lunar Lake) | x86-Linux und Windows durch eigene Läufe belegen (E-013, E-038 liefen) |

## Machbarkeit des eigenen LiteRT-Exports (nur Prüfung)

Zu klären, ohne Training und ohne Veröffentlichung: (1) ob der offizielle Export von Gemma 4 E2B/E4B aus den ursprünglichen Safetensors reproduzierbar läuft (Werkzeug, Version, Python- und Torch-Stand festhalten); (2) ob gemischte Quantisierung und externe PLE-Embeddings darin abbildbar sind, so dass das Verhältnis dem eingefrorenen `q40-ple-q3` entspricht; (3) ob Tokenizer und Chat-Template bytegleich zur GGUF-Seite sind; (4) ob die importance-matrix-geführte Quantisierung eine Entsprechung hat. Ergebnis ist ein Machbarkeitsbefund (ja, nein, teilweise, mit Beleg). Eine Ableitung gilt erst als Kandidat nach den Qualitätssuiten, und ein anderes Gewichtsformat ist eine eigene Freigabe des Eigentümers (Freeze bis 31.12.2026).

## Hardwareadaptive Auswahl

Vorhanden: `vyvy_core/runtime_manager.py` (Eignung nach SIMD-Stufe, Beschleuniger, Quantisierung; automatische Wahl nur mit Zulassung für genau dieses Paket auf genau dieser Hardware-Signatur samt Abnahmelauf; unter den zugelassenen gewinnt die gemessene Geschwindigkeit; llama.cpp auf der CPU ist der immer zugelassene Rückfall, jeder Fehler fällt sichtbar dorthin zurück; `parked` gewinnt nie). Das passt zur Vorgabe „keine automatische Aktivierung nicht qualifizierter Kandidaten“. Es bleibt ein Backend aktiv; die Partneranwendung sieht nur die neutrale Betriebsauskunft.

## Empfehlung (heute)

Kein Engine-Wechsel. Begründung: Der Tempogewinn von LiteRT-LM (1,24 bis 1,65-fach) ist belegt, aber Speicherspitze, E4B, Dauerbetrieb, Werkzeugausgabe und Gewichtsformat sind nicht gegen die Gates gemessen, und die Zielhardware fehlt. Auch ein schnellerer Kern löst das 30-tok/s-Ziel auf schwacher Hardware nicht: bei 1,41 GB gelesenen Bytes je Token (E2B) erreicht selbst 100 % der theoretischen Bandbreite auf Profil C 36 tok/s und auf Profil A 14 tok/s (Rechnung, Lauf 48396765562); das bleibt Hypothese, bis Büro-Hardware gemessen ist. LiteRT-LM bleibt Kandidat mit Priorität HOCH; llama.cpp mit `-lm none` bleibt Referenz und Rückfall.
