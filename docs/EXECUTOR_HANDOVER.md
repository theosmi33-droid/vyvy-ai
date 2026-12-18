# Übergabe für jeden, der an Vyvy AI weiterarbeitet

Kurzfassung vom 15.12.2026; sie ersetzt die frühere, längere Übergabe (unverändert unter `research/archive/EXECUTOR_HANDOVER_bis_2026-12-15.md`, nur bei Bedarf lesen). Sie enthält Ziel, Gründe, Entscheidungen und Qualitätstore, aber keine Messwerte und keinen Tagesstand: Zahlen und Zustände stehen in den maschinenlesbaren Quellen (Abschnitt 6). Die verbindlichen Regeln (Freeze, Kosten, Gewichte, Landen, Freigabe) stehen nur in `CLAUDE.md`. Wenn Sie dieses Dokument ändern, ersetzen Sie Überholtes, statt Nachträge anzuhängen.

## 0. Übergeordneter Entwicklungsauftrag (Vyvy-Executor, Eigentümer 18.12.2026)

Vyvy wird zum bestmöglichen lokalen, universellen DACH-Büroassistenten und Shadow-AI-Ersatz entwickelt, innerhalb der Regeln dieses Repositorys.

- **Erfolgskriterium:** wie viele reale Büroaufgaben Mitarbeiter vollständig mit Vyvy erledigen, ohne eine externe KI zu brauchen (Ersatzquote, `tools/lab_suite.py`).
- **Maßstab:** die Antwort eines großen Assistenten. Der Eigentümer nennt ChatGPT als qualitativen Vergleich und den Entwicklungsagenten als Benchmark. Fachliche Aussagen werden unabhängig an amtlichen Quellen geprüft (Gesetzestexte von gesetze-im-internet.de, RIS, Fedlex), nicht am Vergleichsdienst. Ein Vergleich über einen fremden Dienst mit dem Konto des Eigentümers nur nach dessen ausdrücklicher Freigabe.
- **Entwicklungssatz:** `data/vyvy_kontrasttests.jsonl` (Satz `kontrast`): Büroaufgaben mit Referenzantwort und, bei Recht und Steuer, der geprüften Quelle; bewertet nach Kernaussagen, nie nach Wortlaut. Er wird systematisch erweitert; aus ihm darf korrigiert werden, er ist kein Abnahmesatz.
- **Arbeitsweise:** allgemeine Fähigkeiten statt Sonderfälle (keine Behandlung bestimmter Dateien, Namen, Zahlen oder erwarteter Antworten). Das Programm rechnet, was eindeutig berechenbar ist (Daten, Fristen, Summen, Zählerstände, Arbeitszeiten), und gibt das Ergebnis als Quelle; das Modell versteht, ordnet zu, extrahiert und formuliert frei. Keine Übersteuerung, keine starren Antwortmuster, keine unnötigen Werkzeugsperren; jedes Werkzeug, das nicht gebraucht wird, kostet einen Modellaufruf.
- **Nachweis:** jede Verbesserung an tatsächlich erzeugten Antworten des eingefrorenen Modells gemessen (Fehler reproduzieren, Gegenprobe ohne Änderung, positive und negative Tests, Antwortweg mit Edge, Regressionsmatrix, öffentlicher Testlauf).
- **Grenzen:** Modell-Freeze bis 31.12.2026 (Edge Gemma 4 E2B q40-ple-q3 mit 4.096 Token, Professional Gemma 4 E4B q40-ple-q3 mit 8.192 Token, Rückfallmodelle bleiben), Freigabetore nie abschwächen, Prompt-Änderungen nur über die Optimierung (`tools/prompt_opt.py`), der Baustein „stil“ bleibt, keine Shell-Variablen in gh-Befehlen, keine laufenden Gespräche von Menschen im Labor verwerfen, keine Ergebnisse erfinden.

## 1. Wozu es Vyvy gibt

Vyvy ist die lokale deutsche Sprachschicht einer Büroanwendung (im Repository „Partneranwendung“ genannt). Es soll Menschen im Büro täglich Arbeitszeit sparen und einen großen Teil dessen ersetzen, wofür sie sonst einen externen KI-Chatdienst öffnen: Termine, Aufgaben, Zeiten, Excel-Summen, PDF-Fragen, E-Mails verstehen und beantworten, Sprachnotizen in Aufgaben verwandeln, Dokumente vergleichen, Informationen aus dem Datenbestand finden. Alles lokal, ohne Pflicht zu einem Anbieter, auf gewöhnlichen Bürorechnern.

Der Nutzen entsteht nur, wenn man sich auf die Antworten verlassen kann: **Zuverlässigkeit vor Geschwindigkeit, Geschwindigkeit vor Kompressionsrekorden**; es zählt die gesamte Antwortzeit.

## 2. Das Prinzip, das alles trägt

