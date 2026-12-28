# Ordnersuche: Suchwörter vom Modell gegen kleines Embedding-Modell (28.12.2026)

Lauf 52248160730 (GitHub, Stand `1807e2ab`) [Cloud]. Werkzeug `tools/live/ordnersuche_hybrid.py`, Satz `research/acceptance/pruefstand/ordnersuche_frisch.json`: 48 erfundene Unterlagen, 120 Fragen, vor der ersten Messung festgelegt, ebenso die Auswahlregel.

## Ergebnis (Hälfte „messung“, 61 Fragen, „verfehlt“ = nötige Zeile nicht unter den Zeichen ans Modell)

| Verfahren | 7.000 Zeichen | 3.000 Zeichen | Zusatz-Zeit je Frage | Zusatz-Speicher, Spitze / fest |
|---|---|---|---|---|
| Nur Wortstücke | 11 (18 %) | 15 (25 %) | 0 s | 0 |
| Suchwörter Qwen3.5-4B | 8 (13 %) | 15 (25 %) | 9,0 s | 0 (Modell geladen) |
| Suchwörter Gemma 4 12B | 7 (11 %) | 10 (16 %) | 43,6 s | 0 (Modell geladen) |
| Wortstücke + Granite 97M | 6 (10 %) | 11 (18 %) | 0,01 s | 235 / 116 MiB |
| Wortstücke + EmbeddingGemma 2 | 4 (7 %) | 8 (13 %) | 0,06 s | 467 / 167 MiB |

- **Auswahlregel und Speichergrenze.** An „entwicklung“ gewann EmbeddingGemma 2. Seine Spitze von 467 MiB liegt über der verlangten Grenze von 350 MB; innerhalb der Grenze bleibt Granite. Die Grenze stand im Auftrag, aber nicht in der Auswahlregel.
- **Reine Synonymfälle** (kein gemeinsames Wortstück, nur 9 Fragen, 7.000 Zeichen): Wortstücke 7 verfehlt, Granite 5, Qwen-Suchwörter 4, EmbeddingGemma 3, Gemma-Suchwörter 2. Mit Granite ist die Lücke also nur teilweise geschlossen.
- **Aufbau des Index** (145 Abschnitte): Granite 5,9 s, EmbeddingGemma 2 50,3 s, einmalig je Datei.

## Grenzen

- Entwicklungssatz, von einem Modell geschrieben; kein unabhängiger Nachweis. 61 Fragen: Unterschiede von ein bis drei Fragen sind Zufall nicht auszuschließen.
- Kleiner Ordner (73.000 Zeichen): 7.000 Zeichen sind rund ein Zehntel davon. In großen Ordnern ist mit mehr Fehlschlägen zu rechnen; nicht gemessen.
- Gemessen ist nur, ob die Stelle beim Modell ankommt, nicht die Antwort.
- Speicher und Zeiten gelten für GitHub-Läufer mit 4 Threads, nicht für Büro-PCs.
- Die Granite-GGUF stammt von Dritten; für ein Produkt aus dem Original umzuwandeln.

## Alle Tabellen

Ordner: 48 Unterlagen, 145 Abschnitte, 73260 Zeichen. Fragen: 120.

**Ergebnis: an „entwicklung“ gewählte Varianten, gemessen auf „messung“, 7000 Zeichen ans Modell**

