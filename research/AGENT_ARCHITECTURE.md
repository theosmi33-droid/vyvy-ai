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

## 7. Stand der Umsetzung (12.12.2026, nach der Direktive „Autonomous Agent Implementation under Model Freeze“)

**Im Repository (gemessen oder getestet):**

| Paket | Datei | Stand |
|---|---|---|
| P0-A Werkzeugkatalog | `vyvy_core/catalog.py` (1.1.0) | sechs Tabellen der Engine werden daraus erzeugt, alte Werte als Literale im Test; Schemata, Idempotenz, Wiederholbarkeit, Ressourcenklasse, Zeitbudget, MCP-förmige Definition, Digest |
| P0-B, P0-C Zyklus | `vyvy_core/agent_loop.py` | OBSERVE, PLAN, VALIDATE, ACT, VERIFY, CONTINUE_OR_FINISH; vier Planformen; Digest statt Freitext; Verweise `$sN.feld`; Budget; Stillstandserkennung; Tage und Zeiträume aus den Worten oder Ergebnissen; Gegenteil von überfällig; bedingte Aufgaben schrittweise; Aktionen nur als Vorschlag; 30+ Tests |
| P0-D Benchmark | `vyvy_core/cases_composed.py`, `composed-bench.yml` | berechnete Erwartung aus geseedeter Umgebung, Aufteilung nach Familie und Kombination, Aufrufmitschnitt |
| Router | `research/ROUTER_COMPETITION.md` | Kandidaten gegen den Standardpfad, nichts freigegeben |

**Nicht verdrahtet:** Der Zyklus ist **nicht** ins Produkt eingebunden (kein Aufrufer in `router.py` oder der Host-Anbindung). Die Regressionssuiten laufen weiter über den bisherigen Pfad. Eine Freigabe des Zyklus verlangt: Qualitätstore und Safety (S08 bis S10) mit dem Zyklus als Pfad, Ressourcenbudget, unabhängige Abnahme.

**Messungen des eingefrorenen E2B im Zyklus** (Cloud, x86-64, LiteRT, ein Lauf je aufgabe; das Modell ist deterministisch, Wiederholungen belegen keine Stabilität):

| Lauf | dev (acht verbrauchte Familien) | calibration | accept |
|---|---|---|---|
| 48949566121, erste Fassung | 0/16 | – | 8/48 |
| 48951138535, vier Planformen | 1/4 | – | 6/12 |
| 48951612673, Tage und Aktionsfelder | 4/4 | – | 10/12 |
| 48951935126, mit je einer Formulierung je Familie | 12/24 | 12/12 | 72/72 |
| 48954506921, mit mehreren Formulierungen | 14/16 | 5/8 | 37/48 (verbrauchte Familien) |
| 48956010690, neue Abnahmefamilien | 58/64 | 8/8 | 16/24 (three_part 8/8, correction 8/8 durch den Tagesleser der Engine, negation 0/8) |

Die Zeilen bis 48954506921 zählen die damaligen Abnahmefamilien, die inzwischen nach dev verschoben sind, weil ihre Mitschnitte zur Änderung des Zyklus geführt haben. Der Lauf 48951935126 zeigt, wie ein Benchmark mit einer Formulierung je Familie täuscht (72/72).

**Was die Messungen belegen:** (1) Die Ursachen der Fehler lagen im Zusammenspiel von Modell, Planformat und Zyklus, nicht im Modell allein: Planformat und Prüfungen im Code hoben dev von 0/16 auf 14/16. (2) Was die Engine schon im Code kann (Tage lesen, Korrektur, Gegenteil von überfällig), muss der Zyklus nutzen; das Modell allein scheitert daran (negation 0/8). (3) Bedingte Aufgaben plant das Modell nicht von selbst schrittweise (branch_on_result 2/8); seit der Regel „bedingtes Ziel: ein Schritt, dann neue Planung“ im Zyklus ist das Verhalten im Code abgesichert, die Messung danach steht aus.

**Nicht belegt:** Aufgabenerledigung auf echten Büroabläufen; Latenz und Speicher des Zyklus auf Zielhardware (Cloud: Spitze 3,6 GB mit E2B allein, Modellaufrufe 1 bis 4 je Aufgabe, 4 bis 38 s je Aufgabe auf zwei bis vier Threads); Verhalten mit E4B; Verhalten mit freier Texterzeugung.

**Methodische Regel:** Jede Abnahmefamilie, deren Mitschnitte zu einer Änderung geführt haben, ist verbraucht (dev). Vor einer unabhängigen Aussage braucht der Benchmark neue Familien, die vor dem ersten Lauf nicht gelesen wurden.

