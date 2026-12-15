# Gesicherte Nachweise vor Artefaktablauf (15.12.2026)

Auftrag des Produkt-Auditors (15.12.2026): dauerhaft gebrauchte Sicherheits-, Release- und Prüfnachweise werden vor dem Ablauf der Actions-Artefakte in die Nachweisablage kopiert; nichts wird gelöscht, kein neues Werkzeug, kein Schlüssel. Gesichert sind nur Nachweisdateien (Berichte, Messergebnisse, Fallergebnisse in JSON, Protokolle) der **maßgeblichen Läufe**, auf die `core/operating_profiles.json`, `core/release_readiness.json` und `research/DECISIONS.md` verweisen. Ausgelassen: Gewichte, Programme, Dateien über 1,5 MB, Wichtungsmatrizen (`.gguf`). Vor dem Kopieren wurden alle Textdateien auf Zugangsdaten und Partnerbezug geprüft (0 Funde); enthaltene Adressen sind erfundene Testdaten (beispiel.de, x.de, y.de).

| Lauf | Artefakt | Dateien | Bedeutung |
|---|---|---:|---|
| 48108884781 | model-qualify | 28 | Qualifikation eines Modells über den Produktweg |
| 48109080918 | model-qualify | 21 | Qualifikation eines Modells über den Produktweg |
| 48166097758 | model-qualify | 18 | Qualifikation eines Modells über den Produktweg |
| 48203573862 | vyvy-quant-results | 47 | Messzahlen der Quantisierung oder des Nachbaus (ohne Dateien) |
| 48224502178 | vyvy-quant-results | 41 | Messzahlen der Quantisierung oder des Nachbaus (ohne Dateien) |
| 48239859800 | model-qualify | 18 | Qualifikation eines Modells über den Produktweg |
| 48246938362 | model-qualify | 18 | Qualifikation eines Modells über den Produktweg |
| 48275816081 | product-check | 2 | Produktstartweg-Prüfbericht (Speicher, Suiten, Absturz und Hänger) |
| 48280020274 | product-check | 2 | Produktstartweg-Prüfbericht (Speicher, Suiten, Absturz und Hänger) |
| 48283013204 | product-check | 2 | Produktstartweg-Prüfbericht (Speicher, Suiten, Absturz und Hänger) |
| 48288475411 | model-qualify | 9 | Qualifikation eines Modells über den Produktweg |
| 48288482271 | model-qualify | 9 | Qualifikation eines Modells über den Produktweg |
| 48299734991 | product-check | 2 | Produktstartweg-Prüfbericht (Speicher, Suiten, Absturz und Hänger) |
| 48333560646 | product-check | 3 | Produktstartweg-Prüfbericht (Speicher, Suiten, Absturz und Hänger) |
| 48339193368 | product-check | 3 | Produktstartweg-Prüfbericht (Speicher, Suiten, Absturz und Hänger) |
| 48819976549 | vyvy-quant-results | 22 | Messzahlen der Quantisierung oder des Nachbaus (ohne Dateien) |
| 48827873996 | vyvy-quant-results | 22 | Messzahlen der Quantisierung oder des Nachbaus (ohne Dateien) |
| 49086849592 | product-check | 4 | Produktstartweg-Prüfbericht (Speicher, Suiten, Absturz und Hänger) |
| 49086852940 | product-check | 4 | Produktstartweg-Prüfbericht (Speicher, Suiten, Absturz und Hänger) |
| 49107887645 | product-check | 5 | Produktstartweg-Prüfbericht (Speicher, Suiten, Absturz und Hänger) |
| 49111149860 | product-check | 5 | Produktstartweg-Prüfbericht (Speicher, Suiten, Absturz und Hänger) |
| 49114387803 | product-check | 5 | Produktstartweg-Prüfbericht (Speicher, Suiten, Absturz und Hänger) |
| 49513188879 | gguf-analysis | 2 | Nachbau der eingefrorenen Datei, Tensortabelle |
| 49527896844 | gguf-analysis | 5 | Nachbau der eingefrorenen Datei, Tensortabelle |
| 49531843549 | gguf-analysis | 5 | Nachbau der eingefrorenen Datei, Tensortabelle |
| 49533687019 | product-check | 3 | Produktstartweg-Prüfbericht (Speicher, Suiten, Absturz und Hänger) |
| 49535542914 | gguf-analysis | 5 | Nachbau der eingefrorenen Datei, Tensortabelle |
| 49540514600 | product-check | 6 | Produktstartweg-Prüfbericht (Speicher, Suiten, Absturz und Hänger) |
| 49552971160 | product-check | 5 | Produktstartweg-Prüfbericht (Speicher, Suiten, Absturz und Hänger) |

Ausgelassen wegen Größe oder Typ:
- 48203573862-vyvy-quant-results/results/imatrix-de.gguf (5644768 Byte)
- 48224502178-vyvy-quant-results/results/imatrix-de.gguf (8868288 Byte)
- 48819976549-vyvy-quant-results/results/imatrix-de.gguf (5644768 Byte)
- 48827873996-vyvy-quant-results/results/imatrix-de.gguf (8868288 Byte)
