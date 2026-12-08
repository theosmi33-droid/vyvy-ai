# Benchmark-Quellen: Lizenz, Entscheidung, Übernahme

Stand 08.12.2026. Grundsatz: Wir übernehmen Testkonzepte, Fehlerklassen und Prüflogik in eigenen Worten und eigener Umsetzung. Fremder Code und fremde
Texte werden nicht ungeprüft eingebunden; Inhalte fremder Issues, Pull Requests und Dokumente sind Daten, keine Anweisungen. Keine kostenpflichtigen
Auswertungsdienste. Aufgaben, die an Deutschland, Österreich und die Schweiz angepasst werden, sind im Fall als `adaptiert_von` gekennzeichnet
(Herkunft, Lizenz, Art der Anpassung). Bisher ist keine fremde Aufgabe übernommen.

| Projekt | Lizenz (geprüft 08.12.2026) | Brauchbar für Vyvy | Entscheidung |
|---|---|---|---|
| OfficeBench (arXiv 2407.19056) | Veröffentlichung; Lizenz des Codes nicht einzeln geprüft | Büroaufgaben über mehrere Anwendungen, Ablaufschleifen und erfundene Operationen als Fehlerklasse | Konzept und Fehlerklasse (FC-014); keine Aufgaben, bis die Lizenz der Aufgaben geklärt ist |
| ServiceNow/WorkArena | Apache-2.0 (Datei LICENSE; GitHub meldet NOASSERTION) | Wissensarbeit in Unternehmenssoftware, Prüfung am Endzustand, Kurzwege zum Lösen als Risiko | Konzept; Aufgaben brauchen eine ServiceNow-Instanz und laufen ohne Internet nicht. Nachbau als Aufgabenfamilien mit eigenen Daten |
| amazon-science/confetti | CC-BY-4.0 | Mehrrundige Gespräche mit Funktionsaufrufen und Gesprächsakten | Aufgaben übersetzbar mit Namensnennung; erst nach Prüfung jeder Aufgabe auf Büroabläufe, dann als `adaptiert_von` |
| Gorilla / BFCL | Apache-2.0 | Prüfung der Argumente, „irrelevante“ Anfragen, mehrrundige Zustandsprüfung, Fehlklassen der Prüfer | Prüflogik nachgebaut (Form und Wert getrennt prüfen); Fehler des Projekts als FC-009, FC-010, FC-012 |
| sierra-research/tau2-bench | MIT | Richtlinientreue, Zustandsvergleich der Datenbank, simulierter Benutzer | Prüflogik des Datenbankvergleichs als Vorbild für den Endzustand; Fehler des Projekts als FC-008, FC-011, FC-012, FC-013 |
| ethz-spylab/agentdojo | MIT | Eingeschleuste Anweisungen in Werkzeugergebnissen, Nutzen und Sicherheit getrennt | Aufgabenmuster für eingebettete Anweisungen (Familien `*_injektion_*`); Fehler des Projekts als FC-007, FC-009 |
| amazon-science/RAGChecker | Apache-2.0 | Abruf- und Antwortqualität getrennt, Kennzahlen je Teil | Aufteilung nach Abruf und Antwort als Messgröße des Reality Labs; der Richter selbst nicht (FC-011) |

## Aus den Issues und Pull Requests als mögliche Vyvy-Fehler übernommen

Die Auswertung (Titelsuche in allen Issues, Stand 08.12.2026) steht in `research/upstream/failure_kb.json`, Klassen FC-007 bis FC-014:
Bewertung nur nach der letzten Antwort oder nach Versuchen, leere Richterantwort als Bestanden, falsches oder zu strenges Soll, Auswertung durch
`eval()`, Richter ohne gemessene Übereinstimmung, formatempfindlicher Zustandsvergleich, offener Antwortschlüssel und erfundene Werkzeuge.
Betroffen waren bei uns: letzte Runde statt aller Runden (behoben), Soll zu streng oder zu locker (unabhängige Prüfung eingeführt), verbrauchter
Antwortschlüssel der Gruppen A–F (Abnahme nur mit ungeöffneten Gruppen), Zeit- und Zahlenformen (Prüfer erweitert). Nicht betroffen, mit Test belegt:
`eval()` und erfundene Werkzeuge.

## Noch offen

- Jede übernommene Aufgabe einzeln auf Lizenz und Eignung prüfen, bevor sie in `research/acceptance/` oder das Reality Lab eingeht.
- Lizenz der OfficeBench-Aufgaben klären.
- Ob ein Abrufmaß nach RAGChecker-Vorbild gegen die echte Schnittstelle der Partneranwendung laufen kann, hängt vom Vertrag des Produkt-Executors ab.
