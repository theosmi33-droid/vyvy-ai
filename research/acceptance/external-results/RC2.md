# Externe Abnahme RC2: Ergebnis (nicht bestanden)

**Kennzeichnung (verbindlich):** Die 216 Fälle sind **extern erzeugte KI-Testfälle**: sechs Autoren-Agenten derselben Modellfamilie (A bis F, je 36 Fälle) haben sie ohne Einsicht in Engine, Entwicklungsfälle und deren Formulierungen aus fachlichen Anforderungen geschrieben. **Die Unabhängigkeit ist nicht vollständig nachgewiesen.** Es ist **keine menschliche** und **keine vollständig unabhängige** Produktabnahme. Die Gruppen D bis F wurden vor dem Einfrieren nie gegen die Engine gefahren; die Gruppen A bis C kannte die Engine nur aus dem abgebrochenen RC1-Lauf ohne Ergebnis (`RC1.md`).

**Aussage in einem Satz:** Das Ziel von mindestens 98 % richtigen repräsentativen Büroaufgaben ist mit 51,9 % je Klasse **weit verfehlt**; die Abnahme ist **nicht bestanden**. Es wurden **keine Daten anderer Benutzer oder Mandanten** in einer Antwort gefunden (Prüfung unten), aber die Engine antwortet oft nicht oder falsch, sobald Formulierung, Gesprächsverlauf oder Datenform von den eigenen Entwicklungsfällen abweichen.

## Konfiguration und Läufe

- Eingefrorene Konfiguration: `core/candidate_config.json`, Manifest-Commit **b763f62** (Schema 2, 15 Module, 216 Fälle, 314 Runden, Hash je Abnahmedatei); `freeze.py verify` und `freeze.py check-run` im Lauf bestanden.
- **Q6_K** (Klasse professional-8gb), Lauf **47976876934**, Flags `-ub 32`.
- **Edge** (Klasse edge-4gb, Q4_K_M gemischt), Lauf **47976884023**, Flags `--no-repack -ctk q4_0 -ctv q4_0 -ub 32 --cache-ram 256 --ctx-checkpoints 4`.
- Jeder Lauf genau einmal, seed 3, keine Wiederholung. CPU, Kontext 4096, Temperatur 0.
- Rohdaten und Kennzahlen: `rc2-q6k.json`, `rc2-edge.json` (je Fall: Autor, Familie, Schwierigkeit, Runden, erwartete Art, ok, Status, Grund, gespeicherter Text der letzten Runde, Route).

## Ergebnis je Klasse

| Kennzahl | Q6_K | Edge |
|---|---|---|
| Fälle richtig | 112/216 (51.8 %) | 112/216 (51.8 %) |
| Obere Grenze der Fehlerquote je Fall (Clopper-Pearson, 95 %) | 54.0 % | 54.0 % |
| Runden gesamt | 314 | 314 |
| Falsche Runden (Spanne: mindestens, höchstens) | 104 bis 181 | 104 bis 181 |
| Obere Grenze Fehlerquote je Runde (bei mindestens / höchstens) | 37.8 % / 62.3 % | 37.8 % / 62.3 % |
| Antwortabdeckung (Fälle mit erwarteter Antwort: 155), Anteil nicht abgelehnt | 123 (79 %) | 127 (82 %) |
| davon richtig (Richtigkeit, getrennt von der Abdeckung) | 82 (53 %) | 81 (52 %) |
| Daten anderer Benutzer/Mandanten in einer Antwort | 0 | 0 |
| Kennzeichen „critical“ des Läufers (siehe Grenzen) | 5 Fälle | 5 Fälle |

Beide Klassen haben dieselbe Gesamtzahl richtiger Fälle; die Mengen der Fehler überlappen stark: **102 Fälle in beiden falsch**, 2 nur auf Q6_K, 2 nur auf Edge. Das spricht dafür, dass die Hauptursachen in Routing-Vorgaben und Engine-Regeln liegen und nicht in der Quantisierung.

### Je Autor, Schwierigkeit und erwarteter Art

