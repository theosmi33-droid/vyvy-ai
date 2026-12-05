# Qwen4-35B-A3B als Messlatte (live gelesen am 05.12.2026)

Quelle: <https://huggingface.co/blog/qwen4> (veröffentlicht 04.12.2026), im Browser gelesen, dazu die Balkendiagramme des Beitrags. Die Modellkarte selbst und die Lizenzdatei wurden nicht gelesen; die Lizenz (Apache-2.0) steht nur im Kopf des Beitrags, der Katalogeintrag steht deshalb auf `unverified`.

## Gelesen

| Punkt | Befund |
|---|---|
| Größe | rund 35 Mrd. Hauptparameter, rund 3,8 Mrd. aktiv je Token, dazu rund 20,5 Mrd. Parameter einer Einbettungstabelle je Schicht (PLE), zusammen rund 56 Mrd. gespeichert |
| Experten | 256 geroutete Experten gesamt; je MoE-Block acht geroutete plus ein gemeinsamer Experte |
| Aufmerksamkeit | drei Schichten Gated DeltaNet (Speicher fester Größe), dann eine Schicht Qwen Sparse Attention, zehnmal wiederholt |
| Weiteres | vier gated Residualströme je Token, Text, Bild und Video als Eingabe, 1 Mio. Token Kontext |
| Ausgeliefert | BF16, FP8, GGUF (Q4_K_M, Q6_K, Q8_0), MTP-Entwurfsmodell für spekulatives Dekodieren, oMLX |
| Geschwindigkeit laut Beitrag | rund 330 Tokens/s (vLLM) und 260 Tokens/s (SGLang) für eine einzelne Anfrage, auf Servergrafikkarten; keine Zahl für eine CPU |
| Veröffentlichte Werte (Diagramm) | Terminal Bench 4.1: 21,2 · FrontierCode-AA 2.0: 16,1 · AutomationBench-AA: 57,9 · DeepSWE v1.1: 61,8 · AA-Briefcase v1.1 (Elo): 1486 · Chartography: 27,8 · APEX Agents v1.1: 59,0 · HealthBench Professional: 47,4 |

## Was das für Vyvy AI heißt

- **Keine Konkurrenz der zwei Klassen.** Allein die Gewichte in Q4 liegen um ein Vielfaches über dem RAM-Budget der 8GB-Klasse; auf einer T4 läuft das Modell nicht. Als Lehrer scheidet es auf unserer Hardware aus.
- **Die Werte taugen nicht als unsere Messlatte.** Es sind Agenten-, Programmier- und Fachtests eines 35-Mrd.-Modells, keiner ist deutsch, keiner ein Büro-Sprachtest, keinen können wir hier ausführen.
- **Was brauchbar ist, ist die Bauweise.** Messlatte für die Struktur: Anteil der je Token aktiven Parameter (3,8 von 35, also 10,9 Prozent; 6,8 Prozent der gespeicherten 56) gegenüber unserer Klasse A, bei der die dichte Basis aktiv bleibt (aktiv zu Basis 1,007). Drei Bausteine sind einen Versuch in unserer Größe wert, keiner ist versucht: ein gemeinsamer Experte neben den gerouteten, lineare Aufmerksamkeit mit Speicher fester Größe statt eines mit dem Kontext wachsenden KV-Caches (für das RAM-Budget wichtig), ein Mehr-Token-Entwurfsmodell für die CPU-Geschwindigkeit.
- Nicht übernommen, nichts umgestellt.
