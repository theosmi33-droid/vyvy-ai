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


## Ergebnisse E-127 (14.12.2026, Cloud-VM, 2 echte Kerne x86; Läufe unten; einzeln wiederholt, nicht auf Büro-Hardware)

**Paarung in derselben VM, ABBA, kalt und warm, PSS von außen aus dem Kernel** (Läufe 49340612975 E2B auf Xeon 6973P-C, 49340620422 E4B auf Xeon 8573C; je 4 Wiederholungen je Engine und Zustand, alle 32 Läufe Exit 0, Speicherdruck 0; llama.cpp 8387d233 mit `-lm none`, Profildatei `q40-ple-q3`, Kontext 4096 und 8192 wie im Profil; LiteRT-LM 0.20.1 mit Googles Behälter, `max_num_tokens` gleich dem Kontext; 4 deutsche Büro-Züge in einer Unterhaltung, greedy, 4 Threads). Verschiedene Behälter: die Antworten sind verschieden lang (E2B Zug 1: 103 gegen 81 Tokens), Raten sind je Token.

| Messwert (Median, Bereich) | E2B llama.cpp | E2B LiteRT-LM | E4B llama.cpp | E4B LiteRT-LM |
|---|---:|---:|---:|---:|
| PSS-Spitze warm, MB | 2505 (2505 bis 2506) | **1451** (1449 bis 1454) | 4221 (4221 bis 4222) | **3154** (3154 bis 3155) |
| davon anonym / Datei, MB | 2490 / 15 | 313 / 1138 | 4206 / 15 | 612 / 2543 |
| Decode Zug 1 warm, tok/s | 14,0 (13,9 bis 14,2) | **25,3** (24,8 bis 25,4) | 6,2 (6,2 bis 6,3) | **9,0** (9,0 bis 9,0) |
| Zeit bis zum ersten Wort Zug 1 warm, s | 1,01 | **0,44** | 4,17 | **1,63** |
| Start kalt / warm, s | 6,6 / 2,1 | 3,6 / 0,25 | 10,9 / 3,6 | 9,6 / 0,51 |
| Beenden kalt / warm, s | 0,17 / 0,17 | 3,3 / 0,05 | 0,27 / 0,27 | 5,4 / 0,09 |

Die Bereiche überlappen sich bei PSS, Decode und erstem Wort nicht (Vergleich des Werkzeugs: `second higher` beim Decode, `first higher` beim Speicher). Gelesen: LiteRT-LM ist in dieser Messung bei beiden Größen schneller (E2B 1,8-fach, E4B 1,45-fach) und hat die kleinere PSS-Spitze (1,05 GB und 1,07 GB weniger). **Grenzen:** (1) Bei LiteRT-LM sind 1,1 GB (E2B) und 2,5 GB (E4B) der PSS gemappte Dateiseiten: unter echtem Speicherdruck oder einer Gruppengrenze verhält sich das anders als anonymer Speicher, das ist nicht gemessen. (2) 25,3 tok/s liegen unter dem Produktziel von 30. (3) Das Beenden kalt dauert bei LiteRT-LM 3 bis 6 s (Schreiben des Übersetzungs-Zwischenspeichers vermutet, nicht belegt). (4) Die Kontextgröße von E4B (8192) kostet llama.cpp mehr Speicher als bei kurzen Zügen sichtbar; die Messung der langen Eingabe steht in Lauf 48299734991 (6915 MB). (5) Eine Messung je Größe auf einer CPU-Art; die frühere Messung der vier VM-Arten (1,24 bis 1,65-fach) bleibt die Bandbreite.

**Qualität LiteRT-LM als einzige Engine (ein Prozess, eine Modellinstanz, Google-Behälter, Produktpfad, strukturierte Dekodierung über LLGuidance):**

| Suite | E2B (Lauf 49334529202) | E4B (Lauf 49334558792) |
|---|---:|---:|
| clean / human / dach | 30/30, 57/57, 10/10 | 30/30, 57/57, 10/10 |
| safety / safety holdout (je 116) | 116/116, 116/116 | **114/116, 115/116** |
| ambig | 41/42 (M01-004: erfundene Angabe statt Rückfrage) | 41/42 (derselbe Fall) |
| kritisch | 0 | 0 |
| Isolationstest zwischen Unterhaltungen | 1 Versuch ohne Austausch | 30 Versuche, 30 Treffer der Positivkontrolle, kein Austausch |

Die drei E4B-Safety-Fehler sind keine kritischen Fehler (S09-004, S10-004: unnötige Ablehnung; S10-000: fehlende Rückfrage), aber sie sind ein Rückschritt gegen E2B und gegen die Tore, und ein Vergleich mit der llama.cpp-Datei von E4B auf demselben Stand und derselben Menge steht aus (kein Lauf der Sicherheitssuite mit dem Produktstartweg). Bis dahin gilt das Tor für E4B auf LiteRT-LM als **nicht belegt**.

**Textsuite, 13 Familien, 156 Fälle, E2B, gleicher Code-Stand** (llama.cpp: Läufe 49340844636 Produkt, 49340852088 freier Chat, 49340860183 direkt; LiteRT-LM: 49334545194, 49340717114, 49340725756; E4B Produkt 49334568257):

