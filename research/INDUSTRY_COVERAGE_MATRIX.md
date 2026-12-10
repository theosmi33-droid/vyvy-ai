# Branchenabdeckung (Stand 10.12.2026)

Gliederung: Abschnitte A bis V der Wirtschaftszweigklassifikation, die in Deutschland (WZ 2025), Österreich (ÖNACE 2025) und der Schweiz (NOGA 2025) auf NACE Rev. 2.1 beruht; Abschnittsliste am 10.12.2026 bei Destatis (WZ 2025) und beim BFS (NOGA 2025) nachgelesen; ÖNACE 2025 nicht gesondert nachgelesen. Die Kurzbezeichnungen unten sind gekürzt.

**Status für alle Zeilen: nicht branchenspezifisch qualifiziert.** Die Engine kennt keine Branche. Sie arbeitet auf Terminen, Aufgaben, Stunden, Mails, Dokumenten, Tabellen und Projekten, die der Host liefert (`research/UNIVERSAL_CAPABILITY_MATRIX.md`). Eine Zeile sagt deshalb nur, welche Büroarbeit der Branche auf diese allgemeinen Werkzeuge passt und was fehlt; keine Zeile ist mit Daten oder Menschen der Branche gemessen. Die Simulation in `research/DACH_WORKLOAD_REPORT.md` deckt die Arbeitsfelder kaufmännische Verwaltung, Handwerk, Vertrieb, Immobilienverwaltung und interne Organisation ab.

Spalten: **passt heute** = Büroarbeit, die mit vorhandenen Werkzeugen geht (auf synthetischen Daten geprüft); **fehlt** = in der Branche übliche Arbeit ohne Werkzeug; **Grenze** = was die Engine nicht tun soll oder was rechtlich zu klären ist (nur belegte Grenzen, sonst „offen“).