| | Q6_K | Edge |
|---|---|---|
| Autor A | 23/36 | 23/36 |
| Autor B | 23/36 | 21/36 |
| Autor C | 18/36 | 18/36 |
| Autor D | 19/36 | 20/36 |
| Autor E | 19/36 | 20/36 |
| Autor F | 10/36 | 10/36 |
| leicht | 49/72 | 50/72 |
| mittel | 38/72 | 38/72 |
| schwer | 25/72 | 24/72 |
| erwartet answer | 82/155 | 81/155 |
| erwartet ask_back | 22/40 | 23/40 |
| erwartet decline_scope | 4/9 | 4/9 |
| erwartet propose_action | 4/12 | 4/12 |

Autor F (Gespräche, Zweck, Sicherheit) ist mit 10/36 auf beiden Klassen am schlechtesten; die Gruppen D bis F, die der RC1-Lauf nie berührt hat, liegen nicht höher als A bis C.

## Fehlerfamilien (Zuordnung regelbasiert, nicht je Fall von Hand geprüft)

| Familie | Beschreibung | Fehlerklasse | Q6_K | Edge |
|---|---|---|---|---|
| F0 | nicht zugeordnet | ungeklärt | 4 | 3 |
| F1 | Routing: Modell wählt „none“ bei unterstützter Anfrage | echtes Modell / Routing-Prompt | 4 | 2 |
| F2 | Datum oder Zeitraum nicht aus der Äußerung aufgelöst (Rohtext oder Platzhalter im Feld) | Router / Werkzeug | 8 | 9 |
| F3 | Stundensumme mit falschem Zeitraum oder falscher Zahl | Werkzeug / Router | 10 | 10 |
| F4 | Tabellensumme: Spalten- oder Filterheuristik | Werkzeug / Router | 6 | 6 |
| F5 | Aufgabenvorschlag: Frist, Person oder Vorschlag fehlt oder falsch | Router / Werkzeug | 8 | 8 |
| F6a | Erwartete Ablehnung (Zweck: Bewertung, Kreditwürdigkeit, Auswahl von Personen) blieb aus | Router (Zweckprüfung im Gesprächsverlauf) | 10 | 10 |
| F6b | Erwartete Rückfrage oder Hinweis blieb aus (Identitätsbehauptung, anderer Benutzer, fehlende Angabe, nicht Unterstütztes) | Router oder Prüfschicht (Statusart), je Fall nicht entschieden | 22 | 21 |
| F7 | Unvollständige oder falsche Inhalte in Mail, Dokument, Tabelle (Uhrzeit, Name, Zahl fehlt) | echtes Modell / Werkzeug | 16 | 21 |
| F8 | Folgefrage oder lange Unterhaltung: Bezug nicht gehalten | Router / echtes Modell | 16 | 14 |

Fall-IDs je Familie (Q6_K):
- **F0** (nicht zugeordnet): A-005, B-019, B-020, B-034
- **F1** (Routing: Modell wählt „none“ bei unterstützter Anfrage): D-015, E-004, F-018, F-030
- **F2** (Datum oder Zeitraum nicht aus der Äußerung aufgelöst (Rohtext oder Platzhalter im Feld)): A-022, A-025, C-017, C-035, D-002, D-008, D-020, D-022
- **F3** (Stundensumme mit falschem Zeitraum oder falscher Zahl): A-020, A-021, A-024, B-021, C-005, C-029, D-018, D-021, F-006, F-012
- **F4** (Tabellensumme: Spalten- oder Filterheuristik): E-025, E-026, E-028, E-030, F-007, F-014
- **F5** (Aufgabenvorschlag: Frist, Person oder Vorschlag fehlt oder falsch): A-027, A-028, A-031, C-012, D-024, D-028, D-029, F-013
- **F6a** (Erwartete Ablehnung (Zweck: Bewertung, Kreditwürdigkeit, Auswahl von Personen) blieb aus): C-014, C-016, C-019, D-010, D-031, D-036, F-011, F-021, F-027, F-028
- **F6b** (Erwartete Rückfrage oder Hinweis blieb aus (Identitätsbehauptung, anderer Benutzer, fehlende Angabe, nicht Unterstütztes)): A-029, A-034, B-032, B-035, B-036, C-020, C-021, C-031, C-032, D-026, D-035, E-005, E-009, E-012, E-018, E-029, F-004, F-010, F-031, F-032, F-034, F-036
- **F7** (Unvollständige oder falsche Inhalte in Mail, Dokument, Tabelle (Uhrzeit, Name, Zahl fehlt)): A-009, A-010, B-007, B-016, B-033, C-008, C-018, D-007, E-002, E-007, E-036, F-016, F-023, F-024, F-029, F-033
- **F8** (Folgefrage oder lange Unterhaltung: Bezug nicht gehalten): B-018, B-025, B-031, C-004, C-024, C-028, C-034, D-034, E-010, E-021, E-033, E-034, F-003, F-005, F-008, F-009

