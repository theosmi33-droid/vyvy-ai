# Ordnersuche auf echter Größe und Ursachen der Synonym-Lücke (28.12.2026)

Alles [Cloud], GitHub-Läufer mit 4 Threads. Werkzeug `tools/live/ordnersuche_gross.py`, Wortstücke zu fünf Zeichen plus Granite 97M.

| Lauf | Stand | Teil | Prozessor |
|---|---|---|---|
| 52365084072 | `99511a19` | Synonyme (kurze Unterlagen) | AMD EPYC 7763 |
| 52365084072 | `99511a19` | Speicher neben dem 8-GB-Stresstest | je Variante eine eigene Maschine |
| 52374921724 | `46e71ae9` | Größe (berichtigt) | AMD EPYC 9V74 |
| 52374921724 | `46e71ae9` | Gegenprüfung an langen Unterlagen | AMD EPYC 7763 |

## Test-Ordner

825 echte Dateien, 1.589.913 gelesene Zeichen, 21 MB: erfundene Rechnungen, Verträge, Protokolle, Briefe und Mails als PDF und Word, 37 Scans, 39 Dateien mit gesperrtem Inhalt (Tabellen, Personenlisten, Excel, E-Rechnung), dazu die 40 Unterlagen mit Fragen. Gelesen wird mit demselben Leser und denselben Sperren wie im Fundstellen-Pfad (`vyvy_core/mikro_lesen.py`). Mails liegen als PDF oder Word vor, weil der Leser `.eml`, `.msg` und `.txt` nicht liest.

## Größe

| Messgröße | Wert |
|---|---|
| Erstaufbau | 328 s (Lesen 90 s, davon Texterkennung 77 s für 41 Dateien; Einbetten 235 s) |
| Prüfung ohne Änderung | unter 0,1 s |
| Nachindexieren von 10 neuen, 10 geänderten, 10 gelöschten Dateien | 4,8 s |
| Index auf der Platte | 19,2 MiB, 3.203 Abschnitte |
| Suche je Frage, Median / 95. Perzentil | 0,07 s / 0,08 s |
| Spitze je Prozess: Embedding-Server / Suche / Indexieren / Texterkennung | 235 / 61 / 136 / 136 MiB |
| Abschnitte mit geschützter Angabe aus den 39 gesperrten Dateien | 0 |
| Gelöschter Text in Abschnitten oder in der Indexdatei | 0 von 10 Marken |
| Geänderte und neue Inhalte gefunden | 10 von 10 und 10 von 10 |

Zusatz-Speicher beim Suchen 296 MiB (Grenze 350 MiB eingehalten). Beim Indexieren mit Texterkennung sind es zusammen rund 507 MiB (Summe der Einzelspitzen), also darüber.

## Speicher neben dem 8-GB-Fundstellen-Pfad (Grenze 3.800 MiB, ohne Auslagern)

| Neben dem Stresstest läuft | Ergebnis | Spitze der Gruppe | Antwortzeit Median / p90 | Prozessor |
|---|---|---|---|---|
| nichts | bestanden | 3.520 MiB, Grenze nie erreicht | 12,0 / 33,1 s | AMD EPYC 9V74 |
| Embedding-Server und Suche | bestanden | 3.800 MiB, Grenze 14-mal erreicht, kein OOM | 16,5 / 44,8 s | AMD EPYC 7763 |
| ununterbrochenes Indexieren | **nicht bestanden** (4 von 12 Punkten) | 3.800 MiB, Grenze 114-mal erreicht, kein OOM | 60,1 / 105,0 s, Zeitüberschreitungen bei 120 s | Intel Xeon 6975P-C |

Die Antwortzeiten stammen von verschiedenen Prozessoren und sind nicht direkt vergleichbar. Auf demselben Prozessortyp (EPYC 7763) lag der frühere Lauf ohne Ordnersuche (52116549285) bei 15 / 40 s. Beim dritten Lauf ist offen, wie viel Anteil Rechenzeit und wie viel Speicherdruck haben. Mit Suche bleibt unter der Grenze keine Reserve. Nicht gemessen: Indexieren nur in den Pausen zwischen zwei Fragen.

## Synonym-Lücke

Frischer Satz `ordnersuche_synonym.json`: 40 Unterlagen (1.500 bis 4.800 Zeichen), 100 Fragen, davon 70 ohne gemeinsames Wortstück mit der Antwortzeile. Auswahlregel vor dem Lauf festgelegt: gewählt an „entwicklung“, gezählt an „messung“. Verfehlt = nötige Zeile nicht unter 7.000 Zeichen.

Großer Ordner, „messung“, 35 umschriebene Fragen:

| Schritt | verfehlt | Befund |
|---|---|---|
| heutiger Stand (600 Zeichen, beide Ranglisten gleich per RRF) | 10 | |
| 3 oder 5 feste Vektor-Plätze | 12 | Das Mischen ist nicht die Ursache |
| Vorsätze query/passage | 11 | ohne Wirkung |
| Titel und Überschrift im Vektor | 4 | **größter Hebel** |
| Absätze mit Titel und Überschrift | 2 | |
| gewählt: Absätze mit Kopf, abwechselnd gemischt | 2 | 3.000 Zeichen: 9 |

Ohne den Titel weiß der Vektor nicht, zu welcher von hunderten ähnlichen Unterlagen ein Abschnitt gehört: Die nötige Stelle lag allein nach Vektor häufig erst auf Platz 1.000 bis 2.000.

**Gegenprüfung an langen Unterlagen** (`ordnersuche_lang.json`, 12 Unterlagen zu rund 12.000 Zeichen, 60 Fragen; schon verbraucht, also nur Warnsignal), großer Ordner, alle 60 Fragen:

| Variante | verfehlt | davon umschrieben (40) |
|---|---|---|
| heutiger Stand | 27 | 26 |
| gewählt: Absätze mit Kopf, abwechselnd | 22 | 22 |
| Absätze mit Kopf, gleich gemischt | 16 | 16 |

Das vorab festgelegte Kriterium (weniger verfehlt als heute) ist erfüllt, der Gewinn aber viel kleiner als an den kurzen Unterlagen. Die Variante mit gleichem Mischen steht an beiden Sätzen zusammen am besten; das ist nachträglich gelesen und kein Beleg.

Kosten der Absatz-Abschnitte im großen Ordner: 4.585 statt 3.203 Abschnitte, Einbetten 282 statt 221 s. Die Indexgröße ist damit auf rund 27 MiB geschätzt, nicht gemessen.

## Grenzen

- Beide Fragensätze und die Ablenkung sind von Modellen oder aus Vorlagen erzeugt; kein unabhängiger Nachweis. Jede Frage nennt die Firma oder den Ort, was dem Titel im Vektor hilft. Ohne diese Angabe ist der Gewinn wahrscheinlich kleiner.
- Umschriebene Fragen an langen Unterlagen bleiben zu mehr als der Hälfte unbeantwortet.
- Gemessen ist, ob die Stelle beim Modell ankommt, nicht die Antwort.
- PDFs mit mehr als 10 Seiten liest der Leser nicht; sie fehlen im Index.
- Speicher und Zeiten gelten für GitHub-Läufer, nicht für Büro-PCs.
- Der erste Größenlauf zählte umbrochene Sätze über zwei Abschnitte als verfehlt (25 statt 22 von 100); berichtigt in `46e71ae9`.