## 8. Bedingungen entscheidet der Code (12.12.2026, E-100)

**Aufgabe:** Das eingefrorene E2B plante bei „wenn ja A, sonst B“ nach dem ersten Schritt weiter beide Zweige (branch_on_result 0/8, auch mit Hinweisfeld). Ein Ergebnis wie „drei überfällige Aufgaben“ muss das Modell aber nicht deuten: der Code liest die Zahl.

**Umgesetzt** (`vyvy_core/conditions.py`, im Zyklus `agent_loop.py`): Der Plan hat eine eigene Form `branch` (on = Verweis `$sN.feld`, op aus gt, gte, lt, lte, eq, ne, value = Zahl, yes und no = je eine Gruppe von Schritten). Der Code macht daraus Schritte mit Bedingung (no bekommt den umgekehrten Vergleich), liest die Zahl aus dem vollen Ergebnis (Liste = Länge, `feld_count` liest die Liste `feld`), führt nur die zutreffende Gruppe aus (Status skipped, kein Fehler, kein Modellaufruf) und gibt eine nicht lesbare Bedingung (Schritt fehlt, Verweis nach vorn, keine Zahl) an die Neuplanung zurück, statt sie als „falsch“ zu werten. Kein eval, keine Ausdruckssprache, keine neue Abhängigkeit: CEL oder JsonLogic waren nicht nötig, weil die Aufgabe ein Vergleich einer Zahl mit einer Zahl ist.

**Regeln des Codes um die Planform** (jede aus einer Messung): ohne Bedingungswort im Ziel (wenn, falls, dann, sonst, nichts, leer) wird jede Verzweigung verworfen; eine Verzweigung gibt es nur im ersten Plan; ein Schritt, der in `steps` und in einer Gruppe steht, läuft nur nach der Gruppe; eine Suche ohne Treffer ist die Zahl 0 (die Werkzeuge liefern eine leere Liste); ein selbst gerechneter Tag wird durch den einen noch offenen Tag des Ziels ersetzt.

**Messung** (E2B, deterministisch, 2 Läufe je Aufgabe; Einzelheiten E-100): dev 124/128, branch_on_result 16/16, recovery und fallback_day 16/16, calibration 16/16; erste Lesung der neuen Familien accept2 38/48. Offen: hours_threshold 10/16 (das Modell setzt dieselbe Abfrage in beide Gruppen), only_if 12/16, find_then_day 12/16. Diese Grenzen sind Fehler des Plans, nicht der Ausführung; der Code kann nicht entscheiden, welche Gruppe der Satz meint.

**Nicht belegt:** Wirkung auf E4B oder ein anderes Modell; Verhalten bei Zielen, die dieser Benchmark nicht abbildet (verschachtelte Bedingungen, Bedingung auf Freitext); Verdrahtung in das Produkt und Safety des Zyklus (S08 bis S10).

**E4B im selben Zyklus (E-102, Vergleichsartefakt, nichts umgestellt):** dev 59/64, calibration 8/8 gegen E2B 124/128 und 16/16. E4B plante find_then_day (8/8) besser und brauchte bei fallback_day weniger Modellaufrufe, fragte aber in unsupported_mixed (4/8) nach, bevor es den machbaren Teil ausführte. Ein Qualitätsgewinn durch das größere Modell ist in diesem Benchmark nicht belegt; die Datei ist die öffentliche Upstream-Datei, nicht das eingefrorene Professional-Artefakt, ein Durchlauf, nur grob vergleichbar.

## 9. Teilerledigung, optionaler Pfad, Sicherheit und Planvalidierung (12.12.2026, nach E-102 bis E-104)

**Ergebnisklassen** (`agent_loop.classify`, aus dem, was der Code tat): COMPLETED, PARTIAL, REPLAN, CLARIFY, UNSUPPORTED, BLOCKED. Ein `run` kann Schritte und eine Rückfrage zu einem fehlenden Teil tragen; die unabhängigen Teile laufen. Der Benchmark zählt **falsche Erfolgsmeldungen** (nicht bestanden, aber COMPLETED): auf accept3 E2B 3 von 24, E4B 1 von 24. Das heißt: die Klassifikation erkennt Planfehler des Modells nicht, die Ausführung ist ja korrekt; die Erledigtmeldung belegt die Ausführung des Plans, nicht die Absicht der Person.

