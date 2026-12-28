# Ordnersuche: Gegenprüfung an langen Unterlagen (28.12.2026)

Lauf 52272442996 (GitHub, Stand `b5ddf8e4`) [Cloud]. Satz `ordnersuche_lang.json`: 12 Unterlagen zu je rund 12.000 Zeichen, 60 neue Fragen (36 ohne gemeinsames Wortstück mit der Antwortzeile). Vergleich vor der Messung festgelegt.

| Verfehlt bei 7.000 Zeichen, großer Ordner (1,65 Mio. Zeichen) | alle 60 | 40 umschrieben | 20 direkt |
|---|---|---|---|
| bisher (600 Zeichen, gleich gemischt) | 20 (33 %) | 20 (50 %) | 0 |
| neu (1.200 Zeichen, Titel und Überschrift, abwechselnd) | 29 (48 %) | 29 (72 %) | 0 |

- **Die neue Einstellung ist verworfen.** Ihr Gewinn entstand an Unterlagen, die kaum länger waren als ein Abschnitt.
- **Direkt formulierte Fragen** findet der bisherige Weg alle (20 von 20, obere Grenze 14 %).
- **Umschriebene Fragen** verfehlt er in der Hälfte der Fälle; keine gemessene Einstellung ändert das wesentlich.
- **Aufwand (neue Einstellung, großer Ordner):** 1.809 Abschnitte, Einbetten 207 s, Indexdatei 10,8 MiB, Suche 0,04 s je Frage, Suchprozess 49 MiB, Modellserver 241 MiB. Ersetzt die falsche Zahl 1.101 MiB aus Lauf 52265165442.

Entwicklungssatz, von Modellen geschrieben; kein unabhängiger Nachweis. Gemessen ist nur, ob die Stelle beim Modell ankommt.

## Alle Zahlen


nur lange Unterlagen: 12 Unterlagen, 148220 Zeichen (verfehlt)

| Weg | alle 7.000 | alle 3.000 | umschrieben 7.000 | umschrieben 3.000 | direkt 7.000 | direkt 3.000 | ohne gemeinsames Wortstück 7.000 | ohne gemeinsames Wortstück 3.000 |
|---|---|---|---|---|---|---|---|---|
| bisher | 19 von 60 = 32 % (obere Grenze 43 %) | 23 von 60 = 38 % (obere Grenze 50 %) | 19 von 40 = 48 % (obere Grenze 62 %) | 23 von 40 = 58 % (obere Grenze 71 %) | 0 von 20 = 0 % (obere Grenze 14 %) | 0 von 20 = 0 % (obere Grenze 14 %) | 19 von 36 = 53 % (obere Grenze 67 %) | 21 von 36 = 58 % (obere Grenze 72 %) |
| neu | 21 von 60 = 35 % (obere Grenze 46 %) | 33 von 60 = 55 % (obere Grenze 66 %) | 21 von 40 = 52 % (obere Grenze 66 %) | 31 von 40 = 78 % (obere Grenze 88 %) | 0 von 20 = 0 % (obere Grenze 14 %) | 2 von 20 = 10 % (obere Grenze 28 %) | 21 von 36 = 58 % (obere Grenze 72 %) | 29 von 36 = 81 % (obere Grenze 91 %) |
| 600 Zeichen, Überschrift, abwechselnd | 15 von 60 = 25 % (obere Grenze 36 %) | 27 von 60 = 45 % (obere Grenze 56 %) | 15 von 40 = 38 % (obere Grenze 52 %) | 27 von 40 = 68 % (obere Grenze 80 %) | 0 von 20 = 0 % (obere Grenze 14 %) | 0 von 20 = 0 % (obere Grenze 14 %) | 15 von 36 = 42 % (obere Grenze 57 %) | 25 von 36 = 69 % (obere Grenze 82 %) |
| 1.200 Zeichen, gleich gewichtet | 19 von 60 = 32 % (obere Grenze 43 %) | 30 von 60 = 50 % (obere Grenze 61 %) | 19 von 40 = 48 % (obere Grenze 62 %) | 26 von 40 = 65 % (obere Grenze 77 %) | 0 von 20 = 0 % (obere Grenze 14 %) | 4 von 20 = 20 % (obere Grenze 40 %) | 18 von 36 = 50 % (obere Grenze 65 %) | 25 von 36 = 69 % (obere Grenze 82 %) |
| nur Wortstücke, 600 | 23 von 60 = 38 % (obere Grenze 50 %) | 32 von 60 = 53 % (obere Grenze 64 %) | 23 von 40 = 58 % (obere Grenze 71 %) | 32 von 40 = 80 % (obere Grenze 90 %) | 0 von 20 = 0 % (obere Grenze 14 %) | 0 von 20 = 0 % (obere Grenze 14 %) | 22 von 36 = 61 % (obere Grenze 75 %) | 30 von 36 = 83 % (obere Grenze 92 %) |
| nur Wortstücke, 1.200 | 29 von 60 = 48 % (obere Grenze 60 %) | 37 von 60 = 62 % (obere Grenze 72 %) | 29 von 40 = 72 % (obere Grenze 84 %) | 37 von 40 = 92 % (obere Grenze 98 %) | 0 von 20 = 0 % (obere Grenze 14 %) | 0 von 20 = 0 % (obere Grenze 14 %) | 27 von 36 = 75 % (obere Grenze 86 %) | 34 von 36 = 94 % (obere Grenze 99 %) |