| Verfahren | alle verfehlt | ohne gemeinsames Wortstück verfehlt | umschrieben verfehlt | zusammengesetzt verfehlt | wörtlich verfehlt |
|---|---|---|---|---|---|
| Grundlage: Wortstücke | 11 von 61 = 18 % (obere Grenze 28 %) | 7 von 9 = 78 % (obere Grenze 96 %) | 11 von 31 = 35 % (obere Grenze 52 %) | 0 von 13 = 0 % (obere Grenze 21 %) | 0 von 17 = 0 % (obere Grenze 16 %) |
| Weg 1 gemma, ODER | 7 von 61 = 11 % (obere Grenze 20 %) | 2 von 9 = 22 % (obere Grenze 55 %) | 5 von 31 = 16 % (obere Grenze 31 %) | 2 von 13 = 15 % (obere Grenze 41 %) | 0 von 17 = 0 % (obere Grenze 16 %) |
| Weg 1 qwen, zwei Ranglisten | 8 von 61 = 13 % (obere Grenze 22 %) | 4 von 9 = 44 % (obere Grenze 75 %) | 7 von 31 = 23 % (obere Grenze 38 %) | 1 von 13 = 8 % (obere Grenze 32 %) | 0 von 17 = 0 % (obere Grenze 16 %) |
| Weg 2 embeddinggemma2 | 4 von 61 = 7 % (obere Grenze 14 %) | 3 von 9 = 33 % (obere Grenze 66 %) | 4 von 31 = 13 % (obere Grenze 27 %) | 0 von 13 = 0 % (obere Grenze 21 %) | 0 von 17 = 0 % (obere Grenze 16 %) |

**Ergebnis: an „entwicklung“ gewählte Varianten, gemessen auf „messung“, 3000 Zeichen ans Modell**

| Verfahren | alle verfehlt | ohne gemeinsames Wortstück verfehlt | umschrieben verfehlt | zusammengesetzt verfehlt | wörtlich verfehlt |
|---|---|---|---|---|---|
| Grundlage: Wortstücke | 15 von 61 = 25 % (obere Grenze 35 %) | 8 von 9 = 89 % (obere Grenze 99 %) | 14 von 31 = 45 % (obere Grenze 61 %) | 1 von 13 = 8 % (obere Grenze 32 %) | 0 von 17 = 0 % (obere Grenze 16 %) |
| Weg 1 gemma, ODER | 10 von 61 = 16 % (obere Grenze 26 %) | 3 von 9 = 33 % (obere Grenze 66 %) | 8 von 31 = 26 % (obere Grenze 42 %) | 2 von 13 = 15 % (obere Grenze 41 %) | 0 von 17 = 0 % (obere Grenze 16 %) |
| Weg 1 qwen, zwei Ranglisten | 15 von 61 = 25 % (obere Grenze 35 %) | 8 von 9 = 89 % (obere Grenze 99 %) | 12 von 31 = 39 % (obere Grenze 55 %) | 3 von 13 = 23 % (obere Grenze 49 %) | 0 von 17 = 0 % (obere Grenze 16 %) |
| Weg 2 embeddinggemma2 | 8 von 61 = 13 % (obere Grenze 22 %) | 5 von 9 = 56 % (obere Grenze 83 %) | 8 von 31 = 26 % (obere Grenze 42 %) | 0 von 13 = 0 % (obere Grenze 21 %) | 0 von 17 = 0 % (obere Grenze 16 %) |

**Alle Varianten auf „messung“, 7000 Zeichen ans Modell**

