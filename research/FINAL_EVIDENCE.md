# Abschlussnachweis Mission 50 (Zwischenstand 10.12.2026)

**Das Ziel (mindestens 50 echte Decode-Tokens pro Sekunde auf günstiger x86-Büro-Hardware, nur CPU, auf E2B/E4B selbst) ist nicht erreicht und auf Referenzprofil A bis C mit den geprüften Engines nach Rechnung auch nicht erreichbar.** Es wird nicht abgeschwächt. Die messbare Grenze, die alternativen Wege und die Entscheidungen des Auftraggebers stehen unten. Kennzeichnung wie in `research/VERIFIED_IMPLEMENTATIONS.md`.

## 1. Die physikalische Grenze (LOKAL REPRODUZIERT und gerechnet)

- **Gelesene Bytes je Token:** E2B 1.406.945.174 (58 % der Datei von 2,42 GB), E4B 2.827.011.764 (70 % von 4,04 GB). Die Per-Layer-Embedding-Tabelle (1,0 bzw. 1,2 GB) wird nur mit einer Zeile je Token gelesen, die Ausgabeschicht (Token-Einbettung) in voller Größe. Werkzeug: `tools/benchmark/active_bytes.py`; Lauf 48396765562 (`phase1-baseline.yml`), Eingabedateien `q40-ple-q3.gguf` (E2B SHA-256 `eef9da96…`, E4B `46257f3d…`).
- **Effektive Bandbreite beim Decode:** x86 (Xeon 6975P-C, 2 echte Kerne): 20,1 GB/s (E2B) und 21,3 GB/s (E4B) bei 4 Threads, STREAM Triad 34,9 GB/s, also 58 bis 61 %. ARM (Neoverse N2, 4 echte Kerne): 29,4 und 31,0 GB/s bei STREAM 111,7 GB/s, also 26 bis 28 % (rechengebunden).
- **Budget je Referenzprofil** (`tools/benchmark/bandwidth_budget.py`, Rechnung, Annahme 65 % erreichter Anteil): bei 100 % der theoretischen Bandbreite höchstens E2B 13,6 (A, ein Kanal) / 27,3 (A, zwei Kanäle) / 30,3 (B) / 36,4 tok/s (C); E4B 6,8 / 13,6 / 15,1 / 18,1. 50 tok/s verlangen mindestens 2,1 (C, E2B) bis 5,6 (A, E2B, ein Kanal) Tokens je Lesevorgang der Gewichte. Auf Zweikanal-DDR5 (rund 90 GB/s) wäre die Grenze für E2B rund 64 tok/s (HYPOTHESE, nicht gemessen).

## 2. Bester Messwert und Vergleich auf derselben VM

| Aussage | Wert | Beleg |
|---|---|---|
| Bester Decode E2B, nur CPU | 41,8 tok/s (LiteRT-LM, 2 Threads, AMD EPYC 9V45, 2 echte Kerne) | Lauf 48403398142 (`same-vm-engines.yml`), Messartefakt `same-vm-x86-3` |
| llama.cpp auf derselben VM, eigene Datei / offizielle Q4_0 | 24,3 / 24,5 tok/s (4 Threads) | dasselbe Artefakt, Befehl `llama-bench -ngl 0 -p 0 -n 128 -t 1,2,4 -r 5` (Commit `8387d233`) |
| Faktor LiteRT-LM gegen llama.cpp | 1,24 bis 1,65 auf vier VMs (Xeon 6975P-C, Xeon 8370C, EPYC 9V45, Neoverse V3) | dieselbe Messung |
| Eigene Quantisierung gegen Googles Q4_0 | gleich schnell (innerhalb 1 bis 6 %) | dieselbe Messung |

Lizenzen: llama.cpp MIT; LiteRT-LM Apache-2.0 (Code und Modelldatei); Gemma 4 Apache-2.0 laut Hugging-Face-Metadaten. Einschränkung: Cloud-VM, 2 echte Kerne bei x86, wechselnde CPU; keine physische Büro-Referenzhardware verfügbar.

## 3. Qualität der reproduzierten Alternativen

Siehe `research/QUALITY_GATES.md`. Kurz: LiteRT-LM als Schreib-Engine (llama.cpp routet) clean 30/30, human 56 bis 57/57, dach 10/10, lab 159/160, keine kritischen Fehler; die kompakte Route spart 73 bis 75 % der Routing-Tokens und liegt auf E2B und E4B bis auf einen Fall (L21) auf dem Stand der Tore. **Keine der beiden ist freigegeben:** Standard bleibt `VYVY_COMPACT_ROUTE=0`, kein Engine-Wechsel ohne Entscheidung.

## 4. Menschenbudget (HYPOTHESE, `tools/benchmark/human_latency.py`)

Nachschlagen, Schreiben und Rückfrage werden getrennt gegen Budgets geprüft (siehe `docs/performance-strategy.md`). Beim Schreiben bestimmt der Prefill das erste Wort (2,07 s auf dem 2-Kern-Läufer, Budget 1,5 s); der Strom (14 tok/s) liegt schon über der Lesegeschwindigkeit. Mit LiteRT-LM als Schreibmodell: Nachschlagen Median 0,55 s, p95 2,5 s; Schreiben gesamt Median 2,5 s (EPYC-VM).

## 5. Nicht erreicht oder nicht reproduziert

Feinabgestimmter kleiner Router (Training braucht GPU-Zugang; Kaggle-Zugangsdaten fehlen im Repository, Colab-Notebook `research/notebooks/colab_router_train.ipynb` ist vorbereitet); FunctionGemma (Lizenzbestätigung); E2B-AVX2-Engine (Lauf 48400951083 hing im eigenen Benchmark, nicht reproduziert); T-MAC (TVM-Bau, x86-Nutzen nicht belegt); Spekulation auf bandbreitenbegrenzter Hardware (braucht 6 echte Kerne an DDR4/DDR5: Community-Messung).

## 6. Entscheidungen des Auftraggebers

1. Engine-Wechsel zu LiteRT-LM als Schreib-Engine (Googles Behälter statt der eigenen Datei, keine Zustandsfreigabe, keine Grammatik) oder Verbleib bei llama.cpp.
2. Ob 50 tok/s für Zweikanal-DDR5-Büro-PCs gilt (HYPOTHESE: erreichbar) oder weiter für Profil A bis C (nach Rechnung ausgeschlossen, solange ein Lesevorgang einen Token liefert).
3. Router-Training: Kaggle-Zugangsdaten als Secrets hinterlegen oder das Colab-Notebook starten.
4. Lizenzen: LFM Open License (Umsatzgrenze 10 Mio. USD) und Gemma-Bedingungen für FunctionGemma.
5. Eine echte Büro-PC-Messung (Community-Paket) oder Hardware, auf der Spekulation geprüft werden kann.
