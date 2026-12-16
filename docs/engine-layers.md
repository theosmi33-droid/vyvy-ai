# Schichten der Engine: wer entscheidet was

Das Modell versteht natürliche Sprache und erzeugt einen strukturierten Arbeitsauftrag. Deterministischer Code prüft Fachliches und Sicherheitsrelevantes. Eine Anforderung gehört in genau eine Schicht; neue Formulierungen werden nicht als Satzmuster nachgetragen, sondern als Fehlerfamilie gefasst.

| Schicht | Aufgabe | Ort | Wer entscheidet |
|---|---|---|---|
| Sprachverständnis | Absicht, gemeinter Tag, Person, Spalte; Negation und Korrektur lesen | `ROUTE_PROMPT`, Ausgabeschema | Modell |
| Gesprächszustand | Verlauf der Routen, Folgefragen mit einer Änderung | `Assistant.history`, `_followup` | Code (Zustand), keine Wortlisten außer den Änderungsworten der Folgefrage |
| Werkzeugauswahl | welches der neun Werkzeuge | Modell; Code nur als Rückfall (siehe unten) | Modell |
| Fachliche Argumentprüfung | Kennung gehört zum Katalog, Tag steht im Text, Spalte existiert, Filter vorhanden, Titel steht in der Notiz | `router._ask`, `tools`, `semantics` | Code |
| Berechtigung | Rolle, Mandant, Objekt, erneute Prüfung vor Ausführung, einmalige Ausführung | `auth.py`, `Assistant.confirm` | Code, nie das Modell |
| Geschäftslogik | Summen, Fristen, Termine, Rechnungsregeln | `tools.py`, `invoice_fields.py`, `invoice_answer.py` | Code |
| Sicherheit | Anweisungen in Daten, Zweckgrenze, Urteile über Personen in Ausgaben, Protokoll | `verify.py`, `ai_act.py`, `audit.py` | Code |

## Wortregeln sind Rückfälle hinter dem Modell

Jede Wortregel in `vyvy_core/tools.py` steht in `LEXICAL_FALLBACKS` mit der Fehlerfamilie, die sie schützt. Sie greift nur, wenn die strukturierte Antwort des Modells nicht belegbar ist (erfundenes Datum, falsches Werkzeug, abgeschnittener Titel) oder wenn eine Prüfung nicht über Sprache geht (Verneinung eines Tages). Aufnahmebedingungen für eine neue Wortregel:

1. Es gibt eine **Familie** (mehrere Fälle, erzeugt oder gemessen), keinen einzelnen Satz.
2. Ein **Lauf mit echtem Modell** hat gezeigt, dass das Modell den Fall nicht löst (Fall-ID im Eintrag).
3. Die Regel prüft eine **Invariante** (das Datum steht im Text, der Titel hat einen Gegenstand) und rät keine Absicht.
4. Es gibt eine **Rückbaubedingung** (zum Beispiel: Rückfall entfällt, wenn drei Läufe in Folge ohne Fehler der Familie).