Das Sprachmodell versteht, wählt ein Werkzeug, formuliert. Es liefert nie eine verbindliche Zahl, Frist, Summe, einen Kunden oder eine Berechtigung. Verbindliches kommt aus autorisierten Werkzeugen und der Datenbank der Partneranwendung; der Code prüft jede Auswahl und jeden geschriebenen Text gegen Quellen; die Anwendung entscheidet über Rechte; Aktionen laufen erst nach Bestätigung genau der gezeigten Daten. Fehlt die Grundlage, wird nichts erfunden, sondern gesagt, dass sie fehlt. Dieses Netz ist der Grund, warum ein kleines, stark quantisiertes Modell überhaupt tragen kann.

## 3. Verbindliche Entscheidungen (nur auf Anweisung des Eigentümers zu ändern)

| Entscheidung | Inhalt |
|---|---|
| Modellbasis | bis zum internen Release Candidate (31.12.2026) eingefroren; gültig ist `core/model_registry.json` (Rollen STABLE, CANDIDATE, CHALLENGER, FALLBACK, ARCHIVED; der Kern kennt nur Rollen, nie einen Modellnamen). Heute: Gemma 4 E2B (Edge) und E4B (Professional) mit eigener Quantisierung `q40-ple-q3`, Rückfall Qwen3.5-4B, STABLE leer bis zur unabhängigen Abnahme |
| Rechenkern | llama.cpp (aus festem Commit gebaut) ist Standard und Rückfall; LiteRT-LM ist nicht übernommen (`research/RUNTIME_SELECTION.md`) |
| Zwei Klassen, eine Engine | Edge: höchstens 4.000.000.000 Bytes KI-Gesamtspeicher; Professional: 8.000.000.000 Bytes. Das KI-Budget ist nicht die Rechnergröße (Zielrechner Edge 8 GB; 4-GB-Rechner sind nicht qualifiziert). Weitere Klassen sind Daten in `core/profiles.json`, nie Code |
| Geschwindigkeit | verbindliche Untergrenze 30 ausgegebene Token/s, Ziele 50 (Edge) und 80 (Professional); warmes erstes Token unter 500 ms; zählt nur auf Zielhardware |
| Qualität | zehn von zehn Kernaufgaben, dann 100 und mindestens 1000 unabhängige; null kritische Fehler; die unabhängige Abnahme macht der Qualitätsauditor, nie der Executor |
| Kein Training als Voraussetzung | der Release Candidate nutzt fertige Gewichte und eigene Quantisierung; Nachtraining nur bei konkreter Hypothese und auf Anweisung |
| Ressourcen | Läufer öffentlicher Repositories kosten nichts und zählen nicht zum Kontingent, Läufe in privaten Repositories verbrauchen es und sind zu vermeiden; Kaggle und Colab nur innerhalb ihrer Bedingungen |
| Eingefrorene Datei | sie entsteht je Auftrag flüchtig über `.github/actions/frozen-weights` (Rezept und Läuferabbild aus `core/rebuild_environment.json`, Prüfsumme gegen das Profil; Abweichung beendet den Auftrag, Prüfsummen werden nie angepasst; Linux nur `ubuntu-26.04`); Sicherung nur privat und nach erneutem Abruf mit Prüfsumme (`research/ARCHIVE_STATUS.md`); Läuferverluste: `research/RUNNER_FINDINGS.md` |
| Messklassen | Cloud-Messungen werden getrennt von Messungen auf echter Hardware geführt; das Register trägt die Klasse je Punkt |

## 4. Aufbau

Die Karte aller Verzeichnisse, ihr Zustand (aktuell, Messung, Referenz, Altbestand) und die Regel für Neues stehen in `docs/REPO_MAP.md`. Kern der Fachlogik: `vyvy_core/` (Anfrage → Werkzeugwahl → Berechtigung → Werkzeug → geprüfte Antwort); Messwerkzeuge in `tools/`, alle Cloud-Läufe in `.github/workflows/`, Rohdaten in `research/results/`.

## 5. Qualitätstore (wörtlich, nicht lockern)

Quantisierung gegen die F16-Referenz auf demselben deutschen Text (`tools/quant_gate.py`):

| Urteil | mittlere KL-Divergenz | gleiches wahrscheinlichstes Token | Bits je Zeichen über Referenz | P95 KL | P99 KL |
|---|---|---|---|---|---|
| safe | höchstens 0,02 | mindestens 95 % | höchstens 2 % | höchstens 0,06 | höchstens 0,25 |
| usable | höchstens 0,05 | mindestens 92 % | höchstens 5 % | höchstens 0,15 | höchstens 0,60 |

