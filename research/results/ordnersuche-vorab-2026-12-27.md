# Vorab-Messung Ordnersuche: reines SQLite FTS5 auf deutschen Unterlagen (27.12.2026)

Stand des Skripts und des gezielten Satzes: `60b2c8b7`, vor dem ersten Lauf eingecheckt und danach nicht geändert. `tools/live/ordnersuche_vorab.py`, ohne Modell, Entwicklungsrechner (deterministisch). Rohzahlen: `ordnersuche-vorab-2026-12-27.json`.

## Ergebnis

- **Reine Wortsuche reicht nicht.** Bei den vorhandenen Fragen fehlt die nötige Stelle in rund der Hälfte der Fälle.
- **Beste einfache Spielart** (Trigramm-Index, lange Wörter in Stücke zu fünf Zeichen): 29 % verfehlt im Ordner mit allen Unterlagen, 24 % im Ordner mit 20 Fällen.
- **Zusammensetzungen** löst diese Spielart fast ganz (gezielter Satz: 0 von 16 bei 7.000 Zeichen, Wortsuche 16 von 16).
- **Synonyme und Umschreibungen** löst keine Spielart (15 oder 16 von 16 verfehlt).
- **Mehr Zeichen helfen wenig:** Meist fehlt das gemeinsame Wort, nicht der Platz.

## Grenzen

- Der Ordner ist klein: 121 Abschnitte, rund 50.000 Zeichen. In echten Projektordnern ist eher mit schlechteren Werten zu rechnen; gemessen ist das nicht.
- Die vorhandenen Fragen sind oft salopp formuliert und setzen voraus, dass die Datei bekannt ist; in einem Ordner sind manche mehrdeutig.
- Der gezielte Satz ist selbst geschrieben und absichtlich schwer. Er zeigt, dass die Fehlerart auftritt, nicht wie oft.
- Beide Sätze sind jetzt benutzt. Eine Verbesserung, die an ihnen entsteht, braucht zum Beleg neue Fragen.
- Nachgeprüft: Keine nötige Zeile geht durch eine Abschnittsgrenze verloren (0 von 118).

## Tabellen

Vorhandener Satz: 82 Fragen gewertet, 6 fallen schon beim Lesen oder Sperren weg.

**vorhanden, Ordner mit allen 55 Fällen**

| Spielart | Zeichen ans Modell | verfehlt (obere 95-%-Grenze) | Rangfolge | Wortteil | anderes Wort |
|---|---|---|---|---|---|
| wort | 7000 | 43 von 82 = 52 % (obere Grenze 62 %) | 3 | 21 | 19 |
| wort | 3000 | 49 von 82 = 60 % (obere Grenze 69 %) | 9 | 21 | 19 |
| praefix | 7000 | 38 von 82 = 46 % (obere Grenze 56 %) | 3 | 16 | 19 |
| praefix | 3000 | 46 von 82 = 56 % (obere Grenze 65 %) | 8 | 19 | 19 |
| trigramm | 7000 | 36 von 82 = 44 % (obere Grenze 54 %) | 4 | 13 | 19 |
| trigramm | 3000 | 43 von 82 = 52 % (obere Grenze 62 %) | 9 | 16 | 18 |
| teilstueck | 7000 | 24 von 82 = 29 % (obere Grenze 39 %) | 2 | 6 | 16 |
| teilstueck | 3000 | 31 von 82 = 38 % (obere Grenze 47 %) | 7 | 8 | 16 |

**vorhanden, Ordner mit 20 Fällen**

| Spielart | Zeichen ans Modell | verfehlt (obere 95-%-Grenze) | Rangfolge | Wortteil | anderes Wort |
|---|---|---|---|---|---|
| wort | 7000 | 40 von 82 = 49 % (obere Grenze 58 %) | 0 | 21 | 19 |
| wort | 3000 | 44 von 82 = 54 % (obere Grenze 63 %) | 4 | 21 | 19 |
| praefix | 7000 | 34 von 82 = 41 % (obere Grenze 51 %) | 0 | 15 | 19 |
| praefix | 3000 | 39 von 82 = 48 % (obere Grenze 57 %) | 3 | 17 | 19 |
| trigramm | 7000 | 30 von 82 = 37 % (obere Grenze 46 %) | 1 | 10 | 19 |
| trigramm | 3000 | 34 von 82 = 41 % (obere Grenze 51 %) | 3 | 12 | 19 |
| teilstueck | 7000 | 20 von 82 = 24 % (obere Grenze 33 %) | 0 | 3 | 17 |
| teilstueck | 3000 | 23 von 82 = 28 % (obere Grenze 37 %) | 2 | 5 | 16 |

**gezielt: zusammensetzung, Ordner mit allen Unterlagen**

| Spielart | Zeichen ans Modell | verfehlt (obere 95-%-Grenze) | Rangfolge | Wortteil | anderes Wort |
|---|---|---|---|---|---|
| wort | 7000 | 16 von 16 = 100 % (obere Grenze 100 %) | 0 | 16 | 0 |
| wort | 3000 | 16 von 16 = 100 % (obere Grenze 100 %) | 0 | 16 | 0 |
| praefix | 7000 | 7 von 16 = 44 % (obere Grenze 67 %) | 0 | 7 | 0 |
| praefix | 3000 | 8 von 16 = 50 % (obere Grenze 72 %) | 0 | 8 | 0 |
| trigramm | 7000 | 1 von 16 = 6 % (obere Grenze 26 %) | 0 | 1 | 0 |
| trigramm | 3000 | 1 von 16 = 6 % (obere Grenze 26 %) | 0 | 1 | 0 |
| teilstueck | 7000 | 0 von 16 = 0 % (obere Grenze 17 %) | 0 | 0 | 0 |
| teilstueck | 3000 | 1 von 16 = 6 % (obere Grenze 26 %) | 0 | 1 | 0 |

**gezielt: synonym, Ordner mit allen Unterlagen**

| Spielart | Zeichen ans Modell | verfehlt (obere 95-%-Grenze) | Rangfolge | Wortteil | anderes Wort |
|---|---|---|---|---|---|
| wort | 7000 | 16 von 16 = 100 % (obere Grenze 100 %) | 0 | 1 | 15 |
| wort | 3000 | 16 von 16 = 100 % (obere Grenze 100 %) | 0 | 1 | 15 |
| praefix | 7000 | 16 von 16 = 100 % (obere Grenze 100 %) | 0 | 1 | 15 |
| praefix | 3000 | 16 von 16 = 100 % (obere Grenze 100 %) | 0 | 1 | 15 |
| trigramm | 7000 | 16 von 16 = 100 % (obere Grenze 100 %) | 0 | 1 | 15 |
| trigramm | 3000 | 16 von 16 = 100 % (obere Grenze 100 %) | 0 | 1 | 15 |
| teilstueck | 7000 | 15 von 16 = 94 % (obere Grenze 100 %) | 0 | 1 | 14 |
| teilstueck | 3000 | 15 von 16 = 94 % (obere Grenze 100 %) | 0 | 1 | 14 |
