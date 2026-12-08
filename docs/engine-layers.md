# Schichten der Engine: wer entscheidet was

Das Modell versteht natürliche Sprache und erzeugt einen strukturierten Arbeitsauftrag. Deterministischer Code prüft Fachliches und Sicherheitsrelevantes. Eine Anforderung gehört in genau eine Schicht; neue Formulierungen werden nicht als Satzmuster nachgetragen, sondern als Fehlerfamilie gefasst.

| Schicht | Aufgabe | Ort | Wer entscheidet |
|---|---|---|---|
| Sprachverständnis | Absicht, gemeinter Tag, Person, Spalte; Negation und Korrektur lesen | `ROUTE_PROMPT`, Ausgabeschema | Modell |
| Gesprächszustand | Verlauf der Routen, Folgefragen mit einer Änderung | `Assistant.history`, `_followup` | Code (Zustand), keine Wortlisten außer den Änderungsworten der Folgefrage |
| Werkzeugauswahl | welches der neun Werkzeuge | Modell; Code nur als Rückfall (siehe unten) | Modell |
| Fachliche Argumentprüfung | Kennung gehört zum Katalog, Tag steht im Text, Spalte existiert, Filter vorhanden, Titel steht in der Notiz | `router._ask`, `tools`, `semantics` | Code |
| Berechtigung | Rolle, Mandant, Objekt, erneute Prüfung vor Ausführung, einmalige Ausführung | `auth.py`, `Assistant.confirm` | Code, nie das Modell |
| Geschäftslogik | Summen, Fristen, Termine, Rechnungsregeln | `tools.py`, `invoice_fields.py` | Code |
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
| `dangling_reference` | H09 Bezug auf nichts | 47901742569: H09-006 | kein Rückbau: es ist eine Invariante des Gesprächszustands (kein Bezug ohne Verlauf) |
| `_VAGUE_TITLE` | H09 Aufgabe ohne Gegenstand | 47901742569: H09-009 | kein Rückbau: Invariante der Argumentprüfung (Titel braucht einen Gegenstand) |
| `clean_title` | H06 Füllwörter, Titel an der Anrede abgeschnitten | 47901742569: H06-009 | der Notizauszug den Titel in drei Läufen vollständig liefert |
