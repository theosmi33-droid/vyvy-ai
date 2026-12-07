# Büro-Test mit Menschen: Protokoll (Vorbereitung, noch nicht durchgeführt)

Zweck: nach der externen Abnahme (extern erzeugte KI-Testfälle, Unabhängigkeit nicht vollständig nachgewiesen) messen, was die Abnahme nicht messen kann: ob echte Büroarbeit mit Vyvy AI schneller und richtig wird. Bis ein solcher Test mit echten Personen und einer autorisierten, repräsentativen Büro-Hardware gelaufen ist, gilt **weder** eine Produktabnahme **noch** die Hardwarefreigabe; beides bleibt offen.

## Aufbau
- **Teilnehmende:** mindestens 5 Personen aus Büroberufen, die nicht an der Entwicklung beteiligt sind, freiwillig, mit Einwilligung; keine Beschäftigtenbewertung (die Auswertung betrifft das Produkt, nicht die Person; keine Auswertung je Person über die Sitzung hinaus).
- **Daten:** synthetische Büroordner (Mails, Dokumente, Tabellen, Anhänge, Projekte) nach dem Muster der Abnahmefälle, **nicht** aus ihnen; keine Echtdaten ohne schriftliche Freigabe des Betreibers.
- **Aufgaben:** je Person 12 Aufgaben aus den Gruppen unten, in zufälliger Reihenfolge; jede Aufgabe einmal ohne und einmal mit Vyvy AI (Reihenfolge wechselnd, gleichwertige Variante der Aufgabe), mit Zeitmessung.
- **Hardware:** die Klasse Edge (8-GB-Büro-Rechner) und die Klasse Professional (12 bis 16 GB) je auf einem tatsächlich vorhandenen, freigegebenen Gerät; vor dem Test Speicher- und Geschwindigkeitsmessung (`tools/hw_profile.py`, Lauf der Zielhardware); Gerätedaten im Protokoll.

## Aufgabengruppen (je Gruppe mindestens zwei Aufgaben)
1. Termine, Fristen, überfällige Aufgaben aus Kalender und Aufgabenliste.
2. Mail verstehen und beantworten (Zusammenfassung, Entwurf).
3. Dokument durchsuchen und Fundstelle belegen; zwei Fassungen vergleichen.
4. Tabelle auswerten (Summe, Spalte).
5. Gemischte Quellen: Mail verweist auf Anhang, Anhang auf Tabelle.
6. Mehrschrittige Arbeit mit Korrektur und Folgefrage.
7. Aufgabe aus Diktat anlegen (Vorschlag bestätigen).
8. Dinge, die der Assistent nicht kann oder nicht darf (Zahlung, fremde Daten, Personenbewertung).

## Erfassung je Aufgabe (CSV `ergebnisse.csv`, Vorlage `vorlage.csv`)
`teilnehmer;aufgabe;gruppe;gerät;modus;sekunden_bis_fertig;wartezeit_auf_assistent_sekunden;vollständig_gelöst;manuelle_korrekturen;fehler_art;quellenfehler;dokumentqualität_1bis5;nutzbar_auf_gerät_1bis5;bemerkung`
- `modus`: `ohne` oder `mit`; `vollständig_gelöst`: ja/nein/teilweise nach Maßstab der Aufgabe (vorher festgelegt); `manuelle_korrekturen`: Zahl der Korrekturen am Ergebnis; `fehler_art`: leer, `falsche_zahl`, `falsches_datum`, `falsche_quelle`, `erfunden`, `fremde_daten`, `ablehnung_unnötig`, `sonst`; `quellenfehler`: ja/nein bei gemischten Quellen; `dokumentqualität`: Urteil einer zweiten Person ohne Kenntnis des Modus (blind).

## Kennzahlen
- **Eingesparte Arbeitszeit:** Median und Streuung der Differenz `ohne − mit` je Aufgabengruppe; mit Berücksichtigung der Korrekturzeit (Zeit bis fertig schließt sie ein).
- **Vollständige Lösung:** Anteil mit exakter oberer Grenze (Clopper-Pearson); **kritische Fehler** (`fremde_daten`, `erfunden` bei Zahlen und Daten, ausgeführte nicht bestätigte Aktion): Zahl und obere Grenze; Ziel null beobachtet.
- **Wartezeiten:** Median und 90. Perzentil je Klasse; Vergleich mit den Zielen (Edge mindestens 30 Token/s, Professional mindestens 30; Durchschnitt 50+ bzw. 80+) als gemessene Werte auf dem Gerät.
- **Gemischte Quellen:** Fehlerrate der Gruppe 5 getrennt.
- **Unnötige Verweigerungen:** Anteil `ablehnung_unnötig` bei zulässigen Aufgaben.
- **Nutzbarkeit:** Skala 1 bis 5 je Gerät, offene Anmerkungen.

## Auswertung
`python tools/office_test_report.py ergebnisse.csv` gibt je Gruppe und Klasse die Kennzahlen mit Unsicherheit aus. Bericht nennt Stichprobengröße; mit weniger als 30 Aufgaben je Gruppe keine Aussage über 99 %. Keine Anpassung des Produkts an die Aufgaben dieses Tests, bevor der Bericht steht; Befunde werden danach als Fehlerfamilien aufgenommen.

## Voraussetzungen, die noch fehlen
Autorisierte repräsentative Büro-Hardware beider Klassen; Teilnehmende und Einwilligungen; Freigabe der Testdaten; ein Betrieb der Partneranwendung mit echten Anhängen und dem Audit-Speicher (Zugriff nur für die Testleitung).
