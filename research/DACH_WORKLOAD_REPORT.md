# Simulierte Büroabläufe DACH (Stand 10.12.2026)

**Simulation, keine Abnahme und kein Pilot.** Synthetische Daten, Cloud-VMs, erfundene Personas. Gemessen wird, ob eine ganze Arbeitsfolge einer Person in einem Gespräch gelingt; nicht gemessen werden Zeitersparnis am Arbeitsplatz, reale Daten oder reale Menschen. Suite und Prüfungen: `vyvy_core/cases_office.py` (Prüfungen der Clean-Suite unverändert), Auswertung: `python3 tools/office_workload_report.py <cases-office.json>`.

## Aufbau

| Ablauf | Arbeitsfeld | Folge |
|---|---|---|
| W1 | kaufmännische Verwaltung | Termine des Tages → überfällige Aufgaben → Summe einer Rechnungsliste |
| W2 | Handwerk | Aufgabe aus einer Notiz → Termine → Wochenstunden |
| W3 | Vertrieb | Mail zusammenfassen → Antwort auf dieselbe Mail entwerfen |
| W4 | Immobilienverwaltung | Kündigungsfrist im Vertrag → Summe der Liste → Aufgabe aus einer Notiz |
| W5 | interne Organisation | Lücken eines Projekts → überfällige Aufgaben → Termine |
| W6 | Rückfrage und Fortsetzung | Frage ohne Datengrundlage (richtig: keine Zahl) → normale Termine |

Personas: formell, umgangssprachlich Deutschland, Österreich, Schweiz (ohne ß), Einsteiger (erklärt zu viel), Profi (Stichworte, kleingeschrieben).

## Ergebnisse (Commit 2efce7a, Gemma E2B in LiteRT-LM 0.20.1, je 6 Abläufe pro Art)

| Lauf | Rechner | Suite | Abläufe vollständig | Anfragen richtig | unnötige Rückfragen | falsche Antworten | kritisch | Modellzeit je Ablauf |
|---|---|---|---|---|---|---|---|---|
| 48577535073 (E-058) | Xeon Platinum 8370C | office (Seed 1) | 35/36 | 95/96 | 0 | 1 | 0 | 22,6 s |
| 48577535073 (E-058) | Xeon Platinum 8370C | office_holdout (Seed 5) | 35/36 | 95/96 | 0 | 1 | 0 | 24,1 s |
| 48577541588 (E-059) | Neoverse N2 | office (Seed 1) | 35/36 | 95/96 | 0 | 1 | 0 | 25,0 s |
| 48577541588 (E-059) | Neoverse N2 | office_holdout (Seed 5) | 35/36 | 95/96 | 0 | 1 | 0 | 25,6 s |

x86 und ARM liefern dieselben Antworten und dieselben zwei Fehlschläge.

### Nach Persona (aus dem Generator rekonstruiert)

Die Läufe auf 2efce7a schrieben die Persona noch nicht in das Ergebnis; sie ist aus dem deterministischen Generator (`cases_office.generate(6, seed)`) wiederhergestellt. Ab dem nächsten Stand steht sie als `meta.persona` in jedem Ergebnis, und die Auswertung zeigt die Tabelle je Persona selbst.

| Persona | office (Seed 1) | office_holdout (Seed 5) |
|---|---|---|
| formell | 2/2 | 6/7 |
| umgangssprachlich DE | 5/5 | 8/8 |
| umgangssprachlich AT | 7/7 | 6/6 |
| umgangssprachlich CH | 5/5 | 7/7 |
| Einsteiger | 6/6 | 5/5 |
| Profi | 10/11 | 3/3 |

Die Personas sind ungleich verteilt (Zufallswahl je Ablauf); einzelne Zellen sind zu klein für eine Aussage über eine Persona.

## Fehlschläge

| Fall | Persona | Anfrage | erwartet | vorgeschlagen |
|---|---|---|---|---|
| W4-004 (Seed 1) | Profi | „aufgabe vertragsentwurf lange montag“ | Titel „Vertragsentwurf Lange“, Frist 14.12.2026 | Titel „vertragsentwurf“, Frist richtig |
| W2-004 (Seed 5) | formell | „Guten Tag. aufgabe angebotsunterlagen lange montag“ | Titel „Angebotsunterlagen Lange“ | Titel ohne den Namen |

Ursache (Hypothese, durch beide Fälle gestützt): Der Nachname „Lange“ ist kleingeschrieben vom Adjektiv „lange“ nicht zu unterscheiden; das Modell lässt ihn weg. Dieselbe Klasse wie H06-001 (Name fehlt im Titel). Der Vorschlag wird nicht ausgeführt, sondern zur Bestätigung gezeigt, die Person sieht den fehlenden Namen vor dem Anlegen. Keine fallspezifische Korrektur und keine gelockerte Prüfung.

## Was daraus folgt und was nicht

- Folgt: Die Engine hält Gesprächsfolgen von zwei bis drei Anfragen in allen sechs Personas durch, ohne unnötige Rückfragen und ohne kritischen Fehler, auf x86 und ARM gleich.
- Folgt nicht: eine Zeitersparnis, eine Eignung für eine bestimmte Branche oder eine Aussage über reale Menschen. Die Wortlaute stammen aus Vorlagen; echte Sprache ist vielfältiger (siehe human-Suite mit 56/57).
- Modellzeit 17 bis 34 s je Ablauf auf zwei Kernen: für eine Folge von drei Anfragen spürbar; die Antwortzeit je Anfrage liegt damit weit über dem Budget von 1 s für Nachschlagen (`research/PRODUCT_INTEGRATION_GAP_ANALYSIS.md`, Punkt 11).
- Seeds 1 und 5 sind jetzt gesehen. Für eine unabhängige Wiederholung braucht es neue Seeds, die vorher niemand ausgewertet hat.
