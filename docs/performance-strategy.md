# Strategie ohne Engpass: schnell, gut, menschennah, nachhaltig

Stand 10.12.2026. Gilt für die lokale KI als Baustein einer Partneranwendung; dieses Dokument nennt die Partneranwendung nicht (Regel: nichts darüber im öffentlichen Repository, die Leckprüfung vor jedem Push erzwingt es). Zahlen tragen ihre Quelle (`research/PERFORMANCE_MATRIX.md`, Läufe in `research/FINAL_EVIDENCE.md`) und eine Kennzeichnung: **gemessen**, **gerechnet**, **Hypothese**.

## 1. Zwei Maßstäbe, nie vermischt

1. **Ingenieurziel (unverändert):** mindestens 50 echte Decode-Tokens pro Sekunde auf günstiger x86-Büro-Hardware, nur CPU, auf E2B und E4B selbst. Nicht erreicht, siehe Abschnitt 3.
2. **Menschenbudget (Hypothese, prüfbar):** wie schnell sich die KI anfühlt. Messung: `tools/benchmark/human_latency.py` über die echten Turns der Suiten. Eine Nachschlageantwort (Kalender, Aufgaben, Stunden, Tabellenwert, Dokumentstelle) wird als Ganzes abgewartet und soll sich sofort anfühlen: Median bis 1 s, 95. Perzentil bis 3 s. Ein geschriebener Text wird beim Entstehen gelesen: erstes Wort im Median bis 1,5 s, der Strom schneller als das Lesen (mindestens 8 tok/s, deutsche Lesegeschwindigkeit rund 6 bis 8), ganzer Text bis 20 s. Ablehnung oder Rückfrage wie eine Nachschlageantwort. Grundlage: die bekannten Grenzen der Mensch-Computer-Interaktion (um 0,1 s „sofort“, um 1 s Gedankenfluss, um 10 s Aufmerksamkeitsverlust). Das Budget senkt das Ingenieurziel nicht; es sagt, wo ein Hebel dem Menschen am meisten bringt.

## 2. Was Menschen heute gewohnt sind und was kommt

| Erwartung heute (Chat-Assistenten, Sprachassistenten) | Anforderung an Vyvy | Stand |
|---|---|---|
| Antwort beginnt sofort, Text läuft mit | erstes Wort ≤ 1,5 s, Strom über Lesegeschwindigkeit | E2B auf 2-Kern-Läufer: erstes Wort 2,07 s, Strom 14 tok/s (gemessen) |
| Einfache Fragen („Was habe ich morgen?“) ohne Wartezeit | Nachschlagen ≤ 1 s | Median 1,08 s, 95. Perzentil 4,8 s (gemessen, 2 Kerne) |
| Versteht Tippfehler, Dialekt, Halbsätze, Folgefragen | Qualität auf Human-, DACH- und Lab-Suiten | E2B 57/57, 10/10, 160/160 mit kompakter Route (Lauf 48393012130) |
| Kennt Grenzen: sagt „das kann ich nicht“ statt zu raten, handelt nie ohne Bestätigung | Berechtigungs- und Bestätigungsschicht außerhalb des Modells | unverändert wirksam |
| Funktioniert ohne Internet, Daten bleiben im Haus | Offline-Betrieb, keine Cloud, keine Telemetrie | Produktstartweg, Community-Paket ohne Netz |
| Deutsch, österreichische und Schweizer Eigenheiten, Fachwörter | DACH-Suite, Prüfziffern, Compliance-Register | vorhanden |
| Kommt: Sprache (Diktat, Vorlesen), Bild und Beleg, längere Dokumente, mehrere Aufgaben in einer Anfrage, Hinweise von selbst, mehr Kontext | Audio-/Vision-/Beleg-Pfade mit Speicherbudget, Prefill und Cache für lange Kontexte, Zerlegung zusammengesetzter Anfragen | Audio-, OCR- und Belegmessläufe vorhanden, Zielhardware offen |

## 3. Engpass-Karte (was wirklich bremst)