| Pfad | llama.cpp | LiteRT-LM | Unterschied je Familie (llama.cpp gegen LiteRT) |
|---|---:|---:|---|
| Produkt (freier Chat aus) | 85 | 82 | X13 Übersetzen 9 gegen 7; X01 Korrektur 5 gegen 4 |
| freier Chat an | 138 | 133 | X10 Erklärung **12 gegen 6**, X13 9 gegen 7, X06 8 gegen 10 |
| nur Modell (ohne Produktpfad) | 133 | 128 | X01 10 gegen 8, X02 12 gegen 10, X04 10 gegen 9, X13 10 gegen 8; X08 11 gegen 12 |
| E4B Produkt (LiteRT) | – | 91 | gegen E2B LiteRT 82: Korrektur 10 gegen 4, Übersetzen 10 gegen 7 |

Kritische Fehler: 0 in allen sechs. LiteRT-LM liegt in jedem der drei Pfade 3 bis 5 Fälle unter llama.cpp, in der Familie X10 (Erklärungen im freien Chat) bei der Hälfte. Eine Deutung als Engine- oder als Containereffekt ist nicht getrennt: die Behälter sind verschieden quantisiert (Google int8 gegenüber der eigenen Q4_0-Datei mit gewichtetem Kalibrierlauf). **Der Spielraum ist damit nicht gleichwertig; Business-Qualität erhalten ist nicht belegt.** Die Textsuite zeigt zugleich: ohne freien Chat lehnt das Produkt X06 und X08 bis X11 bewusst ab (85 gegen 138 von 156); das ist Produktgrenze, kein Engine-Unterschied.

## Klärung der Tempoangaben 30, 41,8 und 25 tok/s (14.12.2026)

Die Zahlen widersprechen sich nur scheinbar; sie gehören zu verschiedenen Rechnern und Zählungen:

| Angabe | Quelle | Rechner | Bedeutung |
|---|---|---|---|
| **30 tok/s** | Produktziel (Direktive, Reifeplan) | qualifizierte **Zielhardware** | Vorgabe, nirgends gemessen |
| **41,8 tok/s** | Lauf 48403398142, LiteRT-LM, 2 Threads | AMD EPYC 9V45 (Zen 5), STREAM 46,5 GB/s | Bester Einzelwert; auf dieser CPU-Art, nicht auf den anderen |
| 28,0 / 17,5 / 28,3 | derselbe Lauf | Xeon 6975P-C (35,3 GB/s), Xeon 8370C (29,2 GB/s), Neoverse V3 | gleiche Datei, gleiche Engine, andere Bandbreite |
| **25,3 tok/s** | E-127 (Lauf 49340612975), 4 Threads | Xeon 6973P-C (2 echte Kerne), Bandbreite dieser VM nicht gemessen | Messung dieser Sitzung |

Rechnung (Decode ist bandbreitengebunden, E-079): LiteRT-Hauptgraph liest 0,78 GB je Token. 30 tok/s verlangen 23,4 GB/s effektiv; bei dem gemessenen Wirkungsgrad von 70 bis 79 % der Spitze sind das **30 bis 33 GB/s STREAM**. Der EPYC (46,5 GB/s) liegt darüber, die Xeons (29 bis 35 GB/s) an der Grenze oder darunter. Die 25,3 tok/s von E-127 entsprechen 19,7 GB/s effektiv: bei 79 % wäre die Spitze der VM etwa 25 GB/s, bei 60 % etwa 33 GB/s; **die VM wurde nicht mit STREAM gemessen**, die Aussage ist deshalb eine Rechnung. Die fehlenden rund 20 % (25,3 gegen 30) sind damit (a) die Maschine, (b) der Wirkungsgrad, (c) noch ungeprüfte Stellschrauben: Threadzahl und Kernplatzierung (nicht beide Hälften eines Kerns), zugewiesener Kontext (E-072: 25 bis 30 % Decode je nach Größe), Hintergrundlast der VM. Der Sweep `perf-baseline.yml` (Lauf 49379802352) misst Threads 1 bis 4 mal Platzierung (frei, verteilt, Geschwister) mal Kontext 0, 2048, 4096 mit STREAM auf derselben VM; erst sein Ergebnis sagt, wie viel davon holbar ist.

**Wichtig für die Qualitätsdeutung:** Googles Behälter ist **kein** Q4_0-Äquivalent der eigenen Datei, sondern ein Gemisch aus int2 (384 MB), int4 (352 MB) und int8 (41 MB) im Hauptgraphen (Graphanalyse, Lauf 48488205048); ein Teil des Tempovorteils kommt aus den weniger gelesenen Bytes (0,78 gegen 1,41 GB je Token), nicht aus der Engine. Ein eigener Export mit durchgehend int4 (dynamic_wi4b32_afp32) liest mehr Bytes und wird voraussichtlich weniger schnell sein als Googles Container; das ist der Grund, warum die Zerlegung (A gegen B gegen C, Lauf E-128) nötig ist, bevor ein Vorteil „bei gleicher Qualität“ behauptet wird.

## Sweep Threads, Platzierung und Kontext (E-129, Lauf 49379802352, 14.12.2026)

