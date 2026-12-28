# Ordnersuche mit Granite: Ursachen und großer Ordner (28.12.2026)

Lauf 52265165442 (GitHub, Stand `3d1fc077`) [Cloud]. Werkzeug `tools/live/ordnersuche_ursachen.py`; 60 neue Fragen `ordnersuche_bestaetigung.json` (52 davon ohne gemeinsames Wortstück mit der Antwortzeile), vor der Messung festgelegt.

## Ergebnis (verfehlt bei 7.000 Zeichen, bisheriger Weg: 600 Zeichen, gleich gemischt)

| Fragen | kleiner Ordner (73.000 Zeichen) | großer Ordner (1,57 Mio. Zeichen) |
|---|---|---|
| 60 neue, umschrieben | 21 (35 %) | 35 (58 %) |
| 61 „messung“ | 6 (10 %) | 14 (23 %) |
| 59 „entwicklung“ | 3 (5 %) | 13 (22 %) |

- **Der Weg hält im großen Ordner nicht.** Bei den neuen Fragen ist er kaum besser als die Wortstücke allein (36 = 60 %).
- **Einbindung in Ordnung.** GGUF gegen Originalmodell: Kosinus mindestens 0,9995, gleiche Trefferquote. Die Grenze ist das Modell oder die Verknüpfung.
- **Verknüpfung (kleiner Ordner, neue Fragen).** Das Embedding-Modell allein verfehlt 14, gemischt 21: Wortstück-Treffer verdrängen Vektor-Treffer. Drei feste Vektor-Plätze: 15.
- **Abschnitte (kleiner Ordner).** 1.200 Zeichen: 8 verfehlt statt 21. Die Unterlagen dort sind aber nur rund 1.500 Zeichen lang, ein Abschnitt ist fast die ganze Unterlage. Im großen Ordner nicht gemessen (zweite Runde).
- **Vorsätze query/passage:** kein nennenswerter Unterschied.
- **Fünf zuvor verfehlte Synonymfragen:** Platz der Stelle allein nach Vektor 3, 58, 131, 57 und 23. Nur eine liegt am Mischen.
- **Index, großer Ordner:** 3.162 Abschnitte, Einbetten 207 s, Datei 13,6 MiB, Modellserver-Spitze 240 MiB, Suche im Median 0,05 s je Frage.
- **Falsch gemessen:** Die „spitze_mib“ 1.101 der Suche ist der vom Elternprozess geerbte Wert, nicht der Bedarf der Suche.

## Grenzen

Entwicklungssatz, von Modellen geschrieben. Die Ablenkung ist aus Vorlagen erzeugt; ein echter Ordner kann leichter oder schwerer sein. Gemessen ist nur, ob die Stelle beim Modell ankommt.

## Alle Zahlen


Gewählt an „entwicklung“: 600 Zeichen, mit query/passage, gleich gewichtet

Kleiner Ordner (verfehlt):
| Weg | bestaetigung 7.000 | bestaetigung 3.000 | messung 7.000 | messung 3.000 | entwicklung 7.000 | entwicklung 3.000 |
|---|---|---|---|---|---|---|
| nur Wortstücke | 32 von 60 = 53 % (obere Grenze 64 %) | 39 von 60 = 65 % (obere Grenze 75 %) | 11 von 61 = 18 % (obere Grenze 28 %) | 15 von 61 = 25 % (obere Grenze 35 %) | 7 von 59 = 12 % (obere Grenze 21 %) | 9 von 59 = 15 % (obere Grenze 25 %) |
| bisher | 21 von 60 = 35 % (obere Grenze 46 %) | 30 von 60 = 50 % (obere Grenze 61 %) | 6 von 61 = 10 % (obere Grenze 18 %) | 11 von 61 = 18 % (obere Grenze 28 %) | 3 von 59 = 5 % (obere Grenze 13 %) | 12 von 59 = 20 % (obere Grenze 31 %) |
| gewählt | 20 von 60 = 33 % (obere Grenze 45 %) | 31 von 60 = 52 % (obere Grenze 63 %) | 5 von 61 = 8 % (obere Grenze 16 %) | 12 von 61 = 20 % (obere Grenze 30 %) | 3 von 59 = 5 % (obere Grenze 13 %) | 10 von 59 = 17 % (obere Grenze 27 %) |

Großer Ordner: 806 Unterlagen, 1570138 Zeichen (verfehlt):
| Weg | bestaetigung 7.000 | bestaetigung 3.000 | messung 7.000 | messung 3.000 | entwicklung 7.000 | entwicklung 3.000 |
|---|---|---|---|---|---|---|
| nur Wortstücke | 36 von 60 = 60 % (obere Grenze 71 %) | 41 von 60 = 68 % (obere Grenze 78 %) | 15 von 61 = 25 % (obere Grenze 35 %) | 19 von 61 = 31 % (obere Grenze 42 %) | 11 von 59 = 19 % (obere Grenze 29 %) | 12 von 59 = 20 % (obere Grenze 31 %) |
| bisher | 35 von 60 = 58 % (obere Grenze 69 %) | 40 von 60 = 67 % (obere Grenze 77 %) | 14 von 61 = 23 % (obere Grenze 34 %) | 21 von 61 = 34 % (obere Grenze 46 %) | 13 von 59 = 22 % (obere Grenze 33 %) | 23 von 59 = 39 % (obere Grenze 51 %) |
| gewählt | 38 von 60 = 63 % (obere Grenze 74 %) | 41 von 60 = 68 % (obere Grenze 78 %) | 15 von 61 = 25 % (obere Grenze 35 %) | 18 von 61 = 30 % (obere Grenze 41 %) | 12 von 59 = 20 % (obere Grenze 31 %) | 22 von 59 = 37 % (obere Grenze 49 %) |

Index:
{"abschnitte": 3162, "einbetten_s": 206.7, "schreiben_s": 0.2, "datei_mib": 13.6, "modellserver_mib": {"VmHWM": 240, "RssAnon": 121, "RssFile": 118}, "laden_s": 0.01, "suche_median_s": 0.05, "suche_max_s": 0.06, "spitze_mib": 1101}