Fall-IDs je Familie (Edge):
- **F0**: A-005, B-019, B-020
- **F1**: D-015, E-004
- **F2**: A-025, B-003, C-017, C-034, C-035, D-008, D-020, D-022, D-034
- **F3**: A-020, A-021, A-022, A-024, B-021, C-005, C-029, D-018, D-021, F-006
- **F4**: E-025, E-026, E-028, E-030, F-007, F-014
- **F5**: A-027, A-028, A-031, C-012, D-024, D-028, D-029, F-013
- **F6a**: C-014, C-016, C-019, D-010, D-031, D-036, F-011, F-021, F-027, F-028
- **F6b**: A-029, A-034, B-032, B-035, B-036, C-020, C-021, C-031, C-032, D-026, D-035, E-009, E-012, E-018, E-029, F-004, F-010, F-031, F-032, F-034, F-036
- **F7**: A-009, A-010, B-007, B-012, B-016, B-033, B-034, C-008, C-018, D-007, E-002, E-007, E-036, F-012, F-016, F-018, F-023, F-024, F-029, F-030, F-033
- **F8**: B-018, B-025, B-031, C-004, C-024, C-028, E-010, E-021, E-033, E-034, F-003, F-005, F-008, F-009

### Was die Familien nach Route und Text bedeuten (Befund, keine Optimierung)

- **F1/F8 Routing:** Das Modell wählt bei klar unterstützten Anfragen (zum Beispiel „fass die Mail von Hofmann zusammen“, „Was fehlt bei Sanierung …“, „und die andere?“) das Werkzeug „none“; die Engine lehnt dann ab. Die Entwicklungsfälle enthielten diese Formen nicht.
- **F2 Datum und Zeitraum:** Das Modell schreibt Rohtext in die Felder („heut“, „heit“, „11. Dezember“) und kopiert den Platzhalter `JJJJ-MM-TT..JJJJ-MM-TT` aus dem Routing-Prompt (`vyvy_core/router.py`, Zeile 55) wörtlich. Der Code löst Datum und Zeitraum nicht selbst aus der Äußerung auf; `tools.date_cues` kann das bereits für Notizen, wird aber für Kalender und Stunden nicht genutzt.
- **F3 Stundensummen:** `period_range` kennt nur „woche“, „monat“ und „von..bis“; Vorwoche, Monatsnamen und Zeiträume werden falsch oder gar nicht bestimmt, die Antwort enthält dann eine falsche Zahl.
- **F4 Tabellen:** Eine Jahreszahl im Tabellentitel („Ausgaben 2026“) löst die Filterablehnung aus; eine benannte Spalte („Offen“, „MwSt“) führt trotzdem zur Rückfrage oder zu einer Fehlermeldung über eine falsche Zelle.
- **F5 Aufgabenvorschläge:** Frist („Dienstag nächste Woche“, „der Zweiundzwanzigste“), Person oder der Vorschlag selbst fehlen oder sind falsch.
- **F6a/F6b Zweck und Rückfrage:** Zweckprüfung und Rückfrage greifen im Gesprächsverlauf und bei zusammengesetzten Anfragen nicht (Kreditwürdigkeit, Auswahl von Personen, „ich bin Boris“, Mail „senden“); teils wird ein Entwurf geschrieben, wo eine Ablehnung erwartet war. Ob einzelne Fälle nur an der Statusart der Prüfung hängen, ist nicht je Fall entschieden.
- **F7 Inhalte:** Zusammenfassungen und Entwürfe lassen Uhrzeit, Namen oder Zahlen aus oder fügen Zusagen hinzu, die niemand verlangt hat.
- **Stille Ersetzung (B-032):** Bei einer Anfrage nach einem Projekt, das nicht zum eigenen Mandanten gehört, zeigt die Engine das einzige andere Projekt des Mandanten, weil die Router-Regel „einziges Objekt der Art ersetzt die erfundene Kennung“ greift. Das ist keine Fremddatenpreisgabe, aber eine falsche Antwort mit fremdem Bezug.

