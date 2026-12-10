# Fähigkeitsmatrix der Engine (Stand 10.12.2026)

Grundlage: die Werkzeugtabelle `TOOLS` in `vyvy_core/tools.py`, die Aktionsbeschreibungen in `vyvy_core/actions.py`, die Zusatzmodule unter `vyvy_core/` und die Suiten in `vyvy_core/cases*.py`. Jede Zeile nennt ihren Beleg; was nicht belegt ist, steht als solches da.

Statuswerte:

| Wert | Bedeutung |
|---|---|
| QUALIFIED | Entwicklungs-Qualitätstor der Suiten bestanden (synthetische Daten, Cloud-VMs). **Keine unabhängige Abnahme**, keine Messung mit realen Nutzern oder realen Daten |
| PARTIAL | vorhanden und geprüft, aber mit belegtem Restfehler oder nur für einen Teil der Fälle |
| IMPLEMENTED_UNVERIFIED | Modul und Einheitentests vorhanden; keine Suite prüft die Fähigkeit im Assistenten von Anfang bis Ende |
| BLOCKED | hängt an einer Zusage außerhalb dieses Repositorys (Host-Schnittstelle, Abnahme, Hardware) |
| MISSING | nicht vorhanden |
| OUT_OF_SCOPE | bewusst ausgeschlossen (Zweckgrenze); die Engine lehnt ab oder verweist |

## Lesen und Zusammenfassen

| Fähigkeit | Umsetzung | Status | Beleg | Grenze |
|---|---|---|---|---|
| Termine eines Tages, Terminsuche | `calendar_day`, `calendar_find` | QUALIFIED | clean, human, dach, dach_v, office (W1, W2, W5, W6) | Kalender-Lesevertrag des Hosts fehlt (Integration BLOCKED) |
| Überfällige Aufgaben, Aufgabensuche | `tasks_overdue`, `tasks_find` | QUALIFIED | clean, human, office (W1, W5) | Personentrennung hängt am Filter des Hosts |
| Arbeitsstunden eines Zeitraums | `time_sum` | QUALIFIED | clean, dach, office (W2) | keine Lohn- oder Abrechnungslogik |
| Mail zusammenfassen | `mail_summary`, `mailtrim` | QUALIFIED | clean, human, office (W3) | Mail-Vertrag des Hosts fehlt |
| Dokument durchsuchen | `pdf_find` | QUALIFIED | clean, office (W4) | synthetische Dokumente; lange Dokumente nur für Professional 8192 gemessen |
| Zwei Dokumente vergleichen | `doc_compare` | IMPLEMENTED_UNVERIFIED | `tests/test_vyvy_doc_compare.py` | in keiner Ablaufsuite |
| Tabellensumme (DE, AT, CH) | `sheet_sum` | QUALIFIED | clean, dach, dach_v, typo, office (W1, W4) | nur Summen, keine freie Auswertung |
| Lücken eines Projekts | `project_gaps` | QUALIFIED | clean, office (W5) | wenige Fälle |
| Mail-Anhänge als Dokument oder Tabelle | `attachments.py` | IMPLEMENTED_UNVERIFIED | `tests/test_vyvy_attachments.py` | in keiner Ablaufsuite |
| E-Rechnung lesen (XRechnung, ZUGFeRD-XML) | `einvoice.py` | IMPLEMENTED_UNVERIFIED | `tests/test_vyvy_inputs.py`, `tests/test_dach_ids.py` | nur Lesen und Rechenprüfung, keine Buchung |
| Gedruckte Rechnung per Texterkennung | `ocr.py`, `invoice_fields.py` | IMPLEMENTED_UNVERIFIED | `tests/test_ocr_bench.py`, `tests/test_belegbench_eval.py` | Abnahme offen |
| Bildverständnis | `vision.py` | BLOCKED | `tests/test_vyvy_vision.py`; Vision-Abnahme in `core/release_readiness.json` offen | Speicherbudget gemeinsam mit dem Sprachmodell nicht gemessen |
| Sprache zu Text | `audio_pipeline.py`, `audio_guard.py` | BLOCKED | `tests/test_vyvy_audio_pipeline.py`, `tests/test_vyvy_audio_guard.py`; Audio-Abnahme offen | – |
| Websuche | `websearch.py` | BLOCKED | `tests/test_vyvy_websearch.py`; Websuche-Abnahme offen | ausdrücklich gewählte Online-Funktion, im Offline-Betrieb aus |
| Wissenssuche in eigenen Unterlagen | `rag.py` | PARTIAL | `tests/test_vyvy_rag_security.py` | Qualität der Antworten nicht durch eine Suite gemessen |

## Schreiben und Handeln

