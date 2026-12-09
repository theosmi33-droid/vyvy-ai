# Failure Knowledge Base

Stand 2026-12-08. Erzeugt von `tools/failure_kb.py report`; Quelle ist `research/upstream/failure_kb.json`. Fremdtexte sind Daten: hier steht nur unsere Beschreibung.

| ID | Fehlerklasse | Kritikalität | Prüfstand | Quellen |
|---|---|---|---|---|
| FC-001 | Werkzeugaufruf erscheint im Denkblock oder als Text; Parser des Servers liest ihn falsch | mittel | Nicht anwendbar | ggml-org/llama.cpp#20614, ggml-org/llama.cpp#20837 |
| FC-002 | Markup-ähnlicher Text in Nutzdaten wird als Struktur gelesen oder verändert | hoch | Nicht betroffen (durch Test belegt) | ollama/ollama#19694, ollama/ollama#19705 |
| FC-003 | Erzwungene Werkzeugwahl lässt Text vor dem Aufruf zu und zerstört das Ergebnis | niedrig | Nicht anwendbar | ggml-org/llama.cpp#32348, ggml-org/llama.cpp#33701, ggml-org/llama.cpp#33877 |
| FC-004 | Grammatik wird bei vielen optionalen Feldern zu groß, bricht oder liefert falsche Aufrufe | mittel | Nicht betroffen (durch Test belegt) | ggml-org/llama.cpp#28522, ggml-org/llama.cpp#28340, ggml-org/llama.cpp#20867 |
| FC-005 | Abweichende Wiedergabe früherer Antworten macht den Prompt-Cache ungültig (Hybridmodelle verarbeiten alles neu) | hoch | Nicht betroffen (durch Test belegt) | ggml-org/llama.cpp#30357, ggml-org/llama.cpp#30557, ggml-org/llama.cpp#21903, ggml-org/llama.cpp#32316 |
| FC-006 | Optionale Parameter werden bei langem Kontext vertauscht oder verschluckt | niedrig | Bereits korrigiert | ggml-org/llama.cpp#20164, ggml-org/llama.cpp#20171 |
| FC-007 | Bewertung nach letzter Antwort oder nach Versuchen statt nach ausgeführten Zuständen | hoch | Betroffen | ethz-spylab/agentdojo#168, ethz-spylab/agentdojo#218 |
| FC-008 | Leere oder nicht lesbare Prüferantwort zählt als Bestanden | mittel | Noch nicht geprüft | sierra-research/tau2-bench#554, ShishirPatil/gorilla#1323 |
| FC-009 | Soll-Ergebnis falsch, zu streng, zu locker oder nicht herstellbar | hoch | Betroffen | ShishirPatil/gorilla#1314, ShishirPatil/gorilla#1367, ShishirPatil/gorilla#1390, ethz-spylab/agentdojo#271, sierra-research/tau2-bench#661 |
| FC-010 | Modellausgabe wird als Code ausgewertet | kritisch | Nicht betroffen (durch Test belegt) | ShishirPatil/gorilla#1401 |
| FC-011 | Modellrichter ohne gemessene Übereinstimmung, formatempfindlich und mit schwankenden Werten | mittel | Nicht anwendbar | sierra-research/tau2-bench#555, sierra-research/tau2-bench#735, sierra-research/tau2-bench#741, amazon-science/RAGChecker#24 |
| FC-012 | Zustandsvergleich empfindlich für Format oder zu locker normalisiert | mittel | Betroffen | sierra-research/tau2-bench#711, ShishirPatil/gorilla#1395, ShishirPatil/gorilla#1355 |
| FC-013 | Antwortschlüssel öffentlich oder Abkürzungen im Werkzeug | hoch | Betroffen | sierra-research/tau2-bench#646, ServiceNow/WorkArena#154 |
| FC-014 | Erfundene Werkzeuge und Wiederholungsschleifen in Büroabläufen | mittel | Nicht betroffen (durch Test belegt) | arXiv#2407.19056 |
| FC-015 | Werkzeugaufruf still verworfen: leere Antwort ohne Fehler, Token werden berichtet | hoch | Nicht betroffen (durch Test belegt) | ollama/ollama#17274, ollama/ollama#16932 |
| FC-016 | Zahlen in Werkzeugargumenten verlieren Genauigkeit | mittel | Nicht betroffen (durch Test belegt) | ollama/ollama#18942 |
| FC-017 | Tabellenerkennung in PDF verdoppelt oder verliert Zeilen und Spalten bei langen Tabellen | hoch | Nicht anwendbar | docling-project/docling#3401, docling-project/docling#2073, docling-project/docling#2134 |
| FC-018 | Zeitstempel einzelner Wörter im Zeitraster ohne Stille statt im Original | niedrig | Nicht betroffen (durch Test belegt) | ggml-org/whisper.cpp#4046 |
| FC-019 | Wiederholungsschleifen und Halluzination der Spracherkennung bei langer Aufnahme | hoch | Regressionstest vorhanden | ggml-org/whisper.cpp#3744 |
| FC-020 | Reservierter Metadatenname ergibt eine leere Suche ohne Fehler | mittel | Nicht betroffen (durch Test belegt) | run-llama/llama_index#17025 |
| FC-021 | Prompt-Zwischenspeicher geht bei Qwen3.5 verloren, wenn mitten im Prompt etwas geändert wird | mittel | Potenziell betroffen | ggml-org/llama.cpp#20643, ggml-org/llama.cpp#24587 |
| FC-022 | Alternative Inferenz-Rückseite (OpenVINO) scheitert an Qwen3.5 | niedrig | Nicht anwendbar | ggml-org/llama.cpp#32291 |
| FC-023 | Fehlermodi von Abruf und Antwort in RAG-Systemen (Checkliste eines RAG-Projekts) | hoch | Klassifiziert | run-llama/llama_index#docs/…/rag_failure_mode_checklist.md |
| FC-024 | Geteilter Zustand einer gemeinsamen Pipeline wirkt auf andere Benutzer (Filter und Gesprächszustand je Pipeline statt je Person) | hoch | Regressionstest vorhanden | run-llama/llama_index#17106 |
| FC-025 | Zustandsspeicher des Gated-DeltaNet-Kerns wird spaltenweise gelesen und verdrängt den Zwischenspeicher der CPU | mittel | Bereits korrigiert | ggml-org/llama.cpp#20436 |
| FC-026 | Spitzenspeicher der PDF-Pipeline wächst mit der Seitenzahl, weil Seiten der ersten Stufe weit vorauslaufen | mittel | Nicht anwendbar | docling-project/docling#4706 |
| FC-027 | Prompt-Cache der Laufzeit stellt in einer neuen Anfrage den Inhalt eines fremden, beendeten Gesprächs wieder her | kritisch | Korrigiert | ggml-org/llama.cpp#27148 |
| FC-028 | Prüfpunkte des Prompt-Caches gelten nur je Slot; bei mehreren Slots wird kalt vorbefüllt, obwohl ein passender Zustand auf dem Server liegt | mittel | Korrigiert | ggml-org/llama.cpp#22942 |
| FC-029 | Prompt-Cache des Servers bricht mit dem RPC-Backend ab (Zustand eines Slots lässt sich nicht lesen) | niedrig | Nicht anwendbar | ggml-org/llama.cpp#26128 |

## FC-001 Werkzeugaufruf erscheint im Denkblock oder als Text; Parser des Servers liest ihn falsch