| Verfahren | alle verfehlt | ohne gemeinsames Wortstück verfehlt | umschrieben verfehlt | zusammengesetzt verfehlt | wörtlich verfehlt |
|---|---|---|---|---|---|
| Grundlage: Wortstücke | 11 von 61 = 18 % (obere Grenze 28 %) | 7 von 9 = 78 % (obere Grenze 96 %) | 11 von 31 = 35 % (obere Grenze 52 %) | 0 von 13 = 0 % (obere Grenze 21 %) | 0 von 17 = 0 % (obere Grenze 16 %) |
| Weg 1 gemma, ODER | 7 von 61 = 11 % (obere Grenze 20 %) | 2 von 9 = 22 % (obere Grenze 55 %) | 5 von 31 = 16 % (obere Grenze 31 %) | 2 von 13 = 15 % (obere Grenze 41 %) | 0 von 17 = 0 % (obere Grenze 16 %) |
| Weg 1 gemma, zwei Ranglisten | 4 von 61 = 7 % (obere Grenze 14 %) | 3 von 9 = 33 % (obere Grenze 66 %) | 4 von 31 = 13 % (obere Grenze 27 %) | 0 von 13 = 0 % (obere Grenze 21 %) | 0 von 17 = 0 % (obere Grenze 16 %) |
| Weg 1 qwen, ODER | 10 von 61 = 16 % (obere Grenze 26 %) | 6 von 9 = 67 % (obere Grenze 90 %) | 8 von 31 = 26 % (obere Grenze 42 %) | 2 von 13 = 15 % (obere Grenze 41 %) | 0 von 17 = 0 % (obere Grenze 16 %) |
| Weg 1 qwen, zwei Ranglisten | 8 von 61 = 13 % (obere Grenze 22 %) | 4 von 9 = 44 % (obere Grenze 75 %) | 7 von 31 = 23 % (obere Grenze 38 %) | 1 von 13 = 8 % (obere Grenze 32 %) | 0 von 17 = 0 % (obere Grenze 16 %) |
| nur embeddinggemma2 | 3 von 61 = 5 % (obere Grenze 12 %) | 2 von 9 = 22 % (obere Grenze 55 %) | 3 von 31 = 10 % (obere Grenze 23 %) | 0 von 13 = 0 % (obere Grenze 21 %) | 0 von 17 = 0 % (obere Grenze 16 %) |
| Weg 2 embeddinggemma2 | 4 von 61 = 7 % (obere Grenze 14 %) | 3 von 9 = 33 % (obere Grenze 66 %) | 4 von 31 = 13 % (obere Grenze 27 %) | 0 von 13 = 0 % (obere Grenze 21 %) | 0 von 17 = 0 % (obere Grenze 16 %) |
| zusätzlich: gemma + embeddinggemma2 | 2 von 61 = 3 % (obere Grenze 10 %) | 2 von 9 = 22 % (obere Grenze 55 %) | 2 von 31 = 6 % (obere Grenze 19 %) | 0 von 13 = 0 % (obere Grenze 21 %) | 0 von 17 = 0 % (obere Grenze 16 %) |
| zusätzlich: qwen + embeddinggemma2 | 6 von 61 = 10 % (obere Grenze 18 %) | 4 von 9 = 44 % (obere Grenze 75 %) | 6 von 31 = 19 % (obere Grenze 35 %) | 0 von 13 = 0 % (obere Grenze 21 %) | 0 von 17 = 0 % (obere Grenze 16 %) |
| nur granite | 13 von 61 = 21 % (obere Grenze 32 %) | 5 von 9 = 56 % (obere Grenze 83 %) | 8 von 31 = 26 % (obere Grenze 42 %) | 4 von 13 = 31 % (obere Grenze 57 %) | 1 von 17 = 6 % (obere Grenze 25 %) |
| Weg 2 granite | 6 von 61 = 10 % (obere Grenze 18 %) | 5 von 9 = 56 % (obere Grenze 83 %) | 6 von 31 = 19 % (obere Grenze 35 %) | 0 von 13 = 0 % (obere Grenze 21 %) | 0 von 17 = 0 % (obere Grenze 16 %) |
| zusätzlich: gemma + granite | 3 von 61 = 5 % (obere Grenze 12 %) | 3 von 9 = 33 % (obere Grenze 66 %) | 3 von 31 = 10 % (obere Grenze 23 %) | 0 von 13 = 0 % (obere Grenze 21 %) | 0 von 17 = 0 % (obere Grenze 16 %) |
| zusätzlich: qwen + granite | 7 von 61 = 11 % (obere Grenze 20 %) | 4 von 9 = 44 % (obere Grenze 75 %) | 6 von 31 = 19 % (obere Grenze 35 %) | 1 von 13 = 8 % (obere Grenze 32 %) | 0 von 17 = 0 % (obere Grenze 16 %) |

**Alle Varianten auf „messung“, 3000 Zeichen ans Modell**

