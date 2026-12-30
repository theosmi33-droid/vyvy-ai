# Systemkarte: 100 % lokaler Stand

Stand 30.12.2026. Entwicklungsstand, **nicht freigegeben**. Keine Rechtsberatung und kein Konformitätsnachweis. Rollen und Einordnung im Einzelnen: `docs/compliance-by-design.md`, `core/compliance_register.json`; Bestandteile und Lizenzen: `STUECKLISTE.md`; Abnahmestand: `../freigabekriterien-lokal-entwurf-2026-12-27.md`.

## Zweck

Ein Büroassistent für Deutschland, Österreich und die Schweiz, der auf dem eigenen Rechner arbeitet. In der Stufe für 8 GB findet er in den gegebenen Unterlagen die Zeilen zu einer Frage und zeigt sie wörtlich mit Datei und Ort. Er formuliert keine Antwort, fasst nicht zusammen und rechnet nicht. Das Modell wählt nur Zeilennummern; angezeigt wird, was der Programmcode aus den Unterlagen übernimmt.

Nicht vorgesehen: Auswahl oder Bewertung von Bewerbern und Beschäftigten, Entscheidungen über Arbeitsverhältnisse oder Kreditwürdigkeit, Emotionserkennung, Rechts- oder Steuerauskunft aus dem Modell.

## Bausteine

| Baustein | Aufgabe | Zweig |
|---|---|---|
| gesperrter Dokumentleser (`vyvy_core/mikro_lesen.py`) | Word, Excel, PDF, E-Rechnung, Text und Scans lesen; Gesperrtes entfernen | `lokal/vyvy-gesamt-v1` |
| Zeilenauswahl (`vyvy_core/mikro_fundstelle.py`, Qwen3.5-4B) | Zeilen zur Frage wählen | `lokal/vyvy-gesamt-v1` |
| Ordnersuche (`vyvy_core/ordner_rag.py`, Volltext und Granite 97M) | verknüpften Ordner einlesen, alle 120 s abgleichen und durchsuchen; im Dienst nur mit `--ordner`; nur, wenn die einbindende Anwendung keinen eigenen Index stellt | `lokal/vyvy-gesamt-v1` |
| Aktionsvertrag (`vyvy_core/action_contract.py`) | Aktion vorschlagen, Werte wörtlich aus Zitaten; der Dienst führt nichts aus, Bestätigen und Ausführen gehören der einbindenden Anwendung | `lokal/vyvy-gesamt-v1`, im Dienst nur mit `--aktionen`; mit Modell an erzeugten Bitten gemessen (Cloud, Lauf 52573770894) |

Der Gesamtzweig liegt nicht auf `main`. Er kann mehr als die oben beschriebene Stufe: Eine reine Öffnen-Bitte entscheidet dort das Programm ohne Modell, und eindeutige Datumsfragen rechnet es selbst.

## Grenzen je Speicherklasse

| Klasse | Was geht | Stand |
|---|---|---|
| 8 GB | wörtliche Fundstellen; Ordnersuche mit langer Wartezeit | gemessen nur in der Cloud unter einer Grenze von 3.800 MiB, auf keinem 8-GB-PC |
| 16 GB und mehr | keine zusätzliche Fähigkeit freigegeben | freie Texte, Zusammenfassen und Sparring haben keine Prüfung bestanden |

