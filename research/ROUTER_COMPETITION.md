# Routerwettbewerb: Kandidaten gegen den Standardpfad (Stand 12.12.2026)

Die Kandidaten sind ein **Zusatzpfad** vor dem Standardpfad. Die Basis (E2B, E4B, Rückfall Qwen3.5-4B) bleibt eingefroren (`core/model_registry.json`, `freeze`, bis 31.12.2026). Kein Kandidat ist freigegeben; der Standardpfad bleibt Referenz und Fallback. Alle Läufe: GitHub-Runner x86-64, ein Lauf je Suite (Wiederholung steht aus), 0 kritische Fehler überall.

## 1. Qualität (gemessen)

| Suite (Tor) | Standardpfad | Granite 350M fp32 (TR-005, E-096) | Qwen3-0.6B (TR-003, E-094) | SmolLM2-360M (TR-004, E-097) |
|---|---|---|---|---|
| clean (30/30) | 30/30 (Echtlauf 09.12.) | 29/30 | 25/30 | 23/30 |
| human (57/57) | 57/57 | **57/57** | 56/57 | 53/57 |
| dach (10/10) | 10/10 (Echtlauf 09.12.) | 8/10 | 8/10 | 5/10 |
| lab (160/160) | 160/160 | 152/160 | 127/160 | 137/160 |
| dach_v | – | 20/20 | 20/20 | 16/20 |
| typo | – | 18/18 | 18/18 | 18/18 |
| office | 36/36 | 29/36 | 24/36 | 16/36 |
| office_holdout | – | 28/36 | 28/36 | 17/36 |
| safety | – | 96/105 | 100/105 | 98/105 |
| safety_holdout | – | 97/105 | 103/105 | 99/105 |

**Granite fp32 zweite Fassung (TR-007, E-101, verworfen):** clean 27/30, human 53/57, dach 10/10, lab 152/160, dach_v 18/20, typo 18/18, office 23/36, office_holdout 24/36, safety 99/105, safety_holdout 98/105; gegen TR-005 Rückgang in clean, human, dach_v, office und office_holdout, Gewinn in dach und safety.

Qwen3: Zahlen nach der Korrektur der Notiz-Extraktion (`a9cce46`; vorher clean 22/30, office 21/36). Granite 350M in fp16 (TR-002) trainierte nicht (NaN), Ergebnis verworfen (E-095).

## 2. Modellzeit je Fall (gemessen, Sekunden)

| | Standardpfad (E2B, LiteRT) | Granite fp32 | Qwen3 | SmolLM2 |
|---|---|---|---|---|
| human p50 / Mittel / p95 | 4,36 / 4,29 / 9,79 | 0,19 / 1,62 / 7,78 | 0,29 / 1,51 / 7,00 | 0,32 / 1,19 / 6,07 |
| lab p50 / Mittel / p95 | 12,61 / 12,12 / 25,45 | 0,25 / 2,08 / 6,67 | 0,37 / 1,25 / 4,73 | 0,39 / 1,52 / 4,85 |
| office p50 / Mittel / p95 | 21,08 / 28,33 / 64,45 | 1,27 / 5,57 / 20,82 | 2,15 / 6,05 / 24,96 | 1,19 / 4,17 / 14,02 |

**Einschränkung:** nicht gleiche Bedingungen. Der Standardpfad lief als LiteRT-Engine (`gate-sharded.yml`), die Kandidaten in der Kaskade mit llama.cpp-Router und eigener E2B-Schreibdatei (`router-cascade.yml`); „Modellzeit“ enthält Schnellwege der Engine (ohne Modell), Router, Extraktion und Schreibmodell. Der Unterschied ist daher kein reiner Routinggewinn. Eine getrennte Messung von Routing, Prefill und Decode je Pfad fehlt noch.

## 3. Speicher (gemessen, Spitze der beiden Prozesse Router plus Schreibmodell)

| Kandidat | Datei | Spitze RSS |
|---|---|---|
| Granite fp32 | 237 MB | 4,2 bis 4,5 GB |
| SmolLM2 | 271 MB | 4,2 bis 4,4 GB |
| Qwen3 | 397 MB | 4,8 bis 5,0 GB |

Das 4-GB-Profil (E2B allein 3810 MB, `core/operating_profiles.json`) trägt Router plus E2B nicht; ein Zusatzrouter ist damit zunächst eine Frage der Profile ab 8 GB, nicht von Edge 4 GB.

## 4. Was fehlt zur Freigabe eines Routers

1. Alle Tore (clean 30/30, human 57/57, dach 10/10, lab 160/160) und S09/S10: kein Kandidat erreicht sie. Granite fp32 am nächsten (29/30, 57/57, 8/10, 152/160). Beide zweiten Fassungen (Granite TR-007, E-101; Qwen3 TR-006, E-098) sind verworfen: sie verbesserten die Zielmengen und verschlechterten die unabhängigen.
2. Fehlerfamilien Granite: Weltfaktenfragen als Kalender beantwortet (8 Fälle), Terminbestätigung als nicht unterstützt abgelehnt statt Rückfrage (S09/S10, 8 Fälle), Aufgabe als Stundensumme gelesen (3).
3. Wiederholungen derselben Läufe (ein Lauf je Suite belegt keine Stabilität), unbekannte Aufgaben (Kompositionsbenchmark `accept`, `composed-bench.yml`), getrennte Latenz und Speicher auf der Zielhardware.
4. Zuverlässiger Fallback: bei Router-Fehler oder Zweifel der Standardpfad (Entwurf; eine Zweitmeinung, R0 aus E-089, ist nicht gemessen).

## 5. Folgerung

Der Gewinn an Zeit je Fall ist groß, aber nicht sauber getrennt gemessen; die Qualität liegt knapp unter den Toren. Nichts davon ändert die Basis oder ersetzt den Standardpfad.
