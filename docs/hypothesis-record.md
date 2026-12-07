# Vorlage: Hypothese vor einem größeren Versuch

Ein Versuch, der Rechenzeit über einen einzelnen Lauf hinaus verbraucht, beginnt mit diesem Datensatz in `research/DECISIONS.md` (oder im Ticket). Ohne ausgefüllte Felder wird er nicht gestartet. Gleiche Läufe ohne neue Erkenntnis und die ungeprüfte Kombination mehrerer Optimierungen sind ausgeschlossen.

| Feld | Inhalt |
|---|---|
| Problem | Was ist beobachtet oder gemeldet (Lauf-ID, Ticket, Fehlerklasse FC-nnn)? |
| Bekannte Ursache oder Hypothese | Eine Ursache, als Annahme gekennzeichnet, solange nicht gemessen. |
| Referenz | Wogegen wird verglichen (Konfiguration, Revision, Lauf-ID)? |
| Erwarteter Nutzen | Welche Kennzahl ändert sich um wie viel, und warum ist das für die Büroaufgaben wichtig? |
| Komponente | Ein Modul oder eine Einstellung; nicht mehrere zugleich. |
| Messmethode | Werkzeug, Wiederholungen, Stichprobe; bei Fehlerraten die obere Grenze. |
| Erfolgskriterium | Zahl und Richtung, vor dem Lauf festgelegt. |
| Höchstaufwand | Läufe, Läuferminuten, Grenze der freien Mittel (kein Abrechnungsrisiko). |
| Abbruchkriterium | Ab wann der Versuch endet, ohne weiter zu probieren. |
| Stufe der Prüfpyramide | 1 statisch/Einheit, 2 Engine ohne Modell (Eigenschaften, Zustandsautomaten), 3 gezielte Modellläufe der betroffenen Familien, 4 vollständige unabhängige Abnahme des eingefrorenen Pakets. Fehler der Stufen 1 und 2 werden dort behoben, nicht mit Modellläufen gesucht. |
| Schutz der Abnahme | Entwicklungsdaten, fremde Fehlernachstellungen und Regressionstests sind keine versiegelten Daten; der versiegelte Satz wird nie an Ergebnisse angepasst. |