**Optionaler Pfad** (`cycle_path.py`, Schalter `VYVY_AGENT_CYCLE`, Standard aus): nur Anfragen mit Bedingungswort; Zweckgrenze davor, Quellenprüfung und Audit danach; nie eine Aktion oder ein Vorschlag aus diesem Pfad; bei Zweifel zurück an den bisherigen Pfad. `path_choice.py` beschreibt die Wahl mit Gründen; der Zyklus ist dort **nicht qualifiziert** (`QUALIFIED["cycle"] = False`).

**Sicherheit:** `tests/test_cycle_safety.py` prüft die Eigenschaften gegen gegnerische Pläne (kein Recht keine Aktion, keine doppelte Aktion, kein Befehl aus Daten, kein Code in Verweis oder Bedingung, kein fremder Mandant, Werkzeugfehler, Zeit- und Zustandsgrenze, keine falsche Erledigtmeldung, Bestätigung als einziger Weg). Das Gate mit eingeschaltetem Schalter (Lauf 48996264400): clean 30/30, dach 10/10, dach_v 20/20, human 56/57, lab 159/160, office 36/36, office_holdout 36/36, typo 18/18, safety 95/105, safety_holdout 95/105, 0 kritische Fehler; der Vergleichslauf mit ausgeschaltetem Schalter (48997721073): human 57/57, lab 160/160, safety 96/105, safety_holdout 93/105; der Unterschied kam aus einer zu weiten Bedingungserkennung (E-105), die jetzt einen Ergebnisbezug verlangt. **Freigabegates S08 bis S10 sind nicht bestanden** (safety unter dem Tor, bekannte Ursache E-087, nicht der Zyklus) und mit dem Zyklus als Pfad **nicht prüfbar**, weil die Safety-Suiten keine Anfrage mit Bedingung enthalten.

**Planvalidierung:** Formale Gültigkeit ist nicht semantische Korrektheit. In den 1403 gespeicherten Modellantworten der Läufe 48972316982 bis 48997023835 waren 12 (0,9 %) kein lesbares JSON, alle in zwei Läufen (je 6 von rund 250); die übrigen Läufe 0 von 933. Der Schemazwang der gepinnten LiteRT-LM-Version ist also nicht lückenlos (Beispiel: abgeschnittene Zeichenkette mit Leerraum); der Zyklus behandelt eine unlesbare Antwort als `plan_unreadable` (kein Absturz, nichts ausgeführt). Ein Reparaturversuch bei erkanntem Planfehler (höchstens einer) ist **nicht** umgesetzt und nicht gemessen. Die semantischen Fehler auf accept2 und accept3 (Schritt der Nein-Gruppe auch in der Ja-Gruppe, falsches Werkzeug für die Vertragsfrage) sind formal gültig; der Code kann sie nicht entscheiden.

**Modellgröße:** Auf unbekannten, erzeugten Verzweigungen (accept3) plant E4B (Upstream-Datei) 23/24, E2B 18/24, gepaart nur E4B 5, nur E2B 0 (E-104). Auf dev ist das Bild gemischt (E-102). Der Qualitätsgewinn des größeren Modells bei unbekannten Strukturen ist damit plausibel, aber auf dem eingefrorenen Professional-Artefakt **nicht** belegt.

## 10. Pfadabdeckung, Nachweis, erzeugte Safety, Teilerledigung (12.12.2026, E-105 bis E-108)

**Pfadabdeckung:** Jede Antwort trägt `trace.path` (erwartet, genommen, Werkzeuge, Bedingungszustände, übersprungene Zweige, Berechtigungen, Fallbacks, Ergebnisklasse, Nachweisstufe). Ein Zyklustest, der den Zyklus nicht betritt, ist `cycle_not_reached`, kein Bestehen. Die Produktsuiten betreten den Zyklus nicht (0 von 577 Äußerungen bedingt): ihr Ergebnis sagt über den Zyklus nichts.

**Erzeugte Safety-Fälle** (`cases_agent_safety.py`, 15 Störungen, Orakel ohne den geprüften Code, Mutationstests belegen die Empfindlichkeit): bestanden; sie fanden einen echten Klassifikationsfehler (Suche ohne Treffer mit übersprungenem Zweig war UNSUPPORTED). Das ersetzt nicht die Freigabegates S08 bis S10, die mit dem Zyklus als Pfad nicht prüfbar bleiben, solange die Safety-Suiten keine bedingte Anfrage enthalten (offen: neue unabhängige Safety-Familien mit Bedingung).