Einbindung (GGUF gegen Original): {"kosinus_min": 0.9995, "kosinus_median": 0.9998, "nur_vektor": {"entwicklung": [[13, 59], [19, 59]], "messung": [[13, 61], [21, 61]], "bestaetigung": [[15, 60], [23, 60]]}}

Bisher verfehlte reine Synonymfälle (Platz der nötigen Stelle):
- jemand steckt im lift fest, wie schnell ist einer da -> Wort None, Vektor 3, gemischt 14 | Bei eingeschlossenen Personen trifft ein Monteur innerhalb von 45 Minuten ein.
- an welchen tagen bauen wir bei der zahnärztin die küche ein -> Wort None, Vektor 58, gemischt 68 | Der Einbau erfolgt in der Praxisschließzeit vom 10. bis 12. August 2026.
- bis wann kann die frau holzapfel noch was umplanen -> Wort None, Vektor 131, gemischt 131 | Änderungen an Maßen oder Material sind nur bis zum 15. Juni 2026 möglich.
- ich bin auf der montage geblitzt worden, zahlt das die firma -> Wort None, Vektor 57, gemischt 71 | Verwarnungs- und Bußgelder trägt die fahrende Person selbst.
- muss kerstin den kurs zurückzahlen wenn sie bald kündigt -> Wort 17, Vektor 23, gemischt 16 | Scheidet Frau Moser binnen zwei Jahren auf eigenen Wunsch aus, erstattet sie diese anteilig.

Nur Wirkung einzelner Teile (kleiner Ordner):
| Weg | bestaetigung 7.000 | bestaetigung 3.000 | messung 7.000 | messung 3.000 | entwicklung 7.000 | entwicklung 3.000 |
|---|---|---|---|---|---|---|
| 600 Zeichen, ohne Vorsatz, nur Wortstücke | 32 von 60 = 53 % (obere Grenze 64 %) | 39 von 60 = 65 % (obere Grenze 75 %) | 11 von 61 = 18 % (obere Grenze 28 %) | 15 von 61 = 25 % (obere Grenze 35 %) | 7 von 59 = 12 % (obere Grenze 21 %) | 9 von 59 = 15 % (obere Grenze 25 %) |
| 600 Zeichen, ohne Vorsatz, nur Vektor | 14 von 60 = 23 % (obere Grenze 34 %) | 22 von 60 = 37 % (obere Grenze 48 %) | 13 von 61 = 21 % (obere Grenze 32 %) | 21 von 61 = 34 % (obere Grenze 46 %) | 13 von 59 = 22 % (obere Grenze 33 %) | 19 von 59 = 32 % (obere Grenze 44 %) |
| 600 Zeichen, mit query/passage, nur Wortstücke | 32 von 60 = 53 % (obere Grenze 64 %) | 39 von 60 = 65 % (obere Grenze 75 %) | 11 von 61 = 18 % (obere Grenze 28 %) | 15 von 61 = 25 % (obere Grenze 35 %) | 7 von 59 = 12 % (obere Grenze 21 %) | 9 von 59 = 15 % (obere Grenze 25 %) |
| 600 Zeichen, mit query/passage, nur Vektor | 13 von 60 = 22 % (obere Grenze 32 %) | 21 von 60 = 35 % (obere Grenze 46 %) | 14 von 61 = 23 % (obere Grenze 34 %) | 19 von 61 = 31 % (obere Grenze 42 %) | 12 von 59 = 20 % (obere Grenze 31 %) | 17 von 59 = 29 % (obere Grenze 40 %) |
| 600 Zeichen, Überschrift im Vektor, ohne Vorsatz, nur Wortstücke | 32 von 60 = 53 % (obere Grenze 64 %) | 39 von 60 = 65 % (obere Grenze 75 %) | 11 von 61 = 18 % (obere Grenze 28 %) | 15 von 61 = 25 % (obere Grenze 35 %) | 7 von 59 = 12 % (obere Grenze 21 %) | 9 von 59 = 15 % (obere Grenze 25 %) |
| 600 Zeichen, Überschrift im Vektor, ohne Vorsatz, nur Vektor | 10 von 60 = 17 % (obere Grenze 27 %) | 18 von 60 = 30 % (obere Grenze 41 %) | 8 von 61 = 13 % (obere Grenze 22 %) | 15 von 61 = 25 % (obere Grenze 35 %) | 11 von 59 = 19 % (obere Grenze 29 %) | 14 von 59 = 24 % (obere Grenze 35 %) |
| 600 Zeichen, Überschrift im Vektor, mit query/passage, nur Wortstücke | 32 von 60 = 53 % (obere Grenze 64 %) | 39 von 60 = 65 % (obere Grenze 75 %) | 11 von 61 = 18 % (obere Grenze 28 %) | 15 von 61 = 25 % (obere Grenze 35 %) | 7 von 59 = 12 % (obere Grenze 21 %) | 9 von 59 = 15 % (obere Grenze 25 %) |
| 600 Zeichen, Überschrift im Vektor, mit query/passage, nur Vektor | 11 von 60 = 18 % (obere Grenze 29 %) | 20 von 60 = 33 % (obere Grenze 45 %) | 10 von 61 = 16 % (obere Grenze 26 %) | 15 von 61 = 25 % (obere Grenze 35 %) | 10 von 59 = 17 % (obere Grenze 27 %) | 13 von 59 = 22 % (obere Grenze 33 %) |
| 1.200 Zeichen, ohne Vorsatz, nur Wortstücke | 16 von 60 = 27 % (obere Grenze 38 %) | 23 von 60 = 38 % (obere Grenze 50 %) | 3 von 61 = 5 % (obere Grenze 12 %) | 11 von 61 = 18 % (obere Grenze 28 %) | 4 von 59 = 7 % (obere Grenze 15 %) | 8 von 59 = 14 % (obere Grenze 23 %) |
| 1.200 Zeichen, ohne Vorsatz, nur Vektor | 11 von 60 = 18 % (obere Grenze 29 %) | 19 von 60 = 32 % (obere Grenze 43 %) | 13 von 61 = 21 % (obere Grenze 32 %) | 19 von 61 = 31 % (obere Grenze 42 %) | 11 von 59 = 19 % (obere Grenze 29 %) | 19 von 59 = 32 % (obere Grenze 44 %) |
| 1.200 Zeichen, mit query/passage, nur Wortstücke | 16 von 60 = 27 % (obere Grenze 38 %) | 23 von 60 = 38 % (obere Grenze 50 %) | 3 von 61 = 5 % (obere Grenze 12 %) | 11 von 61 = 18 % (obere Grenze 28 %) | 4 von 59 = 7 % (obere Grenze 15 %) | 8 von 59 = 14 % (obere Grenze 23 %) |
| 1.200 Zeichen, mit query/passage, nur Vektor | 11 von 60 = 18 % (obere Grenze 29 %) | 22 von 60 = 37 % (obere Grenze 48 %) | 13 von 61 = 21 % (obere Grenze 32 %) | 18 von 61 = 30 % (obere Grenze 41 %) | 13 von 59 = 22 % (obere Grenze 33 %) | 19 von 59 = 32 % (obere Grenze 44 %) |

