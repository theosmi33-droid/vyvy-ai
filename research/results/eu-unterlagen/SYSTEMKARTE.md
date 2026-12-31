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

**Standard: alles gesperrt.** Aus dem verknüpften Ordner wird nichts gelesen, bis die Person einen Arbeitsordner ausdrücklich freigibt und bestätigt, dass dort keine Personal-, Lohn- oder Gesundheitsunterlagen liegen. Die Freigabe lässt sich beenden; dann wird ihr Inhalt aus dem Index entfernt und überschrieben, und eine gerade laufende Antwort wird verworfen. (Zweig `lokal/datenschutz-c-plus-a`.)

**In freigegebenen Ordnern wird gelesen, was sichtbar ist**, auch Tabellen und Angaben zu Personen. Dort gibt es keine zeilenweise Sperre. Nur eine ganze Datei, deren Kopf, Betreff oder Dateiname einen Personalvorgang verrät, bleibt als Sicherheitsnetz weg. Das Netz ist eine Regel und erkennt viele solche Unterlagen **nicht**. Welche Ordner freigegeben werden, entscheidet über den Schutz.

**Hochgeladene Dateien** gelten als für dieses Gespräch freigegeben und werden vollständig gelesen; sie kommen nie in den Ordner-Index.

**Zusatz-Maske (zuschaltbar, Standard aus):** ersetzt vor dem Index feste Muster (IBAN und Konto, Anschrift, Telefon, Geburtsdatum, Steuer- und Versicherungsnummern) durch Platzhalter. Sie ist **keine** Sperre für Lohn- oder Gesundheitsangaben, erkennt nicht jede Stelle und gilt nicht für hochgeladene Dateien. Scheitert sie an einer Datei, wird diese nicht eingelesen.

Gemessen an erfundenen Unterlagen (Cloud, Lauf 52780987327, kein Nachweis durch den Auditor): In freigegebenen Ordnern kam auf 106 Rechnungen, je als DOCX und PDF, jedes Wort an (0 zurückgehaltene Rechnungen, obere 95-%-Grenze 2,8 % je Format). Mit Zusatz-Maske gehen dort 12 bis 17 % der Wörter verloren, vor allem durch die gewollten Ersetzungen von Anschriften, Telefon und Konto. Das Sicherheitsnetz hält nur einen kleinen Teil der heiklen Unterlagen zurück.

## Menschliche Aufsicht und Transparenz

- Die Ausgabe ist als „Gefundene Textstellen (Auszug)“ überschrieben und nennt Datei und Ort; der Mensch liest und entscheidet.
- Gesperrtes, Unlesbares und nicht durchsuchte Dateien werden genannt.
- Bei einer Ordnerfrage stehen vorab ungeprüfte Stellen aus der Suche bereit (`vorab`), samt Fortschritt; die Frage lässt sich abbrechen. Die Vorschau kann unpassende Zeilen enthalten.
- Der 8-GB-Weg schreibt nichts und löst nichts aus.
- Aktionen (Aufgabe, Termin, Formular vorbereiten) sind im Aktionsvertrag nur nach Bestätigung genau der gezeigten Daten und höchstens einmal ausführbar; fehlende Felder bleiben leer und markiert.
- Hinweis „Sie sprechen mit einer KI“ und Kennzeichnung erzeugter Inhalte: Pflicht der Oberfläche der einbindenden Anwendung; am installierten System nicht nachgewiesen.