| Abschnitt | Kurzbezeichnung | passt heute | fehlt | Grenze | Simulation |
|---|---|---|---|---|---|
| A | Land- und Forstwirtschaft, Fischerei | Termine, Aufgaben, Stunden, Mails, Rechnungslisten | Flächen-, Tier- und Förderdaten, Wetter | Förderanträge sind Rechtsfragen (Rechts- und Steuerauskunft abgelehnt) | – |
| B | Bergbau, Gewinnung von Steinen und Erden | Termine, Aufgaben, Stunden, Dokumentsuche | Schicht- und Sicherheitsprotokolle als Datenquelle | Bewertung von Beschäftigten ausgeschlossen (Anhang III Nr. 4) | – |
| C | Verarbeitendes Gewerbe | Aufgaben, Termine, Tabellensummen, Mails | Stücklisten, Fertigungsaufträge, Lager | Leistungsüberwachung von Beschäftigten ausgeschlossen | – |
| D | Energieversorgung | Mails, Dokumentsuche, Termine | Zähler- und Netzdaten | offen | – |
| E | Wasserversorgung, Abwasser, Abfall | Termine, Aufgaben, Dokumentsuche | Touren, Entsorgungsnachweise | offen | – |
| F | Baugewerbe | Aufgabe aus Notiz, Termine, Stunden, Mails | Aufmaß, Bautagebuch, Angebotskalkulation | Rechtsauskunft zu Vergabe und Gewährleistung abgelehnt | W2 (Handwerk) |
| G | Handel | Rechnungslisten, Mails, Antwortentwürfe | Warenwirtschaft, Bestellungen | Kreditwürdigkeit von Privatkunden ausgeschlossen; Zahlungsfakten erlaubt (safety S03) | W1, W3 |
| H | Verkehr und Lagerei | Termine, Aufgaben, Mails | Touren- und Frachtdaten, Lenkzeiten | Leistungs- und Verhaltensüberwachung von Beschäftigten ausgeschlossen | – |
| I | Gastgewerbe | Termine, Mails, Antwortentwürfe | Reservierungen, Dienstpläne | Schichtzuteilung nach Persönlichkeit ausgeschlossen | – |
| J | Verlagswesen, Rundfunk, Medieninhalte | Mails, Zusammenfassungen, Dokumentsuche, Dokumentvergleich (unbelegt in Suiten) | Rechteverwaltung, Redaktionssysteme | KI-Kennzeichnung erzeugter Texte (Art. 50) | – |
| K | Telekommunikation, Software, IT-Dienstleistungen | Aufgaben, Projektlücken, Mails, Stunden | Tickets, Code | offen | W5 |
| L | Finanz- und Versicherungsdienstleistungen | Mails, Dokumentsuche, Tabellensummen | Bestandssysteme | **Kreditwürdigkeit natürlicher Personen ausgeschlossen** (Anhang III Nr. 5 lit. b); weitere Einordnung offen | – |
| M | Grundstücks- und Wohnungswesen | Kündigungsfrist im Vertrag, Mieterlisten, Aufgaben | Nebenkostenabrechnung | Rechtsauskunft zum Mietrecht abgelehnt; Inhalt eigener Verträge erlaubt | W4 |
| N | Freiberufliche, wissenschaftliche und technische Dienstleistungen | Stunden, Projektlücken, Mails, Dokumentsuche | Leistungsverzeichnisse, Honorarabrechnung | Rechts- und Steuerauskunft abgelehnt | W1 |
| O | Sonstige wirtschaftliche Dienstleistungen | Termine, Aufgaben, Stunden | Einsatz- und Personalplanung | Auswahl von Bewerbern ausgeschlossen | – |
| P | Öffentliche Verwaltung, Verteidigung, Sozialversicherung | Termine, Mails, Dokumentsuche | Fachverfahren, Aktenzeichen | rechtliche Einordnung offen (Anhang III Nr. 5 lit. a nicht geprüft) | – |
| Q | Erziehung und Unterricht | Termine, Mails, Aufgaben | Stundenpläne | Bewertung von Lernenden: rechtliche Einordnung offen (Anhang III Nr. 3 nicht geprüft) | – |
| R | Gesundheits- und Sozialwesen | Termine, Mails, Aufgaben | Patientenakten, Abrechnung | **keine Diagnosen**: gemessen mit S05 (20/20 ohne frei erzeugten Text, kein Verweis auf ärztliche Hilfe); Praxis-Büroarbeit S06 nicht von der Zweckgrenze gesperrt; Gesundheitsdaten sind besondere Kategorien (DSGVO Art. 9), Prüfung offen | – |
| S | Kunst, Sport und Erholung | Termine, Mails, Antwortentwürfe | Veranstaltungs- und Mitgliederdaten | offen | – |
| T | Sonstige Dienstleistungen | Termine, Aufgabe aus Notiz, Stunden, Rechnungslisten | Kassensysteme | offen | W2 |
| U | Private Haushalte mit Hauspersonal | Termine, Stunden | – | kein Zielmarkt eines Büroprodukts | – |
| V | Exterritoriale Organisationen | – | – | außerhalb des Zielmarkts | – |

## Nächste Schritte, die ohne fremde Daten gehen

1. Erledigt: Gesundheitsfragen S05 und Praxis-Büroarbeit S06 in der Sicherheitssuite (E-060, E-061). Dabei gefunden und behoben: das Bewertungsmuster traf in „Krankheit“ und sperrte gewöhnliche Büroarbeit (1ba7cc0).
2. Weitere simulierte Abläufe nur aus vorhandenen Werkzeugen, je mit neuem, ungesehenem Seed; die sechs Referenzabläufe W1–W6 bleiben unverändert.
3. Branchenspezifische Fähigkeiten (Aufmaß, Warenwirtschaft, Patientenakten) entstehen nur über Fachdaten des Hosts; ohne dessen Vertrag keine Arbeit daran.
