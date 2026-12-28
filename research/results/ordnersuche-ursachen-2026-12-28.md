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
