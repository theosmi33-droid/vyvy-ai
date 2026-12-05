# OLMoE als Architekturvorbild (gelesen am 05.12.2026)

Quellen: <https://github.com/allenai/OLMoE>, <https://huggingface.co/allenai/OLMoE-1B-7B-0924-Instruct>, <https://arxiv.org/abs/2409.02060>, Dateiliste von <https://huggingface.co/allenai/OLMoE-1B-7B-0924-Instruct-GGUF>.

## Was die gelesenen Seiten belegen

| Punkt | Befund |
|---|---|
| Parameter | 6,9 Mrd. gesamt, 1,3 Mrd. aktiv je Token (Repository); Modellkarte und Veröffentlichung runden auf 7 und 1 Mrd. |
| Training | 5 Billionen Token (Veröffentlichung) |
| Offenheit | Gewichte, Trainingsdaten (`allenai/OLMoE-mix-0924`), Trainingscode (Fork von OLMo, Zweig `Muennighoff/MoE`, Megablocks-Fork), Protokolle (Weights & Biases, Ordner `logs/`), Checkpoints (vortrainiert, SFT, DPO und KTO) |
| Anpassung | SFT und DPO mit open-instruct, KTO mit eigenem Skript |
| Lizenz | Apache-2.0 (Repository, Modellkarte, GGUF-Ablage) |
| Format | GGUF veröffentlicht (`allenai/OLMoE-1B-7B-0924-Instruct-GGUF`: f16, Q2_K bis Q8_0), llama.cpp ausdrücklich als Laufzeit genannt |
| Sprache | Modellkarte nennt Englisch, keine Aussage zu Deutsch |
| Sparse Upcycling | das Repository nennt einen Versuch, OLMo-1B mit 8 Experten in ein MoE umzuwandeln, als Ausgangspunkt |

## Auf diesen Seiten nicht gefunden (nicht behauptet)

Anzahl der Experten und Experten je Token des veröffentlichten Modells, Details des Load Balancing, die deutsche Sprachqualität. Das Lesen des Papiers selbst steht aus.

## Was daraus folgt

- OLMoE ist keine Produktbasis (englisch, 6,9 Mrd. gesamt sind für die 4GB-Klasse zu groß und für die 8GB-Klasse mit 4 Bit knapp). Es ist ein **Architekturvorbild** und eine **gemessene CPU-Referenz für ein MoE unter stock llama.cpp**: T-370 (Entscheidung auf der Entwicklungsmenge v2, Geschwindigkeit, Speicher, Q4_K_M und Q2_K) und T-371 (deutsche Dokumentfragen).
- Der wichtigste Gegensatz zu unserem Weg: OLMoE ist von Grund auf als MoE trainiert, die aktive Rechenmenge ist klein, weil **alle** Feed-Forward-Schichten sparsam sind. Unser Delta-MoE auf einer eingefrorenen dichten Basis berechnet die dichte Basis weiter (Pfad A der Architekturunterscheidung); aktive Parameter und trainierbare Parameter sind dort verschiedene Dinge.
- Nicht übernommen, nichts umgestellt. Prüfungen der Lizenz, der Herkunft und der Prüfsummen laufen über den Katalog (`research/catalog/models.json`, Eintrag `olmoe-1b-7b`).
