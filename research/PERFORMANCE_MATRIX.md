# Leistungsmatrix: Beschleunigung der lokalen KI (nur CPU)

Stand 09.12.2026. Jede Zeile nennt Messwert, Quelle (Lauf) und Status: **implementiert**, **gemessen** (Cloud-Messung auf einer GitHub-VM, keine Zielhardware), **qualifiziert** (mit bestandener Qualitätsprüfung), **geschätzt**, **offen**. Gezählt werden nur vom Modell erzeugte Tokens (die Zahl des Servers). Cloud-Läufer streuen um 25 bis 37 Prozent; Vergleiche gelten nur innerhalb einer Maschine (ABBA). Die Freigaberegel bleibt: mindestens 30 Decode-Tokens pro Sekunde auf der Zielhardware, Qualität unverändert; **50 Tokens pro Sekunde sind Entwicklungsziel, nicht erreicht**.

## Stand gegen das Ziel (Erzeugung, eigene Dateien q40-ple-q3, `llama-bench`, nur CPU, Lauf 48370893088)

| Plattform (Cloud-VM, 4 vCPU) | STREAM Triad | E2B 1 / 2 / 4 Threads (tok/s) | E4B 1 / 2 / 4 Threads (tok/s) | Befund |
|---|---|---|---|---|
| x86-64, AMD EPYC 7763 | 30,8 GB/s (1 Thread), 38,1 GB/s (4) | 9,1 / 17,0 / 18,9 | 4,78 / 8,53 / 8,89 | ab 2 Threads kein Gewinn: Speicher begrenzt (rund 2 GB je Token bei 38 GB/s) |
| ARM64, Neoverse N2 | 31,3 GB/s (1 Thread), 112,9 GB/s (4) | 6,7 / 11,9 / 21,0 | 3,39 / 6,21 / 11,1 | fast linear mit den Threads trotz 113 GB/s: Rechenleistung je Kern begrenzt |
| Apple Silicon, Apple M1 (virtuell, 3 Kerne, 7 GB, macos-26, nur CPU, Lauf 48384341057) | nicht gemessen | 16,0 / 24,0 / 27,1 (1 / 2 / 3 Threads); 4 Threads auf 3 Kernen brechen auf 0,55 ein (Überbelegung) | 7,6 / 13,3 / 13,9 | bester Messwert bisher: 27,1 tok/s mit nur 3 Kernen, aber keine Büro-Zielhardware; je Kern doppelt so schnell wie x86 und ARM-Neoverse |
| x86-64, Intel Xeon 6975P-C (ubuntu-24.04, Lauf 48384341057, anderer Läufer als oben) | nicht gemessen | 7,5 / 12,2 / 14,8 | 3,9 / 6,6 / 7,7 | der Läufer wechselt die CPU von Lauf zu Lauf: Werte nur innerhalb eines Laufs vergleichbar |
| x86-64, Intel Core i7-8700B (macos-26-intel, Büro-CPU von 2018, 4 Kerne, Lauf 48384341057) | nicht gemessen | 4,75 / 7,9 / 4,6 (1 / 2 / 4 Threads) | 2,4 / 3,8 / 5,4 | der 4-Thread-Wert von E2B bricht ein (Nachbarn auf dem Wirt); ein Einzellauf, Wiederholung nötig |

Der Apple-M1-Wert (27,1 tok/s mit 3 Kernen und rund 68 GB/s Speicherbandbreite laut Hersteller) ist die Messung, die dem Ziel am nächsten kommt; eine Hochrechnung auf M-Pro/Max (mehr Kerne, 200 bis 400 GB/s) ist nur eine Schätzung, nicht gemessen. Entscheid vom 08.12.2026: Vyvy wird nicht für Apple Silicon entwickelt, sondern für günstige Büro-Hardware.

Rechnung (keine Messung): bei der ARM-Skalierung wären für 50 tok/s mit E2B rund zehn Kerne dieser Klasse nötig; auf x86 mit 38 GB/s ist die Grenze bei etwa 19 tok/s erreicht und nur mit deutlich höherer Bandbreite überwindbar. Fremdmessung (nicht von uns): Gemma 4 E2B Q4_0 auf einem Ryzen 5 7530U, 6 Threads, llama.cpp: 25,7 tok/s (AMD-Community-Beitrag, siehe Quellen im Bericht).

