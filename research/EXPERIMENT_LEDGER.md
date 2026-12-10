# Experimentbuch

Erzeugt aus `research/experiments.json` (`python tools/experiment_ledger.py render`); nicht von Hand ändern. Status: QUEUED, RUNNING, COMPLETED, QUALIFIED, REJECTED, BLOCKED, FAILED_INFRASTRUCTURE, DEFERRED. Zahlen, Quellen und Begründungen im Feld Ergebnis; Entscheidungen auch in `research/DECISIONS.md`.

| ID | Status | Hypothese | Lauf | Ergebnis | Entscheidung |
|---|---|---|---|---|---|
| E-001 | COMPLETED | Ein-Engine LiteRT-LM (Routing, Extraktion, Schreiben in einem Prozess) hält die Qualitätstore | 48489491724 | Qualität: clean 30/30, human 53/57, dach 9/10, lab 160/160, 0 kritisch; human 57/57 und dach 10/10 verfehlt (H06, H09, H17, D04) | Referenz |
| E-002 | REJECTED | Klon einer kalten Vorlage hält die Anweisung im Zustand | 48507296268 | Leistung: erstes Wort wechselt zwischen 5,0 und 0,39 s | REJECTED: Anweisung bleibt nicht im Zustand |
| E-003 | COMPLETED | Klon einer aufgewärmten Vorlage senkt das erste Wort ohne Qualitätsverlust | 48513035638 | Qualität: clean 30/30, human 54/57, dach 9/10, lab 159/160; Leistung: erstes Wort 0,07 s statt 5,1 s; Nachschlagen p50 1,61 s | nur experimentell: lab L02-000 kippt: Aufwärmantwort none lenkt die Routenwahl; Isolation und Geschwister-Konsistenz bestanden |
| E-004 | REJECTED | Feste Systemnachricht (Katalog in die Nutzernachricht) macht die Vorlage für alle gleich | 48501786504 | Qualität: human 51/57, lab 148/160 | REJECTED: Qualität schlechter, kein Prefill-Gewinn |
| E-005 | BLOCKED | Nativer Präfix-Prefill (SetPrefillPrefaceOnInit, Session-Checkpoint) ohne künstliche Nachricht | – | nicht in litert-lm-api 0.20.1 gebunden; Session ohne eingeschränkte Dekodierung | BLOCKED: wartet auf ein Paket mit dem C-Aufruf; bei jeder neuen Version `tools/benchmark/litert_native_probe.py` prüfen |
| E-006 | QUALIFIED | Geschwister-Konsistenz der Klone (Muster Upstream-Issue 2991) | 48511941351 | Qualität: 12 Klone je Länge (771, 1926, 3004 Tokens): 1 Antwort, 0 Treffer; Speicher +53 MB nach 40 Klonen | –: Isolation für diese Konfiguration belegt |
| E-007 | COMPLETED | max_num_tokens senkt die Zugriffsmenge und beschleunigt den Decode | 48515498230 | Leistung: 2 Threads: 1024 31,1; 2048 29,8; Standard 27,1 tok/s (+15 % / +10 %); Qualitätslauf mit 2048 und 3072 läuft | – |
| E-008 | RUNNING | Qualität bei max_num_tokens 2048 | 48518045338 | – | – |
| E-009 | RUNNING | Qualität bei max_num_tokens 3072 | 48518053336 | – | – |
| E-010 | COMPLETED | Spekulation (adaptiv) über alle Aufrufe der Suiten | 48515541424 | Qualität: clean 30/30, human 54/57 (ein Laufzeitfehler H09-000), dach 9/10, lab 159/160: gleiche Fehlerfälle wie ohne Spekulation; Leistung: Stream-Rate Nachschlagen 47 tok/s gegen 35 (andere CPU, nicht vergleichbar); Gesamtzeit p50 1,91 s | DEFERRED für Produktion: kein Qualitätsunterschied, Gewinn auf gleicher CPU nicht abgegrenzt; Wiederholung mit gleicher CPU-Sorte nötig |
| E-011 | RUNNING | Frische Basis wiederholt: Reproduzierbarkeit der Qualität über CPU-Sorten | 48515548141 | – | – |
| E-012 | RUNNING | Ein-Engine-Qualität auf ARM64 (Neoverse) | 48515843889 | – | – |
| E-013 | RUNNING | LiteRT-LM läuft auf Windows, macOS (Apple Silicon, Intel) und Linux ARM | 48515836244 | – | – |
| E-014 | REJECTED | OpenVINO-CPU ist schneller als LiteRT-LM auf derselben VM | 48502217858 | Leistung: 9,7 bis 9,9 gegen 25 bis 30 tok/s | REJECTED: Entscheidungsregel 1,2× deutlich verfehlt; nur eine Einstellung geprüft |
| E-015 | REJECTED | llama.cpp-Quantisierungsleiter: kleinere Gewichte decodieren schneller | 48501657165 | Leistung: Q2_K, Q3_K_S, IQ4_XS langsamer als Q4_0 | REJECTED: K-Quant-Kernel entpackungsbegrenzt |
| E-016 | COMPLETED | Profil llama.cpp mit eingefrorener Datei: Kernel an der Speichergrenze? | 48507063658 | Leistung: Kernel 80,7 % der Zyklen, Zen 5 an der Speichergrenze | eigener Kernel zurückgestellt: kein Bedarf belegt |
| E-017 | COMPLETED | Kernel-Benchmark (int2/int4/int8, AVX2, AVX-VNNI, AVX-512 VNNI, NEON) gegen Leseschleife | 48517954240, 48517963805, 48517971306 | Leistung: Xeon: int2 256 Bit 13 bis 15 GB/s, 512 Bit 24 bis 27, Leseschleife 33; Zen 5: alle Kernel an der Leseschleife (48 bis 52); erste Läufe fehlerhaft (laufzeitvariable Verschiebung), mit konstanter Bitbreite wiederholt | Hypothese: int2-Anteil kostet auf CPUs ohne AVX-512 Rechenzeit: auf echten Büro-CPUs (Intel 12. bis 14. Generation) zu messen |
| E-018 | REJECTED | Kopf-Screening der externen E2B-Engine | – | – | REJECTED: Greedy-only; bei 4-Bit-Kopf kein Bytegewinn; LiteRT geschlossen |
| E-019 | REJECTED | T-MAC, BitNet-Kernel, llamafile, Threadpools als Übernahme | – | – | REJECTED: eingefroren, ternär, bereits in llama.cpp |
| E-020 | BLOCKED | YNNPACK in LiteRT-LM (Linux x86) | 48496946194 | Paket 0.20.1 ohne YNNPACK | BLOCKED: Bazel-Schalter seit PR 4925; kein fertiges x86-Paket belegt |
| E-021 | RUNNING | DACH-Variantensuite dach_v auf LiteRT-LM (frische Unterhaltung) | 48517574461 | – | – |
| E-022 | RUNNING | DACH-Variantensuite dach_v mit Klon | 48517586568 | – | – |
| E-023 | QUALIFIED | Hardwareklasse und Thread-Kalibrierung im Produktstart (ISA-Erkennung Windows) | – | Einheitentests grün; Wirkung auf echter Hardware ungemessen | QUALIFIED: Code und Tests; keine Messung |
| E-024 | BLOCKED | Ausführung auf Windows- und Apple-Hardware in Hand (nicht VM) | – | – | BLOCKED: keine eigene Hardware; Community-Paket |
| E-025 | BLOCKED | Routing-Feinabstimmung kleines Modell (LFM, FunctionGemma) mit Cloud-Training | – | Kaggle-Zugangsdaten leer; Colab-Notebook vorbereitet | BLOCKED: Zugang gehört dem Eigentümer; kein Training ohne Freigabe |
| E-026 | RUNNING | llama.cpp draft-mtp und ngram-mod auf x86 mit Gemma 4 E2B | 48518428360 | Profil Edge E2B (Standard); der E4B-Lauf 48360430548 zeigt mtp2 −8,5 % (Annahme 0,74), mtp4 −9,5 %, ngram-mod −18,7 % auf Schreibaufgaben mit 4 Threads | – |
| E-027 | QUEUED | Ein-Engine mit Kontext 2048 und Aufwärmklon kombiniert (nach E-008 und E-003) | – | – | – |
| E-028 | REJECTED | llama.cpp draft-mtp und ngram-mod beschleunigen die E4B-Schreibaufgaben | 48360430548 | Leistung: mtp2 −8,5 %, mtp4 −9,5 %, ngram-mod −18,7 % gegen 8,56 tok/s; Antworten gleich | REJECTED: kein Gewinn auf 4 Kernen |
| E-029 | RUNNING | Product-Auditor-Anfrage Vollintegration (Anforderungsmatrix) | – | Anfrage zugestellt; Antwort ausstehend | – |
| E-030 | QUALIFIED | Antwortvertrag core/answer.schema.json gilt für alle Antworten aller Suiten | – | – | QUALIFIED: tests/test_contract_answer.py: 121 Antworten ohne Verstoß; nur Simulation des Consumers |
| E-031 | QUALIFIED | Laufzeitfehler erreichen die Anwendung als unavailable statt als Ausnahme | – | – | QUALIFIED: Einheitentest; Bestätigung im Cloud-Lauf offen |
| E-032 | COMPLETED | Sammelantwort aus Rückfragen trägt abstained (L02-000) | – | Korrektur gepusht; Bestätigung durch den Cloud-Lauf mit Klon (48519178598) offen | – |
| E-033 | BLOCKED | Gesamtprodukt-Ressourcen auf 4, 8 und 16 GB mit Anwendung und KI zugleich | – | – | BLOCKED: braucht die Anwendung (Produkt-Executor) und eine Freigabe des Nutzers für den Austausch interner Angaben |
| E-034 | QUEUED | Abbruch und Fortschritt laufender KI-Operationen (Schnittstelle) | – | – | – |
| E-035 | QUEUED | Ursache Exit 139 der Laufzeit beim Prozessende | – | – | – |
| E-036 | QUEUED | Robustheitssuite für Tippfehler in Spaltenwörtern | – | – | – |