- Je Frage höchstens 7.000 Zeichen Unterlagen (Ordnerfrage 6.000, auf langsamen Rechnern bis hinunter auf 3.000) und 120 Sekunden; darüber kommt eine klare Absage.
- Eine Ordnerfrage wird in zwei Stufen gelesen: zuerst die bestplatzierten Stellen, die übrigen nur, wenn dort nichts gefunden wird. Lauf 52573351473 (Cloud, Xeon 8573C, ohne Speichergrenze, 69 Fragenpaare): Median 35,6 s statt 63,4 s in einem Durchgang, 90 % in höchstens 73,9 s statt 66,2 s.
- Ohne Ordner (Lauf 52416739912, Stand `a6540004`): Speicherspitze 3.529 MiB, 45 Anfragen ohne Speicherabbruch. Antwortzeiten aus Lauf 52403719439 (AMD EPYC 9V45): 17 beantwortete Fragen mit Median 10 s, längste 43 s. Auf einem Büro-PC sind längere Zeiten zu erwarten.
- Mit verknüpftem Ordner, vor dem Lesen in zwei Stufen (Lauf 52446681023, 29.12.2026, Stand `73742745`, Xeon 6975P-C): Speicher bis an die Grenze von 3.800 MiB ohne Abbruch; eine Ordnerfrage dauert im Median 72 s, längste 83 s, bei einer Frist von 120 s. Auf langsameren Rechnern dauert sie länger. Die Qualität der Ordnerantworten hat dieser Lauf nicht gemessen.
- Fundstellen fehlen oder sind zu viel: Die Auswahl ist nicht fehlerfrei. Eine Absage heißt „nicht gefunden“, nicht „steht nirgends“.

## Lokal, ohne Netzabfluss

- Im Programmcode öffnen nur namentlich festgelegte Module eine Verbindung, und zwar zu `127.0.0.1` (Test `test_only_the_named_modules_may_open_a_network_connection`).
- Der Container des Dienstes wird ohne Netz und mit schreibgeschützter Wurzel geprüft.
- Keine Telemetrie, keine Online-KI-Dienste.
- **Nicht belegt:** eine Messung am installierten Produkt auf einem Büro-PC (Kriterium 4.3).

## Datenschutz-Sperrschicht

Vor dem Modell und vor jedem Index entfernt der Leser Angaben zu einzelnen Personen (unter anderem Gehalt, Gesundheit, Abmahnung, Kündigung) sowie gesperrte Tabellenzeilen. Verrät schon der Kopf, der Betreff oder der Dateiname einen Personalvorgang, wird die ganze Datei gesperrt. Ein gesperrter Dateiname geht nicht ans Modell.

Die Sperre arbeitet mit Regeln und ist **nicht vollständig**. Bekannte Lücken:

- ein einzelner unbekannter Nachname mit harmlos klingender Angabe („Okafor 4200 / Mbeki 3900“),
- ausgeschriebene Beträge in Umgangssprache, englische Sätze,
- Sätze ohne Namen und ohne Signalwort („Die Behandlung beginnt im April“).

Positionen und Summen kaufmännischer Belege (PDF, Scan, E-Rechnung) werden seit dem 29.12.2026 nicht mehr als Personentabelle gesperrt (`495051bd`).

Preis der Sperre an 200 bekannten Fragen: Bei 9 von 88 Textaufgaben fehlt eine nötige Zeile (15 vor der Korrektur für Belege, 6 vor der Verschärfung). An zwei Sätzen der Ordnersuche waren es vor dieser Korrektur 1 von 100 und 2 von 60 Fragen (vor der Verschärfung 0). Sie ersetzt weder Zugriffsrechte noch die Entscheidung, welche Ordner verknüpft werden.

## Menschliche Aufsicht und Transparenz

- Die Ausgabe ist als „Gefundene Textstellen (Auszug)“ überschrieben und nennt Datei und Ort; der Mensch liest und entscheidet.
- Gesperrtes, Unlesbares und nicht durchsuchte Dateien werden genannt.
- Bei einer Ordnerfrage stehen vorab ungeprüfte Stellen aus der Suche bereit (`vorab`), samt Fortschritt; die Frage lässt sich abbrechen. Die Vorschau kann unpassende Zeilen enthalten.
- Der 8-GB-Weg schreibt nichts und löst nichts aus.
- Aktionen (Aufgabe, Termin, Formular vorbereiten) sind im Aktionsvertrag nur nach Bestätigung genau der gezeigten Daten und höchstens einmal ausführbar; fehlende Felder bleiben leer und markiert.
- Hinweis „Sie sprechen mit einer KI“ und Kennzeichnung erzeugter Inhalte: Pflicht der Oberfläche der einbindenden Anwendung; am installierten System nicht nachgewiesen.