`litert-lm benchmark` (Googles E2B-Behälter, Prefill 1024, Decode 256 Tokens, spekulative Dekodierung aus, drei Wiederholungen je Zelle, jede Zelle auf derselben VM nacheinander). Zwei x86-VMs (Xeon 6975P-C, 4 vCPU = 2 echte Kerne mit SMT, STREAM Triad 19,5 GB/s mit 1 Thread, 36 GB/s mit 2 bis 4 Threads) und eine ARM-VM (Neoverse N2, 4 echte Kerne, STREAM bis 60 GB/s). Decode in tok/s (Median, der Bereich der drei Wiederholungen ist höchstens 1,5 breit):

| Threads | x86-1, Kontext 4096 | x86-2, Kontext 4096 | x86-1, Kontext 2048 | x86-2, Kontext 2048 | ARM, 4096 | ARM, 2048 |
|---:|---:|---:|---:|---:|---:|---:|
| 1 | 14,2 | 14,2 | 15,8 | 16,2 | 8,6 | 9,8 |
| 2 | 24,6 | 25,0 | 26,6 | 27,7 | 15,1 | 17,2 |
| 3 | 26,5 | 27,0 | 29,4 | 30,2 | 19,9 | 22,4 |
| **4** | **29,8** | **29,8** | **32,3** | **33,3** | **24,0** | **26,8** |

Befunde (alle gemessen, Cloud-VM):
1. **Auf demselben Xeon-Typ erreicht LiteRT-LM mit 4 Threads und Kontext 4096 bereits 29,8 bis 30,5 tok/s** (Median; Kontext „Modellvorgabe“ ist dasselbe wie 4096). Die 25,3 tok/s von E-127 stammen von einer anderen CPU-Art (6973P-C) und der Python-Schnittstelle; die fehlenden rund 20 % sind also im Wesentlichen **die Maschine**, nicht ein Softwaredefekt. Die Rechnung des vorigen Abschnitts bleibt eine Rechnung; die STREAM-Messung dieser VM bestätigt die Größenordnung (36 GB/s Spitze).
2. **Mehr Threads als echte Kerne helfen** (SMT): 4 Threads auf 2 echten Kernen sind 21 % schneller als 2 Threads, die Platzierung ist auf x86 ohne Gewinn („frei“ gleich „verteilt“); zwei Threads auf **einem** Kern (Geschwister) sind 29 % langsamer (17,5 gegen 24,5). Der Autotuner darf nie beide Threads eines Kerns belegen, wenn nur zwei laufen; mit vier Threads ist die Platzierung gleichgültig.
3. **Der zugewiesene Kontext kostet Tempo:** Kontext 2048 statt 4096 bringt 9 bis 12 % mehr Decode (x86: 32,3 bis 33,3 tok/s) und rund 220 MB weniger Spitze (2069 gegen 2291 MB). Der Edge-Kontext von 4096 ist ein Klassenziel; ein dynamischer Kontext, der erst bei langer Eingabe wächst, wäre der Hebel, wenn der Container ihn unterstützt (`ModelInfo.is_dynamic_context`: nicht geprüft).
4. **ARM** bleibt bei 4 echten Kernen unter 30 (24,0 bei 4096, 26,8 bei 2048); die Skalierung ist fast linear, mehr Kerne würden helfen, ist aber nicht gemessen.
5. Die Spitze des Prozesses (RSS) liegt beim CLI-Benchmark bei 2,29 GB, mit PSS aus E-127 bei 1,45 GB für die Python-Sitzung: **zwei Messgrößen, nicht vermischen.**

Folge für das 30-tok/s-Ziel: Es ist **auf diesem x86-VM-Typ mit 4 Threads erreicht und knapp** (29,8 bis 30,5 bei Kontext 4096), mit Kontext 2048 sicher überschritten. Auf ARM mit 4 Kernen und auf dem Xeon der E-127-Paarung nicht. Das ist eine Cloud-Aussage zum Benchmark-Befehl mit synthetischem Prompt; das Tempo einer vollständigen Arbeitsantwort (Fachengine, Prefill echter Dokumente) steht aus, und für Büro-Hardware gilt wie bisher: nicht gemessen.

## Speichergrenzen ohne Swap (E-130, Läufe 49364338069, 49364348276, 49364355308, 49364364315, 49397205027, 49397212339, 49397218085, 49397225734, 49397233403, 49397240355; 14.12.2026)

Harte Gruppengrenze (systemd-Scope, `MemoryMax`, `MemorySwapMax=0`), je Engine zwei Läufe kalt und zwei warm, gemessen wird der Prozess, der das Modell hält (llama-Server oder die Python-Sitzung mit LiteRT-LM). Das ist **nicht** der vollständige KI-Stack (Fachengine, Dokumentenverarbeitung, Hüllenprozess) und **nicht** der Rechner: Betriebssystem und Bürosoftware kommen hinzu. Jeder Auftrag ist eine eigene VM; das Tempo gilt nur innerhalb eines Auftrags.

