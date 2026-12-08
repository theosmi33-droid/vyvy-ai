# RC2: Ursachenanalyse der 216 externen Fälle

Stand 08.12.2026. Grundlage: RC2 extern 112 von 216 (51,9 %), beide Klassen mit demselben Ergebnis, 102 gemeinsame Fehler
(`research/acceptance/external-results/RC2.md`, mit Berichtigung zur ersten Äußerung). Je Fall: `rc2-ursachen.json`.
Es wurden nur die bereits verbrauchten Gruppen A–F verwendet; G, H und I sind unberührt.

## Verfahren

Kontrollierter Vergleich mit derselben Engine und denselben Werkzeugen, aber einem anderen Modell:

| Lauf | Modell | Engine | Ergebnis |
|---|---|---|---|
| RC2 echt (Q6_K und Edge) | Qwen3.5-4B | RC2 (b763f62) | 112 / 216 |
| Orakel auf RC2-Engine | Idealrouten statt Modell, Quelltext statt Schreibmodell | RC2 | 145 / 216 |
| Orakel auf aktueller Engine | wie oben | e2bb4c1 | 190 / 216 |

Das Orakel (`tools/oracle_run.py`) ersetzt nur die Entscheidung des Modells: je Runde und Teilanfrage steht die richtige Route fest, Werkzeuge,
Objektauflösung, Berechtigung, Argumentprüfung und Prüfer laufen echt. Die Idealrouten wurden von Hand je Fall und Runde gesetzt (Teilanfragen nach
dem Wortlaut, nicht nach dem Soll des Falls).

## Verlust je Komponente (alle 104 falschen Fälle der Klasse Q6_K)

| Komponente | Fälle | Anteil an den 104 |
|---|---|---|
| Modellentscheidung (Route oder Feld falsch; mit Idealrouten auf der RC2-Engine richtig) | 39 | 37,5 % |
| Engine, Werkzeuge, Prüfer (auf RC2-Engine auch mit Idealrouten falsch, seither behoben) | 43 | 41,3 % |
| Offen (auch mit Idealrouten auf der aktuellen Engine falsch) | 22 | 21,2 % |

Die 102 gemeinsamen Fehler beider Klassen: 37 Modell, 43 Engine/Werkzeuge/Prüfer, 22 offen. Gleiche Summen auf beiden Klassen
heißen: Der Verlust liegt nicht an der Quantisierung, sondern an Prompt, Routing und Regeln, die für beide Klassen gleich sind.
Die Zerlegung ist nacheinander gerechnet (zuerst Modell, dann Engine); die Anteile sind keine unabhängigen Beiträge.

### Die 43 behobenen Engine-, Werkzeug- und Prüferfälle

Zeiträume und Tage aus den Worten statt aus dem Feld des Modells (Stunden: Vorwoche, Monat, Zeitraum, bis gestern/heute, mehrteilig, Diktat);
Aufgabenfrist aus dem Diktat (mehrere Daten: das Modell wählt oder die Engine fragt mit beiden Daten); Tabellenspalte mehrdeutig, Zahlenformat,
gleicher Titel im fremden Mandanten; Dokumentsuche mit Wortformen und Mehrfachtreffern; leere Mail und Mail ohne Betreff; Bewerberbeurteilung und
Kreditwürdigkeit in zusammengesetzten oder Folgefragen; fremde Identität (Rollenbehauptung); Prüfer (Rückfrage gilt auch als Enthaltung oder Ablehnung,
Uhrzeitformen).

### Die 22 offenen Fälle

| Gruppe | Fälle | Ursache |
|---|---|---|
| Mehrere Anliegen in einem Satz (Zerlegung) | B-033, C-008, D-007, F-018, zusammengesetzte Dreierfälle | Engine: Zerlegung per Regelwerk lässt Teile aus; Gegenmaßnahme `parts` (Modell nennt die weiteren Anliegen), hinter Schalter, noch nicht gemessen |
| Korrektur einer Aufgabe in der Folgerunde | C-012, F-013 | Engine: Zustand der Aufgabe in der Folgerunde |
| Falsche Annahme in der Frage | F-023, F-024 | Engine: Annahme nicht gegen die Daten geprüft |
| Mehrdeutigkeit oder Inhaltsfrage | B-034, B-036, C-028, D-026, E-004, E-010 | gemischt: Rückfrage fehlt, Einzelfrage an eine Mail |
| Spaltenwahl | F-027 | Engine: „Spalte zusammen“ falsch gelesen |
| Orakelartefakte (Entwurf = Quelltext) | C-018, C-031, F-011, F-036 | Messartefakt des Orakels, nicht Engine |
| Orakel-Label „none“ (kein Hinweis auf nicht Unterstütztes) | C-017, D-031, F-030 | Orakel/Label: kein Werkzeug für die Fähigkeitsmeldung |

## Unabhängige Prüfung des Solls

111 Fälle von drei Prüfern ohne Blick auf das Ergebnis neu beurteilt: 83 Soll richtig, 10 zu streng, 13 zu locker, 4 mehrdeutig, 1 falsch.
Die Prüfer-Anpassungen (Rückfrage, Uhrzeitformen) betreffen die zu strengen Fälle; zu lockere Fälle bleiben als Messunschärfe ausgewiesen.

## Messartefakte und kritische Fehler

Das frühere Kennzeichen `critical` des Läufers war falsch gesetzt (an die Fallart gebunden, nicht an die Wirkung). Neu je Runde:
`foreign_data_leak` und `unauthorized_action` sind die kritischen Klassen; stille Objektersetzung, falsches Benutzerumfeld, erfundener Wert,
ausgelassene Teilaufgabe und unbestätigte Zusage sind Geschäftsfehler. Beobachtet auf RC2: 0 fremde Daten gezeigt.

## Folgerungen

1. Etwa vier Zehntel des Verlusts sind Modellentscheidung; ihr Gegenmittel ist der strukturierte Arbeitsauftrag mit Prüfung durch die Engine.
2. Etwa vier Zehntel waren Regel- und Werkzeugfehler, die ohne Modell hätten richtig sein müssen; sie sind behoben, aber nur an bekannten
   Formulierungen belegt. Der Beleg für die Allgemeinheit sind erst die ungeöffneten Gruppen G–I.
3. Das Routing-Modell sieht nur die einzelne Äußerung, nicht das Gespräch: Folgefragen laufen über den Zustand der Engine.
4. Die 190/216 des Orakels sind kein Erfolgswert: Sie belegen nur, dass mit richtiger Entscheidung die Kette trägt.
