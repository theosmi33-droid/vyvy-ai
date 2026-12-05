# Vyvy Forschungsbericht

Erzeugt aus den maschinenlesbaren Ergebnissen. Werte ohne Messung: „nicht gemessen“. Kein Produkt-Release.

## Die zwei Produktklassen

Aus research/product_classes.json: Ziele und Suchräume, keine Messungen. Der beste eigene Wert ist die Entwicklungsmenge im Benchmark-Entscheid, getrennt je Klasse.

## Research-Champion

Bester Wert auf der Entwicklungsmenge. Kein Produkt-Release; gemessen auf einem Cloud-Runner, nicht auf einem Büro-Mini-PC.

## Vergleich aller gemessenen Modelle

Gruppiert nach Version der Entwicklungsmenge (Prüfsumme in der ersten Spalte): Werte verschiedener Versionen werden nie in eine Rangliste gestellt. Geschwindigkeit: Tokens je Sekunde beim Erzeugen auf dem Runner.

## Deutsche Dokumentfragen (freie Antworten)

Fragen zu ausgedachten Rechnungen mit festgelegter Antwort (research/office_qa.py). Streng: der erste genannte Wert stimmt. Locker: der Wert kommt in der Antwort vor. Ohne Beurteilungsmodell.

## Eigene trainierte Vyvy-Modelle (Kaggle-Läufe)

Entwicklungsmenge als Entscheidung wie im Benchmark, das unveränderte Basismodell auf denselben Fragen daneben. Nicht zum Auswählen benutzt.

## GPU-Auslastung der Trainingsläufe

Aus nvidia-smi alle 5 Sekunden im Kernel gemessen (training/telemetry.py). Auslastung = Anteil der Messfenster mit laufendem Kernel, nicht Anteil der Höchstleistung. Ohne Telemetrie: nicht gemessen. Sätze je Minute = Trainingssätze mal Epochen durch Laufzeit.

## Expertenauslastung

Anteil der Tokens je Experte und Schicht; „tote“ Experten haben unter 1 %. Entropie 1,00 heißt gleichmäßig.

## Routing-Ablation der eigenen MicroMoE

Dieselben Fragen, dieselben Gewichte, anderes Routing; ohne MoE = unverändertes Basismodell. Liegt der gelernte Wert im Intervall einer Variante, ist der Unterschied bei so wenigen Fragen nicht belegt.

## Export und Quantisierung

Jede Zeile ein Versuch des Quantisierers; eine abgelehnte Art steht mit ihrem Grund da.

## Letzte Modellantworten auf die ausgedachten Fragen

Wörtlich aus dem Lauf; Fragen aus research/preview/questions_de.json (keine Kundendaten).

## Controller

Letzter Heartbeat: 2026-12-05T08:30:05Z. Aktiv: T-353-office-qa-qwen3.5-0.8b-q4km. Nächste: T-205-lora-reference-0.5b.

## Blocker und Sperren

Wartet oder gesperrt; der Grund steht an der Aufgabe.

Die Tabellen stehen in `DASHBOARD.html`; hier nur die Gliederung, damit der Bericht ohne Browser lesbar bleibt.