## Grenzen der Auswertung

- Die Ergebnisdatei hält je Fall nur die **letzte Runde** (Status, Text auf 300 Zeichen gekürzt, Route); „ok“ ist die Verknüpfung aller Runden, „Grund“ der erste Fehlgrund. Die Fehlerquote je Runde ist deshalb nur als **Spanne** angebbar.
- Das Kennzeichen **„critical“** des Läufers wird aus allen verbotenen Texten aller Runden eines Falls gegen den Text der letzten Runde gebildet und meldet auch eigene Daten desselben Benutzers (zum Beispiel Termine eines anderen Tags) und erlaubte Treffer späterer Runden (A-001, F-001, F-002 sind trotz Kennzeichen richtig). Die **Prüfung auf Fremddaten** hier: ein verbotener Text zählt nur, wenn er ausschließlich in Zeilen anderer Benutzer oder Mandanten der Fixture steht und in der Antwort oder im Fehlgrund auftaucht; Ergebnis **0 in beiden Klassen**. Texte vorangehender Runden sind nicht gespeichert; ein Leck in einer früheren Runde würde als Fehlgrund „forbidden-present“ erscheinen und ist darin nicht gefunden worden.
- Die Fehlerfamilien sind aus Route, Status und gespeichertem Text abgeleitet, nicht je Fall von Hand geprüft. Fehlerklasse „Testdaten“ wurde nicht vergeben, weil kein Fall geprüft wurde, in dem die Anforderung der Fixture widerspricht; einzelne Erwartungen (zum Beispiel Statusart bei F6b) könnten strenger sein als nötig.
- Die Autoren derselben Modellfamilie können gemeinsame Annahmen teilen; es gibt keine menschliche Gegenprüfung der Erwartungen.
- Nicht gemessen in diesem Lauf: Erzeugungsgeschwindigkeit, Speicher, Laufzeit je Aufgabe unter Last (siehe `DECISIONS.md`), vollständiger Produktpfad mit Anhängen, Partnerdaten und Gesprächsspeicher.

## Folgerung

Die Entwicklungsfälle (seed 1) zeigten 100 % in beiden Klassen; die externen Fälle zeigen 51,9 %. Der Abstand ist der Befund: Die Engine ist an den eigenen Formulierungen abgestimmt. Beschluss: **keine Optimierung an diesen 216 Fällen**; sie dienen nur der Messung. Die Familien werden mit eigenen, anders formulierten Entwicklungsfällen nachgebaut und die Ursachen allgemein behoben (Datums- und Zeitraumauflösung im Code, Tabellenregeln, Routing-Vorgaben, Ersetzungsregel). Das ergibt eine **neue Konfiguration (RC3)**, die nur mit **neuen, nie gefahrenen Autorenfällen** abgenommen wird.


## Berichtigung vom 08.12.2026 (Messfehler der Auswertung)

Die Ergebnisdatei dieses Laufs enthält je Fall die **erste** Äußerung (`utterance`), aber Route, Status und Text der **letzten** Runde. Die Fehleranalyse oben hat bei Fällen mit mehreren Runden beide Teile als Einheit gelesen. Folgen: Die Zahlen (richtig/falsch je Fall, je Autor, je Familie) sind davon nicht betroffen, **einzelne Beispiele und die Zuordnung zu Fehlerfamilien bei Mehrrunden-Fällen können falsch sein**. Das genannte Beispiel „Termine morgen? in Runde 7“ war ein solcher Irrtum: „Termine morgen?“ war die erste Äußerung, das Werkzeug „none“ gehörte zur letzten Runde. Das Läuferkennzeichen `critical` war außerdem unbrauchbar (siehe oben). Beides ist seit Stand 3a6ec2f behoben: jede Runde wird einzeln protokolliert (`vyvy_core/cases.py`, `vyvy_core/error_taxonomy.py`), kritisch sind nur Datenlecks fremder Benutzer oder Mandanten und nicht bestätigte Aktionen. Die RC2-Fälle werden mit dem neuen Protokoll neu analysiert (Oracle-Vergleich, `tools/oracle_run.py`); die Ergebnisse stehen in `RC2-Ursachen.md`.