## Engines auf derselben VM (Lauf 48403398142, LOKAL REPRODUZIERT; E2B, nur CPU, Decode in tok/s, 4 Threads)

Jede Zeile ist eine eigene VM, auf der beide Engines nacheinander liefen (Wiederholung 5 bei llama.cpp, 3 bei LiteRT-LM). Die Läufer bekommen von Lauf zu Lauf eine andere CPU: nur Vergleiche innerhalb einer Zeile gelten. Die Dateien sind zwei Behälter derselben QAT-int4-Basis (Google-GGUF, eigene `q40-ple-q3`, Google-`.litertlm`), ein Vergleich der Engines, keine Qualitätsaussage zur LiteRT-Datei.

| VM (4 vCPU, 2 echte Kerne bei x86) | STREAM Triad (4 Threads) | llama.cpp offizielle Q4_0 | llama.cpp eigene Datei | LiteRT-LM | LiteRT-LM gegen llama.cpp | Prefill llama.cpp / LiteRT-LM |
|---|---:|---:|---:|---:|---:|---:|
| Intel Xeon 6975P-C | 35,3 GB/s | 17,9 | 17,8 | 28,0 | 1,57 | 438 / 372 |
| Intel Xeon Platinum 8370C | 29,2 GB/s | 14,1 | 14,0 | 17,5 | 1,24 | 180 / 269 |
| AMD EPYC 9V45 (Zen 5) | 46,5 GB/s | 24,5 | 24,3 | 40,3 bis 41,2 (2 Threads: 41,8) | 1,65 | 382 / 590 |
| ARM Neoverse V3 (4 echte Kerne) | 154,4 GB/s | 22,3 | 20,9 | 28,3 | 1,27 | 121 / 244 |

Befunde: (1) Die eigene Datei decodiert gleich schnell wie Googles offizielle Q4_0-Datei (innerhalb von 1 bis 6 %): die Eigenquantisierung kostet kein Tempo. (2) LiteRT-LM decodiert 1,24- bis 1,65-mal schneller als llama.cpp bei demselben Modell und nur 2 echten Kernen. Der Höchstwert 41,8 tok/s auf dem Zen-5-Läufer liegt bei etwa 85 bis 100 % der gemessenen Bandbreite der VM: die Kernel nutzen den Speicher fast vollständig, weiteres Tempo kommt dann nur aus weniger Bytes je Token oder mehr Tokens je Lesevorgang (Spekulation). (3) Hochrechnung (HYPOTHESE, nicht gemessen): auf Zweikanal-DDR5 (rund 90 GB/s Spitze) reichen die Kernel für 50 tok/s und mehr; auf Zweikanal-DDR4-3200 liegt die Grenze bei etwa 39 tok/s ohne und, mit einem Spekulationsgewinn von 1,15 (Herstellerangabe auf einem Telefon), bei etwa 45. (4) Beim Prefill gewinnt LiteRT-LM auf drei von vier VMs (Faktor 1,5 bis 2), llama.cpp auf dem Xeon 6975P-C.

## Spekulative Dekodierung nach Aufgabenart (native LiteRT-LM-Schnittstelle, echte deutsche Bürotexte, LOKAL REPRODUZIERT)

Lauf 48489125194 (`litert-native.yml`, `tools/benchmark/litert_native_probe.py`), E2B-`.litertlm`, 4 Threads, Greedy, je Aufgabe ein Lauf; Rate = erzeugte Tokens nach dem ersten Stück ÷ Zeit nach dem ersten Stück (Tokens nach dem Tokenizer der Engine). Spekulation und Basis laufen auf derselben VM nacheinander. Ein Lauf je Aufgabe: Streuung nicht ausgewiesen, nur die Richtung gilt.