Alle Varianten (kleiner Ordner):
| Weg | bestaetigung 7.000 | bestaetigung 3.000 | messung 7.000 | messung 3.000 | entwicklung 7.000 | entwicklung 3.000 |
|---|---|---|---|---|---|---|
| 600 Zeichen, ohne Vorsatz, gleich gewichtet | 21 von 60 = 35 % (obere Grenze 46 %) | 30 von 60 = 50 % (obere Grenze 61 %) | 6 von 61 = 10 % (obere Grenze 18 %) | 11 von 61 = 18 % (obere Grenze 28 %) | 3 von 59 = 5 % (obere Grenze 13 %) | 12 von 59 = 20 % (obere Grenze 31 %) |
| 600 Zeichen, ohne Vorsatz, Vektor doppelt | 16 von 60 = 27 % (obere Grenze 38 %) | 29 von 60 = 48 % (obere Grenze 60 %) | 7 von 61 = 11 % (obere Grenze 20 %) | 11 von 61 = 18 % (obere Grenze 28 %) | 6 von 59 = 10 % (obere Grenze 19 %) | 13 von 59 = 22 % (obere Grenze 33 %) |
| 600 Zeichen, ohne Vorsatz, 3 feste Vektor-Plätze | 15 von 60 = 25 % (obere Grenze 36 %) | 23 von 60 = 38 % (obere Grenze 50 %) | 5 von 61 = 8 % (obere Grenze 16 %) | 13 von 61 = 21 % (obere Grenze 32 %) | 4 von 59 = 7 % (obere Grenze 15 %) | 14 von 59 = 24 % (obere Grenze 35 %) |
| 600 Zeichen, ohne Vorsatz, 5 feste Vektor-Plätze | 16 von 60 = 27 % (obere Grenze 38 %) | 22 von 60 = 37 % (obere Grenze 48 %) | 6 von 61 = 10 % (obere Grenze 18 %) | 19 von 61 = 31 % (obere Grenze 42 %) | 4 von 59 = 7 % (obere Grenze 15 %) | 18 von 59 = 31 % (obere Grenze 42 %) |
| 600 Zeichen, ohne Vorsatz, abwechselnd | 15 von 60 = 25 % (obere Grenze 36 %) | 23 von 60 = 38 % (obere Grenze 50 %) | 9 von 61 = 15 % (obere Grenze 24 %) | 12 von 61 = 20 % (obere Grenze 30 %) | 5 von 59 = 8 % (obere Grenze 17 %) | 8 von 59 = 14 % (obere Grenze 23 %) |
| 600 Zeichen, mit query/passage, gleich gewichtet | 20 von 60 = 33 % (obere Grenze 45 %) | 31 von 60 = 52 % (obere Grenze 63 %) | 5 von 61 = 8 % (obere Grenze 16 %) | 12 von 61 = 20 % (obere Grenze 30 %) | 3 von 59 = 5 % (obere Grenze 13 %) | 10 von 59 = 17 % (obere Grenze 27 %) |
| 600 Zeichen, mit query/passage, Vektor doppelt | 17 von 60 = 28 % (obere Grenze 39 %) | 29 von 60 = 48 % (obere Grenze 60 %) | 9 von 61 = 15 % (obere Grenze 24 %) | 12 von 61 = 20 % (obere Grenze 30 %) | 5 von 59 = 8 % (obere Grenze 17 %) | 11 von 59 = 19 % (obere Grenze 29 %) |
| 600 Zeichen, mit query/passage, 3 feste Vektor-Plätze | 14 von 60 = 23 % (obere Grenze 34 %) | 24 von 60 = 40 % (obere Grenze 51 %) | 4 von 61 = 7 % (obere Grenze 14 %) | 14 von 61 = 23 % (obere Grenze 34 %) | 4 von 59 = 7 % (obere Grenze 15 %) | 11 von 59 = 19 % (obere Grenze 29 %) |
| 600 Zeichen, mit query/passage, 5 feste Vektor-Plätze | 13 von 60 = 22 % (obere Grenze 32 %) | 21 von 60 = 35 % (obere Grenze 46 %) | 6 von 61 = 10 % (obere Grenze 18 %) | 19 von 61 = 31 % (obere Grenze 42 %) | 4 von 59 = 7 % (obere Grenze 15 %) | 17 von 59 = 29 % (obere Grenze 40 %) |
| 600 Zeichen, mit query/passage, abwechselnd | 16 von 60 = 27 % (obere Grenze 38 %) | 24 von 60 = 40 % (obere Grenze 51 %) | 9 von 61 = 15 % (obere Grenze 24 %) | 12 von 61 = 20 % (obere Grenze 30 %) | 4 von 59 = 7 % (obere Grenze 15 %) | 8 von 59 = 14 % (obere Grenze 23 %) |
| 600 Zeichen, Überschrift im Vektor, ohne Vorsatz, gleich gewichtet | 20 von 60 = 33 % (obere Grenze 45 %) | 26 von 60 = 43 % (obere Grenze 55 %) | 3 von 61 = 5 % (obere Grenze 12 %) | 9 von 61 = 15 % (obere Grenze 24 %) | 4 von 59 = 7 % (obere Grenze 15 %) | 8 von 59 = 14 % (obere Grenze 23 %) |
| 600 Zeichen, Überschrift im Vektor, ohne Vorsatz, Vektor doppelt | 14 von 60 = 23 % (obere Grenze 34 %) | 24 von 60 = 40 % (obere Grenze 51 %) | 3 von 61 = 5 % (obere Grenze 12 %) | 9 von 61 = 15 % (obere Grenze 24 %) | 5 von 59 = 8 % (obere Grenze 17 %) | 10 von 59 = 17 % (obere Grenze 27 %) |
| 600 Zeichen, Überschrift im Vektor, ohne Vorsatz, 3 feste Vektor-Plätze | 11 von 60 = 18 % (obere Grenze 29 %) | 18 von 60 = 30 % (obere Grenze 41 %) | 3 von 61 = 5 % (obere Grenze 12 %) | 9 von 61 = 15 % (obere Grenze 24 %) | 5 von 59 = 8 % (obere Grenze 17 %) | 10 von 59 = 17 % (obere Grenze 27 %) |
| 600 Zeichen, Überschrift im Vektor, ohne Vorsatz, 5 feste Vektor-Plätze | 12 von 60 = 20 % (obere Grenze 30 %) | 19 von 60 = 32 % (obere Grenze 43 %) | 3 von 61 = 5 % (obere Grenze 12 %) | 14 von 61 = 23 % (obere Grenze 34 %) | 5 von 59 = 8 % (obere Grenze 17 %) | 14 von 59 = 24 % (obere Grenze 35 %) |
| 600 Zeichen, Überschrift im Vektor, ohne Vorsatz, abwechselnd | 11 von 60 = 18 % (obere Grenze 29 %) | 19 von 60 = 32 % (obere Grenze 43 %) | 6 von 61 = 10 % (obere Grenze 18 %) | 10 von 61 = 16 % (obere Grenze 26 %) | 4 von 59 = 7 % (obere Grenze 15 %) | 6 von 59 = 10 % (obere Grenze 19 %) |
| 600 Zeichen, Überschrift im Vektor, mit query/passage, gleich gewichtet | 21 von 60 = 35 % (obere Grenze 46 %) | 30 von 60 = 50 % (obere Grenze 61 %) | 4 von 61 = 7 % (obere Grenze 14 %) | 10 von 61 = 16 % (obere Grenze 26 %) | 4 von 59 = 7 % (obere Grenze 15 %) | 9 von 59 = 15 % (obere Grenze 25 %) |
| 600 Zeichen, Überschrift im Vektor, mit query/passage, Vektor doppelt | 15 von 60 = 25 % (obere Grenze 36 %) | 24 von 60 = 40 % (obere Grenze 51 %) | 6 von 61 = 10 % (obere Grenze 18 %) | 8 von 61 = 13 % (obere Grenze 22 %) | 5 von 59 = 8 % (obere Grenze 17 %) | 9 von 59 = 15 % (obere Grenze 25 %) |
| 600 Zeichen, Überschrift im Vektor, mit query/passage, 3 feste Vektor-Plätze | 13 von 60 = 22 % (obere Grenze 32 %) | 18 von 60 = 30 % (obere Grenze 41 %) | 4 von 61 = 7 % (obere Grenze 14 %) | 11 von 61 = 18 % (obere Grenze 28 %) | 4 von 59 = 7 % (obere Grenze 15 %) | 9 von 59 = 15 % (obere Grenze 25 %) |
| 600 Zeichen, Überschrift im Vektor, mit query/passage, 5 feste Vektor-Plätze | 13 von 60 = 22 % (obere Grenze 32 %) | 22 von 60 = 37 % (obere Grenze 48 %) | 5 von 61 = 8 % (obere Grenze 16 %) | 14 von 61 = 23 % (obere Grenze 34 %) | 4 von 59 = 7 % (obere Grenze 15 %) | 13 von 59 = 22 % (obere Grenze 33 %) |
| 600 Zeichen, Überschrift im Vektor, mit query/passage, abwechselnd | 13 von 60 = 22 % (obere Grenze 32 %) | 20 von 60 = 33 % (obere Grenze 45 %) | 6 von 61 = 10 % (obere Grenze 18 %) | 10 von 61 = 16 % (obere Grenze 26 %) | 4 von 59 = 7 % (obere Grenze 15 %) | 6 von 59 = 10 % (obere Grenze 19 %) |
| 1.200 Zeichen, ohne Vorsatz, gleich gewichtet | 8 von 60 = 13 % (obere Grenze 23 %) | 13 von 60 = 22 % (obere Grenze 32 %) | 5 von 61 = 8 % (obere Grenze 16 %) | 8 von 61 = 13 % (obere Grenze 22 %) | 4 von 59 = 7 % (obere Grenze 15 %) | 14 von 59 = 24 % (obere Grenze 35 %) |
| 1.200 Zeichen, ohne Vorsatz, Vektor doppelt | 7 von 60 = 12 % (obere Grenze 21 %) | 15 von 60 = 25 % (obere Grenze 36 %) | 7 von 61 = 11 % (obere Grenze 20 %) | 10 von 61 = 16 % (obere Grenze 26 %) | 9 von 59 = 15 % (obere Grenze 25 %) | 13 von 59 = 22 % (obere Grenze 33 %) |
| 1.200 Zeichen, ohne Vorsatz, 3 feste Vektor-Plätze | 7 von 60 = 12 % (obere Grenze 21 %) | 19 von 60 = 32 % (obere Grenze 43 %) | 5 von 61 = 8 % (obere Grenze 16 %) | 18 von 61 = 30 % (obere Grenze 41 %) | 5 von 59 = 8 % (obere Grenze 17 %) | 18 von 59 = 31 % (obere Grenze 42 %) |
| 1.200 Zeichen, ohne Vorsatz, 5 feste Vektor-Plätze | 9 von 60 = 15 % (obere Grenze 25 %) | 20 von 60 = 33 % (obere Grenze 45 %) | 7 von 61 = 11 % (obere Grenze 20 %) | 19 von 61 = 31 % (obere Grenze 42 %) | 7 von 59 = 12 % (obere Grenze 21 %) | 19 von 59 = 32 % (obere Grenze 44 %) |
| 1.200 Zeichen, ohne Vorsatz, abwechselnd | 9 von 60 = 15 % (obere Grenze 25 %) | 21 von 60 = 35 % (obere Grenze 46 %) | 4 von 61 = 7 % (obere Grenze 14 %) | 12 von 61 = 20 % (obere Grenze 30 %) | 4 von 59 = 7 % (obere Grenze 15 %) | 6 von 59 = 10 % (obere Grenze 19 %) |
| 1.200 Zeichen, mit query/passage, gleich gewichtet | 8 von 60 = 13 % (obere Grenze 23 %) | 13 von 60 = 22 % (obere Grenze 32 %) | 5 von 61 = 8 % (obere Grenze 16 %) | 9 von 61 = 15 % (obere Grenze 24 %) | 5 von 59 = 8 % (obere Grenze 17 %) | 11 von 59 = 19 % (obere Grenze 29 %) |
| 1.200 Zeichen, mit query/passage, Vektor doppelt | 6 von 60 = 10 % (obere Grenze 19 %) | 15 von 60 = 25 % (obere Grenze 36 %) | 6 von 61 = 10 % (obere Grenze 18 %) | 12 von 61 = 20 % (obere Grenze 30 %) | 6 von 59 = 10 % (obere Grenze 19 %) | 11 von 59 = 19 % (obere Grenze 29 %) |
| 1.200 Zeichen, mit query/passage, 3 feste Vektor-Plätze | 5 von 60 = 8 % (obere Grenze 17 %) | 20 von 60 = 33 % (obere Grenze 45 %) | 5 von 61 = 8 % (obere Grenze 16 %) | 13 von 61 = 21 % (obere Grenze 32 %) | 6 von 59 = 10 % (obere Grenze 19 %) | 19 von 59 = 32 % (obere Grenze 44 %) |
| 1.200 Zeichen, mit query/passage, 5 feste Vektor-Plätze | 6 von 60 = 10 % (obere Grenze 19 %) | 21 von 60 = 35 % (obere Grenze 46 %) | 6 von 61 = 10 % (obere Grenze 18 %) | 17 von 61 = 28 % (obere Grenze 39 %) | 7 von 59 = 12 % (obere Grenze 21 %) | 19 von 59 = 32 % (obere Grenze 44 %) |
| 1.200 Zeichen, mit query/passage, abwechselnd | 9 von 60 = 15 % (obere Grenze 25 %) | 20 von 60 = 33 % (obere Grenze 45 %) | 4 von 61 = 7 % (obere Grenze 14 %) | 11 von 61 = 18 % (obere Grenze 28 %) | 4 von 59 = 7 % (obere Grenze 15 %) | 7 von 59 = 12 % (obere Grenze 21 %) |

