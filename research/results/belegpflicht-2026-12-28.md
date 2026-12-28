# Belegpflicht für die Vollstufe: vier Wege mit Gemma 4 12B (28.12.2026)

Lauf 52258010867 (GitHub-Läufer mit 4 Kernen, CPU, Stand `e9872677`) [Cloud]. Satz `belege_frisch.json`: 24 Dokumente, 72 Aufgaben (je 24 Zusammenfassungen, Fragen und Fragen nach nicht Enthaltenem). Entwicklungssatz, von Modellen geschrieben; kein unabhängiger Nachweis.

„heute + Vorbehalte“ entsteht ohne weiteren Modellaufruf: die Antwort des heutigen Wegs, darunter wörtlich die Vorbehalte aus Schritt 1, die ihr nach Wortvergleich fehlen. Regel und Schwelle standen mit `8997314e` fest, als die Antworten zu 48 der 72 Aufgaben ungelesen waren. Die Zahlen dieser 48 sind unten maßgeblich.

## Ergebnis an den 48 ungesehenen Aufgaben (alle Antworten vollständig gelesen)

| | heute | heute + Vorbehalte | zwei Schritte | mit Nachfrage |
|---|---|---|---|---|
| Zusammenfassungen ohne Antwort (von 16) | 8 | 8 | 3 | 0 |
| Pflichtstellen Zusammenfassung, beantwortete | 46 von 61 | 60 von 61 | 89 von 98 | 118 von 120 |
| Pflichtstellen Frage | 26 von 37 | 32 von 37 | 35 von 37 | 36 von 37 |
| Nicht Enthaltenes ohne falsche Angabe, beantwortete | 11 von 14 | 11 von 14 | 14 von 16 | 14 von 16 |
| Länge der Zusammenfassung zum Dokument (Median) | 49 % | 97 % | 86 % | 86 % |

## Alle 72

| | heute | heute + Vorbehalte | zwei Schritte | mit Nachfrage |
|---|---|---|---|---|
| Ohne Antwort | 15 | 15 | 3 | 0 |
| Pflichtstellen Zusammenfassung, beantwortete | 74 von 100 | 99 von 100 | 150 von 159 | 179 von 181 |
| Pflichtstellen Frage | 39 von 53 | 47 von 53 | 49 von 53 | 50 von 53 |
| Antworten mit klar falscher Angabe (obere Grenze, 95 %) | 6 von 57 (20 %) | wie heute | 1 von 69 (7 %) | 2 von 72 (8 %) |

## Falsche Angaben

- **heute:** Gesamtpreis eines Caterings als Preis je Person ausgegeben (a058); ein dreijähriger Kündigungsverzicht als „Kündigungsfrist von drei Jahren“ (a008); eine Betriebskostenzahlung nach 24 Monaten behauptet, zu der das Dokument nichts sagt (a012); auf die Frage nach einem Betriebsausfall die Versicherungssumme für Sachen genannt (a015); ein Liefergebiet als kostenfreien Umkreis beschrieben (a033); eine Anzeigepflicht vom Teilnehmertausch auf den Trägerwechsel übertragen (a047). Dazu ungenaue Stellen in a031, a040, a052, a016 und a061.
- **Zwei Schritte:** „Sie erlischt“ der Gewährleistung als Erlöschen der Haftung wiedergegeben, die Gewährleistung selbst fehlt (a007).
- **Mit Nachfrage:** wie a007; außerdem die Voraussetzung für unbezahlten Urlaub an den Ferienübertrag gehängt (a029).

## Befunde

- **Kein Weg ist so verwendbar.** Das Ziel unter 5 % Fehler ist nicht belegt.
- **Anhängen** schließt die Lücken in Zusammenfassungen, macht sie aber fast so lang wie das Dokument, teils doppelt, weil der Wortvergleich Umschreibungen nicht erkennt. Bei Fragen kommen oft unpassende Zeilen dazu, im Extrem 17 auf eine Ja-Nein-Frage. Falsche Angaben der Antwort bleiben stehen.
- **Wörtliche Zeilen verlieren ihren Bezug.** „Sie“, „Er“, „Diese“ und „Andernfalls“ zeigen angehängt auf das Falsche oder ins Leere.
- **Schritt 1 lässt Vorbehalte still aus.** In a022 und a002 nannte er keinen einzigen; in a022 fehlen so alle acht Pflichtstellen. Die Nachfrage fand hier sieben.
- **Zwei Schritte sind überwiegend Abschrift.** Häufig verwirft der Code alle Sätze des zweiten Schritts und hängt die Zeilen wörtlich an. Warum, ist offen: Die Rohausgaben werden nicht gespeichert.
- **Dauer je Zusammenfassung auf dieser Maschine:** heute 2 bis 5 Minuten oder Abbruch, zwei Schritte 6 bis 28 Minuten, mit Nachfrage 6 bis 21 Minuten. Drei Aufrufe überschritten die 15 Minuten des Messskripts. Auf stärkerer Hardware ist nichts davon gemessen.

## Vorläufige Zählung des Skripts (alle 72, Merkmale wörtlich)

Sie unterschätzt umschreibende Antworten.

| Weg | Aufgaben | Pflichtstellen Zusammenfassung | Pflichtstellen Frage | „fehlt“ fest abgelehnt | fälschlich abgelehnt | ohne Text | Länge zum Dokument, Zusammenfassung | Median / längste s |
|---|---|---|---|---|---|---|---|---|
| heute | 72 | 58 von 181 | 35 von 53 | 0 von 24 | 0 | 15 | 54% | 156 / 337 |
| zwei Schritte | 72 | 150 von 181 | 49 von 53 | 22 von 24 | 0 | 3 | 88% | 318 / 1656 |
| zwei Schritte mit Nachfrage | 72 | 179 von 181 | 50 von 53 | 22 von 24 | 0 | 0 | 88% | 304 / 1240 |
| heute + Vorbehalte | 72 | 90 von 181 | 46 von 53 | 0 von 24 | 0 | 15 | 96% | nicht gemessen |