| Engpass | Beleg | Hebel |
|---|---|---|
| Erzeugung ist speichergebunden: E2B liest 1,41 GB, E4B 2,83 GB je Token (Lookup-Tabelle der Per-Layer-Embeddings nur als eine Zeile gezählt) | gemessen (Phase 1, `tools/benchmark/active_bytes.py`) | weniger Bytes je Token, mehr Tokens je Lesevorgang, bessere Bandbreitennutzung |
| Obergrenze durch den Speicher: auch bei 100 % der Bandbreite erreicht E2B auf Profil C (DDR4-3200 zweikanalig) höchstens 36 tok/s, E4B 18; auf Profil A (ein Kanal) 14 und 7 | gerechnet (`tools/benchmark/bandwidth_budget.py`) | 50 braucht mehr als einen Token je Lesevorgang: 2,1 (C, E2B) bis 5,6 (A) |
| Kernelwirkungsgrad: llama.cpp erreicht 58 bis 61 % der STREAM-Bandbreite auf x86 und 26 bis 28 % auf ARM (dort rechengebunden) | gemessen | effizientere Kernel (LiteRT-LM: 28 bis 29 tok/s auf einem Läufer mit 2 echten Kernen, 1,5-fach, verschiedene CPUs, Vergleich auf derselben VM läuft) |
| Prefill bestimmt das erste Wort beim Schreiben: 100 bis 150 tok/s auf 2 Kernen; LiteRT-LM 295 | gemessen | Prompt-Cache, gekürzte Mails, Prefill-schnelle Engine |
| Routing kostete 60 % der Modellzeit | gemessen | deterministischer Schnellweg (14 bis 39 % ohne Modellaufruf), kompakte Zeile statt JSON (−73 % Tokens), später ein trainierter kleiner Router (ohne Training unbrauchbar: 13/30 clean) |
| Läufer ohne echte Kerne: GitHub x86 hat 2 echte Kerne auf 4 vCPU | gemessen | Aussagen über Büro-PCs nur mit der Community-Messung auf echter Hardware |

## 4. Strategie in Schichten (jede Schicht allein abschaltbar, jede mit Qualitätstor)

- **S0 Nichts tun, wo nichts nötig ist:** Schnellweg ohne Modell, Antworten aus Daten (implementiert, Standard an).
- **S1 Wenig erzeugen:** kompakte Routenzeile, kurze Antwortlänge, strukturierte Antworten aus Code statt aus Text (Route implementiert, Freigabe nach Qualifikation).
- **S2 Wenig lesen:** Prompt-Cache (98 % Treffer), Präfix stabil halten, Mail ohne Zitate und Fußzeilen (Schalter vorhanden).
- **S3 Kleiner Spezialist für Routing:** feinabgestimmtes 350M-Modell (Daten, Training, Prüfung gebaut; Training wartet auf GPU-Zugang), E2B/E4B als Rückfall bei Unsicherheit, Entscheidung aus externen Signalen (Grammatik, Katalog, Schnellweg-Übereinstimmung), nicht aus Selbstauskunft.
- **S4 Engine nach Hardware:** hardwareadaptive Auswahl (`vyvy_core/perf_engine.py`, Profile A/B/C): Gleichungsbasis aus Bytes je Token und gemessener Bandbreite; Kandidaten llama.cpp, LiteRT-LM, ik_llama.cpp (Prefill). Wechsel nur nach Qualifikation auf allen Suiten und Entscheidung des Auftraggebers.
- **S5 Mehrere Tokens je Lesevorgang:** Spekulation (MTP, N-Gramm, Prompt-Lookup) dort, wo der Speicher bremst (6 echte Kerne an DDR4), nicht auf 2-Kern-Läufern; adaptiv, weil sie bei geringer Annahme langsamer ist (gemessen: LiteRT-LM mit Spekulation an 11,3 gegen 28,4 aus bei synthetischen Tokens).
- **S6 Stufen der Modelle:** E2B für Edge, E4B für Professional, Rückfall Qwen3.5-4B; kein Modellwechsel ohne Freigabe.
- **S7 Wahrnehmung:** Strom der Antwort, früh sichtbarer Beginn, Hinweis bei langen Aufgaben statt Stille.

## 5. Nachhaltigkeit

Messung kostenlos und wiederholbar (Null-Euro-Regel, `research/ZERO_COST_POLICY.md`), Ergebnisse im gemeinsamen Schema, Community-Paket für echte Büro-Hardware ohne Netzzugriff. Jede Schicht hat einen Schalter und einen Rückweg. Quellen und Lizenzen fremder Bausteine stehen in `docs/open-source-adoption.md`. Qualität zuerst: nichts wird wegen Tempo freigegeben, was 97/97, Human, DACH oder Lab unterschreitet. Energie: weniger erzeugte Tokens und weniger Modellaufrufe sind zugleich weniger Strom und weniger Abwärme auf Bürogeräten.

## 6. Geheimhaltung

Das Repository ist öffentlich. Es enthält keine Angabe zur Partneranwendung, ihrem Namen, ihren Pfaden oder Domänen; die Schnittstellen heißen „Partneranwendung“ (`docs/product-interfaces.md`). Vor jedem Push prüft eine Leckprüfung gegen eine Begriffsliste, Treffer blockieren. Neue Dokumente, Testdaten, Kommentare und Commit-Texte folgen derselben Regel.