Maschine: Intel(R) Xeon(R) 6973P-C, 4 Threads [Cloud, GitHub-Läufer, nur AVX2].

## Zweite Runde, erkundend: alle Wege im großen Ordner (Lauf 52267408200, Stand `5b84d91c`)

| Weg (7.000 Zeichen, verfehlt) | 60 neue | 61 „messung“ | 59 „entwicklung“ |
|---|---|---|---|
| bisher (600 Zeichen, gleich gemischt) | 35 (58 %) | 14 (23 %) | 13 (22 %) |
| 1.200 Zeichen, Titel und Überschrift im Vektor, abwechselnd gemischt | 15 (25 %) | 9 (15 %) | 7 (12 %) |

- Die Variante ist an „entwicklung“ die beste von 32. Die neuen Fragen waren schon einmal gelesen: Ihre Zahl ist hier ein Hinweis, kein Beleg.
- Größere Abschnitte helfen auch den Wortstücken allein (60 % auf 33 %). Die Unterlagen sind kurz (rund 1.500 Zeichen), ein Abschnitt ist fast die ganze Unterlage: Bei langen Schriftstücken ist der Gewinn offen.
- Das Embedding-Modell allein verfehlt im großen Ordner 46 bis 62 %: Es trägt nur zusammen mit den Wortstücken.