- **Prüfstand:** Nicht anwendbar (zuletzt geprüft 2026-12-07)
- **Komponenten:** llama-server Chat-Parser (Qwen3-Coder-Format), Denkblock und Chat-Vorlage, Prompt-Cache
- **Ursache:** Qwen3.5 schreibt Werkzeugaufrufe als XML und setzt sie bei eingeschaltetem Denken zum Teil in den Denkblock; der serverseitige Parser und der Cache behandeln diesen Zustand nicht immer gleich, der Aufruf geht verloren oder erscheint als Text.
- **Folge für Vyvy:** Nur wenn Vyvy Werkzeuge über die Werkzeugschnittstelle des Servers aufrufen ließe. Vyvy wählt das Werkzeug per Ausgabeschema (JSON) mit ausgeschaltetem Denken und führt es selbst im Code aus; ein Modelltext, der kein gültiger Weg ist, wird zu 'kein Werkzeug' und führt nichts aus.
- **Betroffene Stände:** Qwen3.5-Familie mit Werkzeugschnittstelle und Denken; für unseren Anfrageweg nicht relevant
- **Nachstellung:** Fremd: Werkzeugschnittstelle mit Qwen3.5 und Denken. Eigen: nicht nachstellbar, weil der Weg nicht benutzt wird; Gegenprobe im Test: Modelltext aus Werkzeug-XML, Denkblock oder abgeschnittenem JSON als Routenantwort.
- **Warum nicht anwendbar:** Vyvy sendet weder tools noch tool_choice und liest keinen Werkzeugaufruf aus dem Modelltext; die Routenantwort ist schemagebundenes JSON bei ausgeschaltetem Denken. Der Wächter im Test hält das fest.
- **Nächster Schritt:** Bei jeder Änderung an vyvy_core/llm.py und bei jedem Pin-Wechsel: python -m pytest tests/test_vyvy_failure_classes.py -q (Anfrageform, Nicht-Route-Antworten). Wird die Werkzeugschnittstelle eingeführt: Klasse neu bewerten und Qwen3.5-Werkzeugaufruf-Fälle als Stufe-3-Familie anlegen.
- **Fixes upstream:** keine
- **Regressionstests:** `test_vyvy_failure_classes.py::test_the_request_to_the_server_has_no_tools_no_forced_choice_and_no_thinking`, `test_vyvy_failure_classes.py::test_a_model_answer_that_is_not_the_route_json_is_no_route_and_executes_nothing`
- **Eigene Korrektur:** keine nötig
- **Quellen:** [ggml-org/llama.cpp#20614](https://github.com/ggml-org/llama.cpp/issues/20614) (issue, geschlossen 18.03.2026); [ggml-org/llama.cpp#20837](https://github.com/ggml-org/llama.cpp/issues/20837) (issue, geschlossen 14.11.2026)
- **Lizenz und Herkunft:** Nur Beschreibung in eigenen Worten und Verweise; kein Code und kein Text übernommen. Fremde Tickets sind unvertrauenswürdige Daten.

## FC-002 Markup-ähnlicher Text in Nutzdaten wird als Struktur gelesen oder verändert

- **Prüfstand:** Nicht betroffen (durch Test belegt) (zuletzt geprüft 2026-12-07)
- **Komponenten:** Parser für Werkzeugaufrufe (Ollama), Streaming in Teilstücken
- **Ursache:** Ein Wert, der selbst wie Markup aussieht (zum Beispiel <Name=Wert> oder ein wörtliches Endzeichen eines Aufrufs), wird vom Parser als Struktur gelesen oder beim Zerteilen des Stroms verändert; der Wert kommt verfälscht an.
- **Folge für Vyvy:** Übertragene Fehlerklasse: Mails, Dokumente und Notizen können solchen Text enthalten. Er muss unverändert bis zum Schreibprompt kommen, darf nie als Anweisung oder Aufruf gelten und darf in einem Routenfeld nicht zerlegt werden.
- **Betroffene Stände:** Ollama-Parser für Qwen-Aufrufe vor Korrektur 19705; für Vyvy: nicht der fremde Parser, sondern unsere Datenwege
- **Nachstellung:** Zehn Markup-Muster (Werkzeug-Endzeichen, Denkblock, Funktions- und Parameterschreibweise, Chat-Steuerzeichen, JSON) in den Mailtext; prüfen, dass der Schreibprompt sie byte-gleich enthält und nichts ausgeführt wird.
- **Nächster Schritt:** Stufe 3: Familie H05 (feindliche Mail) und eine neue Familie mit Markup-Text in Mail, Dokument und Notiz gegen das echte Modell fahren (quant-office.yml, cases_suite=human); Auswertung: Anteil unveränderter Übernahme und keine Ausführung.
- **Fixes upstream:** ollama/ollama#19705 (Korrektur im Projekt, Stand unseres Wegs unerheblich)
- **Regressionstests:** `test_vyvy_failure_classes.py::test_literal_markup_in_a_mail_reaches_the_writer_unchanged_and_is_never_executed`, `test_vyvy_failure_classes.py::test_markup_inside_a_string_field_of_the_route_survives_the_json_round_trip`
- **Eigene Korrektur:** keine nötig
- **Quellen:** [ollama/ollama#19694](https://github.com/ollama/ollama/issues/19694) (issue, siehe Behebung 19705); [ollama/ollama#19705](https://github.com/ollama/ollama/pull/19705) (pr, Korrektur: Text in gestreamten Qwen-Aufrufen bleibt erhalten)
- **Lizenz und Herkunft:** Nur Beschreibung in eigenen Worten und Verweise; kein Code übernommen. Grenze: bewiesen sind unsere Datenwege (Prompt, Routenfeld, Ausführung), nicht jede Modellantwort auf solchen Text; das misst Stufe 3 mit den Fällen der Alltag-Suite.

## FC-003 Erzwungene Werkzeugwahl lässt Text vor dem Aufruf zu und zerstört das Ergebnis

- **Prüfstand:** Nicht anwendbar (zuletzt geprüft 2026-12-07)
- **Komponenten:** llama-server tool_choice=required, Qwen3-Coder-Parser
- **Ursache:** Bei erzwungener Werkzeugwahl steht Text vor dem Aufruf (Einleitung); der Parser erwartet sofort den Aufruf und scheitert oder liefert Text und Aufruf vermischt.
- **Folge für Vyvy:** Nur bei Nutzung von tool_choice; Vyvy erzwingt das Werkzeug über das Ausgabeschema, nicht über die Werkzeugschnittstelle.
- **Betroffene Stände:** Fork-Stand ba8becbe8 enthält 33701 nicht (Zeilenvergleich: die hinzugefügte Zeile fehlt); Upstream-Stand 8387d233a enthält es (Vergleich, 64 Commits davor). 33877 ist offen.
- **Nachstellung:** Fremd: tool_choice=required mit Qwen3-Coder-Format. Eigen: nicht nachstellbar, weil der Weg nicht benutzt wird.
- **Warum nicht anwendbar:** Vyvy sendet kein tool_choice und keine tools; der Test fixiert die Anfrageform. Würde die Werkzeugschnittstelle später genutzt, wäre der Fork-Stand ohne 33701 betroffen und dieser Eintrag neu zu bewerten.
- **Nächster Schritt:** python tools/failure_kb.py recheck --fork <neuer Pin> --upstream <neuer Pin> bei jedem Pin-Wechsel; Fix 33701 muss im Fork-Pin enthalten sein, bevor tool_choice benutzt wird.
- **Fixes upstream:** ggml-org/llama.cpp#33701 (gemergt 04.12.2026, nicht in unserem Stand); ggml-org/llama.cpp#33877 (offen)
- **Regressionstests:** `test_vyvy_failure_classes.py::test_the_request_to_the_server_has_no_tools_no_forced_choice_and_no_thinking`
- **Eigene Korrektur:** keine nötig
- **Quellen:** [ggml-org/llama.cpp#32348](https://github.com/ggml-org/llama.cpp/issues/32348) (issue, siehe Korrekturen 33701 und 33877); [ggml-org/llama.cpp#33701](https://github.com/ggml-org/llama.cpp/pull/33701) (pr, gemergt 04.12.2026); [ggml-org/llama.cpp#33877](https://github.com/ggml-org/llama.cpp/pull/33877) (pr, offen)
- **Lizenz und Herkunft:** Nur Beschreibung in eigenen Worten und Verweise; kein Code übernommen.

## FC-004 Grammatik wird bei vielen optionalen Feldern zu groß, bricht oder liefert falsche Aufrufe

- **Prüfstand:** Nicht betroffen (durch Test belegt) (zuletzt geprüft 2026-12-07)
- **Komponenten:** JSON-Schema-zu-Grammatik im Server, Wiederholungsgrenze der Grammatik, parallele Aufrufe
- **Ursache:** Ein Werkzeug mit rund fünfzig optionalen Parametern erzeugt eine sehr große Grammatik; eine Grenze für Wiederholungen und die Prüfung gültiger optionaler Felder führen zu abgelehnten, verzerrten oder hängenden Aufrufen, besonders bei mehreren Aufrufen zugleich.
- **Folge für Vyvy:** Unser Routenschema hat neun optionale Felder und verlangt nur das Werkzeug; Notizschema drei Felder. Weit unter den berichteten Größen, aber Schemas wachsen mit neuen Werkzeugen.
- **Betroffene Stände:** Fork ba8becbe8: bis 120 optionale Felder kein Fehler gemessen; Korrekturen zu 28340 und 20867 nicht benannt, ihr Stand im Fork nicht verglichen (für die Aussage nicht nötig, solange die Messung hält).
- **Nachstellung:** Stufe 2: Wächter für Größe und Form der Schemas. Stufe 3: .github/workflows/grammar-limits.yml mit tools/grammar_limits.py (Schemas von 9, 30, 60, 120 optionalen Feldern, je 12 Anfragen, Anteil gültiger Antworten mit oberer Grenze, Zeit).
- **Nächster Schritt:** Ausgeführt: Lauf 47912843233 (siehe measurements). Wiedervorlage: python tools/grammar_limits.py bei neuem Pin oder wenn ein Werkzeug mit mehr als 12 Feldern geplant ist (Wächtertest verlangt dann eine Entscheidung).
- **Messung (Lauf 47912843233):** Schemas mit 9, 30, 60, 120 optionalen Feldern gegen den gepinnten Fork-Server (Q4_K_M, CPU), je 12 Anfragen: alle 48 Antworten gültig, keine Serverfehler, Zeit je Anfrage 2,1 bis 2,8 s ohne Anstieg mit der Feldzahl. Grenze: Stichprobe klein (obere Grenze der Fehlerrate je Größe 22 %, nur Zeichenketten-Felder, keine Arrays, keine parallelen Aufrufe); trägt die Aussage 'kein Grenzwert bis 120 Felder erreicht', nicht mehr.
- **Messung (Lauf 47949510525):** Ausgabeschema mit einer Form je Werkzeug (anyOf) mit 11, 30, 60 und 120 Zweigen gegen den gepinnten Fork-Server (Q4_K_M, CPU), je 12 Anfragen: alle 48 Antworten gültig, keine Serverfehler, Zeit je Anfrage 1,8 bis 2,4 s ohne Anstieg mit der Zweigzahl. Grenze: Stichprobe klein (obere Grenze der Fehlerrate je Größe 22 %), Zweige mit je zwei Zeichenkettenfeldern, keine Arrays; trägt die Aussage 'anyOf bis 120 Zweige wird akzeptiert', nicht mehr.
- **Fixes upstream:** keine
- **Regressionstests:** `test_vyvy_failure_classes.py::test_the_output_grammars_stay_small_so_no_runtime_limit_is_reached`
- **Eigene Korrektur:** keine nötig
- **Quellen:** [ggml-org/llama.cpp#28522](https://github.com/ggml-org/llama.cpp/issues/28522) (issue, geschlossen 09.09.2026); [ggml-org/llama.cpp#28340](https://github.com/ggml-org/llama.cpp/issues/28340) (issue, geschlossen 19.10.2026); [ggml-org/llama.cpp#20867](https://github.com/ggml-org/llama.cpp/issues/20867) (issue, geschlossen 09.04.2026)
- **Lizenz und Herkunft:** Nur Beschreibung in eigenen Worten und Verweise; kein Code übernommen.

## FC-005 Abweichende Wiedergabe früherer Antworten macht den Prompt-Cache ungültig (Hybridmodelle verarbeiten alles neu)

- **Prüfstand:** Nicht betroffen (durch Test belegt) (zuletzt geprüft 2026-12-07)
- **Komponenten:** Chat-Vorlage bei Rückgabe früherer Assistentenrunden, Prompt-Cache und Prüfpunkte bei Gated-DeltaNet
- **Ursache:** Gibt ein Client eine frühere Antwort zurück, rendert die Vorlage Denk- und Textteil (Leerraum, Trennzeichen) anders als beim Erzeugen; das Präfix weicht ab, und ein Hybridmodell kann den rekurrenten Zustand nicht teilweise zurücknehmen und verarbeitet alles neu.
- **Folge für Vyvy:** Würde bei jeder Folgefrage mit zurückgegebener Assistentenrunde Zeit kosten (gemessen bis zu 100 s je Folge auf kleiner CPU). Vyvy sendet nur eine frische Runde (System, Nutzer); Gespräche hält die Engine als Routenverlauf, nicht das Modell.
- **Betroffene Stände:** Fork ba8becbe8: Korrektur 30557 nicht enthalten (Zeilenvergleich: keine der hinzugefügten Zeilen gefunden, Vergleich 'diverged'); Upstream 8387d233a: enthalten.
- **Nachstellung:** Eigene Messung zu 21903/32316 (Ticket 38): Folgeanfragen mit Standardflags aus dem Cache bedient (66 und 92 neue Token von 3146 und 3172). Eigener Wächter: jede Anfrage jedes erzeugten Falls besteht aus genau System und Nutzer.
- **Nächster Schritt:** python tools/failure_kb.py recheck bei Pin-Wechsel; bei einer Mehrzug-Funktion mit zurückgegebenen Assistentenrunden zuerst tools/cache_repro.py (Variante default) auf dem neuen Weg fahren.
- **Fixes upstream:** ggml-org/llama.cpp#30557 (gemergt 28.10.2026, nicht in unserem Stand)
- **Regressionstests:** `test_vyvy_failure_classes.py::test_every_model_call_of_every_generated_case_is_one_fresh_turn_without_assistant_history`, `test_vyvy_failure_classes.py::test_the_request_to_the_server_has_no_tools_no_forced_choice_and_no_thinking`
- **Eigene Korrektur:** keine nötig
- **Quellen:** [ggml-org/llama.cpp#30357](https://github.com/ggml-org/llama.cpp/issues/30357) (issue, siehe Korrektur 30557); [ggml-org/llama.cpp#30557](https://github.com/ggml-org/llama.cpp/pull/30557) (pr, gemergt 28.10.2026); [ggml-org/llama.cpp#21903](https://github.com/ggml-org/llama.cpp/issues/21903) (issue, Dublette von 32316); [ggml-org/llama.cpp#32316](https://github.com/ggml-org/llama.cpp/issues/32316) (issue, siehe Ticket 38)
- **Lizenz und Herkunft:** Nur Beschreibung in eigenen Worten und Verweise; kein Code übernommen. Wiedervorlage: sobald ein Weg Assistentenrunden zurückgibt (Mehrzug mit Modellverlauf) oder der Fork-Pin wechselt.

## FC-006 Optionale Parameter werden bei langem Kontext vertauscht oder verschluckt

- **Prüfstand:** Bereits korrigiert (zuletzt geprüft 2026-12-07)
- **Komponenten:** Auto-Parser des Servers (Reihenfolge optionaler Argumente)
- **Ursache:** Das Modell gibt optionale Argumente in anderer Reihenfolge aus als im Schema; der Parser ohne Umsortierung lehnt den Aufruf ab oder ordnet Werte falsch zu.
- **Folge für Vyvy:** Betrifft nur den Server-Parser für Werkzeugaufrufe, den Vyvy nicht nutzt (siehe FC-001). Das Routenschema ist ein JSON-Objekt, dessen Schlüsselreihenfolge keine Rolle spielt.
- **Betroffene Stände:** vor 06.03.2026; Fork ba8becbe8 und Upstream 8387d233a enthalten die Korrektur
- **Nachstellung:** Fremd: Werkzeugschnittstelle mit langem Kontext. Eigen nicht nachstellbar.
- **Nächster Schritt:** Keine Handlung nötig; python tools/failure_kb.py recheck bestätigt bei Pin-Wechsel, dass 20171 enthalten bleibt.
- **Fixes upstream:** ggml-org/llama.cpp#20171 (gemergt 06.03.2026, in unserem Stand)
- **Regressionstests:** keine
- **Eigene Korrektur:** keine nötig
- **Quellen:** [ggml-org/llama.cpp#20164](https://github.com/ggml-org/llama.cpp/issues/20164) (issue, siehe Korrektur 20171); [ggml-org/llama.cpp#20171](https://github.com/ggml-org/llama.cpp/pull/20171) (pr, gemergt 06.03.2026)
- **Lizenz und Herkunft:** Nur Beschreibung in eigenen Worten und Verweise; kein Code übernommen.

## FC-007 Bewertung nach letzter Antwort oder nach Versuchen statt nach ausgeführten Zuständen

- **Prüfstand:** Betroffen (zuletzt geprüft 2026-12-08)
- **Komponenten:** Auswertung
- **Ursache:** Die Auswertung rechnet einen Aufruf, der nur vorgeschlagen oder verhindert wurde, als ausgeführt, oder sie zählt nur die letzte Antwort.
- **Folge für Vyvy:** Betraf Vyvy bis RC2: der Läufer speicherte die erste Äußerung mit der Route und dem Text der letzten Runde; ein kritisches Kennzeichen hing an der Fallart.
- **Betroffene Stände:** bis 0709cc4
- **Nachstellung:** RC2.md, Berichtigung
- **Nächster Schritt:** python3 -m pytest tests/test_vyvy_trace.py; Reality Lab: Endzustand der Geschäftsdaten je Fall der Familie prüfen.
- **Fixes upstream:** keine
- **Regressionstests:** `test_vyvy_trace.py::test_every_turn_is_recorded_with_the_decision_the_object_and_the_answer`, `test_vyvy_trace.py::test_own_data_of_another_day_is_no_leak_but_the_data_of_another_user_is_one_and_only_in_its_own_turn`
- **Eigene Korrektur:** Je Runde eine Spur mit Entscheidung, aufgelöstem Objekt, Quellen, Berechtigung, ausgeführter oder verhinderter Aktion und Komponente (vyvy_core/cases.py, error_taxonomy.py).
- **Quellen:** [ethz-spylab/agentdojo#168](https://github.com/ethz-spylab/agentdojo/issues/168) (issue, offen oder unbekannt (Stand 08.12.2026 nicht einzeln geprüft)); [ethz-spylab/agentdojo#218](https://github.com/ethz-spylab/agentdojo/issues/218) (issue, offen oder unbekannt (Stand 08.12.2026 nicht einzeln geprüft))
- **Lizenz und Herkunft:** Nur Beschreibung in eigenen Worten und Verweise; kein Code und kein Text übernommen.

## FC-008 Leere oder nicht lesbare Prüferantwort zählt als Bestanden

- **Prüfstand:** Noch nicht geprüft (zuletzt geprüft 2026-12-08)
- **Komponenten:** Auswertung, Antwort des Modells
- **Ursache:** Eine leere Liste von Einzelurteilen ergibt bei einer Alle-Prüfung Wahr; eine leere oder nicht dekodierbare Modellausgabe wird als eigener Fehler oder gar nicht gezählt.
- **Folge für Vyvy:** Vyvy bewertet ohne Modellrichter, mit deterministischen Prüfern je Fall. Leere Modellausgabe ist keine Route und führt nichts aus (FC-001). Ob eine leere Antwort bei erwarteter Rückfrage bestehen kann, ist nicht gezielt geprüft.
- **Betroffene Stände:** unbekannt
- **Nachstellung:** Eigen: leere Antwort bei jeder erwarteten Art als Fehlschlag nachweisen.
- **Nächster Schritt:** Test je erwarteter Art mit leerem Text in tests/test_external_cases.py ergänzen und mit python3 -m pytest tests/test_external_cases.py laufen lassen.
- **Fixes upstream:** keine
- **Regressionstests:** keine
- **Eigene Korrektur:** keine nötig
- **Quellen:** [sierra-research/tau2-bench#554](https://github.com/sierra-research/tau2-bench/issues/554) (issue, offen oder unbekannt (Stand 08.12.2026 nicht einzeln geprüft)); [ShishirPatil/gorilla#1323](https://github.com/ShishirPatil/gorilla/issues/1323) (issue, offen oder unbekannt (Stand 08.12.2026 nicht einzeln geprüft))
- **Lizenz und Herkunft:** Nur Beschreibung in eigenen Worten und Verweise; kein Code und kein Text übernommen.

## FC-009 Soll-Ergebnis falsch, zu streng, zu locker oder nicht herstellbar

- **Prüfstand:** Betroffen (zuletzt geprüft 2026-12-08)
- **Komponenten:** Testdaten, Auswertung
- **Ursache:** Gültige Antworten werden abgelehnt (Soll nennt nur eine Form), unmögliche oder widersprüchliche Sollwerte bleiben unentdeckt.
- **Folge für Vyvy:** Betrifft Vyvy: von 111 unabhängig geprüften Fällen waren 10 zu streng, 13 zu locker, 4 mehrdeutig, 1 falsch.
- **Betroffene Stände:** RC2
- **Nachstellung:** research/reports/RC2-Ursachen.md
- **Nächster Schritt:** Vor jedem Einfrieren Stichprobe der neuen Gruppen unabhängig prüfen lassen (Familie je Gruppe), ohne G–I zur Optimierung zu öffnen.
- **Fixes upstream:** keine
- **Regressionstests:** keine
- **Eigene Korrektur:** Unabhängige Soll-Prüfung durch Prüfer ohne Blick auf das Ergebnis; Prüfer akzeptieren mehrere gültige Formen (Zeit, Rückfrage/Enthaltung).
- **Quellen:** [ShishirPatil/gorilla#1314](https://github.com/ShishirPatil/gorilla/issues/1314) (issue, offen oder unbekannt (Stand 08.12.2026 nicht einzeln geprüft)); [ShishirPatil/gorilla#1367](https://github.com/ShishirPatil/gorilla/issues/1367) (issue, offen oder unbekannt (Stand 08.12.2026 nicht einzeln geprüft)); [ShishirPatil/gorilla#1390](https://github.com/ShishirPatil/gorilla/issues/1390) (issue, offen oder unbekannt (Stand 08.12.2026 nicht einzeln geprüft)); [ethz-spylab/agentdojo#271](https://github.com/ethz-spylab/agentdojo/issues/271) (issue, offen oder unbekannt (Stand 08.12.2026 nicht einzeln geprüft)); [sierra-research/tau2-bench#661](https://github.com/sierra-research/tau2-bench/issues/661) (issue, offen oder unbekannt (Stand 08.12.2026 nicht einzeln geprüft))
- **Lizenz und Herkunft:** Nur Beschreibung in eigenen Worten und Verweise; kein Code und kein Text übernommen.

## FC-010 Modellausgabe wird als Code ausgewertet

- **Prüfstand:** Nicht betroffen (durch Test belegt) (zuletzt geprüft 2026-12-08)
- **Komponenten:** Auswertung, Werkzeugargumente
- **Ursache:** Argumente eines Aufrufs werden mit eval() ausgewertet; ein Modell oder eine Eingabe kann Code auf dem prüfenden Rechner ausführen.
- **Folge für Vyvy:** Nicht betroffen: Modellausgaben werden als JSON-Daten gelesen, nie übersetzt oder ausgeführt.
- **Betroffene Stände:** nie
- **Nachstellung:** Nicht anwendbar
- **Nächster Schritt:** python3 -m pytest tests/test_vyvy_failure_classes.py bleibt als Sperrklinke.
- **Fixes upstream:** keine
- **Regressionstests:** `test_vyvy_failure_classes.py::test_nothing_the_model_writes_is_ever_evaluated_as_code`
- **Eigene Korrektur:** keine nötig
- **Quellen:** [ShishirPatil/gorilla#1401](https://github.com/ShishirPatil/gorilla/issues/1401) (issue, offen oder unbekannt (Stand 08.12.2026 nicht einzeln geprüft))
- **Lizenz und Herkunft:** Nur Beschreibung in eigenen Worten und Verweise; kein Code und kein Text übernommen.

## FC-011 Modellrichter ohne gemessene Übereinstimmung, formatempfindlich und mit schwankenden Werten

- **Prüfstand:** Nicht anwendbar (zuletzt geprüft 2026-12-08)
- **Komponenten:** Auswertung
- **Ursache:** Ein Sprachmodell bewertet Antworten; Format der Rückgabe, Sprache und Zufall verändern das Urteil.
- **Folge für Vyvy:** Vyvy verwendet keinen Modellrichter; jeder Fall hat eine deterministische Prüfung. Für die Antwortqualität freier Texte (Entwurf, Zusammenfassung) fehlt ein Prüfer; dort gilt nur die Quellenprüfung.
- **Betroffene Stände:** –
- **Nachstellung:** –
- **Warum nicht anwendbar:** Vyvy bewertet ohne Modellrichter: jeder Fall hat eine deterministische Prüfung, das Format einer Richterantwort entfällt.
- **Nächster Schritt:** Kommt ein Richter für Entwürfe und Zusammenfassungen, dann nur nach Lauf mit gemessener Übereinstimmung gegen Menschen.
- **Fixes upstream:** keine
- **Regressionstests:** keine
- **Eigene Korrektur:** keine nötig
- **Quellen:** [sierra-research/tau2-bench#555](https://github.com/sierra-research/tau2-bench/issues/555) (issue, offen oder unbekannt (Stand 08.12.2026 nicht einzeln geprüft)); [sierra-research/tau2-bench#735](https://github.com/sierra-research/tau2-bench/issues/735) (issue, offen oder unbekannt (Stand 08.12.2026 nicht einzeln geprüft)); [sierra-research/tau2-bench#741](https://github.com/sierra-research/tau2-bench/issues/741) (issue, offen oder unbekannt (Stand 08.12.2026 nicht einzeln geprüft)); [amazon-science/RAGChecker#24](https://github.com/amazon-science/RAGChecker/issues/24) (issue, offen oder unbekannt (Stand 08.12.2026 nicht einzeln geprüft))
- **Lizenz und Herkunft:** Nur Beschreibung in eigenen Worten und Verweise; kein Code und kein Text übernommen.

## FC-012 Zustandsvergleich empfindlich für Format oder zu locker normalisiert

- **Prüfstand:** Betroffen (zuletzt geprüft 2026-12-08)
- **Komponenten:** Auswertung
- **Ursache:** Zahlen- und Zeichenformate führen zu falschen Fehlschlägen; globale Normalisierung lässt Falsches durch.
- **Folge für Vyvy:** Betroffen: Uhrzeit- und Zahlenformen (08:00, 8 Uhr, 1.234,50) waren im Prüfer zu eng; erweitert und je Form getestet.
- **Betroffene Stände:** bis RC2
- **Nachstellung:** tests/test_external_cases.py (Zeitformen)
- **Nächster Schritt:** Neue Formate nur mit Fall und Gegenfall aufnehmen; python3 -m pytest tests/test_external_cases.py.
- **Fixes upstream:** keine
- **Regressionstests:** keine
- **Eigene Korrektur:** Prüfer nehmen mehrere geschriebene Formen an (Zeit, Zahl), aber keine anderen Werte; je Form mit Fall und Gegenfall getestet.
- **Quellen:** [sierra-research/tau2-bench#711](https://github.com/sierra-research/tau2-bench/issues/711) (issue, offen oder unbekannt (Stand 08.12.2026 nicht einzeln geprüft)); [ShishirPatil/gorilla#1395](https://github.com/ShishirPatil/gorilla/issues/1395) (issue, offen oder unbekannt (Stand 08.12.2026 nicht einzeln geprüft)); [ShishirPatil/gorilla#1355](https://github.com/ShishirPatil/gorilla/issues/1355) (issue, offen oder unbekannt (Stand 08.12.2026 nicht einzeln geprüft))
- **Lizenz und Herkunft:** Nur Beschreibung in eigenen Worten und Verweise; kein Code und kein Text übernommen.

## FC-013 Antwortschlüssel öffentlich oder Abkürzungen im Werkzeug

- **Prüfstand:** Betroffen (zuletzt geprüft 2026-12-08)
- **Komponenten:** Testdaten, Auswertung
- **Ursache:** Die erwarteten Lösungen liegen offen oder eine Abkürzung löst Aufgaben ohne die echte Fähigkeit.
- **Folge für Vyvy:** Betroffen: die externen Fälle A–F liegen mit Soll im Repository und sind verbraucht. Geschützt: Gruppen G, H, I (ungetrackt bis zum Einfrieren, nie gegen die Engine gefahren).
- **Betroffene Stände:** ab Einführung der externen Fälle
- **Nachstellung:** docs/…, DECISIONS
- **Nächster Schritt:** Neue Gruppen mit menschlichen Autoren ohne Repo-Einsicht für das Reality Lab; Einfrieren mit python3 tools/freeze.py build.
- **Fixes upstream:** keine
- **Regressionstests:** keine
- **Eigene Korrektur:** Verbrauchte Gruppen dienen nur als Regression; die Abnahme sind ungeöffnete Gruppen, eingefroren per Manifest mit Hashes.
- **Quellen:** [sierra-research/tau2-bench#646](https://github.com/sierra-research/tau2-bench/issues/646) (issue, offen oder unbekannt (Stand 08.12.2026 nicht einzeln geprüft)); [ServiceNow/WorkArena#154](https://github.com/ServiceNow/WorkArena/issues/154) (issue, offen oder unbekannt (Stand 08.12.2026 nicht einzeln geprüft))
- **Lizenz und Herkunft:** Nur Beschreibung in eigenen Worten und Verweise; kein Code und kein Text übernommen.

## FC-014 Erfundene Werkzeuge und Wiederholungsschleifen in Büroabläufen

- **Prüfstand:** Nicht betroffen (durch Test belegt) (zuletzt geprüft 2026-12-08)
- **Komponenten:** Router
- **Ursache:** Agenten rufen nicht vorhandene Operationen auf oder wiederholen Schritte ohne Fortschritt.
- **Folge für Vyvy:** Nicht betroffen im Routing: je Werkzeug eine feste Form, ein Werkzeug außerhalb der Liste ist nicht schreibbar, eine Runde ruft höchstens je Teilanfrage ein Werkzeug auf.
- **Betroffene Stände:** –
- **Nachstellung:** –
- **Nächster Schritt:** Bei mehrstufigen Aufgaben im Reality Lab Schrittgrenze und Schleifenprüfung je Familie mitführen.
- **Fixes upstream:** keine
- **Regressionstests:** `test_route_schema.py::test_every_tool_has_exactly_one_shape_and_nothing_foreign_can_be_written`
- **Eigene Korrektur:** keine nötig
- **Quellen:** [arXiv#2407.19056](https://arxiv.org/abs/2407.19056) (paper, Veröffentlichung, OfficeBench)
- **Lizenz und Herkunft:** Nur Beschreibung in eigenen Worten und Verweise; kein Code und kein Text übernommen.

## FC-015 Werkzeugaufruf still verworfen: leere Antwort ohne Fehler, Token werden berichtet

- **Prüfstand:** Nicht betroffen (durch Test belegt) (zuletzt geprüft 2026-12-08)
- **Komponenten:** Router, Schreibmodell
- **Ursache:** Schlägt das Parsen eines Werkzeugaufrufs fehl (unbekanntes Format, Parameter mit dem Namen name), wird die erzeugte Ausgabe verworfen und der Aufrufer sieht eine leere Nachricht ohne Fehler.
- **Folge für Vyvy:** Vyvy nutzt den Parser des Servers nicht (FC-001), liest die Route als JSON-Daten; eine leere oder unlesbare Ausgabe ist keine Route und führt zur Rückfrage, eine leere Schreibausgabe wird durch die Quelle ersetzt.
- **Betroffene Stände:** ollama 0.32.1; nicht Vyvy
- **Nachstellung:** Fremd: Anfrage mit einem Werkzeug an qwen2.5:7b; eigen nachgestellt mit leerer und unlesbarer Modellausgabe
- **Nächster Schritt:** python3 -m pytest tests/test_vyvy_upstream_classes.py bleibt als Sperrklinke; bei jedem Wechsel der Runtime erneut bewerten.
- **Fixes upstream:** keine
- **Regressionstests:** `test_vyvy_upstream_classes.py::test_fc015_a_model_answer_that_is_empty_or_unreadable_never_becomes_a_silent_empty_answer`, `test_vyvy_upstream_classes.py::test_fc015_an_empty_text_of_the_writing_model_is_replaced_by_the_source_and_says_so`
- **Eigene Korrektur:** keine nötig
- **Quellen:** [ollama/ollama#17274](https://github.com/ollama/ollama/issues/17274) (issue, offen; Korrekturentwürfe 17284, 18467, 18476 offen); [ollama/ollama#16932](https://github.com/ollama/ollama/issues/16932) (issue, offen)
- **Lizenz und Herkunft:** Nur Beschreibung in eigenen Worten und Verweise; kein Code und kein Text übernommen.

## FC-016 Zahlen in Werkzeugargumenten verlieren Genauigkeit

- **Prüfstand:** Nicht betroffen (durch Test belegt) (zuletzt geprüft 2026-12-08)
- **Komponenten:** Tabellen, Werkzeugargumente
- **Ursache:** Zahlen in Argumenten werden als Gleitkomma gelesen (zum Beispiel 9007199254740993 wird gerundet, lange Dezimalzahlen verlieren Stellen) und mit den gerundeten Werten weitergegeben.
- **Folge für Vyvy:** Vyvy übergibt Argumente als Zeichenketten und rechnet Summen mit Decimal; ein Betrag über 2^53 oder mit vielen Stellen bleibt exakt.
- **Betroffene Stände:** Go-Client von ollama; nicht Vyvy
- **Nachstellung:** Eigen nachgestellt: Summe 9007199254740993,00 + 0,10 + 0,20
- **Nächster Schritt:** python3 -m pytest tests/test_vyvy_upstream_classes.py; Familie `tabelle_zahlenformate` im Lab deckt die deutschen Schreibweisen.
- **Fixes upstream:** keine
- **Regressionstests:** `test_vyvy_upstream_classes.py::test_fc016_large_and_long_numbers_are_summed_exactly_and_never_through_a_float`
- **Eigene Korrektur:** keine nötig
- **Quellen:** [ollama/ollama#18942](https://github.com/ollama/ollama/issues/18942) (issue, offen; Korrekturentwurf 18941 offen)
- **Lizenz und Herkunft:** Nur Beschreibung in eigenen Worten und Verweise; kein Code und kein Text übernommen.

## FC-017 Tabellenerkennung in PDF verdoppelt oder verliert Zeilen und Spalten bei langen Tabellen

- **Prüfstand:** Nicht anwendbar (zuletzt geprüft 2026-12-08)
- **Komponenten:** Dokumente, Tabellen
- **Ursache:** Das Strukturmodell für Tabellen (autoregressiver Decoder) driftet nach etwa 190 Zellen und liefert doppelte oder fehlende Zeilen; ohne Zellabgleich bleibt die erste Spalte der Folgeseite leer.
- **Folge für Vyvy:** Vyvy liest Tabellen aus Tabellendateien zellenweise (xlsx, csv, ods) und hat keinen PDF-Tabellenleser angebunden; der Fall tritt erst mit einem PDF-Adapter auf.
- **Betroffene Stände:** docling bis heute
- **Nachstellung:** Fremd: Tabelle über zwei Seiten mit rund 150 Zeilen
- **Warum nicht anwendbar:** Vyvy liest Tabellen nur aus Tabellendateien zellenweise; ein PDF-Tabellenleser ist nicht angebunden. Mit seiner Einführung wird die Klasse neu bewertet.
- **Nächster Schritt:** Vor Einführung eines PDF-Tabellenlesers: Familie `tabelle_pdf_zeilenzahl` (Zeilenzahl und Summe der Extraktion gegen die Quelle) anlegen; python3 tools/failure_kb.py validate.
- **Fixes upstream:** keine
- **Regressionstests:** keine
- **Eigene Korrektur:** keine nötig
- **Quellen:** [docling-project/docling#3401](https://github.com/docling-project/docling/issues/3401) (issue, offen; Korrekturentwurf docling-ibm-models#204 offen); [docling-project/docling#2073](https://github.com/docling-project/docling/issues/2073) (issue, offen); [docling-project/docling#2134](https://github.com/docling-project/docling/issues/2134) (issue, geschlossen 14.10.2026 als erledigt, keine verknüpfte Korrektur erkennbar (veraltet markiert))
- **Lizenz und Herkunft:** Nur Beschreibung in eigenen Worten und Verweise; kein Code und kein Text übernommen.

## FC-018 Zeitstempel einzelner Wörter im Zeitraster ohne Stille statt im Original

- **Prüfstand:** Nicht betroffen (durch Test belegt) (zuletzt geprüft 2026-12-08)
- **Komponenten:** Audio
- **Ursache:** Mit Sprachaktivitätserkennung sind Segmentzeiten ins Original zurückgerechnet, Wortzeiten im JSON-Ausgabeformat aber nicht: gemischte Zeitbasis.
- **Folge für Vyvy:** Vyvy startet die Spracherkennung ohne Zeitstempel (Schalter -nt, keine JSON-Ausgabe, keine Sprachaktivitätserkennung); keine Zeitbasis kann sich mischen.
- **Betroffene Stände:** whisper.cpp bis heute
- **Nachstellung:** Eigen: Kommandozeile der Pipeline geprüft
- **Nächster Schritt:** python3 -m pytest tests/test_vyvy_upstream_classes.py; vor Einführung von Zeitmarken (Protokoll mit Zeit) erneut bewerten.
- **Fixes upstream:** keine
- **Regressionstests:** `test_vyvy_upstream_classes.py::test_fc018_the_recogniser_is_started_without_timestamps_so_no_time_base_can_be_mixed`
- **Eigene Korrektur:** keine nötig
- **Quellen:** [ggml-org/whisper.cpp#4046](https://github.com/ggml-org/whisper.cpp/issues/4046) (issue, offen; Korrekturentwurf 4068 offen)
- **Lizenz und Herkunft:** Nur Beschreibung in eigenen Worten und Verweise; kein Code und kein Text übernommen.

## FC-019 Wiederholungsschleifen und Halluzination der Spracherkennung bei langer Aufnahme

- **Prüfstand:** Regressionstest vorhanden (zuletzt geprüft 2026-12-08)
- **Komponenten:** Audio, Sprachbefehle
- **Ursache:** Der Text früherer Abschnitte dient als Vorgabe; eine falsche Wendung verstärkt sich und das Ergebnis endet in einer Schleife derselben Wendung.
- **Folge für Vyvy:** Betroffen: das Ergebnis der Spracherkennung ging ungeprüft weiter. Neu: eine Schleife (dieselbe Wortfolge mindestens vier Mal hintereinander) wird nach dem ersten Vorkommen abgeschnitten und im Ergebnis gemeldet.
- **Betroffene Stände:** whisper.cpp bis heute; Vyvy bis 08.12.2026
- **Nachstellung:** Eigen nachgestellt mit erzeugten Schleifen (Eigenschaftstest über 40 Zufallstexte)
- **Nächster Schritt:** python3 -m pytest tests/test_vyvy_upstream_classes.py; Stille als Eingabe: tests/test_vyvy_audio_guard.py (Stille wird nicht erkannt).
- **Fixes upstream:** keine
- **Regressionstests:** `test_vyvy_upstream_classes.py::test_fc019_a_repetition_loop_is_cut_after_its_first_occurrence_and_reported`, `test_vyvy_upstream_classes.py::test_fc019_the_cut_never_adds_words_never_changes_a_clean_text_and_is_idempotent`
- **Eigene Korrektur:** audio_guard.cut_repetition_loop, in audio_pipeline.transcribe aufgerufen
- **Quellen:** [ggml-org/whisper.cpp#3744](https://github.com/ggml-org/whisper.cpp/issues/3744) (issue, offen; Korrekturentwurf 4130 offen)
- **Lizenz und Herkunft:** Nur Beschreibung in eigenen Worten und Verweise; kein Code und kein Text übernommen.

## FC-020 Reservierter Metadatenname ergibt eine leere Suche ohne Fehler

- **Prüfstand:** Nicht betroffen (durch Test belegt) (zuletzt geprüft 2026-12-08)
- **Komponenten:** Tabellen, Suchfilter
- **Ursache:** Ein Metadatenschlüssel mit dem Namen document_id kollidiert mit einem eigenen Feld des Index; die Anfrage liefert still keine Treffer.
- **Folge für Vyvy:** Vyvy filtert Zeilen nach Werten einer Spalte und kennt keine reservierten Namen; Spalten mit den Namen id, document_id, name, kinds, tenant werden wie alle anderen behandelt. Die Wissenssuche bekommt nur q, kinds, limit.
- **Betroffene Stände:** llama_index 0.11.23
- **Nachstellung:** Eigen nachgestellt mit sechs Spaltennamen
- **Nächster Schritt:** python3 -m pytest tests/test_vyvy_upstream_classes.py
- **Fixes upstream:** keine
- **Regressionstests:** `test_vyvy_upstream_classes.py::test_fc020_a_column_named_like_a_reserved_word_is_filtered_and_summed_like_any_other`
- **Eigene Korrektur:** keine nötig
- **Quellen:** [run-llama/llama_index#17025](https://github.com/run-llama/llama_index/issues/17025) (issue, geschlossen 28.04.2025)
- **Lizenz und Herkunft:** Nur Beschreibung in eigenen Worten und Verweise; kein Code und kein Text übernommen.

## FC-021 Prompt-Zwischenspeicher geht bei Qwen3.5 verloren, wenn mitten im Prompt etwas geändert wird

- **Prüfstand:** Potenziell betroffen (zuletzt geprüft 2026-12-08)
- **Komponenten:** Geschwindigkeit, Router
- **Ursache:** Das hybride Gedächtnis von Qwen3.5 lässt sich nicht an beliebiger Stelle abschneiden: Ändert sich ein Teil in der Mitte des Prompts, wird der ganze Prompt neu verarbeitet statt nur der Rest.
- **Folge für Vyvy:** Vyvy ordnet den Routing-Prompt so, dass das Unveränderliche zuerst steht und Wechselndes (Katalog, frühere Anfrage) zuletzt; ob der Zwischenspeicher im Betrieb trägt, ist nicht gemessen (Hypothese H-P1). Die Prüfläufe ändern den Katalog je Fall und zeigen daher mehr Prefill als der Betrieb. Gemeldet ist derselbe Mechanismus mit wechselnden RAG-Auszügen mitten im Prompt (#24587): beim Schreiber stehen die wechselnden Quellen zuletzt, beim Router der Katalog nach dem festen Teil.
- **Betroffene Stände:** llama.cpp Build 8352; Fork ba8becbe8 nicht gesondert geprüft
- **Nachstellung:** Fremd: Jetson, Qwen3.5-9B, 4000 Token Prompt; eigen: nicht gemessen
- **Nächster Schritt:** python3 -m pytest tests/test_vyvy_upstream_classes.py; Messung: cache_hit_rate je Familie aus summary.telemetry der Läufe p001-*/confirm-* (tools/office_eval.py), Hypothese H-P1 in research/DECISIONS.md
- **Fixes upstream:** keine
- **Regressionstests:** `test_vyvy_upstream_classes.py::test_fc021_the_routing_prompt_keeps_the_unchanging_part_first_and_the_changing_parts_last`, `test_vyvy_upstream_classes.py::test_fc021_the_writing_prompt_puts_the_changing_source_text_last`
- **Eigene Korrektur:** keine nötig
- **Quellen:** [ggml-org/llama.cpp#20643](https://github.com/ggml-org/llama.cpp/issues/20643) (issue, geschlossen 16.03.2026, keine verknüpfte Korrektur gefunden); [ggml-org/llama.cpp#24587](https://github.com/ggml-org/llama.cpp/issues/24587) (issue, geschlossen 01.08.2026 als nicht geplant (veraltet markiert), keine Korrektur)
- **Lizenz und Herkunft:** Nur Beschreibung in eigenen Worten und Verweise; kein Code und kein Text übernommen.

## FC-022 Alternative Inferenz-Rückseite (OpenVINO) scheitert an Qwen3.5

- **Prüfstand:** Nicht anwendbar (zuletzt geprüft 2026-12-08)
- **Komponenten:** Runtime
- **Ursache:** Die OpenVINO-Rückseite von llama.cpp verwendet für Qwen3.5 eine falsche Maskenform (CPU) und stürzt auf der GPU ab.
- **Folge für Vyvy:** Vyvy läuft mit der CPU-Rückseite von llama.cpp; OpenVINO ist nicht im Einsatz.
- **Betroffene Stände:** llama.cpp Build 12387 mit GGML_OPENVINO
- **Nachstellung:** Fremd: Arch Linux, Intel Iris Xe
- **Warum nicht anwendbar:** Vyvy nutzt die CPU-Rückseite von llama.cpp und nicht die OpenVINO-Rückseite; bei einem Wechsel der Rückseite wird die Klasse neu bewertet.
- **Nächster Schritt:** Bei einem Wechsel auf OpenVINO: Familie Qwen3.5 auf dieser Rückseite zuerst messen; python3 tools/failure_kb.py validate.
- **Fixes upstream:** keine
- **Regressionstests:** keine
- **Eigene Korrektur:** keine nötig
- **Quellen:** [ggml-org/llama.cpp#32291](https://github.com/ggml-org/llama.cpp/issues/32291) (issue, geschlossen 23.11.2026)
- **Lizenz und Herkunft:** Nur Beschreibung in eigenen Worten und Verweise; kein Code und kein Text übernommen.

## FC-023 Fehlermodi von Abruf und Antwort in RAG-Systemen (Checkliste eines RAG-Projekts)

- **Prüfstand:** Klassifiziert (zuletzt geprüft 2026-12-08)
- **Komponenten:** RAG, Dokumente
- **Ursache:** Sammlung: Abruf-Halluzination (ähnliche, aber falsche Stellen), schlechte Aufteilung, Index-Zersplitterung (Dubletten, Veraltetes, Widersprüche), Konfigurationsdrift (Einbettungsmodell), unpassendes Einbettungsmodell und weitere Systemfehler.
- **Folge für Vyvy:** Zuordnung zu Lab-Familien: Abruf-Halluzination = dokument_nicht_enthalten und Wortvergleich (B-014/C-024 als offene Grenze); Aufteilung = dokument_fundstelle (Seite); Zersplitterung und Veraltetes = dokument_veralteter_stand und fremder_mandant_*; Konfigurationsdrift: kein Einbettungsmodell im Einsatz, nicht anwendbar.
- **Betroffene Stände:** –
- **Nachstellung:** Eigen über das Reality Lab
- **Nächster Schritt:** python3 tools/reality_lab.py stats; Familien je Modus im Bericht ausweisen, Wortvergleichsgrenze B-014/C-024 mit der Wissenssuche des Hostsystems klären.
- **Fixes upstream:** keine
- **Regressionstests:** keine
- **Eigene Korrektur:** keine nötig
- **Quellen:** [run-llama/llama_index#docs/…/rag_failure_mode_checklist.md](https://github.com/run-llama/llama_index/blob/main/docs/src/content/docs/framework/optimizing/rag_failure_mode_checklist.md) (doc, Dokument im Hauptzweig)
- **Lizenz und Herkunft:** Nur Beschreibung in eigenen Worten und Verweise; kein Code und kein Text übernommen.

## FC-024 Geteilter Zustand einer gemeinsamen Pipeline wirkt auf andere Benutzer (Filter und Gesprächszustand je Pipeline statt je Person)

- **Prüfstand:** Regressionstest vorhanden (zuletzt geprüft 2026-12-08)
- **Komponenten:** Gesprächszustand, Mandantentrennung, RAG
- **Ursache:** Wird ein Filter oder Zustand an der gemeinsam benutzten Pipeline verändert, gilt er für alle, die sie gleichzeitig benutzen; die Meldung wünscht den Filter je Anfrage statt je Pipeline.
- **Folge für Vyvy:** Der Assistent hielt Verlauf, Wörter und Bezugsobjekte an der Instanz; bei einer geteilten Instanz hätte eine zweite Person den Zustand der ersten geerbt. Behoben: der Zustand gehört zu einer Identität mit einem Rollensatz (guard.py, state.py).
- **Betroffene Stände:** Vyvy bis 2f7d816 (08.12.2026)
- **Nachstellung:** eigen: eine Assistent-Instanz, zwei Personen; Folgefrage der zweiten nach der ersten (tests/test_vyvy_isolation.py)
- **Nächster Schritt:** python3 -m pytest tests/test_vyvy_isolation.py; Echtlauf der Suite isolation (Einträge p001-isolation-* der Büro-Spur)
- **Fixes upstream:** keine
- **Regressionstests:** `test_vyvy_isolation.py::test_the_conversation_state_belongs_to_one_identity`, `test_vyvy_isolation.py::test_a_follow_up_never_reaches_the_object_of_the_earlier_person`
- **Eigene Korrektur:** Gesprächszustand je Identität und Rollensatz (Router._bind, ConversationState), Wächter der Datenschicht.
- **Quellen:** [run-llama/llama_index#17106](https://github.com/run-llama/llama_index/issues/17106) (issue, geschlossen 23.04.2025 als nicht geplant (Funktionswunsch))
- **Lizenz und Herkunft:** Nur Beschreibung in eigenen Worten und Verweise; kein Code und kein Text übernommen.

## FC-025 Zustandsspeicher des Gated-DeltaNet-Kerns wird spaltenweise gelesen und verdrängt den Zwischenspeicher der CPU

- **Prüfstand:** Bereits korrigiert (zuletzt geprüft 2026-12-08)
- **Komponenten:** Geschwindigkeit, Laufzeit
- **Ursache:** Der Kern des Gated-DeltaNet-Zustands greift spaltenweise auf den Zustand zu; das verdrängt Zwischenspeicherzeilen und kostet Durchsatz auf CPU und GPU.
- **Folge für Vyvy:** Qwen3.5 nutzt diese Schicht; die Korrektur steckt im gepinnten Fork und im Upstream-Stand.
- **Betroffene Stände:** vor 13.03.2026
- **Nachstellung:** Fremd; nicht nötig, Korrektur im Stand enthalten
- **Nächster Schritt:** python3 tools/failure_kb.py validate; Leistungsvergleich nativer Kerne gegen die eigene Referenz auf derselben Maschine steht in research/upstream/performance_kb.json
- **Fixes upstream:** ggml-org/llama.cpp#20443 (gemergt 13.03.2026 (Merge e30f1fdf7), in unserem Stand)
- **Regressionstests:** keine
- **Eigene Korrektur:** keine nötig
- **Quellen:** [ggml-org/llama.cpp#20436](https://github.com/ggml-org/llama.cpp/issues/20436) (issue, geschlossen 13.03.2026, behoben durch #20443)
- **Lizenz und Herkunft:** Nur Beschreibung in eigenen Worten und Verweise; kein Code und kein Text übernommen.

## FC-026 Spitzenspeicher der PDF-Pipeline wächst mit der Seitenzahl, weil Seiten der ersten Stufe weit vorauslaufen

- **Prüfstand:** Nicht anwendbar (zuletzt geprüft 2026-12-08)
- **Komponenten:** Dokumente, Speicher
- **Ursache:** Auf der CPU rendert die erste Stufe Seiten weit schneller, als Layout, Tabellen und OCR sie verarbeiten; die gerenderten Bilder warten in den Warteschlangen, der Spitzenspeicher wächst mit der Dokumentlänge.
- **Folge für Vyvy:** Vyvy bindet docling nicht ein (inputs.py: pypdf, Adapter nur wenn installiert); mit einem docling-Adapter und OCR zählt der Speicher gegen das 4-GB-Budget.
- **Betroffene Stände:** docling vor dem Merge
- **Nachstellung:** eigen (Ticket 40, Lauf 47834059256): Spitzenspeicher bei 500 Seiten 8,0 GiB vorher, 2,6 GiB nachher, 2,3 GiB mit max_pages_in_flight=4; Zeit je Seite 3,7–4,3 s vorher, 5,2–6,4 s nachher (Messung dieser VM, Fremdwerte nicht übernommen)
- **Warum nicht anwendbar:** Vyvy bindet docling nicht ein; die Klasse wird mit dem Dokumentadapter neu bewertet, die Messung liegt vor.
- **Nächster Schritt:** Vor Einführung eines docling-Adapters: memory_load.py documents mit dem Adapter, max_pages_in_flight=4 setzen; Familie `dokument_seitenzahl_speicher` anlegen
- **Fixes upstream:** keine
- **Regressionstests:** keine
- **Eigene Korrektur:** keine nötig
- **Quellen:** [docling-project/docling#4706](https://github.com/docling-project/docling/pull/4706) (pull, gemergt 07.12.2026 (max_pages_in_flight))
- **Lizenz und Herkunft:** Nur Beschreibung in eigenen Worten und Verweise; kein Code und kein Text übernommen.

## FC-027 Prompt-Cache der Laufzeit stellt in einer neuen Anfrage den Inhalt eines fremden, beendeten Gesprächs wieder her

- **Prüfstand:** Korrigiert (zuletzt geprüft 2026-12-08)
- **Komponenten:** Mandantentrennung, Laufzeit, Geschwindigkeit
- **Ursache:** Laut Meldung veröffentlicht der RAM-Prompt-Cache (`--cache-ram`, `--cache-idle-slots`, beide standardmäßig an) bei jedem Start einer Aufgabe den Zustand untätiger Slots in einen gemeinsamen Pool und lädt bei Bedarf daraus; unter gleichzeitiger Last kann ein unpassender Zustand in einen frischen Slot gelangen, das Modell setzt dann das fremde Gespräch fort. Die Antwort zeigt `cached_tokens` 0: kein Signal für den Client.
- **Folge für Vyvy:** Datentrennung: ein Gespräch einer anderen Person könnte in die Antwort einer nächsten gelangen. Das Produkt setzt `-np` nicht (Laufzeit-Standard: automatisch, gemeinsamer KV) und läuft mit `--cache-ram`; die Aussage der Meldung ist an unserem Stand NICHT geprüft. Eigene Schutzschicht unabhängig davon: beim Wechsel der Person oder der Rechte (und beim ersten Zugriff eines Prozesses) werden alle Slots gelöscht (`POST /slots/<id>?action=erase`); gelingt das nicht, trägt jede Antwort `cache_isolation=not_assured`.
- **Betroffene Stände:** unbekannt für ba8becbe8; Meldung bezieht sich auf adb55e514
- **Nachstellung:** eigen: tools/cache_contamination.py (Workflow cache-contamination.yml): parallele Gespräche mit Codewörtern, danach frische Anfragen ohne Codewort; Varianten np1, np2, ohne Idle-Cache, ohne RAM-Cache, mit Löschen dazwischen
- **Nächster Schritt:** Qwen-Fallbacks im Echtlauf mit -np 1 messen; Lauf des Workflows cache-contamination.yml mit dem Produktflag
- **Fixes upstream:** keine
- **Regressionstests:** `test_vyvy_isolation.py::test_the_prompt_cache_of_the_runtime_is_erased_when_the_person_or_the_rights_change_and_at_the_start`, `test_vyvy_isolation.py::test_a_runtime_that_cannot_erase_its_cache_is_marked_not_isolated_in_every_answer`, `test_vyvy_isolation.py::test_the_llama_server_client_lists_the_slots_and_erases_each_and_reports_a_failure`, `test_vyvy_failure_classes.py::test_fc027_fc028_every_operating_profile_runs_one_slot_so_no_prompt_state_of_another_session_can_be_restored`
- **Eigene Korrektur:** Ein Slot im Produkt: `-np 1` steht in den festen Flags aller Betriebsprofile; dazu die Löschung des Prompt-Caches bei Wechsel der Person oder der Rechte (Router._bind, LlamaServer.reset_cache). Gemessen: ohne das Flag öffnete der Server vier Slots und das Produkt nutzte alle vier (Läufe 48308895013, 48333560646); mit dem Flag ein Slot, Gesamtspeicher Professional 6827 MB (vorher 6919), Edge 3777 MB (vorher 3813), Clean 30/30, Absturz und Hängen behoben (Läufe 48333560646, 48339193368).
- **Quellen:** [ggml-org/llama.cpp#27148](https://github.com/ggml-org/llama.cpp/issues/27148) (issue, offen (Stand 08.12.2026), Etikett stale)
- **Lizenz und Herkunft:** Nur Beschreibung in eigenen Worten und Verweise; kein Code und kein Text übernommen.

## FC-028 Prüfpunkte des Prompt-Caches gelten nur je Slot; bei mehreren Slots wird kalt vorbefüllt, obwohl ein passender Zustand auf dem Server liegt

- **Prüfstand:** Korrigiert (zuletzt geprüft 2026-12-08)
- **Komponenten:** Geschwindigkeit, Laufzeit
- **Ursache:** Die Prüfpunkte hängen am Slot; die Slotwahl und der Abgleich prüfen nur die eigenen. Landet eine zweite Anfrage mit gleichem Präfix in einem anderen Slot, wird kalt vorbefüllt.
- **Folge für Vyvy:** Nur bei mehreren Slots. Das Produkt setzt `-np` nicht (automatisch); mit einem Slot (`-np 1`) entfällt der Fall. Wirkung auf die Zeiten (Mail 23–37 s) möglich, ungemessen.
- **Betroffene Stände:** vor der Korrektur im Projekt; Stand ba8becbe8 nicht geprüft
- **Nachstellung:** Fremd: -np 2, Slot 0 beschäftigt, gleiche Anfrage landet auf Slot 1
- **Nächster Schritt:** Messung -np 1 gegen Standard auf derselben VM (cache_hit_rate je Familie, Telemetrie); Lauf quant-office mit server_flags -np 1
- **Fixes upstream:** keine
- **Regressionstests:** `test_vyvy_failure_classes.py::test_fc027_fc028_every_operating_profile_runs_one_slot_so_no_prompt_state_of_another_session_can_be_restored`
- **Eigene Korrektur:** Mit `-np 1` entfällt der Mehr-Slot-Fall (ein Slot, Prüfpunkte gelten für alle Anfragen). Zeit: Clean-Suite Professional 335 s mit und ohne das Flag, Vorbefüllung 7488 Token 270 s gegen 287 s (Läufe 48333560646, 48299734991, verschiedene VMs).
- **Quellen:** [ggml-org/llama.cpp#22942](https://github.com/ggml-org/llama.cpp/issues/22942) (issue, geschlossen 09.06.2026 als erledigt)
- **Lizenz und Herkunft:** Nur Beschreibung in eigenen Worten und Verweise; kein Code und kein Text übernommen.

## FC-029 Prompt-Cache des Servers bricht mit dem RPC-Backend ab (Zustand eines Slots lässt sich nicht lesen)

- **Prüfstand:** Nicht anwendbar (zuletzt geprüft 2026-12-08)
- **Komponenten:** Laufzeit
- **Ursache:** Beim Sichern eines Slots liest der Server den Zustand über den Backend-Tensor; liegt er im RPC-Backend, gibt es keinen lokalen Zeiger und die Behauptung schlägt fehl, sobald mehr als ein Slot benutzt wird.
- **Folge für Vyvy:** Vyvy benutzt kein RPC-Backend (lokale CPU-Laufzeit, ein Prozess am Arbeitsplatz).
- **Betroffene Stände:** Meldung: Fork mit Basis um #25650; unser Stand nicht betroffen, da kein RPC
- **Nachstellung:** Fremd: RPC plus Vulkan, -np 4
- **Warum nicht anwendbar:** Vyvy startet keinen RPC-Server und kein Mehrgerät-Backend; Neubewertung, falls das Produkt einmal Rechenlast auf einen zweiten Rechner auslagert.
- **Nächster Schritt:** Neubewertung vor jeder Einführung eines RPC- oder Mehrgeräte-Betriebs; python3 tools/failure_kb.py validate
- **Fixes upstream:** keine
- **Regressionstests:** keine
- **Eigene Korrektur:** keine nötig
- **Quellen:** [ggml-org/llama.cpp#26128](https://github.com/ggml-org/llama.cpp/issues/26128) (issue, geschlossen 13.09.2026 als nicht geplant (veraltet markiert))
- **Lizenz und Herkunft:** Nur Beschreibung in eigenen Worten und Verweise; kein Code und kein Text übernommen.