| Verfahren | alle verfehlt | ohne gemeinsames Wortstück verfehlt | umschrieben verfehlt | zusammengesetzt verfehlt | wörtlich verfehlt |
|---|---|---|---|---|---|
| Grundlage: Wortstücke | 15 von 61 = 25 % (obere Grenze 35 %) | 8 von 9 = 89 % (obere Grenze 99 %) | 14 von 31 = 45 % (obere Grenze 61 %) | 1 von 13 = 8 % (obere Grenze 32 %) | 0 von 17 = 0 % (obere Grenze 16 %) |
| Weg 1 gemma, ODER | 10 von 61 = 16 % (obere Grenze 26 %) | 3 von 9 = 33 % (obere Grenze 66 %) | 8 von 31 = 26 % (obere Grenze 42 %) | 2 von 13 = 15 % (obere Grenze 41 %) | 0 von 17 = 0 % (obere Grenze 16 %) |
| Weg 1 gemma, zwei Ranglisten | 11 von 61 = 18 % (obere Grenze 28 %) | 4 von 9 = 44 % (obere Grenze 75 %) | 9 von 31 = 29 % (obere Grenze 45 %) | 2 von 13 = 15 % (obere Grenze 41 %) | 0 von 17 = 0 % (obere Grenze 16 %) |
| Weg 1 qwen, ODER | 14 von 61 = 23 % (obere Grenze 34 %) | 7 von 9 = 78 % (obere Grenze 96 %) | 12 von 31 = 39 % (obere Grenze 55 %) | 2 von 13 = 15 % (obere Grenze 41 %) | 0 von 17 = 0 % (obere Grenze 16 %) |
| Weg 1 qwen, zwei Ranglisten | 15 von 61 = 25 % (obere Grenze 35 %) | 8 von 9 = 89 % (obere Grenze 99 %) | 12 von 31 = 39 % (obere Grenze 55 %) | 3 von 13 = 23 % (obere Grenze 49 %) | 0 von 17 = 0 % (obere Grenze 16 %) |
| nur embeddinggemma2 | 7 von 61 = 11 % (obere Grenze 20 %) | 4 von 9 = 44 % (obere Grenze 75 %) | 7 von 31 = 23 % (obere Grenze 38 %) | 0 von 13 = 0 % (obere Grenze 21 %) | 0 von 17 = 0 % (obere Grenze 16 %) |
| Weg 2 embeddinggemma2 | 8 von 61 = 13 % (obere Grenze 22 %) | 5 von 9 = 56 % (obere Grenze 83 %) | 8 von 31 = 26 % (obere Grenze 42 %) | 0 von 13 = 0 % (obere Grenze 21 %) | 0 von 17 = 0 % (obere Grenze 16 %) |
| zusätzlich: gemma + embeddinggemma2 | 6 von 61 = 10 % (obere Grenze 18 %) | 3 von 9 = 33 % (obere Grenze 66 %) | 5 von 31 = 16 % (obere Grenze 31 %) | 1 von 13 = 8 % (obere Grenze 32 %) | 0 von 17 = 0 % (obere Grenze 16 %) |
| zusätzlich: qwen + embeddinggemma2 | 10 von 61 = 16 % (obere Grenze 26 %) | 6 von 9 = 67 % (obere Grenze 90 %) | 9 von 31 = 29 % (obere Grenze 45 %) | 1 von 13 = 8 % (obere Grenze 32 %) | 0 von 17 = 0 % (obere Grenze 16 %) |
| nur granite | 21 von 61 = 34 % (obere Grenze 46 %) | 6 von 9 = 67 % (obere Grenze 90 %) | 14 von 31 = 45 % (obere Grenze 61 %) | 5 von 13 = 38 % (obere Grenze 65 %) | 2 von 17 = 12 % (obere Grenze 33 %) |
| Weg 2 granite | 11 von 61 = 18 % (obere Grenze 28 %) | 6 von 9 = 67 % (obere Grenze 90 %) | 10 von 31 = 32 % (obere Grenze 49 %) | 1 von 13 = 8 % (obere Grenze 32 %) | 0 von 17 = 0 % (obere Grenze 16 %) |
| zusätzlich: gemma + granite | 7 von 61 = 11 % (obere Grenze 20 %) | 3 von 9 = 33 % (obere Grenze 66 %) | 5 von 31 = 16 % (obere Grenze 31 %) | 2 von 13 = 15 % (obere Grenze 41 %) | 0 von 17 = 0 % (obere Grenze 16 %) |
| zusätzlich: qwen + granite | 12 von 61 = 20 % (obere Grenze 30 %) | 7 von 9 = 78 % (obere Grenze 96 %) | 10 von 31 = 32 % (obere Grenze 49 %) | 2 von 13 = 15 % (obere Grenze 41 %) | 0 von 17 = 0 % (obere Grenze 16 %) |