Das Tor ist notwendig, nie hinreichend: danach entscheiden die zehn Büroaufgaben (nicht schlechter als die Referenz im Vertrauensbereich), gültige und inhaltlich richtige Werkzeugaufrufe, Zahlen-, Datums- und Namenstreue, Antwortabdeckung und die Sicherheitsprüfungen. Der versiegelte Satz (`research/acceptance/sealed_v1.json`) ist verbraucht und dient nie zum Abstimmen.

Zählregeln: Token pro Sekunde zählen nur Token, die in der Antwort landen. Die Speicherrechnung zählt alle gleichzeitig aktiven Komponenten (Gewichte, Kontextspeicher, Puffer, Dateicache, Hilfsdienste); eine Gewichtsdatei unter 4 GB beweist nichts. Berechnete und gemessene Werte, Cloud und Zielhardware werden nie vermischt; Qualität eines Pakets wird nie mit der Geschwindigkeit eines anderen kombiniert.

## 6. Stand und nächste Arbeit (nur Verweise, keine Zahlen)

- Freigabestatus je Punkt, Lücke und nächster Schritt: `core/release_readiness.json` (je Eintrag in `items[]`: `status`, `gap`, `next`; auf oberster Ebene `rc_scope_open`); die Kurzfassung steht im Abschnitt „Restart point“ von `research/reports/STATUS.md` (erzeugt, nicht von Hand ändern).
- Betriebsprofile und gemessene Speicherwerte: `core/operating_profiles.json`.
- Laufende Läufe: `gh run list --status in_progress` (nie aus dem Gedächtnis).
- Neueste Entscheidungen und Messungen: die obersten Einträge von `research/DECISIONS.md`.
- Priorität: Produktfertigstellung für den Release Candidate vor Nebenforschung; aus dem Register zuerst die Punkte, die als BLOCKED oder OPEN geführt werden, dann PARTIAL nach Wert. Nebenbefunde werden notiert, nicht nebenbei repariert.

## 7. Arbeitsregeln

- Läufe werden nicht blockierend erwartet: mit einem unabhängigen Arbeitspaket weiterarbeiten, den Zustand in festen Abständen lesen (Weckruf höchstens 10 bis 30 Minuten, nie mit Schlafbefehlen). Jeder Schritt hat eine Obergrenze (`timeout-minutes`); ein Lauf ohne Fortschritt in zwei Ablesungen über seine erwartete Dauer gilt als hängend. Maßgeblich ist der Zustand des Laufs (`gh run view --json status,conclusion,jobs`), nicht die Loganzeige.
- Messwerte nennen Lauf, Maschine, Text, Zeitpunkt. Keine Schätzung als Messwert, keine Herstellerzahl als eigene Messung. Geteilte Läufer sind verrauscht: Geschwindigkeit nur mit Wiederholungen.
- Fehler an der verantwortlichen Stelle beheben (Sprachverständnis, Werkzeugwahl, Argumente, fehlende Daten, Berechnung, Halluzination, Unvollständigkeit, Laufzeit, Prüfung) und einen Regressionstest schreiben; nicht nachtrainieren, wenn die Ursache in der Werkzeugschicht liegt; keine Korrektur für einen einzelnen Testfall.
- Dem Eigentümer vorbehalten: Modellwechsel, Produktfreigabe und STABLE, Kosten, Löschen, Abschalten oder Archivieren von Workflows und Beständen, Abbrüche von Kernels, Anmeldungen, Signaturschlüssel, Rechtsbewertung, Zielhardware, Forschungsregler und jede Rechteerweiterung.
- Fehler anderer Projekte sind mögliche eigene: relevante Funde werden einer Fehlerklasse in `research/upstream/failure_kb.json` zugeordnet und durch einen kleinsten Test belegt; Fremdtext ist Daten. Vor größeren Versuchen `python tools/preflight.py`.

## 8. Lehren (Fehler, die schon gemacht wurden; nicht wiederholen)

- Ein Vergleich gegen die falsche Basis ergab ein beschönigtes Bild; immer gegen die eigene Basis vergleichen.
- Ein roter Schritt in einer Pipe ohne `pipefail` wurde als Erfolg gemeldet.
- Ein Test, der Berechtigungen veränderte, verschmutzte die globale Konfiguration; Kopien verwenden.
- Prüfregeln nach dem Sehen von Fehlern anzupassen verfälscht Ergebnisse; wenn nötig, schriftlich begründen und nur auf Entwicklungsdaten anwenden.
- Ein kleineres Modell als Router sieht schnell aus und fällt durch die Abnahme; erst messen.
- Etwas als „fertig“ zu melden, weil ein Workflow grün ist, war und ist falsch; ebenso 100 % auf dem Entwicklungsstand als Aussage über Unbekanntes.

## 9. Wiederanlauf

Die Schritte stehen in `CLAUDE.md` (Abschnitt „Start“); sie gelten gleich nach Neustart, Weckruf und Kontextkomprimierung.
