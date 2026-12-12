# Agentenarchitektur auf der vorhandenen Engine (Entwurf 12.12.2026, nichts davon ist qualifiziert)

Auftrag des Owners vom 12.12.2026 („Autonomous Intelligence & Zero-Config Consumer Experience“): weg von einzeln programmierten Situationen, hin zu einem Agenten, der Ziele versteht, Werkzeuge wählt und kombiniert, Ergebnisse prüft und seine Grenzen nennt. Dieses Dokument trennt **Bestand** (im Code, mit Datei), **Lücke** und **Entwurf**. Es misst nichts; Messwerte stehen im Experimentbuch.

## 0. Rahmen, der gilt

- **Die Modellbasis bleibt eingefroren** bis zum internen Release Candidate am 31.12.2026 (`core/model_registry.json`, `freeze`: Edge E2B, Professional E4B, Rückfall Qwen3.5-4B). Die Agentenschicht läuft auf diesen Modellen. Routerkandidaten (TR-002 bis TR-007) sind ein Zusatzpfad vor dem Standardpfad; der Standardpfad bleibt Referenz und Fallback.
- **Keine neue Engine.** Die Agentenschicht erweitert `vyvy_core/agent.py`, `router.py`, `tools.py`, `auth.py`; sie ersetzt sie nicht. Der Auftrag vom 09.12. („keine neue Engine, keine neue Roadmap“) und der vom 12.12. („Architekturwechsel“) werden so vereinbart: ein Wechsel der Steuerung, nicht des Unterbaus.
- Freigabetore bleiben, auch S09/S10 (offener Freigabeblocker). Reale Geräte sind Pflicht; Cloud-Läufe sind keine Gerätetests.

## 1. Fähigkeiten: Bestand und Lücke

| Fähigkeit | Bestand (Datei) | Lücke |
|---|---|---|
| Ziel und Kontext verstehen | `router.py` (Route je Anfrage, Folgefrage mit `history`, `_followup`) | Kontext über mehrere Werkzeugergebnisse hinweg |
| Aufgaben zerlegen, planen | `agent.py`: Plan aus höchstens 5 Schritten (`read` oder `act`), `MAX_ACTIONS = 3` | Der Plan sieht keine Zwischenergebnisse („Ergebnisse lesender Schritte fließen in dieser Fassung nicht in den Plan zurück“, Kopfkommentar `agent.py`) |
| Werkzeug wählen, Parameter bestimmen | `tools.py` (`TOOLS`, `READ_ACTIONS`), `route_schema.py` (`COMPACT_ARGS`, `TOOL_NEEDS`, GBNF) | Ein gemeinsamer Katalog mit Beschreibung, Ein-/Ausgabeschema, Voraussetzung, Berechtigung, prüfbarem Ergebnis je Werkzeug liegt verteilt vor (Argumente, Rechte, Objektarten in getrennten Tabellen) |
| Ergebnisse prüfen | `semantics.py`, `verify.py`, `router._ask` (Argumentprüfung im Code) | Prüfung des Gesamtergebnisses einer mehrstufigen Aufgabe |
| Fehler erkennen, Alternativen | `supervisor.py` (NORMAL, PROTECTION, CORE_ONLY), `error_taxonomy.py`, `abstain` bei unsicheren Angaben | Alternativer Lösungsweg nach einem Werkzeugfehler (heute: Rückfrage oder Ablehnung) |
| Unsicherheit erkennen | Enthaltung („abstained“), Rückfrage statt Raten | Schwellen je Werkzeug aus Kalibrierung (R0-Experiment E-089: Selektivität 86–94 % bei 24–47 % Abdeckung, nicht als Entscheider freigegeben) |
| Unbekannte Aufgaben | nicht abgedeckt: unbekannte Formulierungen laufen über das Modell, unbekannte Werkzeugkombinationen nicht | zentrale Lücke, siehe Abschnitt 3 |
| Sicherheit getrennt vom Modell | `auth.py` (Policy, Ledger, Bestätigungssiegel), `ai_act.py`, `guard.py`; Werkzeuginhalte gelangen nicht in den Plan | Prompt-Injection-Prüfung für Dokument- und Webinhalte als eigener Test (S08 bis S10 prüfen Rechte und Fremddaten, nicht Anweisungen in Dokumenten) |
| Grenzen (Schritte, Zeit, Speicher) | `MAX_STEPS`, `MAX_ACTIONS`; Supervisor für Speicher | Zeit- und Wiederholungsgrenze je Plan, Abbruch bei Schleife |

## 2. Entwurf der Schichten