**Alle Varianten auf „entwicklung“, 7000 Zeichen ans Modell**

| Verfahren | alle verfehlt | ohne gemeinsames Wortstück verfehlt | umschrieben verfehlt | zusammengesetzt verfehlt | wörtlich verfehlt |
|---|---|---|---|---|---|
| Grundlage: Wortstücke | 7 von 59 = 12 % (obere Grenze 21 %) | 1 von 15 = 7 % (obere Grenze 28 %) | 7 von 29 = 24 % (obere Grenze 41 %) | 0 von 17 = 0 % (obere Grenze 16 %) | 0 von 13 = 0 % (obere Grenze 21 %) |
| Weg 1 gemma, ODER | 2 von 59 = 3 % (obere Grenze 10 %) | 0 von 15 = 0 % (obere Grenze 18 %) | 2 von 29 = 7 % (obere Grenze 20 %) | 0 von 17 = 0 % (obere Grenze 16 %) | 0 von 13 = 0 % (obere Grenze 21 %) |
| Weg 1 gemma, zwei Ranglisten | 3 von 59 = 5 % (obere Grenze 13 %) | 1 von 15 = 7 % (obere Grenze 28 %) | 2 von 29 = 7 % (obere Grenze 20 %) | 0 von 17 = 0 % (obere Grenze 16 %) | 1 von 13 = 8 % (obere Grenze 32 %) |
| Weg 1 qwen, ODER | 8 von 59 = 14 % (obere Grenze 23 %) | 3 von 15 = 20 % (obere Grenze 44 %) | 8 von 29 = 28 % (obere Grenze 44 %) | 0 von 17 = 0 % (obere Grenze 16 %) | 0 von 13 = 0 % (obere Grenze 21 %) |
| Weg 1 qwen, zwei Ranglisten | 7 von 59 = 12 % (obere Grenze 21 %) | 1 von 15 = 7 % (obere Grenze 28 %) | 5 von 29 = 17 % (obere Grenze 33 %) | 2 von 17 = 12 % (obere Grenze 33 %) | 0 von 13 = 0 % (obere Grenze 21 %) |
| nur embeddinggemma2 | 5 von 59 = 8 % (obere Grenze 17 %) | 2 von 15 = 13 % (obere Grenze 36 %) | 4 von 29 = 14 % (obere Grenze 29 %) | 0 von 17 = 0 % (obere Grenze 16 %) | 1 von 13 = 8 % (obere Grenze 32 %) |
| Weg 2 embeddinggemma2 | 2 von 59 = 3 % (obere Grenze 10 %) | 1 von 15 = 7 % (obere Grenze 28 %) | 2 von 29 = 7 % (obere Grenze 20 %) | 0 von 17 = 0 % (obere Grenze 16 %) | 0 von 13 = 0 % (obere Grenze 21 %) |
| zusätzlich: gemma + embeddinggemma2 | 3 von 59 = 5 % (obere Grenze 13 %) | 1 von 15 = 7 % (obere Grenze 28 %) | 2 von 29 = 7 % (obere Grenze 20 %) | 0 von 17 = 0 % (obere Grenze 16 %) | 1 von 13 = 8 % (obere Grenze 32 %) |
| zusätzlich: qwen + embeddinggemma2 | 2 von 59 = 3 % (obere Grenze 10 %) | 1 von 15 = 7 % (obere Grenze 28 %) | 2 von 29 = 7 % (obere Grenze 20 %) | 0 von 17 = 0 % (obere Grenze 16 %) | 0 von 13 = 0 % (obere Grenze 21 %) |
| nur granite | 13 von 59 = 22 % (obere Grenze 33 %) | 4 von 15 = 27 % (obere Grenze 51 %) | 10 von 29 = 34 % (obere Grenze 51 %) | 3 von 17 = 18 % (obere Grenze 40 %) | 0 von 13 = 0 % (obere Grenze 21 %) |
| Weg 2 granite | 3 von 59 = 5 % (obere Grenze 13 %) | 1 von 15 = 7 % (obere Grenze 28 %) | 3 von 29 = 10 % (obere Grenze 25 %) | 0 von 17 = 0 % (obere Grenze 16 %) | 0 von 13 = 0 % (obere Grenze 21 %) |
| zusätzlich: gemma + granite | 2 von 59 = 3 % (obere Grenze 10 %) | 1 von 15 = 7 % (obere Grenze 28 %) | 1 von 29 = 3 % (obere Grenze 15 %) | 0 von 17 = 0 % (obere Grenze 16 %) | 1 von 13 = 8 % (obere Grenze 32 %) |
| zusätzlich: qwen + granite | 5 von 59 = 8 % (obere Grenze 17 %) | 1 von 15 = 7 % (obere Grenze 28 %) | 4 von 29 = 14 % (obere Grenze 29 %) | 1 von 17 = 6 % (obere Grenze 25 %) | 0 von 13 = 0 % (obere Grenze 21 %) |