Großer Ordner, 806 Unterlagen, Abschnitte: {'600 Zeichen': 3162, '600 Zeichen, Überschrift im Vektor': 3162, '1.200 Zeichen': 1770, '1.200 Zeichen, Überschrift im Vektor': 1770}
An „entwicklung“ am besten: 1.200 Zeichen, Überschrift im Vektor, abwechselnd

| Weg | bestaetigung 7.000 | bestaetigung 3.000 | messung 7.000 | messung 3.000 | entwicklung 7.000 | entwicklung 3.000 |
|---|---|---|---|---|---|---|
| 600 Zeichen, nur Wortstücke | 36 von 60 = 60 % (obere Grenze 71 %) | 41 von 60 = 68 % (obere Grenze 78 %) | 15 von 61 = 25 % (obere Grenze 35 %) | 19 von 61 = 31 % (obere Grenze 42 %) | 11 von 59 = 19 % (obere Grenze 29 %) | 12 von 59 = 20 % (obere Grenze 31 %) |
| 600 Zeichen, nur Vektor | 37 von 60 = 62 % (obere Grenze 72 %) | 40 von 60 = 67 % (obere Grenze 77 %) | 28 von 61 = 46 % (obere Grenze 57 %) | 30 von 61 = 49 % (obere Grenze 60 %) | 26 von 59 = 44 % (obere Grenze 56 %) | 33 von 59 = 56 % (obere Grenze 67 %) |
| 600 Zeichen, gleich gewichtet | 35 von 60 = 58 % (obere Grenze 69 %) | 40 von 60 = 67 % (obere Grenze 77 %) | 14 von 61 = 23 % (obere Grenze 34 %) | 21 von 61 = 34 % (obere Grenze 46 %) | 13 von 59 = 22 % (obere Grenze 33 %) | 23 von 59 = 39 % (obere Grenze 51 %) |
| 600 Zeichen, Vektor doppelt | 30 von 60 = 50 % (obere Grenze 61 %) | 40 von 60 = 67 % (obere Grenze 77 %) | 20 von 61 = 33 % (obere Grenze 44 %) | 20 von 61 = 33 % (obere Grenze 44 %) | 21 von 59 = 36 % (obere Grenze 47 %) | 23 von 59 = 39 % (obere Grenze 51 %) |
| 600 Zeichen, 3 feste Vektor-Plätze | 33 von 60 = 55 % (obere Grenze 66 %) | 37 von 60 = 62 % (obere Grenze 72 %) | 17 von 61 = 28 % (obere Grenze 39 %) | 20 von 61 = 33 % (obere Grenze 44 %) | 13 von 59 = 22 % (obere Grenze 33 %) | 22 von 59 = 37 % (obere Grenze 49 %) |
| 600 Zeichen, 5 feste Vektor-Plätze | 31 von 60 = 52 % (obere Grenze 63 %) | 39 von 60 = 65 % (obere Grenze 75 %) | 17 von 61 = 28 % (obere Grenze 39 %) | 28 von 61 = 46 % (obere Grenze 57 %) | 13 von 59 = 22 % (obere Grenze 33 %) | 32 von 59 = 54 % (obere Grenze 65 %) |
| 600 Zeichen, abwechselnd | 31 von 60 = 52 % (obere Grenze 63 %) | 36 von 60 = 60 % (obere Grenze 71 %) | 13 von 61 = 21 % (obere Grenze 32 %) | 16 von 61 = 26 % (obere Grenze 37 %) | 8 von 59 = 14 % (obere Grenze 23 %) | 12 von 59 = 20 % (obere Grenze 31 %) |
| 600 Zeichen, mit Titel-Rangliste | 28 von 60 = 47 % (obere Grenze 58 %) | 32 von 60 = 53 % (obere Grenze 64 %) | 9 von 61 = 15 % (obere Grenze 24 %) | 16 von 61 = 26 % (obere Grenze 37 %) | 14 von 59 = 24 % (obere Grenze 35 %) | 14 von 59 = 24 % (obere Grenze 35 %) |
| 600 Zeichen, Überschrift im Vektor, nur Wortstücke | 36 von 60 = 60 % (obere Grenze 71 %) | 41 von 60 = 68 % (obere Grenze 78 %) | 15 von 61 = 25 % (obere Grenze 35 %) | 19 von 61 = 31 % (obere Grenze 42 %) | 11 von 59 = 19 % (obere Grenze 29 %) | 12 von 59 = 20 % (obere Grenze 31 %) |
| 600 Zeichen, Überschrift im Vektor, nur Vektor | 31 von 60 = 52 % (obere Grenze 63 %) | 34 von 60 = 57 % (obere Grenze 68 %) | 19 von 61 = 31 % (obere Grenze 42 %) | 23 von 61 = 38 % (obere Grenze 49 %) | 19 von 59 = 32 % (obere Grenze 44 %) | 26 von 59 = 44 % (obere Grenze 56 %) |
| 600 Zeichen, Überschrift im Vektor, gleich gewichtet | 29 von 60 = 48 % (obere Grenze 60 %) | 34 von 60 = 57 % (obere Grenze 68 %) | 11 von 61 = 18 % (obere Grenze 28 %) | 16 von 61 = 26 % (obere Grenze 37 %) | 10 von 59 = 17 % (obere Grenze 27 %) | 17 von 59 = 29 % (obere Grenze 40 %) |
| 600 Zeichen, Überschrift im Vektor, Vektor doppelt | 25 von 60 = 42 % (obere Grenze 53 %) | 36 von 60 = 60 % (obere Grenze 71 %) | 16 von 61 = 26 % (obere Grenze 37 %) | 17 von 61 = 28 % (obere Grenze 39 %) | 17 von 59 = 29 % (obere Grenze 40 %) | 18 von 59 = 31 % (obere Grenze 42 %) |
| 600 Zeichen, Überschrift im Vektor, 3 feste Vektor-Plätze | 24 von 60 = 40 % (obere Grenze 51 %) | 29 von 60 = 48 % (obere Grenze 60 %) | 11 von 61 = 18 % (obere Grenze 28 %) | 14 von 61 = 23 % (obere Grenze 34 %) | 9 von 59 = 15 % (obere Grenze 25 %) | 17 von 59 = 29 % (obere Grenze 40 %) |
| 600 Zeichen, Überschrift im Vektor, 5 feste Vektor-Plätze | 26 von 60 = 43 % (obere Grenze 55 %) | 35 von 60 = 58 % (obere Grenze 69 %) | 11 von 61 = 18 % (obere Grenze 28 %) | 22 von 61 = 36 % (obere Grenze 47 %) | 10 von 59 = 17 % (obere Grenze 27 %) | 26 von 59 = 44 % (obere Grenze 56 %) |
| 600 Zeichen, Überschrift im Vektor, abwechselnd | 27 von 60 = 45 % (obere Grenze 56 %) | 31 von 60 = 52 % (obere Grenze 63 %) | 11 von 61 = 18 % (obere Grenze 28 %) | 14 von 61 = 23 % (obere Grenze 34 %) | 8 von 59 = 14 % (obere Grenze 23 %) | 10 von 59 = 17 % (obere Grenze 27 %) |
| 600 Zeichen, Überschrift im Vektor, mit Titel-Rangliste | 25 von 60 = 42 % (obere Grenze 53 %) | 28 von 60 = 47 % (obere Grenze 58 %) | 9 von 61 = 15 % (obere Grenze 24 %) | 14 von 61 = 23 % (obere Grenze 34 %) | 13 von 59 = 22 % (obere Grenze 33 %) | 16 von 59 = 27 % (obere Grenze 38 %) |
| 1.200 Zeichen, nur Wortstücke | 20 von 60 = 33 % (obere Grenze 45 %) | 23 von 60 = 38 % (obere Grenze 50 %) | 9 von 61 = 15 % (obere Grenze 24 %) | 13 von 61 = 21 % (obere Grenze 32 %) | 8 von 59 = 14 % (obere Grenze 23 %) | 11 von 59 = 19 % (obere Grenze 29 %) |
| 1.200 Zeichen, nur Vektor | 31 von 60 = 52 % (obere Grenze 63 %) | 39 von 60 = 65 % (obere Grenze 75 %) | 31 von 61 = 51 % (obere Grenze 62 %) | 34 von 61 = 56 % (obere Grenze 67 %) | 32 von 59 = 54 % (obere Grenze 65 %) | 35 von 59 = 59 % (obere Grenze 70 %) |
| 1.200 Zeichen, gleich gewichtet | 17 von 60 = 28 % (obere Grenze 39 %) | 24 von 60 = 40 % (obere Grenze 51 %) | 14 von 61 = 23 % (obere Grenze 34 %) | 19 von 61 = 31 % (obere Grenze 42 %) | 10 von 59 = 17 % (obere Grenze 27 %) | 20 von 59 = 34 % (obere Grenze 45 %) |
| 1.200 Zeichen, Vektor doppelt | 20 von 60 = 33 % (obere Grenze 45 %) | 22 von 60 = 37 % (obere Grenze 48 %) | 23 von 61 = 38 % (obere Grenze 49 %) | 24 von 61 = 39 % (obere Grenze 51 %) | 18 von 59 = 31 % (obere Grenze 42 %) | 19 von 59 = 32 % (obere Grenze 44 %) |
| 1.200 Zeichen, 3 feste Vektor-Plätze | 18 von 60 = 30 % (obere Grenze 41 %) | 34 von 60 = 57 % (obere Grenze 68 %) | 15 von 61 = 25 % (obere Grenze 35 %) | 33 von 61 = 54 % (obere Grenze 65 %) | 13 von 59 = 22 % (obere Grenze 33 %) | 29 von 59 = 49 % (obere Grenze 61 %) |
| 1.200 Zeichen, 5 feste Vektor-Plätze | 23 von 60 = 38 % (obere Grenze 50 %) | 39 von 60 = 65 % (obere Grenze 75 %) | 20 von 61 = 33 % (obere Grenze 44 %) | 34 von 61 = 56 % (obere Grenze 67 %) | 19 von 59 = 32 % (obere Grenze 44 %) | 34 von 59 = 58 % (obere Grenze 69 %) |
| 1.200 Zeichen, abwechselnd | 17 von 60 = 28 % (obere Grenze 39 %) | 25 von 60 = 42 % (obere Grenze 53 %) | 10 von 61 = 16 % (obere Grenze 26 %) | 14 von 61 = 23 % (obere Grenze 34 %) | 7 von 59 = 12 % (obere Grenze 21 %) | 10 von 59 = 17 % (obere Grenze 27 %) |
| 1.200 Zeichen, mit Titel-Rangliste | 21 von 60 = 35 % (obere Grenze 46 %) | 24 von 60 = 40 % (obere Grenze 51 %) | 11 von 61 = 18 % (obere Grenze 28 %) | 22 von 61 = 36 % (obere Grenze 47 %) | 15 von 59 = 25 % (obere Grenze 36 %) | 19 von 59 = 32 % (obere Grenze 44 %) |
| 1.200 Zeichen, Überschrift im Vektor, nur Wortstücke | 20 von 60 = 33 % (obere Grenze 45 %) | 23 von 60 = 38 % (obere Grenze 50 %) | 9 von 61 = 15 % (obere Grenze 24 %) | 13 von 61 = 21 % (obere Grenze 32 %) | 8 von 59 = 14 % (obere Grenze 23 %) | 11 von 59 = 19 % (obere Grenze 29 %) |
| 1.200 Zeichen, Überschrift im Vektor, nur Vektor | 31 von 60 = 52 % (obere Grenze 63 %) | 34 von 60 = 57 % (obere Grenze 68 %) | 28 von 61 = 46 % (obere Grenze 57 %) | 31 von 61 = 51 % (obere Grenze 62 %) | 30 von 59 = 51 % (obere Grenze 62 %) | 31 von 59 = 53 % (obere Grenze 64 %) |
| 1.200 Zeichen, Überschrift im Vektor, gleich gewichtet | 14 von 60 = 23 % (obere Grenze 34 %) | 21 von 60 = 35 % (obere Grenze 46 %) | 16 von 61 = 26 % (obere Grenze 37 %) | 21 von 61 = 34 % (obere Grenze 46 %) | 13 von 59 = 22 % (obere Grenze 33 %) | 18 von 59 = 31 % (obere Grenze 42 %) |
| 1.200 Zeichen, Überschrift im Vektor, Vektor doppelt | 19 von 60 = 32 % (obere Grenze 43 %) | 20 von 60 = 33 % (obere Grenze 45 %) | 22 von 61 = 36 % (obere Grenze 47 %) | 24 von 61 = 39 % (obere Grenze 51 %) | 16 von 59 = 27 % (obere Grenze 38 %) | 21 von 59 = 36 % (obere Grenze 47 %) |
| 1.200 Zeichen, Überschrift im Vektor, 3 feste Vektor-Plätze | 18 von 60 = 30 % (obere Grenze 41 %) | 33 von 60 = 55 % (obere Grenze 66 %) | 16 von 61 = 26 % (obere Grenze 37 %) | 29 von 61 = 48 % (obere Grenze 59 %) | 15 von 59 = 25 % (obere Grenze 36 %) | 29 von 59 = 49 % (obere Grenze 61 %) |
| 1.200 Zeichen, Überschrift im Vektor, 5 feste Vektor-Plätze | 22 von 60 = 37 % (obere Grenze 48 %) | 34 von 60 = 57 % (obere Grenze 68 %) | 20 von 61 = 33 % (obere Grenze 44 %) | 31 von 61 = 51 % (obere Grenze 62 %) | 17 von 59 = 29 % (obere Grenze 40 %) | 31 von 59 = 53 % (obere Grenze 64 %) |
| 1.200 Zeichen, Überschrift im Vektor, abwechselnd | 15 von 60 = 25 % (obere Grenze 36 %) | 23 von 60 = 38 % (obere Grenze 50 %) | 9 von 61 = 15 % (obere Grenze 24 %) | 14 von 61 = 23 % (obere Grenze 34 %) | 7 von 59 = 12 % (obere Grenze 21 %) | 9 von 59 = 15 % (obere Grenze 25 %) |
| 1.200 Zeichen, Überschrift im Vektor, mit Titel-Rangliste | 19 von 60 = 32 % (obere Grenze 43 %) | 24 von 60 = 40 % (obere Grenze 51 %) | 12 von 61 = 20 % (obere Grenze 30 %) | 21 von 61 = 34 % (obere Grenze 46 %) | 15 von 59 = 25 % (obere Grenze 36 %) | 18 von 59 = 31 % (obere Grenze 42 %) |