mit Ablenkung: 770 Unterlagen, 1650372 Zeichen (verfehlt)

| Weg | alle 7.000 | alle 3.000 | umschrieben 7.000 | umschrieben 3.000 | direkt 7.000 | direkt 3.000 | ohne gemeinsames Wortstück 7.000 | ohne gemeinsames Wortstück 3.000 |
|---|---|---|---|---|---|---|---|---|
| bisher | 20 von 60 = 33 % (obere Grenze 45 %) | 30 von 60 = 50 % (obere Grenze 61 %) | 20 von 40 = 50 % (obere Grenze 64 %) | 27 von 40 = 68 % (obere Grenze 80 %) | 0 von 20 = 0 % (obere Grenze 14 %) | 3 von 20 = 15 % (obere Grenze 34 %) | 20 von 36 = 56 % (obere Grenze 70 %) | 25 von 36 = 69 % (obere Grenze 82 %) |
| neu | 29 von 60 = 48 % (obere Grenze 60 %) | 35 von 60 = 58 % (obere Grenze 69 %) | 29 von 40 = 72 % (obere Grenze 84 %) | 33 von 40 = 82 % (obere Grenze 91 %) | 0 von 20 = 0 % (obere Grenze 14 %) | 2 von 20 = 10 % (obere Grenze 28 %) | 28 von 36 = 78 % (obere Grenze 88 %) | 31 von 36 = 86 % (obere Grenze 94 %) |
| 600 Zeichen, Überschrift, abwechselnd | 22 von 60 = 37 % (obere Grenze 48 %) | 32 von 60 = 53 % (obere Grenze 64 %) | 22 von 40 = 55 % (obere Grenze 69 %) | 32 von 40 = 80 % (obere Grenze 90 %) | 0 von 20 = 0 % (obere Grenze 14 %) | 0 von 20 = 0 % (obere Grenze 14 %) | 22 von 36 = 61 % (obere Grenze 75 %) | 30 von 36 = 83 % (obere Grenze 92 %) |
| 1.200 Zeichen, gleich gewichtet | 26 von 60 = 43 % (obere Grenze 55 %) | 35 von 60 = 58 % (obere Grenze 69 %) | 22 von 40 = 55 % (obere Grenze 69 %) | 29 von 40 = 72 % (obere Grenze 84 %) | 4 von 20 = 20 % (obere Grenze 40 %) | 6 von 20 = 30 % (obere Grenze 51 %) | 21 von 36 = 58 % (obere Grenze 72 %) | 27 von 36 = 75 % (obere Grenze 86 %) |
| nur Wortstücke, 600 | 24 von 60 = 40 % (obere Grenze 51 %) | 32 von 60 = 53 % (obere Grenze 64 %) | 24 von 40 = 60 % (obere Grenze 73 %) | 32 von 40 = 80 % (obere Grenze 90 %) | 0 von 20 = 0 % (obere Grenze 14 %) | 0 von 20 = 0 % (obere Grenze 14 %) | 23 von 36 = 64 % (obere Grenze 77 %) | 30 von 36 = 83 % (obere Grenze 92 %) |
| nur Wortstücke, 1.200 | 28 von 60 = 47 % (obere Grenze 58 %) | 37 von 60 = 62 % (obere Grenze 72 %) | 28 von 40 = 70 % (obere Grenze 82 %) | 37 von 40 = 92 % (obere Grenze 98 %) | 0 von 20 = 0 % (obere Grenze 14 %) | 0 von 20 = 0 % (obere Grenze 14 %) | 26 von 36 = 72 % (obere Grenze 84 %) | 34 von 36 = 94 % (obere Grenze 99 %) |

Index und Suche (neu, mit Ablenkung): {"abschnitte": 1809, "einbetten_s": 206.9, "datei_mib": 10.8, "modellserver_mib": {"VmHWM": 241, "RssAnon": 123, "RssFile": 118}, "laden_s": 0.01, "suche_median_s": 0.04, "suche_max_s": 0.05, "spitze_mib": 49}

Maschine: AMD EPYC 9V74 80-Core Processor [Cloud, GitHub-Läufer, nur AVX2].