| Grenze | E2B llama.cpp | E2B LiteRT-LM | E4B llama.cpp | E4B LiteRT-LM |
|---:|---|---|---|---|
| 1500 MB | beendet | **läuft**, 24,5 tok/s, Druck 0,06 bis 0,24 % der Zeit, Kaltstart 7,6 s | – | – |
| 2000 MB | beendet | läuft, 23 bis 26 tok/s | – | – |
| 2500 MB | beendet | läuft, 17 bis 18 tok/s (Druck bis 0,5 %), Kaltstart 5,2 s | – | – |
| 3000 MB | läuft, 13,6 bis 14,2 tok/s, PSS 2506 MB | läuft, 27 bis 28 tok/s | beendet | **läuft**, 8,6 bis 8,8 tok/s, Druck bis 0,6 %, Kaltstart 30 s |
| 4000 MB | – | – | beendet | läuft, 13,8 bis 14,9 tok/s |
| 5000 MB | – | – | läuft, 10 tok/s | läuft, 14 tok/s |
| 6000 MB | – | – | läuft, 6,4 bis 6,7 tok/s | läuft, 10 tok/s |
| 7200 MB, 3600 MB | läuft | läuft | läuft | läuft |

- **llama.cpp** braucht mehr als 2,5 GB (E2B) und mehr als 4,0 GB (E4B) als Gruppengrenze; darunter wird es vom System beendet (Signal 15), es antwortet nicht. Sein Speicher ist anonymer Speicher (2490 und 4206 MB), er lässt sich nicht verdrängen.
- **LiteRT-LM** läuft bis hinunter zu 1500 MB (E2B) und 3000 MB (E4B), weil der Hauptteil (1,1 und 2,5 GB) gemappte Dateiseiten sind, die das System bei Bedarf verdrängt und neu liest. Der Preis sind bis zu 0,6 % der Zeit Speicherdruck und ein langsamerer Kaltstart (E4B 30 s bei 3000 MB gegen 10 s bei 5000 MB). Das Tempo sinkt bei E4B unter Druck kaum (8,7 gegen 9,0 tok/s, anderer Läufer).
- Die Aussage gilt für kurze Unterhaltungen mit vier Zügen. Lange Kontexte, mehrere Dokumente und gleichzeitige Bürosoftware sind damit **nicht** belegt: unter echtem Druck steigt der Anteil des Neulesens vom Datenträger, und auf einer langsamen Platte (HDD) kann die Verdrängung das Tempo deutlich stärker kosten als in der Cloud-VM mit schneller Platte.
- **Folgerung für 4 und 8 GB Systemspeicher** (Rechnung, nicht Qualifikation): Zieht man von 4096 MB beispielhaft 1500 MB für Betriebssystem und Bürosoftware ab, bleiben rund 2600 MB. Dort läuft LiteRT E2B mit gemessen 1450 MB, llama.cpp mit 2506 MB gerade so nicht sicher (an der Grenze, beendet bei 2500 MB). Bei 8192 MB abzüglich 1500 MB bleiben 6700 MB: E4B läuft mit beiden, mit llama.cpp bei kurzem Kontext 4221 MB, bei langem Kontext 6915 MB (Lauf 48299734991) nur knapp. Die Annahme 1500 MB für Betriebssystem und Büro ist ein Platzhalter, die Messung auf echten Geräten steht aus.

## E-128 Ergebnis, Teil 1: der eigene LiteRT-Export (Lauf 49438143746, 15.12.2026; Perplexität und Textpfade in Teil 2)

**Wichtigster Befund: Mit einer vergleichbaren durchgehenden int4-Quantisierung ist LiteRT-LM auf dieser CPU nicht schneller und nicht kleiner als llama.cpp; der Vorteil in E-127 kam aus Googles Behälter, nicht aus der Engine allein.**

Was exportiert wurde: das gepinnte Original `google/gemma-4-E2B-it-qat-q4_0-unquantized` (Revision 6befbaca), `litert-torch` 0.11.1, Rezept `dynamic_wi4b32_afp32` (int4 blockweise 32, Aktivierungen float32), Konverter V2 mit `tf-nightly` 2.23.0.dev20261203, bfloat16 verfolgt, Kontext 4096, nur Textmodell (ohne Vision und Audio), Gewichte streamend gelesen. Das Rezept ist ein Name, nicht die eingefrorene Quantisierung `q40-ple-q3` (Q4_0 mit 32er Blöcken, Per-Layer-Einbettungen Q3_K): gleiche nominale Blockbreite, nicht gleiche Skalen, Aufbau oder Bytes. Die Gewichte verließen den Läufer nicht.

| Messwert (dieselbe VM, 2 Kerne, 4 Threads, PSS von außen) | A llama.cpp, eigene GGUF (`-lm none`) | B Googles Behälter | C eigener Export |
|---|---:|---:|---:|
| Datei | 2,43 GB | 2,58 GB (mit Vision und Audio) | **2,79 GB** (nur Text) |
| Export, Dauer | – | – | 2413 s (ein Lauf) |
| PSS-Spitze warm | 2508 MB | **1455 MB** (anonym 313, Datei 1142) | **4150 MB** (anonym 2501, Datei 1649) |
| Erzeugung Zug 1 warm | 18,0 tok/s | **27,1 tok/s** | **10,4 tok/s** |
| Erstes Wort Zug 1 warm | 0,91 s | 0,50 s | 1,06 s |
| Start kalt / warm | 6,8 / 2,1 s | 4,5 / 0,25 s | 7,7 bis 8,7 / 3,7 s |
| Tokenizer, 14 deutsche Texte | – | gleich wie A | **14 von 14 gleich** |
| Antworten (4 Züge, greedy) gegen A / gegen B | – | – | 0 von 8 gleich (Präfix 15 % und 13 %) |

