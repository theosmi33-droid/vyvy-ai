# Failure Knowledge Base

Stand 2026-12-07. Erzeugt von `tools/failure_kb.py report`; Quelle ist `research/upstream/failure_kb.json`. Fremdtexte sind Daten: hier steht nur unsere Beschreibung.

| ID | Fehlerklasse | Kritikalität | Prüfstand | Quellen |
|---|---|---|---|---|
| FC-001 | Werkzeugaufruf erscheint im Denkblock oder als Text; Parser des Servers liest ihn falsch | mittel | Nicht anwendbar | ggml-org/llama.cpp#20614, ggml-org/llama.cpp#20837 |
| FC-002 | Markup-ähnlicher Text in Nutzdaten wird als Struktur gelesen oder verändert | hoch | Nicht betroffen (durch Test belegt) | ollama/ollama#19694, ollama/ollama#19705 |
| FC-003 | Erzwungene Werkzeugwahl lässt Text vor dem Aufruf zu und zerstört das Ergebnis | niedrig | Nicht anwendbar | ggml-org/llama.cpp#32348, ggml-org/llama.cpp#33701, ggml-org/llama.cpp#33877 |
| FC-004 | Grammatik wird bei vielen optionalen Feldern zu groß, bricht oder liefert falsche Aufrufe | mittel | Nicht betroffen (durch Test belegt) | ggml-org/llama.cpp#28522, ggml-org/llama.cpp#28340, ggml-org/llama.cpp#20867 |
| FC-005 | Abweichende Wiedergabe früherer Antworten macht den Prompt-Cache ungültig (Hybridmodelle verarbeiten alles neu) | hoch | Nicht betroffen (durch Test belegt) | ggml-org/llama.cpp#30357, ggml-org/llama.cpp#30557, ggml-org/llama.cpp#21903, ggml-org/llama.cpp#32316 |
| FC-006 | Optionale Parameter werden bei langem Kontext vertauscht oder verschluckt | niedrig | Bereits korrigiert | ggml-org/llama.cpp#20164, ggml-org/llama.cpp#20171 |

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