**Alle Varianten auf „entwicklung“, 3000 Zeichen ans Modell**

| Verfahren | alle verfehlt | ohne gemeinsames Wortstück verfehlt | umschrieben verfehlt | zusammengesetzt verfehlt | wörtlich verfehlt |
|---|---|---|---|---|---|
| Grundlage: Wortstücke | 9 von 59 = 15 % (obere Grenze 25 %) | 2 von 15 = 13 % (obere Grenze 36 %) | 9 von 29 = 31 % (obere Grenze 48 %) | 0 von 17 = 0 % (obere Grenze 16 %) | 0 von 13 = 0 % (obere Grenze 21 %) |
| Weg 1 gemma, ODER | 8 von 59 = 14 % (obere Grenze 23 %) | 4 von 15 = 27 % (obere Grenze 51 %) | 6 von 29 = 21 % (obere Grenze 37 %) | 2 von 17 = 12 % (obere Grenze 33 %) | 0 von 13 = 0 % (obere Grenze 21 %) |
| Weg 1 gemma, zwei Ranglisten | 8 von 59 = 14 % (obere Grenze 23 %) | 2 von 15 = 13 % (obere Grenze 36 %) | 6 von 29 = 21 % (obere Grenze 37 %) | 1 von 17 = 6 % (obere Grenze 25 %) | 1 von 13 = 8 % (obere Grenze 32 %) |
| Weg 1 qwen, ODER | 12 von 59 = 20 % (obere Grenze 31 %) | 6 von 15 = 40 % (obere Grenze 64 %) | 12 von 29 = 41 % (obere Grenze 58 %) | 0 von 17 = 0 % (obere Grenze 16 %) | 0 von 13 = 0 % (obere Grenze 21 %) |
| Weg 1 qwen, zwei Ranglisten | 15 von 59 = 25 % (obere Grenze 36 %) | 4 von 15 = 27 % (obere Grenze 51 %) | 11 von 29 = 38 % (obere Grenze 55 %) | 4 von 17 = 24 % (obere Grenze 46 %) | 0 von 13 = 0 % (obere Grenze 21 %) |
| nur embeddinggemma2 | 6 von 59 = 10 % (obere Grenze 19 %) | 2 von 15 = 13 % (obere Grenze 36 %) | 5 von 29 = 17 % (obere Grenze 33 %) | 0 von 17 = 0 % (obere Grenze 16 %) | 1 von 13 = 8 % (obere Grenze 32 %) |
| Weg 2 embeddinggemma2 | 6 von 59 = 10 % (obere Grenze 19 %) | 2 von 15 = 13 % (obere Grenze 36 %) | 5 von 29 = 17 % (obere Grenze 33 %) | 0 von 17 = 0 % (obere Grenze 16 %) | 1 von 13 = 8 % (obere Grenze 32 %) |
| zusätzlich: gemma + embeddinggemma2 | 3 von 59 = 5 % (obere Grenze 13 %) | 1 von 15 = 7 % (obere Grenze 28 %) | 2 von 29 = 7 % (obere Grenze 20 %) | 0 von 17 = 0 % (obere Grenze 16 %) | 1 von 13 = 8 % (obere Grenze 32 %) |
| zusätzlich: qwen + embeddinggemma2 | 7 von 59 = 12 % (obere Grenze 21 %) | 1 von 15 = 7 % (obere Grenze 28 %) | 6 von 29 = 21 % (obere Grenze 37 %) | 1 von 17 = 6 % (obere Grenze 25 %) | 0 von 13 = 0 % (obere Grenze 21 %) |
| nur granite | 19 von 59 = 32 % (obere Grenze 44 %) | 4 von 15 = 27 % (obere Grenze 51 %) | 14 von 29 = 48 % (obere Grenze 65 %) | 4 von 17 = 24 % (obere Grenze 46 %) | 1 von 13 = 8 % (obere Grenze 32 %) |
| Weg 2 granite | 12 von 59 = 20 % (obere Grenze 31 %) | 2 von 15 = 13 % (obere Grenze 36 %) | 11 von 29 = 38 % (obere Grenze 55 %) | 1 von 17 = 6 % (obere Grenze 25 %) | 0 von 13 = 0 % (obere Grenze 21 %) |
| zusätzlich: gemma + granite | 4 von 59 = 7 % (obere Grenze 15 %) | 1 von 15 = 7 % (obere Grenze 28 %) | 3 von 29 = 10 % (obere Grenze 25 %) | 0 von 17 = 0 % (obere Grenze 16 %) | 1 von 13 = 8 % (obere Grenze 32 %) |
| zusätzlich: qwen + granite | 11 von 59 = 19 % (obere Grenze 29 %) | 2 von 15 = 13 % (obere Grenze 36 %) | 8 von 29 = 28 % (obere Grenze 44 %) | 3 von 17 = 18 % (obere Grenze 40 %) | 0 von 13 = 0 % (obere Grenze 21 %) |

**Aufwand** (Median / 90. Perzentil je Frage)

| Baustein | Zusatz-Speicher MiB (Spitze / fest) | Zusatz-Zeit je Frage s | einmalig |
|---|---|---|---|
| Suchwörter vom Modell gemma | 0 zusätzlich (Modell ist geladen: 7440 / 749) | 43.64 / 47.24 | – |
| Suchwörter vom Modell qwen | 0 zusätzlich (Modell ist geladen: 3067 / 440) | 8.97 / 10.69 | – |
| Embedding embeddinggemma2 | 467 / 167 | 0.06 / 0.08 | Index 145 Abschnitte in 50.3 s |
| Embedding granite | 235 / 116 | 0.01 / 0.01 | Index 145 Abschnitte in 5.9 s |

Maschinen: AMD EPYC 7763 64-Core Processor, 4 Threads; AMD EPYC 9V45 96-Core Processor, 4 Threads; Intel(R) Xeon(R) 6975P-C, 4 Threads [Cloud, GitHub-Läufer, nur AVX2].
