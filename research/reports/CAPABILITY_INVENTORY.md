# Bestandsaufnahme: wo Vyvys Fähigkeiten liegen

Vier Orte: **Engine** (Code und Daten des Repositories: ändert sich beim Modellwechsel nichts), **RAG** (Wissen zur Fragezeit), **Prompt/Schema** (für ein Modell geschrieben, mit dem neuen neu zu messen), **Gewichte** (im Modell gelernt: wandert nicht in eine andere Architektur).

| Fähigkeit | Ort | Dateien | Beim Modellwechsel |
|---|---|---|---|
| Berechtigung (Identität, Mandant, Rolle, Aktion, Objekt), Default-Deny | Engine | `vyvy_core/auth.py`, `vyvy_core/guard.py` | nichts |
| Datenherkunft je Zeile, Ausgabewächter, Gesprächsbindung an die Identität | Engine | `vyvy_core/guard.py`, `vyvy_core/state.py` | nichts |
| Löschen des Prompt-Caches bei Personen- und Rechtewechsel | Engine | `vyvy_core/router.py`, `vyvy_core/llm.py`, `vyvy_core/model_pack.py` | Laufzeit-Flag je Paket prüfen (--slot-save-path) |
| Zweckprüfung (KI-Verordnung, Bewertung von Personen) | Engine | `vyvy_core/ai_act.py` | nichts |
| Prüfschicht für geschriebene Texte (nur belegte Zahlen, Daten, Namen; Anweisungen in Fremdtext) | Engine | `vyvy_core/verify.py` | nichts |
| Datumsverständnis (Wochentage, Zeiträume, Jänner/Feber, Korrekturen im Satz) | Engine | `vyvy_core/tools.py` | nichts |
| Beträge und Tabellen (DE, AT, CH), Summen, Zeilenfilter | Engine | `vyvy_core/tools.py`, `vyvy_core/inputs.py` | nichts |
| Gesprächszustand (Entwürfe, nachgetragene Angaben, Korrekturen, Rückfragen, besprochene Objekte) | Engine | `vyvy_core/state.py`, `vyvy_core/router.py` | nichts |
| Aufteilung zusammengesetzter Anfragen, Bezug „die andere“, fremde Personen | Engine | `vyvy_core/router.py`, `vyvy_core/semantics.py` | nichts |
| Hostanbindung (Kalender, Mail, Ablage, Tabellen, Aufgaben, Projekte), nur lesend | Engine | `vyvy_core/partner_data_http.py`, `vyvy_core/partner_http.py`, `tools/host_contract.py` | nichts |
| Dokumente lesen (PDF, Word, Excel, Mail, Anhänge), Mailkürzung ohne Faktenverlust | Engine | `vyvy_core/inputs.py`, `vyvy_core/attachments.py`, `vyvy_core/mailtrim.py` | nichts |
| Audio (Wächter, Pipeline), Bild und OCR, E-Rechnung und Belegfelder | Engine | `vyvy_core/audio_guard.py`, `vyvy_core/audio_pipeline.py`, `vyvy_core/vision.py`, `vyvy_core/ocr.py`, `vyvy_core/einvoice.py`, `vyvy_core/invoice_fields.py` | Schnittstellen prüfen (Bildmodell, Spracherkennung sind eigene Modelle) |
| Betriebsmittel, Telemetrie, Hardwareprofile, Speicherbudget | Engine | `vyvy_core/resources.py`, `vyvy_core/telemetry.py`, `vyvy_core/hardware.py`, `core/profiles.json` | Speicher je Modell neu messen |
| Audit ohne Inhalt, Herkunftskennzeichnung | Engine | `vyvy_core/audit.py`, `vyvy_core/provenance_io.py` | nichts |
| Wissensabruf (RAG) und Kontextaufbau | RAG | `vyvy_core/rag.py`, `vyvy_core/context.py` | Kontextlänge und Zitierformat je Modell prüfen |
| Fehlerwissen aus fremden Projekten, Regressionsfamilien, Reality Lab, Isolations- und DACH-Suiten | Engine | `research/upstream/failure_kb.json`, `research/reality_lab`, `vyvy_core/cases_isolation.py`, `vyvy_core/cases_dach.py`, `vyvy_core/cases_human.py` | nichts |
| Aufgabensteuerung (Büro-Spur, Controller), Telemetrie-Auswertung, Matrix, Wächter für Abnahmedaten | Engine | `tools/office_next.py`, `tools/regression_matrix.py`, `tools/cloud_matrix.py`, `tools/protect_guard.py` | nichts |
| Werkzeugwahl und Argumente: Anweisungstext des Routers | Prompt/Schema | `vyvy_core/router.py` | neu messen, ggf. Wortlaut je Modell |
| Strukturierte Ausgabe: JSON-Schema je Werkzeug (Grammatik des Servers) | Prompt/Schema | `vyvy_core/route_schema.py` | Server-Unterstützung der Grammatik je Laufzeit prüfen |
| Schreib-Anweisung (nur Quelle, keine Anweisungen aus Fremdtext) | Prompt/Schema | `vyvy_core/router.py`, `vyvy_core/verify.py` | neu messen |
| Chat-Vorlage und Parameter (zum Beispiel enable_thinking) | Prompt/Schema | `core/model_packs.json`, `vyvy_core/model_pack.py` | Eintrag im Modellpaket |
| Deutsche Sprachqualität, Anweisungsbefolgung, Werkzeugkompetenz des Sprachkerns | Gewichte | `core/model_packs.json`, `tools/model_qualify.py` | Qualifikation Stufe 1 und 2; Nachtraining nur bei gemessener Lücke |
| Trainingsdaten (alt: Absichtserkennung der früheren Adapterlinie, 16 706 Zeilen, Format text/intent) | Gewichte | `data/train`, `training/train_lora.py` | Format der alten Architektur (Absichten statt Werkzeugrouten): nicht unmittelbar nutzbar |
| Modellunabhängige Trainingsdaten (validierte Routen aus den Generatoren, Seed 3 und höher) | Gewichte | `tools/export_training.py` | Format vyvy-sft-v1; Nachtraining nur bei gemessener Lücke |

Zeilen: Engine 16, RAG 1, Prompt/Schema 4, Gewichte 3. Zu ersetzen oder neu zu messen sind nur die Zeilen der Orte Prompt/Schema und Gewichte.

Die Tabelle wird von `tests/test_export_training.py` auf vorhandene Dateien geprüft; sie sagt nichts über die Güte einer Fähigkeit.
