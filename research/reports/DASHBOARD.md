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

## Zuverlässigkeit der Entscheidung: Fehler, Verweigerungen, Reichweite des Belegs

Je Frage ein Ausgang. Falsch beantwortet und erfundene Antwort (kein Aufgabenfall erkannt) zählen als Fehler unter den beantworteten; unberechtigte Verweigerungen sind Aufgaben, die nicht erledigt wurden. Die obere Grenze ist das einseitige exakte 95-%-Konfidenzintervall der Fehlerrate unter den beantworteten Fragen, für die Aufgabenverteilung dieser Menge und unter Unabhängigkeit; sie belegt keine Fehlerfreiheit. Kalibrierungsfehler (ECE) und Abdeckung bei höchstens 5 % Fehlern stehen nur dort, wo der Lauf das Vertrauen des Modells je Frage gespeichert hat (seit 06.12.2026); ältere Läufe zeigen „nicht gespeichert“, nie einen erfundenen Wert.

## Vokabular-Beschneidung (VQ4-001)

Aus dem echten Qwen-Tokenizer gebaute, beschnittene Tokenizer, dieselben synthetischen deutschen Texte neu kodiert. Kosten = mehr Tokens je 100 Zeichen. Kleiner, synthetischer Text: Ergebnis zur Methode und Größenordnung, nicht die endgültige Auswahl.

## Spekulatives Dekodieren auf der CPU (VQ4-004)

Antworten auf deutsche Rechnungsfragen mit n-Gramm-Entwürfen aus dem Prompt gegen reines Greedy. Gleiche Antworten sind Voraussetzung: der Anteil identischer Antworten steht dabei. Cloud-Runner, kein Büro-PC; akzeptierte Tokens je Schritt werden nicht ausgewiesen.

## Parameter: gespeichert, trainierbar, aktiv je Token

Nach Formel aus der Modellkonfiguration (Milliarden). Trainierbar ist nicht aktiv: bei Klasse A wird die dichte Basis für jedes Token vollständig gerechnet, aktiv ist also nie weniger als die Basis. Operatorzahl und Speicherbandbreite sind damit nicht gemessen.

## GPU-Smoke-Test und VRAM-Kalibrierung

Echte Schritte auf der Trainings-GPU vor dem Training (Geräte, Datentypen, Gradienten, Basis unverändert, Prüfpunkt) und der gemessene Speicherspitzenwert neben der Schätzung. Verhältnis unter 1: die Schätzung war zu niedrig. Letzte Spalte: Tokens/s der freien Antworten auf der Trainings-GPU (keine CPU- und keine Büro-PC-Zahl).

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

## Leerlaufkontrolle

Stand 2026-12-06T21:33:35Z, Heartbeat OK. Gelesen aus dem Zustand des Controllers, nicht aus Kaggle selbst: ein Wert ohne Quelle bleibt „nicht gemessen“. Die Aufteilung in produktive und verlorene GPU-Minuten wird nicht geführt, weil der Zustand keine Minuten je Lauf hält.

## Controller

Letzter Heartbeat: 2026-12-06T21:33:19Z. Aktiv: T-430-bonsai2-2b-q2-0. Nächste: T-205-lora-reference-0.5b.

## Blocker und Sperren

Wartet oder gesperrt; der Grund steht an der Aufgabe.

Die Tabellen stehen in `DASHBOARD.html`; hier nur die Gliederung, damit der Bericht ohne Browser lesbar bleibt.