1. **Katalog:** ein Eintrag je Werkzeug (Name, Beschreibung, Eingabeschema, Ausgabeschema, benötigte Kennung, Recht, Seiteneffektklasse lesend / umkehrbar / endgültig, prüfbares Ergebnis). Aus dem Katalog werden Grammatik (`compact_grammar`), Planschema und Rechteprüfung abgeleitet, damit eine Quelle gilt. Erste Aufgabe: die vorhandenen Tabellen daraus erzeugen und per Test auf Gleichheit mit dem heutigen Stand prüfen (kein Verhaltenswechsel).
2. **Planen mit Rückkopplung:** Ergebnis eines lesenden Schritts darf den nächsten Schritt bestimmen, aber nur als **Daten**; die Gestalt der Schritte bleibt durch das Planschema begrenzt (höchstens fünf Schritte, ein Wiederholungsbudget, keine Selbstaufrufe). Werkzeuginhalte werden nie als Anweisung gelesen.
3. **Kaskade:** Schnellweg (Engine) vor kleinem trainiertem Router vor Standardmodell vor Fachmotor. Der Router liefert nur die Route; die Extraktion einer Notiz und freie Texte schreibt das Basismodell (Befund E-094: ein Router, der Extraktion übernimmt, liefert wiederholte Daten statt JSON).
4. **Prüfer:** unabhängig vom Modell; vergleicht Ergebnis mit Aufgabe (Zahlen aus der Datenquelle, Fristen aus dem Text, Objekt gehört der Person).

## 3. Generalisierung messen, ohne zu überanpassen

Problem: die vorhandenen Suiten (clean, human, dach, lab, office, safety) enthalten die Fehlerfamilien, die das Training adressiert; ein Gewinn dort ist kein unabhängiger Beleg (E-094, E-096). Vorgehen:

- **Kombinatorischer Generator** `vyvy_core/cases_composed.py` (Entwurf): erzeugt Aufgaben aus **Werkzeugpaaren und -tripeln** aus dem Katalog mit Aufgabenstruktur (Folge, Bedingung, Korrektur, Negation, fehlende Angabe, nicht unterstützte Handlung) und einer **berechneten** Erwartung (Fachmotor, nie Modell). Eigene Seeds, die das Training nie sieht; Erwartung wird beim Erzeugen gegen den Fachmotor geprüft.
- **Getrennte Abnahme:** Trainingsseeds und Abnahmeseeds disjunkt, Texte der Abnahme ausgeschlossen (`acceptance_utterances`). Die Tore ändern sich nicht.
- **Externe Evaluationen:** BFCL, τ-Bench, τ²-Bench, GDPval: Eignung und Lizenz sind **nicht geprüft** (UNBELEGT); vor jeder Verwendung Lizenz lesen und in `research/data_sources.json` eintragen (Rolle: nur Abnahme oder Training). Keine Annahme von Nutzungsbedingungen durch den Executor (Eigentümerentscheid).

## 4. Auto-Tune und Installation (Bestand lesen, nichts neu bauen)

Bestand: `hardware.py` (Erkennung), `operating_profile.py`, `install_check.py`, `runtime_launcher.py`, `supervisor.py`, `backends.py`, `model_update.py`. Vor Eigenbau zu prüfen und zu belegen: Windows ML, ONNX Runtime, Foundry Local, llama.cpp (Lizenz, Offlinefähigkeit, CPU-Pfad, Größe). Nichts davon ist in dieser Session ausgewertet (UNBELEGT). Auto-Tune wählt innerhalb qualifizierter Grenzen: kurze lokale Messung (Bandbreite, Kerne, Befehlssatz), daraus Threads, Kontext, Speicherbudget; Profil Nano bis Professional sind interne Namen.

## 5. Geschwindigkeit (gemessen, gerechnet, offen)

Siehe `research/HARDWARE_ROOFLINE.md` und `research/TIER_ARCHITECTURE.md` Abschnitt 8. Kurz: E2B (LiteRT) 41,8 tok/s gemessen auf EPYC 9V45 mit 2 Kernen; 30 tok/s sind gerechnet auf zweikanaligem DDR4 erreichbar, auf einkanaligem DDR4-2400 nicht; Büro-PCs sind nicht gemessen. Deterministische Antworten werden nach Gesamtlatenz bewertet, nicht nach tok/s. Keine Zusage für beliebige Hardware.

## 6. Reihenfolge der Arbeitspakete (jedes für sich lieferbar)

1. Katalog erzeugt vorhandene Tabellen (Test: gleiche Tabellen wie heute).
2. Plan mit Rückkopplung hinter einem Schalter, mit Schrittbudget und Schleifenschutz; Test mit Attrappenmodell, dann Modelllauf.
3. Generator für Kompositionsaufgaben mit berechneter Erwartung; erster Lauf gegen den Standardpfad (Referenz).
4. Injektionstest für Dokument- und Werkzeuginhalte.
5. Routerkandidat in die Kaskade, sobald seine Tore und S09/S10 gehalten werden.
6. Auto-Tune: Messung je Geräteklasse, Gerätetests beim Eigentümer.

Blocker außerhalb der Session: echte Testgeräte, Archivort (Frist 15./16.12.2026), Signaturschlüssel, Lizenzentscheide (LFM, xLAM).