| Aufgabe (Tokens) | x86 EPYC 9V74: aus | an | adaptiv | ARM Neoverse V3: aus | an | adaptiv |
|---|---:|---:|---:|---:|---:|---:|
| E-Mail-Antwort (145 / 396) | 28,9 | 27,3 (−6 %) | 28,3 (−2 %) | 29,4 | 25,2 (−14 %) | 27,7 (−6 %) |
| Zusammenfassen (80 / 76) | 29,0 | 35,5 (+22 %) | 35,4 (+22 %) | 29,6 | 31,6 (+7 %) | 31,5 (+7 %) |
| Umschreiben (347 / 305) | 28,6 | 28,5 (±0 %) | 29,6 (+3 %) | 29,5 | 26,0 (−12 %) | 27,4 (−7 %) |
| Extraktion (63 / 63) | 28,9 | 40,0 (+38 %) | 40,2 (+39 %) | 29,4 | 37,7 (+28 %) | 37,7 (+28 %) |
| Code (1191 / 1161) | 28,7 | 30,7 (+7 %) | 29,5 (+3 %) | 29,5 | 30,4 (+3 %) | 30,7 (+4 %) |

Befund: Spekulation hilft dort, wo die Ausgabe Teile der Eingabe wiederholt (Extraktion +28 bis +39 %, Zusammenfassung +7 bis +22 %) und kostet bei freier Erzeugung (E-Mail-Antwort, Umschreiben) bis 14 %. Der Modus „adaptiv“ mildert die Verluste (−2 bis −7 %), beseitigt sie nicht. Höchste gemessene Rate: 40,2 tok/s bei Extraktion; die rohe Erzeugung ohne Spekulation liegt auf beiden VMs bei 28,6 bis 29,6 tok/s. Auf diesen VMs mit 2 echten Kernen (x86) ist das nicht bandbreitenbegrenzt; ob die Gewinne auf Büro-PCs mit 6 echten Kernen größer ausfallen, ist offen. Die native Schnittstelle erreicht die Rate der Kommandozeile (28 bis 29 tok/s); Abbruch eines Streams funktioniert (erstes Stück nach 0,44 bis 0,50 s).

## Maßnahmen