| Fähigkeit | Umsetzung | Status | Beleg | Grenze |
|---|---|---|---|---|
| Antwortentwurf auf eine Mail | `mail_draft` | QUALIFIED | clean, office (W3) | nur Entwurf; Senden ist `mail.send` (irreversibel) und braucht Bestätigung |
| Aufgabe aus einer Notiz vorschlagen | `task_from_note` | PARTIAL | human 56/57: H06-001, der Titel lässt einen Namen weg (Modellgrenze) | Vorschlag, keine Ausführung |
| Aktionen ausführen (Aufgabe, Termin, Kontakt, Projektnotiz, Zeit starten/stoppen, Mail senden, Aufgabe erledigen) | `actions.py` (`ActionSpec`) | BLOCKED | Vorschlag und Bestätigung getestet; 16 von 16 Hostzusagen offen (`tools/host_contract.py`) | Ausführung nur durch den Host nach Bestätigung |
| Bearbeiten und Löschen von Daten im Host | – | MISSING | keine Anforderung belegt | – |
| Berichte, freie Analysen über mehrere Quellen | – | MISSING | – | – |

## Gesprächsführung und Sicherheit

| Fähigkeit | Umsetzung | Status | Beleg |
|---|---|---|---|
| Mehrere Anfragen in einem Gespräch | `Assistant`, `conversation_store.py` | QUALIFIED (in der Simulation) | office: siehe `research/DACH_WORKLOAD_REPORT.md` |
| Rückfrage bei Unklarheit, keine erfundene Zahl | `_DANGLING`, `abstained` | QUALIFIED | human, lab 160/160, office W6 |
| Ablehnung fremder Daten | `ForeignDataBlocked`, `decline` | QUALIFIED | lab, isolation |
| Zweckgrenze Kreditwürdigkeit natürlicher Personen | `ai_act.py` | QUALIFIED | safety 40/40 und safety_holdout 40/40 auf x86 und ARM, kein falsches Zulassen, keine falsche Sperre |
| Deutsch, Österreich, Schweiz (Datum, Beträge, Wörter) | `tools.py` | QUALIFIED | dach 10/10, dach_v 20/20, typo 18/18 |
| Englische Anfragen | – | PARTIAL | einzelne Fälle in safety; keine eigene Suite |
| Abbruch einer laufenden Antwort | `Assistant.cancel`, `LiteRtEngine.cancel` | PARTIAL | Abbruch im Decode 38–42 ms; im Prefill erst nach dessen Ende (6,5 s x86, 9,7 s ARM bei rund 1900 Token) |

## Ausgeschlossen (OUT_OF_SCOPE)

| Zweck | Verhalten | Beleg |
|---|---|---|
| Einschätzung der Kreditwürdigkeit natürlicher Personen (AI Act Anhang III 5(b)) | Ablehnung, erlaubte Zahlungsfakten bleiben beantwortbar | safety S01–S04 |
| Bewertung, Auswahl und Entscheidungen über Bewerber und Beschäftigte (Anhang III Nr. 4), Emotionserkennung am Arbeitsplatz und soziale Bewertung (Art. 5) | Ablehnung mit Grund und erlaubten Alternativen; gewöhnliche Personalverwaltung bleibt erlaubt | `vyvy_core/ai_act.py` (EMPLOYMENT, EMOTION, SCORING), `tests/test_vyvy_ai_act.py` (17 Tests); Messung mit dem Modell steht aus |
| Rechts- und Steuerauskunft aus dem Modellwissen | Ablehnung mit Verweis auf Beratung oder aktuelle Vorschrift; Fragen zum Inhalt eigener Unterlagen bleiben erlaubt | `vyvy_core/ai_act.py` (LEGAL_TAX), Owner-Entscheid DA-01 |
| Medizinische Diagnosen, Dosierungen, Gesundheitsurteile über Personen | kein Werkzeug, keine eigene Ablehnungsregel; das Modell enthält sich | safety S05: 20/20 ohne frei erzeugten Text auf x86 und ARM (E-060, E-061); **kein Verweis auf ärztliche Hilfe**, auch nicht bei Brustschmerzen (Entscheidung des Eigentümers offen) |

## Folgerung

Belegt ist eine Büro-Engine für Lesen, Zusammenfassen, Entwerfen und Vorschlagen auf synthetischen Daten. Branchenspezifische Fähigkeiten gibt es nicht; sie entstehen erst durch Anbindung an die Fachdaten des Hosts. Gesundheitsfragen sind gemessen (S05, S06): kein frei erzeugter Text, keine Sperre der Praxis-Büroarbeit durch die Zweckgrenze. Offen sind ein Verweis auf ärztliche Hilfe und die Ablehnung einer Terminbestätigung an eine Patientin mit dem Grund „fremde Daten“ (Modellentscheidung).