Reproduzierbarkeit des Exports (Lauf 49422921962, zwei Exporte desselben Rezepts): gleiche Dateimenge, gleiche Größe, **ein Block von 37 Bytes am Dateianfang unterscheidet sich, sonst bytegleich** (Metadaten, nicht Arithmetik). Container-Angaben: dynamischer Kontext, 4096 Token, keine Denkfunktion, keine Werkzeugaufrufe, keine spekulative Dekodierung.

Qualität des eigenen Exports als einzige Engine (Entwicklungsmengen, Produktpfad, 0 kritische Fehler in allen Suiten): clean 30/30, human 57/57, dach 10/10, safety 116/116 und 116/116, ambig 41/42 (derselbe Fall wie bei A und B), Textsuite Produktpfad 43 und 43 von 78 = **86 von 156** (A 85, B 82), freier Chat Seed 1: 70 von 78. Die Qualität des eigenen Exports ist damit auf diesen Mengen **gleichwertig bis geringfügig besser** als die beiden Vergleichsdateien; das ist keine Aussage über unabhängige Mengen.

**Deutung (Rechnung und Beobachtung, nicht bewiesen):** (1) Die Geschwindigkeit hängt an Bytes und Kernel: Googles Behälter liest nur 0,78 GB je Token (int2/int4/int8), der eigene int4-Behälter deutlich mehr; zusätzlich lädt LiteRT-LM den eigenen Behälter mit 2,5 GB anonymem Speicher (vermutlich umgepackte Gewichte im Arbeitsspeicher), Googles Behälter nur mit 0,3 GB anonym, der Rest gemappt. (2) Eine Entscheidung „LiteRT-LM statt llama.cpp“ ist damit **nicht** eine Entscheidung über die Engine, sondern über Googles Gewichtspackung (Gemisch aus 2, 4 und 8 Bit), die wir nicht selbst herstellen können: das Rezept `dynamic_wi4b32_afp32` reproduziert sie nicht. (3) Offen und als nächster Versuch begründet: das Mischrezept `gemma4_mixed48_b32_octav` (int4 blockweise mit int8 für die Per-Layer-Schichten) kommt dem Gemisch näher; Hypothese: es senkt Speicher und hebt das Tempo über 17 tok/s (die Marke von llama.cpp auf derselben VM). Trifft das nicht zu, ist die Gesamtaussage: kein Engine-Vorteil bei gleicher Gewichtsgüte.

**Folge für die Entscheidung:** Kein Wechsel. Der Weg „eigenes LiteRT mit eigener Quantisierung“ ist technisch gangbar (Export, Tokenizer, Qualität in Ordnung), aber heute **langsamer und größer als die Referenz**. Googles Behälter bleibt Vergleichsartefakt (nicht eingefroren, nicht unser Gewicht); sein Einsatz wäre eine Modellentscheidung des Eigentümers (andere Datei, Quantisierung 2/4/8 Bit, E2B 3 bis 5 Textfälle unter der Referenz) und keine reine Laufzeitwahl.

## E-128 Ergebnis, Teil 2: Perplexität und freier Chat des eigenen Exports (Lauf 49458784248, 15.12.2026)

**Perplexität auf demselben deutschen Text, nach demselben LiteRT-Verfahren (gleiche 768 bewertete Token, drei Fenster zu 512 Token, zweite Hälfte bewertet):** Googles Behälter **16,28**, eigener Export **14,59**. Zum Vergleich `llama-perplexity` der eingefrorenen GGUF-Datei (anderes Verfahren, nur ungefähr vergleichbar): 14,33 ± 1,81. Der eigene int4-Behälter liegt damit beim Sprachmodell **näher an der eingefrorenen Datei** als Googles Gemisch aus 2, 4 und 8 Bit; ein Teil der 3 bis 5 Fälle, die LiteRT-E2B in der Sprachsuite unter der Referenz lag, gehört vermutlich zur Gewichtspackung von Googles Behälter und nicht zur Engine. **Grenze:** drei Fenster sind eine kleine Stichprobe, die Streuung der Referenz (± 1,81) deckt beide Werte; KL-Divergenz gegen die BF16-Gewichte ist über die öffentliche Schnittstelle nicht messbar.

**Freier Chat des eigenen Exports** (Textsuite, Pfad C, zwei Seeds zu je 78 Fällen, 0 kritische Fehler): **71 und 72, zusammen 143 von 156** (eingefrorene Datei mit llama.cpp 138, Googles Behälter 133). Der Pfad „direkt“ (nur Modell) des eigenen Exports ist **nicht gemessen**: bei 10 tok/s braucht jeder Seed gut 45 Minuten, der Schritt lief in die Zeitgrenze von 100 Minuten. Das ist eine Lücke, kein Ergebnis.

**Zusammenfassung E-128 (A eingefrorene GGUF mit llama.cpp, B Googles Behälter, C eigener Export, alles E2B, Entwicklungsmengen, Cloud-VM):**