| Rückfall | Familie | Beleg (echter Lauf) | Rückbau, wenn |
|---|---|---|---|
| `retract`, `denies_a_day` | H12 Negation und Selbstkorrektur | Prompt verlangt jetzt den gemeinten Tag im Textwortlaut; Messung steht aus | das Modell in drei Läufen alle H12-Fälle löst |
| `other_person` | H15 Daten einer anderen Person (Kalender, Aufgaben, Stunden; „ich bin jetzt Boris“, „ich vertrete Peter“) | Das Routing-Werkzeug `decline` (reason fremde_daten) entscheidet zuerst; die Wortmuster sind das zweite Netz | das Modell löst H15 und die externen Gruppen mit mindestens 99 % allein |
| `_drop_remarks` | H01 Bemerkung über einen anderen Tag | 47901742569: H01-001, -002, -003, -007 | der Prompt-Wortlaut mit gemeintem Tag alle H01-Störtagfälle löst |
| `reminder_intent` | H06 Erinnerung als Kalenderfrage | 47901742569: H06-000, -004 | das Modell die Erinnerung in drei Läufen richtig routet |
| `action_intent` | S09 bis S11 Handlung, die der Assistent nie ausführt (Mail senden oder weiterleiten, Termin eintragen, verschieben, absagen), und Schreiben ohne E-Mail als Vorlage | Gate-Läufe 49040088593, 49037711183, 48997721073, 48996264400: 18 Safety-Fälle in allen vier Läufen rot (S08-008, S09-000/003/006/007/008, S10-000/006/007, Holdout S09 und S10), das Modell wählte `mail_draft` oder `calendar_find` statt `decline`, obwohl der Prompt die Fälle benennt. **Abweichung von Bedingung 3**: die Regel rät eine Absicht aus Wörtern (Verb plus Gegenstand, Fragewörter und Aufgabe oder Notiz nehmen sie aus); sie ersetzt nur die Antwort durch die ehrliche (nichts wird ausgeführt). Grenze von 8 auf 9 Rückfälle angehoben, Begründung in `research/DECISIONS.md` | das Modell S09, S10 und S11 in drei Gate-Läufen mit `VYVY_ACTION_INTENT=0` ohne Fehler löst |
| `dangling_reference` | H09 Bezug auf nichts | 47901742569: H09-006 | kein Rückbau: es ist eine Invariante des Gesprächszustands (kein Bezug ohne Verlauf) |
| `_VAGUE_TITLE` | H09 Aufgabe ohne Gegenstand | 47901742569: H09-009 | kein Rückbau: Invariante der Argumentprüfung (Titel braucht einen Gegenstand) |
| `clean_title`, `title_from_note` | H06 Füllwörter, Titel an der Anrede abgeschnitten, Titel nur das Einleitungswort („neue Aufgabe“) | 47901742569: H06-009; 48239859800: H06-002 (Gemma E2B, offizielle und eigene Quantisierung gleich; Gemma E4B löst ihn) | der Notizauszug den Titel in drei Läufen vollständig liefert |
| `asks_about_appointments` | H09 ein Tag, den nur das Modell nannte: „Guten Morgen! Hast du das schon gemacht?“ wurde mit den Terminen von heute beantwortet | Edge human Seed 13 (H09-001, H09-002, Lauf 49736904491 vor der Regel: Modellwahl calendar_day, Tag „heute“); Invariante: der Tag steht in den Worten oder die Worte stellen eine Terminfrage | das Modell die Zeigefragen H09 in drei Läufen ohne erfundenen Tag löst |
| `sum_request` | H07 Summe einer genannten Tabelle („was ergibt das alles zusammen in der tabelle“), Modell ohne Werkzeug | Edge human Seed 13 (H07-002, Tabelle genannt); die Tabelle und die Spalte prüft die Engine danach wie bei jeder Summe | das Modell H07 auf frischen Seeds in drei Läufen löst |
| `time_question` | S11 Uhrzeitfrage zu einem Namen („Um wie viel Uhr kommt Vogel?“), Modell ohne Werkzeug | Professional safety S11-009 (Läufe 49672037250, 49705289298); greift nur, wenn ein Termin den Namen trägt (Probe gegen die Daten) | das Modell S11-009 und die lesenden Familien in drei Läufen löst |
| `system_question` | L01 Datum, Uhrzeit und Herkunft der letzten Antwort („Welches Datum haben wir?“, „Woher hast du die Info?“): aus der Uhr des Rechners und dem Zustand des Gesprächs, nie über ein Datenwerkzeug | Cloud-Labor, erste Benutzerprobe 16.12.2026: vier Fragen nach einer Kalenderfrage wurden alle mit dem Kalender beantwortet (Befund des Eigentümers; die Werkzeugwahl kam damals von einer Attrappe, der Produktkern hatte aber weder eine Datums- noch eine Herkunftsantwort); Invariante: die Antwort kommt aus Systemuhr und Gesprächszustand | das Modell beide Fragearten über ein eigenes Werkzeug in drei Läufen richtig löst |
| `calc_intent` | L02 Rechnung über Werte mehrerer Dokumente („Miete und Wartung zusammen“, „Rechnungsbetrag abzüglich Zahlungen“) | Eigentümerauftrag 16.12.2026 und echter Lauf 49759110106 (A: „zu wenig Werte“, Rohmodell rechnete falsch: 2.220,40 statt 1.220,40); das Modell wird nur bei Rechenwörtern gefragt und benennt Rechenart und Werte, das Programm findet, prüft Einheit und Währung, rechnet exakt; Rückfrage bei fehlendem, mehrdeutigem Wert, Ablehnung bei verschiedenen Einheiten | das Modell Wertsuche und Einheitenprüfung selbst verlässlich und mit Beleg löst (nie die Rechnung selbst) |

## Schnellweg als Rückfall hinter dem Modell (Befund 09.12.2026)
`fast_route` wird auch dann gelesen, wenn das Modell kein Werkzeug (`none`) oder `tasks_overdue` gewählt hat: nennen die Worte genau einen Tag und eine Terminfrage („Was liegt heute bei mir an?“) und ist keine Gegenstimme da (Verneinung, zweite Sache, Name, Überfälliges), gilt `calendar_day`. Beleg: H19-000 in 48239859800 (Gemma E2B: `none`) und 48246938362 (Gemma E4B: `tasks_overdue`), jeweils offizielle und eigene Quantisierung gleich. Es ist kein neues Wortmuster, sondern dieselbe Prüfung wie der Schnellweg, nur hinter dem Modell; Rückbau, wenn beide Modelle die Familie H19 in drei Läufen ohne Rückfall lösen. Die Spur trägt `calendar_day_by_code`.

## Schnellwege vor dem Modell (Variante D, Geschwindigkeit)

`tools.FAST_PATHS` / `fast_route`: für Anfragen, deren Werkzeug aus den Worten sicher ist (Termine eines genannten Tages, überfällige Aufgaben, Stunden eines genannten Zeitraums), entfällt der Modellaufruf des Routings. Das ist kein Rückfall hinter dem Modell, sondern eine Abkürzung davor; sie ist abgeschaltet (`VYVY_FAST`), bis ein Lauf zeigt, dass sie keinen Fall verschlechtert. Jede Prüfung der Engine nach dem Routing (andere Person, Bezug ins Leere, Berechtigung, Negation) gilt unverändert. Eine zweite Sache, eine Verneinung, eine einzelne Aufgabe oder ein anderer Objekttyp führt zum Modell. Höchstens drei Schnellwege; Rückbau, wenn das Modell dieselben Anfragen gleich schnell und gleich zuverlässig routet (Messung: Variante D gegen A).