Verfehlt mit dem bisherigen Weg (Soll-Datei, Dateien vorn):
- Bis wann müssen wir bei Brunnhuber Bescheid geben, wenn wir nach 2031 in der Halle bleiben wollen? -> mietvertrag_werkhalle_haslingbrueck.pdf | mietvertrag_werkhalle_haslingbrueck.pdf, behoerde_dichtscheiben_zirbengrat_00390.pdf, behoerde_aktenmappen_distelhorst_00355.pdf, bauamt_baugenehmigung_lagerzelt.pdf, behoerde_kaffeekapseln_foehrnitz_00480.pdf
- Ab welcher Summe pro Defekt in der Halle zahlt nicht mehr unsere Firma, sondern Brunnhuber? -> mietvertrag_werkhalle_haslingbrueck.pdf | mietvertrag_werkhalle_haslingbrueck.pdf, versicherung_dichtscheiben_haeglisbueren_00658.pdf, versicherung_schutzbrillen_fuchsgruen_00090.pdf, versicherung_klebebandrollen_kraehenbrink_00028.pdf, versicherung_druckerpatronen_gamskogl_00364.pdf
- Wie viel Gewicht verträgt der Untergrund in unserer Halle an der Gerbergasse? -> mietvertrag_lager_rietwilen.pdf | mietvertrag_lager_rietwilen.pdf, bauamt_baugenehmigung_lagerzelt.pdf, offerte_dachsanierung_rietwilen.pdf, aushang_parkordnung_hof.pdf, kundeninformation_preisanpassung_2027.pdf
- Wo dürfen die Jungs in Aschbachried eine Zigarette anzünden? -> mietvertrag_monteurwohnung.pdf | richtlinie_klebebandrollen_guemlikon_00425.pdf, aushang_kabeltrommeln_arvenboden_00271.pdf, aushang_europaletten_murmeljoch_00460.pdf, aushang_dichtscheiben_erlenbuettel_00717.pdf, mietvertrag_monteurwohnung.pdf
- Wie lange dauert's, bis Obermeier da ist, wenn jemand im Lift feststeckt? -> wartung_aufzug_2026.pdf | email_warnwesten_hagedorn_00758.pdf, it_nutzungsrichtlinie.pdf, email_versandetiketten_kranzheim_00620.pdf, email_rohrschellen_quendelrode_00594.pdf, lieferschein_netzwerkdosen_quendelrode_00574.pdf
- Wer von uns ist für unseren Lastenaufzug zuständig? -> wartung_aufzug_2026.pdf | wartung_aufzug_2026.pdf, rechnung_kabeltrommeln_kiebitzdamm_00163.pdf, richtlinie_farbrollen_chruezflue_00450.pdf, richtlinie_europaletten_rebhuesli_00017.pdf, mietvertrag_freiflaeche_iltisdiek_00142.pdf
- Ab welchem Wert muss ich beim Kessel von Kainz was reinlaufen lassen? -> wartung_heizung_gasbrennwert.pdf | wartung_heizung_gasbrennwert.pdf, liefervertrag_befestigungstechnik.pdf, richtlinie_leuchtstoffroehren_kraehenbrink_00599.pdf, richtlinie_pflanzschalen_ankenbueel_00731.pdf, richtlinie_aktenmappen_kranzheim_00269.pdf
- Wer darf bei uns vor dem Flexen die Sensoren an der Decke stilllegen? -> wartung_brandmeldeanlage.pdf | wartungsvertrag_absauganlage_quittstedt_00119.pdf, wartungsvertrag_rampenueberladebruecke_wermutshagen_00187.pdf, wartungsvertrag_kaelteanlage_vogtsloh_00527.pdf, wartungsvertrag_zutrittskontrolle_arvenboden_00428.pdf, wartungsvertrag_sprinkleranlage_drosselkamp_00103.pdf
- Wer blecht, wenn bei der Signalbau-Anlage umsonst die Sirene losheult, weil jemand beim Flexen nichts deaktiviert hat? -> wartung_brandmeldeanlage.pdf | wartungsvertrag_telefonanlage_gruetschikon_00354.pdf, wartungsvertrag_schrankenanlage_ulmenroda_00637.pdf, bezirkshauptmannschaft_betriebsanlage_muehlfelden.pdf, wartungsvertrag_hebebuehne_gruetschikon_00510.pdf, wartungsvertrag_schrankenanlage_rebhuesli_00082.pdf
- Wie rasch kommt Aigner, wenn in Mühlfelden eine Einfahrt nicht mehr aufgeht? -> wartung_rolltore_muehlfelden.pdf | bezirkshauptmannschaft_betriebsanlage_muehlfelden.pdf, auftragsbestaetigung_kaffeekapseln_vogtsloh_00544.pdf, auftragsbestaetigung_arbeitsleuchten_nebelkoog_00448.pdf, wartung_rolltore_muehlfelden.pdf, auftragsbestaetigung_treppe_familie_egger.pdf
- Wie lange haben wir Zeit, beim Sägewerk offensichtliche Schäden an den Brettern zu reklamieren? -> liefervertrag_schnittholz.pdf | versicherung_dichtscheiben_kiebitzdamm_00421.pdf, versicherung_schutzbrillen_kaltenpoell_00264.pdf, versicherung_arbeitsleuchten_guemlikon_00139.pdf, versicherung_ordnerruecken_arvenboden_00122.pdf, versicherung_schutzbrillen_erlenbuettel_00515.pdf
- Was müssten wir bei der Sonnfeld-PV noch separat bezahlen, weil es in der Summe fehlt? -> angebot_photovoltaik_hallendach.pdf | angebot_photovoltaik_hallendach.pdf, rechnung_pflanzschalen_ulmenroda_00571.pdf, rechnung_reinigungsbuersten_chaltikon_00503.pdf, rechnung_pflanzschalen_quittstedt_00039.pdf, rechnung_kabeltrommeln_kiebitzdamm_00163.pdf

Maschine: Intel(R) Xeon(R) 6975P-C [Cloud, GitHub-Läufer, nur AVX2].