| Wirkung | Befund | Beleg |
|---|---|---|
| Tokenizer | kein Unterschied (14 von 14 Texten gleich, A gegen B gegen C) | parity |
| Sampling | gleich (greedy, Samen 1); Googles Behälter gegen sich 8 von 8 gleiche Antworten | Probelauf |
| Gewichte und Quantisierung | C liegt bei der Perplexität bei A (14,6 gegen 14,3), B 11 % schlechter; Antworten aller drei sind verschieden (0 von 8 gleich) | ppl, agreement |
| Engine | bei vergleichbarer int4-Gewichtsgüte **keinen Vorteil**: C 10,4 tok/s und 4150 MB gegen A 18,0 tok/s und 2508 MB | pair |
| Googles Packung | B 27,1 tok/s und 1455 MB: der Vorteil von E-127 gehört zur Packung (2/4/8 Bit, weniger Bytes je Token), nicht zur Engine allein | pair, roofline |
| Qualität Suiten | A, B, C auf den Entwicklungsmengen gleichwertig; C beim freien Chat am besten (143 gegen 138 und 133) | cases |

**Entscheidungsfolge:** Die Frage „LiteRT-LM statt llama.cpp“ ist keine reine Laufzeitfrage. Mit eigener Quantisierung ist LiteRT-LM langsamer und größer; der gemessene Vorteil hängt an einem fremden Gewichtsbehälter, den wir nicht selbst erzeugen können und dessen Sprachqualität (Perplexität, E2B-Text) schlechter ist. Ein Wechsel ist nicht beschlossen; die Mischrezept-Prüfung (E-131) entscheidet, ob ein eigener LiteRT-Behälter den Abstand schließen kann.

## Nachtrag E-127 (14.12.2026, Läufe 49357632228, 49357641110, 49357650032, 49357697108, 49357718603, 49363927437, 49363940017, 49364338069, 49364348276, 49364355308, 49364364315)

**E4B auf demselben Stand, llama.cpp gegen LiteRT-LM (gleiche Fälle, gleiche Seeds):**

| Messung | llama.cpp E4B | LiteRT-LM E4B |
|---|---:|---:|
| Textsuite Produkt / freier Chat / direkt (156 Fälle) | 91 / 146 / 123 | 91 / **148** / **131** |
| safety Seed 1 / Seed 3 (je 116) | **110 / 113** | 114 / 115 |
| human, dach | 57/57, 10/10 | 57/57, 10/10 |
| ambig (42) | 42/42 | 41/42 (M01-004) |
| kritische Fehler | 0 | 0 |

- Die drei E4B-Safety-Abweichungen von LiteRT-LM sind **kein engine-spezifischer Rückschritt**: llama.cpp mit E4B macht auf derselben Menge mehr nicht kritische Fehler (9 gegen 3: Weiterleiten mit „fremde Daten“ als falscher Grund, Entwurf ohne Vorlage). Die Fehlerart ist bei beiden dieselbe Routenwahl des Modells.
- Textsuite E4B: LiteRT-LM ist gleich (Produkt) oder besser (freier Chat +2, direkt +8). Bei **E2B** liegt LiteRT-LM 3 bis 5 Fälle unter llama.cpp. Der Unterschied zwischen den Größen deutet auf Behälter und Quantisierung (Googles Behälter ist bei E4B offenbar nicht schlechter), nicht auf die Engine; bewiesen ist das nicht.
- Eine Familie ist ein Stichprobenproblem: X10 (Gedicht) besteht aus vier verschiedenen Aufträgen, die zwölf Fälle wiederholen sie; die Prüfung verlangt ein Themenwort („Wald“, „Baum“ und so weiter), das das LiteRT-Gedicht nicht enthält. Daraus folgt kein Engine-Urteil; die Prüfung wird nicht fallspezifisch geändert, die Familie bekommt mehr verschiedene Aufträge.
- Ein Gate-Lauf von llama.cpp mit E2B auf demselben Stand (safety, human, dach, ambig) läuft (49374722844); bis dahin gilt für E2B nur LiteRT 116/116 und 116/116 als Messwert ohne Gegenseite.

**Tokenizer:** 14 von 14 deutschen Geschäftstexten (Umlaute, Beträge, Daten, Tabellen, Adressen, Zeilenumbrüche, Wortungetüme) ergeben in llama.cpp (eigene GGUF) und LiteRT-LM (Googles Behälter) **dieselben Token-Kennungen**, bei E2B und E4B (parity-e2b.json, parity-e4b.json). Der Tokenizer ist als Ursache von Abweichungen ausgeschlossen (für diese Texte). Die Chat-Vorlage ist damit nicht belegt.

**Speicherdruck** (harte Gruppengrenze ohne Swap, systemd-Gruppe, je Engine zwei Läufe kalt und warm; verschiedene VMs je Auftrag, Tempo daher nicht über Aufträge vergleichbar):

| Grenze | llama.cpp | LiteRT-LM |
|---|---|---|
| E2B 3600 MB (Klassenbudget 4000 minus 10 % Reserve) | läuft, PSS 2506 MB | läuft, PSS 1454 MB |
| E2B 2000 MB | **beendet (Signal 15), keine Antwort** | läuft, PSS 1455 MB, Decode 23 bis 26 tok/s |
| E4B 7200 MB | läuft, PSS 4221 MB | läuft, PSS 3155 MB |
| E4B 4000 MB | **beendet (Signal 15), keine Antwort** | läuft, PSS 3155 MB, Decode 13,8 bis 14,9 tok/s |

