# Belegpflicht für die Vollstufe: vier Wege mit Gemma 4 12B (28.12.2026)

Lauf 52258010867 (GitHub-Läufer mit 4 Kernen, CPU, Stand `e9872677`) [Cloud]. Satz `belege_frisch.json`: 24 Dokumente, 72 Aufgaben (je 24 Zusammenfassungen, Fragen und Fragen nach nicht Enthaltenem). Entwicklungssatz, von Modellen geschrieben; kein unabhängiger Nachweis.

„heute + Vorbehalte“ entsteht ohne weiteren Modellaufruf: die Antwort des heutigen Wegs, darunter wörtlich die Vorbehalte aus Schritt 1, die ihr nach Wortvergleich fehlen. Regel und Schwelle standen mit `8997314e` fest, als die Antworten zu 48 der 72 Aufgaben ungelesen waren. Die Zahlen dieser 48 sind unten maßgeblich.

## Nachtrag zum GPU-Lauf: Fehler im Prototyp

Die Zahlenprüfung von Schritt 2 strich richtige Sätze: Den Verweis „[4]“ im Satz wertete sie als unbelegte Zahl und „zwölf“ gegen „12“ als Widerspruch. Gestrichene Zeilen wurden wörtlich angehängt und die zweite Anfrage lief fast immer. **Die Spalten „zwei Schritte“ unten sind damit kein Maß für das Modell**, weder bei Länge und Dauer noch bei Fehlern und Pflichtstellen. Behoben mit Test; „heute“ und „heute + Vorbehalte“ sind nicht betroffen.

## Zweiter Lauf auf einer T4: zwei Schritte mit Nachfrage und Kurz-Karte

Privates Kaggle-Notebook, GPU T4 (eine Karte), llama.cpp `8387d233`, Gemma 4 12B QAT Q4_0, Stand `d249f833` [Cloud]. Dieselben 72 Aufgaben, jetzt nicht mehr ungesehen. Die Ausgaben unten sind mit dem korrigierten Code **auf den gespeicherten Rohantworten nachgerechnet**, ohne neuen Modellaufruf; wo eine zweite Anfrage nötig blieb, stammt deren Antwort noch aus dem fehlerhaften Lauf. Alle Ausgaben wurden gelesen (im Fließtext die vom Dokument abweichenden Sätze; wortgleiche wurden maschinell abgeglichen).

| | Fließtext | Kurz-Karte (nur 24 Zusammenfassungen) |
|---|---|---|
| Länge zum Dokument, Median (kürzeste bis längste) | 87 % (50–95 %) | 49 % (32–62 %) |
| Pflichtstellen Zusammenfassung, wörtlich gezählt | 178 von 181 | 96 von 181 |
| Pflichtstellen Zusammenfassung, nach Lesen | 179 von 181 | etwa 169 von 181 |
| Antworten mit falscher Angabe (obere Grenze, 95 %) | 3 von 50 (15 %) | 6 von 24 (43 %) |
| Dauer je Zusammenfassung, Median | 101 s | 76 s |

- **Kurz-Karte: Ziel verfehlt.** Verlangt waren unter 40–45 % Länge bei etwa gleicher Quote. Falsch: Haftungsgrenze „auf ein Vertragsjahr“ statt auf dessen Vergütung (a004), „Haftung erlischt“ statt Gewährleistung (a007), Kaution „um 3 Grundmieten“ statt auf drei (a010), „keine Papierunterlagen“ ohne „vertrauliche“ (a022), eine Palettengutschrift liest sich als Gutschrift für Warenrückgabe (a031), „> 90 %“ statt mindestens 90 % (a061).
- **Kurz-Karte, sichtbare Mängel:** fremde Schriftzeichen (a016, a058) und Wortreste (a067); 16 von 266 Stichpunkten an der Grenze von 160 Zeichen abgeschnitten; wichtigste Regel fehlt (a022: zwei Tage je Woche; a070: Warmwassersperre).
- **Fließtext ist auch ohne den Fehler eine Abschrift.** Falsch: a007, a029 und a068 („sie“ und „Er“ zeigen nach dem Umstellen auf das Falsche). Irreführend: a015 (Versicherungssumme auf eine Frage, die das Dokument nicht beantwortet), a041. In a056 steht die interne Marke „(Vorbehalt: frist)“ in der Antwort. a009 und a015 wurden nicht abgelehnt.
- **Warum so lang:** Schritt 1 wählt bei Zusammenfassungen im Median 25 Zeilen, in 20 von 24 Fällen mehr als die 20 Sätze, die Schritt 2 schreiben darf. Das ist keine Auswahl.
- **Schritt 1, Pflichtzeilen gewählt:** ohne Nachfrage 222 von 234, mit Nachfrage 230, Vorbehalte zuerst 216. In a022 schrieb das Modell mit der Reihenfolge Kernaussagen zuerst eine leere Vorbehaltsliste (0 von 8; Nachfrage 7, umgestellt 8). Umgestellt geriet es in a010 und a031 in eine Wiederholungsschleife (0 von 7). Keine Reihenfolge ist verlässlich.
- **Zeiten** gelten nur für diese Rechenzentrumskarte, nicht für Büro-PCs.

Die Rohantworten liegen in der Ausgabe des privaten Notebooks, nicht im Repository.

## Erster Lauf (CPU): Ergebnis an den 48 ungesehenen Aufgaben (alle Antworten vollständig gelesen)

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
- **Zwei Schritte waren überwiegend Abschrift.** Ursache ist der oben beschriebene Fehler in der Zahlenprüfung.
- **Dauer je Zusammenfassung auf dieser Maschine:** heute 2 bis 5 Minuten oder Abbruch, zwei Schritte 6 bis 28 Minuten, mit Nachfrage 6 bis 21 Minuten. Drei Aufrufe überschritten die 15 Minuten des Messskripts. Auf stärkerer Hardware ist nichts davon gemessen.

## Vorläufige Zählung des Skripts (alle 72, Merkmale wörtlich)

Sie unterschätzt umschreibende Antworten.

| Weg | Aufgaben | Pflichtstellen Zusammenfassung | Pflichtstellen Frage | „fehlt“ fest abgelehnt | fälschlich abgelehnt | ohne Text | Länge zum Dokument, Zusammenfassung | Median / längste s |
|---|---|---|---|---|---|---|---|---|
| heute | 72 | 58 von 181 | 35 von 53 | 0 von 24 | 0 | 15 | 54% | 156 / 337 |
| zwei Schritte | 72 | 150 von 181 | 49 von 53 | 22 von 24 | 0 | 3 | 88% | 318 / 1656 |
| zwei Schritte mit Nachfrage | 72 | 179 von 181 | 50 von 53 | 22 von 24 | 0 | 0 | 88% | 304 / 1240 |
| heute + Vorbehalte | 72 | 90 von 181 | 46 von 53 | 0 von 24 | 0 | 15 | 96% | nicht gemessen |
