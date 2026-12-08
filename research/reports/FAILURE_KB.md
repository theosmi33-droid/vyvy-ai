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