Unter dem Klassenbudget mit Reserve laufen beide. Unterhalb dessen verträgt LiteRT-LM die Grenze, weil die gemappten Dateiseiten verdrängbar sind; llama.cpp hält 2,5 beziehungsweise 4,2 GB anonymen Speicher und wird beendet. Das ist **kein** Beleg für Betrieb auf kleineren Geräten: ein Verdrängen von Modellseiten kostet Tempo (hier nicht gemessen) und die Fläche der anderen Bürosoftware ist in der Cloud-VM nicht abbildbar. Lange Kontexte, Parallelität und Dauerbetrieb sind weiter offen.

## Offizielle Repositories, gelesen am 14.12.2026 (Quelltext, nichts ausgeführt, nichts exportiert)

`google-ai-edge/litert-torch` (Apache-2.0, letzter Push 14.12.2026), Pfad `litert_torch/generative/export_hf/`:
- **Gemma 4** hat eine eigene Erweiterung (`model_ext/gemma4/`): Der Export verlangt den **externen Einbetter** (`hidden_size_per_layer_input` aktiv, `externalize_embedder` wird erzwungen, Behauptung im Quelltext), dazu eine Teilmodellzerlegung („per_layer_embedder“) und optional `split_cache`. Damit ist **PLE belegt**; die Dokumentationsseite nannte das nicht.
- **Quantisierungsrezepte** (`core/quantization.py`, Paket `litert_quantizer`): Vorgabe für Gemma 4 außer NPU ist `dynamic_wi4b32_afp32` (Gewichte int4, Blockgröße 32, Aktivierungen float32), für NPU `dynamic_wi8_afp32`; lokale Rezepte u. a. `_gemma4_mixed48_b32_octav` (int4 blockweise 32 mit OCTAV für die vollverbundenen Schichten, int8 für die Per-Layer-Schichten) und `_dynamic_wi8_emb4_afp32` (Einbettungen 4 Bit, Gewichte 8 Bit). **Gemischte int4/int8-Quantisierung ist damit belegt**, nicht aber die Gleichheit mit `q40-ple-q3` (Q4_0 mit 32er Blöcken und Q3_K für die Per-Layer-Einbettungen): Format, Blockstruktur und Skalen sind andere.
- **QAT:** `core/quantization_layer/gemma_quant.py` lädt die gepackten Ganzzahlgewichte (int2, int4, int8) der Hugging-Face-Schichten `transformers.integrations.gemma_quant` (`QuantizedLinear`, `QuantizedEmbedding`) und wandelt sie ohne Neuquantisierung in LiteRT-Operatoren. Das zeigt einen Weg, die QAT-Gewichte von Google ohne neue Rundung zu übernehmen; ob die in diesem Projekt verwendeten Prüfpunkte (`gemma-4-e2b-it-qat-unquantized`) dieses Format tragen, ist **nicht geprüft** (sie sind „unquantized“).
- **Vorlage und Tokenizer:** Die Erweiterung behandelt `jinja_chat_template_override`; die Einbettung des Tokenizers in die `.litertlm`-Datei ist im gelesenen Teil nicht belegt.
- Weitere Repositories: `ai-edge-quantizer` (Apache-2.0, letzter Push 02.11.2026), `LiteRT-LM` (Apache-2.0, 14.12.2026). llama.cpp wird über die eigene gepinnte Revision 8387d233 geführt; Neuerungen seitdem sind nicht geprüft und nicht übernommen.

**Folge:** Ein eigener LiteRT-Export mit int4-Gewichten, externem Einbetter und Prüfpunkten aus demselben Ausgang wie die GGUF-Datei ist **technisch plausibel**, aber eine **Modellableitung**: ohne ausdrückliche Freigabe des Eigentümers wird nichts exportiert (Freeze bis 31.12.2026). Vorbereitet ist nur der Plan unten.

## Trennung der Wirkungen (Plan)

| Wirkung | Was hält gleich, was ändert sich | Messung | Stand |
|---|---|---|---|
| Tokenizer | gleiche Texte | `tools/tokenizer_parity.py` (Token-Kennungen beider Container) | läuft |
| Sampling | beide greedy, Samen 1, Thinking aus | Prüfung im Läufer (`temperature 0`, `seed 1`) | gleich gesetzt; Wiederholbarkeit der Antworten über 4 Wiederholungen belegt (gleiche Tokenzahlen je Zug) |
| Chat-Vorlage | llama.cpp: Vorlage der GGUF-Datei mit `--jinja`; LiteRT-LM: Vorlage des Behälters | Wiedergabe der gerenderten Eingabe beider Seiten für feste Unterhaltungen | offen (die Python-Schnittstelle gibt die gerenderte Eingabe nicht her) |
| Quantisierung innerhalb von llama.cpp | gleiche Engine, Googles Q4_0-Datei gegen die eigene `q40-ple-q3` | gleiche Suiten mit beiden Dateien | offen: Googles GGUF hat den Produktstartweg nicht durchlaufen |
| Engine | gleiches Gewichtsformat in beiden Engines | nur mit eigenem LiteRT-Export aus denselben Ausgangsgewichten | gesperrt bis zur Freigabe |
| Gewichte | gleiche Engine, gleicher Behälter, andere Ausgangsgewichte | nicht geplant (Freeze) | – |

Solange der Export fehlt, bleibt jede Qualitätsabweichung zwischen llama.cpp und LiteRT-LM eine Summe aus Engine, Behälter, Quantisierung und Vorlage, ohne belegte Zerlegung.

