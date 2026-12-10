# Roofline je Referenzprofil (Decode eines Tokens, nur CPU)

Stand 10.12.2026. Ein Decode-Schritt liest die Gewichte einmal aus dem Hauptspeicher; die Rechnung dahinter ist **Obergrenze = Spitzenbandbreite ÷ gelesene Bytes je Token**. Gelesene Bytes sind eine Eigenschaft des **Containers** (Quantisierung, Packung), nicht des Modells: der Wert des GGUF gilt nicht für die LiteRT-Datei und umgekehrt. Kennzeichnung: **LOKAL REPRODUZIERT** (gemessen oder aus dem Graphen gelesen), **GERECHNET**, **HYPOTHESE**. Hardware-Zähler für echte DRAM-Bytes (perf) stehen auf den Cloud-VMs nicht zur Verfügung: die „effektive Bandbreite“ ist aus Bytes × Rate abgeleitet, nicht gezählt (Unsicherheit siehe unten).

## 1. Gelesene Bytes je Token (E2B)

| Container | Bytes je Token | Quelle und Methode |
|---|---:|---|
| llama.cpp, eigene Datei `q40-ple-q3` (Q4_0 Körper, Q3 für Per-Layer-Embeddings) | 1,41 GB (58 % der Datei von 2,42 GB; Lookup-Tabelle 1,01 GB zählt als eine Zeile) | LOKAL REPRODUZIERT, `tools/benchmark/active_bytes.py`, Lauf 48396765562 |
| LiteRT-LM, Googles `gemma-4-E2B-it.litertlm`, Hauptgraph `prefill_decode` | 0,778 GB (int2 384 MB, int4 352 MB, int8 41 MB, float 1 MB; Dateien auf Platte 818 MB) | LOKAL REPRODUZIERT, Graphanalyse `tools/benchmark/litert_active_bytes.py`, Lauf 48488205048 |
| LiteRT-LM, MTP-Drafter (int4 37 MB, int8 4 MB) | 0,041 GB je Entwurfsschritt | derselbe Lauf |
| LiteRT-LM, Einbettungen: `embedder` 104 MB, `per_layer_embedder` 1285 MB | Nachschlagen (eine Zeile je Token); ob die Ausgabeschicht die 104 MB der Einbettungsdatei voll liest, ist nicht belegt (Obergrenze der Rechnung: 0,88 GB) | derselbe Lauf, UNBELEGT für den Kopf |

Ausdrücklich nicht übertragen: der Bytebedarf des GGUF auf den LiteRT-Container (Google beschreibt ein Gemisch aus 2-, 4- und 8-Bit-Gewichten; der Graph bestätigt es, Anteile siehe Tabelle).

## 2. Obergrenzen (GERECHNET, tok/s, 100 % der Spitzenbandbreite und bei 70 % Wirkungsgrad)

| Profil | Spitze GB/s | llama.cpp-Datei 1,41 GB | LiteRT-Hauptgraph 0,78 GB | LiteRT mit Kopf 0,88 GB (Obergrenze der Bytes) |
|---|---:|---:|---:|---:|
| A, ein Kanal DDR4-2400 | 19,2 | 14 (70 %: 10) | 25 (17) | 22 (15) |
| A, zwei Kanäle | 38,4 | 27 (19) | 49 (35) | 44 (30) |
| B, DDR4-2666 zweikanalig | 42,7 | 30 (21) | 55 (38) | 48 (34) |
| C, DDR4-3200 zweikanalig | 51,2 | 36 (25) | 66 (46) | 58 (41) |
| DDR5-5600 zweikanalig (HYPOTHESE-Profil, nicht in den Referenzprofilen) | 89,6 | 64 (45) | 115 (81) | 102 (71) |

## 3. Gemessener Wirkungsgrad (Cloud-VM, STREAM Triad gegen Bytes × Rate)

| Engine, Datei, VM | Rate | effektive Bandbreite | STREAM (4 Threads) | Anteil |
|---|---:|---:|---:|---:|
| llama.cpp, eigene Datei, Xeon 6975P-C (2 echte Kerne) | 14,3 tok/s (Phase 1) | 20,1 GB/s | 34,9 GB/s | 58 % |
| llama.cpp, eigene Datei, Neoverse N2 (4 echte Kerne) | 20,9 tok/s | 29,4 GB/s | 111,7 GB/s | 26 % (rechengebunden) |
| LiteRT-LM, EPYC 9V45 (Zen 5, 2 echte Kerne), Bytes 0,78 bis 0,88 GB | 41,8 tok/s (Lauf 48403398142) | 32,6 bis 36,8 GB/s (abgeleitet) | 46,5 GB/s | 70 bis 79 % |
| bitnet.cpp, Xeon 6975P-C, 1,1 GB | 21,5 tok/s | 23,7 GB/s | 34,9 GB/s | 68 % (anderes Modell) |

## 4. Folgerungen

1. **Nach Rechnung ist 50 tok/s für E2B in der LiteRT-Packung auf Profil C (DDR4-3200 zweikanalig) knapp erreichbar** (46 bei 70 %, 58 bis 66 bei 100 %), auf B (38 bei 70 %) und A mit zwei Kanälen (35) nicht ohne mehrere Tokens je Lesevorgang, auf A mit einem Kanal (17) nicht. Mit der llama.cpp-Datei verfehlen alle Profile 50 deutlich (Profil C höchstens 36 bei 100 %). Das ist GERECHNET und HYPOTHESE bis zur Messung auf echter Hardware.
2. **Der Gewinn von LiteRT-LM hat zwei Ursachen**, beide gemessen: weniger Bytes je Token (0,78 gegen 1,41 GB, minus 45 %) und ein höherer Anteil der Bandbreite (70 bis 79 gegen 58 %). Beide zusammen erklären 1,24 bis 1,65 mal schneller.
3. **MTP lohnt auf Bandbreitenbegrenzung**: der Drafter liest nur 41 MB je Schritt (5 % des Hauptgraphen). Bei einer Annahme von 61 bis 85 % je Entwurfstoken (Herstellerangabe 1,15 bis 1,3 mal auf einem Telefon, unsere Messung 84 % bei llama.cpp E4B) ist ein Faktor von 1,2 bis 1,5 erreichbar (HYPOTHESE); auf VMs mit nur 2 echten Kernen nicht messbar.
4. **Unsicherheit:** keine Hardware-Zähler; STREAM-Anteile der VMs wechseln mit dem Nachbarn; Lage der Ausgabeschicht im LiteRT-Container offen; Profile A, B, C nur gerechnet, keine physische Hardware vermessen.
