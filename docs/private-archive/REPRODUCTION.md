# Neuerzeugung der eigenen Modelldateien (gemessen am 11.12.2026)

Die zwei eigenen Dateien der Betriebsprofile sind aus aufgezeichneten Eingaben **byte-genau** neu erzeugbar. Das ist die Absicherung, solange die Artefakte nur 7 Tage in den Läufen liegen (Ablauf 16.12.2026, 02:29 UTC beziehungsweise 05:46 UTC) und das private Archiv des Eigentümers noch fehlt.

| Profil | Datei | SHA-256 (Profil, Original und Neuerzeugung gleich) | Original-Lauf | Neuerzeugung |
|---|---|---|---|---|
| edge-4gb/main | q40-ple-q3.gguf (2.432.011.808 Bytes) | `eef9da96598c616ab545275160c86ecf62c50180cfb77fac9da5433eca3648d2` | 48203573862 | 48819976549 |
| professional-8gb/main | q40-ple-q3.gguf (4.053.936.032 Bytes) | `46257f3d51cb6e693328210e4ad68cb98efad2670a351cba7f978f836e40038b` | 48224502178 | 48827873996 |

## Aufruf (Cloud, kostenfrei, kein `keep`: die Datei wird nicht als Artefakt veröffentlicht, die SHA-256 steht im Ergebnis)

Arbeitsablauf `vyvy-quantize.yml` im Reiter Actions von Hand starten, mit diesen Eingaben (alle anderen unverändert lassen):

| Eingabe | Edge (E2B) | Professional (E4B) |
|---|---|---|
| original | `gemma-4-e2b-it-qat-unquantized` | `gemma-4-e4b-it-qat-unquantized` |
| recipes | `q40-ple-q3` | `q40-ple-q3` |
| control | leer | leer |
| runtime_commit | `8387d233a5c1024f236c53ce6d9dea8087deb535` | `8387d233a5c1024f236c53ce6d9dea8087deb535` |
| imatrix_chunks | 60 | 60 |
| kld_chunks | 4 | 4 |

Das Ergebnis steht im Artefakt `vyvy-quant-results`, Datei `results/sha-q40-ple-q3.txt`. Prüfung: Vergleich mit der SHA-256 aus `core/operating_profiles.json`.

## Voraussetzungen, die erreichbar bleiben müssen

- Original bei der aufgezeichneten Revision (`research/provenance/<original>.json`, Hugging Face).
- llama.cpp bei Commit `8387d233a5c1024f236c53ce6d9dea8087deb535`.
- Die deutschen Kalibrierungstexte (SHA-256 `dafbb440414076c5c69a4794efa1f8e77916a5a0ee895ebc429aa2a33ec08e25`, Datei `calib-all.txt`); `tools/fetch_german_texts.py` holt sie aus dem Netz.
- Das Paket `transformers` ist nur als Bereich festgelegt (`>=5.5,<6`).

## Grenzen (nicht belegt)

- Je ein Wiederholungslauf, einige Tage nach dem ersten. Ob die Bytes auch nach Wochen, mit anderem Runner-Abbild oder neuerer `transformers`-Unterversion gleich bleiben, ist unbekannt.
- Sind die Kalibrierungstexte im Netz später geändert, ändert sich die Wichtigkeitsmatrix und damit die Datei. Die Prüfsumme der Texte steht oben; ein Unterschied wäre sichtbar.
- Das ersetzt die zweite Sicherung nicht: das **private Archiv** (`README.md` in diesem Ordner) bleibt offen und braucht drei Handgriffe des Eigentümers in dessen GitHub-Konto.