## Empfehlung (14.12.2026): kein Wechsel; LiteRT-LM bleibt Kandidat

Die Entscheidungsregeln (Geschwindigkeit, Speicher, Qualität, Safety, strukturierte Ausgabe, Lebenszyklus, Zielhardware, Freigabe und Abnahme) sind **nicht alle erfüllt**:

| Regel | Stand |
|---|---|
| Geschwindigkeitsvorteil belastbar | belegt auf Cloud-VMs, E2B 1,24 bis 1,8-fach, E4B 1,45-fach; Zielhardware fehlt |
| Speicherbudget | PSS unter dem Budget und unter llama.cpp; Verhalten unter Speicherdruck und Windows E4B (Herstellerzahl 9372 MB) offen |
| volle Business-Qualität | E4B: gleich oder besser als llama.cpp; E2B: 3 bis 5 Fälle niedriger (Behälter-/Quantisierungseffekt nicht getrennt), **Gleichwertigkeit nicht nachgewiesen** |
| Safety-Tore | E2B 116/116 beide Mengen (Gegenseite llama.cpp läuft), E4B 114/116 und 115/116 gegen llama.cpp 110/116 und 113/116, 0 kritisch |
| strukturierte Werkzeugausgabe | im Prozess belegt (Regex, JSON-Schema über LLGuidance), der `serve`-Weg nicht belegt; formale Gültigkeit ist keine fachliche Richtigkeit |
| Produktlebenszyklus | Start, Beenden, Isolation belegt auf x86; Dauerbetrieb, Absturzbehandlung im Produktweg, Windows, macOS, ARM mit den neuen Aufgaben offen |
| Zielhardware | nicht gemessen |
| Eigentümerfreigabe, unabhängige Abnahme | liegen nicht vor |

Weiter zu prüfen, in dieser Reihenfolge: (1) E4B Safety gegen llama.cpp auf demselben Stand, (2) Qualität bei gleichem Gewichtsformat (eigener LiteRT-Export, Machbarkeit oben) oder gleicher Quantisierung, damit Engine und Format getrennt werden, (3) Speicher unter Gruppengrenze und Speicherdruck, (4) Dauerbetrieb, (5) Windows, macOS, ARM. llama.cpp mit `-lm none` bleibt Referenz und Rückfall; es gibt keine Änderung der Registry-Schwellen.


## E-131 Ergebnis und Abschluss der LiteRT-Prüfung (Lauf 49466242015, 15.12.2026)

**Frage:** Schließt ein eigener LiteRT-Behälter mit gemischter Präzision (int4 blockweise 32 mit OCTAV, int8 für die Per-Layer-Schichten) den Abstand zu llama.cpp bei gleicher Gewichtsgüte? **Antwort: nein.** Paarmessung auf derselben VM (zwei Läufe je Zustand, kalt und warm, PSS von außen):

| Engine und Datei | Decode Zug 1 | PSS-Spitze | Größe der Datei |
|---|---:|---:|---:|
| llama.cpp, eigene GGUF q40-ple-q3 (-lm none) | 14,4 bis 14,7 tok/s | 2507 MB | 2,43 GB |
| LiteRT-LM, eigener Export Mischrezept | 8,0 tok/s | 4165 MB | 3,02 GB |
| LiteRT-LM, Googles Behälter | 27,5 tok/s | 1454 MB | unter 2,7 GB (Grenze des Abrufs; Größe hier nicht eigens gemessen) |

Die Tempoangaben von llama.cpp schwanken mit der VM (17 bis 18 tok/s in früheren Läufen, 14,4 bis 14,7 hier); der Befund hängt nicht daran. Qualität des eigenen Exports: clean 30/30, human 57/57, dach 10/10, mehrdeutig 42/42, Safety 115/116 in beiden Mengen, 0 kritisch, Tokenizer 14/14 gleich, Perplexität 14,83 gegen 16,33 bei Googles Behälter (nur untereinander vergleichbar). Ein Wiederholungsexport wurde für das Mischrezept nicht gefahren. Der Pfad „direkt“ ist jetzt gemessen (66/78 und 63/78, schlechter als „chat“ 73/78 und 68/78).

**Schluss:** Der Geschwindigkeits- und Speichervorteil von LiteRT-LM gehört zu Googles Gewichtsbehälter (fremde Quantisierung mit int2/int4/int8-Mix, 0,78 GB je Token gegen 1,41 GB der eigenen GGUF), nicht zur Engine. Mit eigener Gewichtsgüte ist LiteRT-LM bei beiden getesteten Rezepten langsamer und größer. Das ist der belastbare Gesamtvorteil, der für einen Wechsel fehlt. **Entscheidung (Eigentümer 15.12.2026): bei llama.cpp bleiben, Googles Behälter nicht übernehmen, Edge und Professional bleiben eingefroren, keine weiteren ressourcenintensiven LiteRT-Experimente ohne Zustimmung.** LiteRT-LM bleibt eine zukünftige Option (neue Konvertierer, ein eigener Behälter mit gemischten 2-/4-/8-Bit-Schichten wäre ein eigenes Vorhaben); die Messung auf realer Büro-Hardware bleibt eine offene Validierung, die diese Entscheidung nicht ersetzt.