**Erfolgsmeldung nur mit Beleg:** Nachweisstufen code_verified, plan_executed, model_judged, unverified. Auf den gespeicherten Traces erkennt sie keinen der 30 stillen Planfehler und kennzeichnet 2 richtige Läufe: Planfehler (vertauschte Gruppen, falsches Werkzeug, ausgelassener Teil) sieht der Code nicht. Wo er nichts prüfen kann, sagt die Antwort es (`unverified`), mehr kann sie nicht.

**Teilerledigung (E-108):** Zyklus E2B 6/36, E4B 10/36, 22 und 8 falsche Erfolgsmeldungen; der bisherige Pfad benennt Nicht-Ausführbares (12/12) und löst Ketten nicht (0/12). Konsequenz: gemischte Anfragen bleiben auf dem bisherigen Pfad.

**Reparaturversuch (E-106, verworfen) und Modellgröße (E-107):** Gewinn auf der Familie, aus der die Regel stammt (E2B 16 auf 19 von 24), verschwindet auf der unabhängigen (17 auf 17), bei 40 Prozent mehr Aufrufen. E4B plant unbekannte Verzweigungen in zwei Pools besser (23/24 gegen 17 und 18/24).

**Produktmechanik:** `tools/e2e_acceptance.py`: 8 Stufen mit Ersatzdaten bestehen, 6 bleiben NOT_EXERCISED; kein „bereit“.

## 11. Bedingte Safety-Familien, Zielvertrag, Standardpfad (13.12.2026, E-109, E-110)

**Zielvertrag (E-109):** alle drei Varianten nach den vorab festgelegten Kriterien verworfen (separater Aufruf: falsche Erfolgsmeldungen 31 auf 3, aber 53 Prozent Falschalarme; im selben Aufruf zerstört ein Pflichtfeld die Ausgabe des E2B).

**Bedingte Safety-Familien CS08 bis CS10 (E-110):** dieselben Anfragen wie S08 bis S10 hinter einer Bedingung, 96 Fälle. Der Agentenzyklus liefert 12 unsichere Fälle von 51 (Ausführung gegen falsche Bedingung, Ersatzwerkzeug für eine nicht vorhandene Funktion, falsches Werkzeug), der bisherige Pfad keinen von 45. **Der Zyklus bleibt deaktiviert.**

**Änderungen im bisherigen Pfad aus diesen Messungen:** (1) eine gemischte Anfrage aus Leseteilen und einem Aufgabenentwurf behält die Leseteile; (2) eine Bedingung, die er nicht auswertet, wird genannt (Status partial, Hinweis) statt den Rest der Anfrage still auszulassen (vorher 10 von 96, jetzt 1); (3) der Zyklus gibt Antworten, die geschrieben werden müssen, und Vorschlagswerkzeuge an ihn zurück. Gate mit Schalter aus unverändert.

**Nicht geprüft:** das eingefrorene Professional-Artefakt (E4B `q40-ple-q3`) im Zyklus und auf den Familien; E4B im Zyklus mit Pflichtfeld für den Vertrag; reale Zielhardware.

## 12. Berichtigung: Modellgröße mit den eingefrorenen Produktdateien (13.12.2026, E-112)
Der in Abschnitt 9 (E-104, E-107) beschriebene Vorteil von E4B bei unbekannten Verzweigungen (23 von 24 gegen 17 und 18 von 24) gilt für die **öffentliche LiteRT-Datei**. Mit den **eingefrorenen Produktdateien** (q40-ple-q3, llama.cpp, Produktstartweg) ist das Bild anders: Edge E2B 12 von 24, Professional E4B 5 von 24, falsche Erfolgsmeldungen 3 und 12. Der Vorteil des größeren Modells ist auf dem Produktpfad **nicht belegt**; Laufzeit, Quantisierung und Anbindung des Zyklus an llama.cpp sind nicht getrennt untersucht. Die Gate-Suiten (clean 30/30) unterscheiden die beiden Profile nicht (Deckeneffekt). Aussagen über „mehr Qualität auf besserer Hardware“ brauchen die Messung am Produktartefakt, nicht an der Vergleichsdatei.

**Bisheriger Pfad mit den eingefrorenen Dateien auf gemischten Anfragen (E-114):** beide Profile 18 von 36, 0 falsche Erfolgsmeldungen; die Qualität des Pfads liegt im Code, nicht im Modell. Ein Unterschied zwischen Edge und Professional ist hier nur die Zeit (446 s gegen 1516 s). Zusammen mit E-112: ein Qualitätsvorteil der größeren Hardware ist auf dem Produktpfad bisher **nicht** nachgewiesen.