| Optimierung | Ausgangswert | Neuer Messwert | Verbesserung | RAM | Qualität | Sicherheit | Status |
|---|---|---|---|---|---|---|---|
| Deterministischer Schnellweg (Termine, überfällige Aufgaben, Stunden, Mail zusammenfassen oder beantworten) | jede Anfrage ruft das Modell zur Routenwahl (rund 60 % der Modellzeit) | 14 bis 39 % der Routen ohne Modellaufruf (clean 23 %, human 38,6 %, dach 30 %, lab 14,2 %), 0 Abweichungen vom Ideal | entfallene Aufrufe, Zeit je Anfrage ohne Modell rund 0 s | unverändert | 97/97 erhalten; E2B Lab 159/160, E4B Lab 160/160 | alle Engine-Prüfungen nach der Route laufen unverändert | implementiert, qualifiziert, Standard an (Abschalter `VYVY_FAST=0`) |
| Kompakte Routenzeile statt JSON (`werkzeug\|angabe`, Grammatik) | 352 bis 363 Modell-Tokens für 12 Beispielanfragen | 89 bis 94 Tokens (E2B 94, E4B 89) | −73 bis −75 % Tokens | unverändert | Route-Probe 12/12 (E2B und E4B); Clean E2B 30/30, E4B 29/30; Qualifikation mit Human, DACH, Lab läuft (E2B zuletzt Lab 144/160, Ursachen behoben, Wiederholung offen) | Berechtigungs- und Kennungsprüfung unverändert; Kennungen nur aus dem Katalog | implementiert, **nicht freigegeben**, Standard aus (`VYVY_COMPACT_ROUTE`) |
| Gesamtzeit der Clean-Suite E2B mit kompakter Route | 79,0 s (Mainline, JSON-Route, Lauf 48360439520) | 58,0 s (Lauf 48368851404) | −27 % (Einzellauf, Streuung der VM 25 bis 37 %) | – | Clean 30/30 | – | gemessen, nicht abgesichert |
| Spekulatives Dekodieren, Gemma-Assistent (MTP), E4B | 8,89 tok/s | 8,62 tok/s (mtp1, Annahme 0,838) | −3 % | +275 MB (6489 → 6763 MB) | – | – | gemessen: kein Gewinn auf 2 Kernen, nicht übernommen (Lauf 48366531587) |
| Spekulation mit N-Gramm-Verfahren | – | kein Gewinn auf 4 Kernen | – | – | – | – | gemessen (früherer Lauf), Standard aus; adaptive Entscheidung `perf_engine.decide_speculation` |
| Rechenkern ik_llama.cpp statt llama.cpp, E4B (`llama-bench`, ABBA) | 8,59 tok/s Erzeugung, 34,9 tok/s Prompt (4 Threads) | 8,89 tok/s Erzeugung, 43,6 tok/s Prompt | Erzeugung −5,8 / −12,1 / +3,6 % (1 / 2 / 4 Threads), Prompt +29,5 / +29,1 / +25,0 % | – | – | – | gemessen (Lauf 48366504586): Erzeugung im Rauschen, Prompt-Lesen schneller; als Erzeugungshebel verworfen, für lange Prompts offen |
| ik_llama.cpp im Produktstartweg (E2B, Clean-Suite) | 21,8 tok/s Erzeugung, 79,0 s (Lauf 48360439520) | 24,7 tok/s, 60,5 s (Lauf 48368488101) | +13 % / −23 % Zeit | 2780 MB PSS | Clean 30/30 | – | gemessen, Einzellauf; der Gewinn stammt voraussichtlich aus dem Prompt-Lesen und Cache-Verhalten, nicht aus der Erzeugung |
| Speicher je Token (Bytes) | E2B rund 2 GB je Token (Rechnung aus 38 GB/s und 18,9 tok/s) | – | – | – | – | – | geschätzt; tiefere Quantisierung ändert die eingefrorene Modellbasis und braucht Genehmigung |
| Thread-Zahl = physische Kerne | 12 Threads auf 6 Kernen (Fremdmessung): 21,4 tok/s | 6 Threads: 25,7 tok/s | +20 % | – | – | – | Fremdmessung; im Produkt wählt `operating_profile.autotune` nur qualifizierte Werte |
| `-np 1` (ein Slot, keine Prompt-Zustände zwischen Personen) | – | – | – | gesenkt | – | Isolationsmaßnahme (FC-027/028) | implementiert, Standard in allen Profilen |
| Build-Cache mit Herkunftsnachweis | Bau bei jedem Lauf | Treffer nur bei gleichem Commit, Toolchain, Betriebssystem, Flags | Wartezeit gespart | – | – | binäre Prüfsumme im Nachweis | implementiert |
| Weight-Repacking, Kernel-Optimierung (AVX2, VNNI, NEON/SDOT), adaptive Leistungs-Engine, Backends (LiteRT-LM, OpenVINO, geistlib) | – | – | – | – | – | – | offen; Messplattform: `compute-matrix.yml` und Kaggle (siehe Zero-Cost-Politik) |

## Nächste Optimierungen (Reihenfolge nach erwartetem Wert)

1. Kompakte Route freigeben: Qualifikation mit dem behobenen Prompt (E2B und E4B) abwarten; nur bei 97/97 und Lab auf altem Stand Standard an.
2. Plattformleiter vervollständigen (Apple Silicon, Intel-Mac, später Windows) über `compute-matrix.yml`, danach die Kernel-Frage je Architektur (ARM: Rechenleistung je Kern, x86: Bandbreite).
3. Weitere Anfragen ohne Modellaufruf (Schnellweg ausbauen), nur mit belegter Null-Abweichung.
4. Spekulation erneut auf einer CPU mit mehr als 4 Kernen messen (Kaggle: 4 Kerne, 30 GB RAM), bevor sie endgültig verworfen wird.
5. Repacking und Kernel (ik_llama-Kerne für Q4_0 übernehmen, Ergebnisgleichheit mit festem Seed prüfen).
