# Geprüfte Implementierungen (Mission 50)

Stand 10.12.2026. Jede Aussage trägt eine Kennzeichnung: **EXTERN BELEGT** (Quelle gelesen, nicht von uns gemessen), **LOKAL REPRODUZIERT** (von uns gemessen, Lauf und Artefakt genannt), **NICHT REPRODUZIERT** (versucht oder nicht möglich, mit Grund), **HYPOTHESE** (Rechnung oder Annahme). Alle Läufe sind Cloud-Messungen auf wechselnden GitHub-VMs (4 vCPU, bei x86 nur 2 echte Kerne) und damit Orientierung, keine Zielhardware. Die Zahlen stehen vollständig in `research/PERFORMANCE_MATRIX.md`; Befehle stehen in den genannten Arbeitsabläufen unter `.github/workflows/`.

## Referenz A: LFM2.5-350M (Router-Kandidat)

| Aussage | Status | Beleg |
|---|---|---|
| 313 tok/s Decode auf Ryzen AI Max 395+ (CPU, llama.cpp Q4); 99 tok/s auf Xbox Series S, 6 Threads (Drittmessung) | EXTERN BELEGT | Liquid-AI-Blog; `gianlucamazza/xllama` docs/benchmarks.md |
| Modell frei ladbar, Revision `657e078c…` (GGUF), `9921cd4d…` (Basis); Q4_K_M 229 MB; Architektur `lfm2` in llama.cpp | EXTERN BELEGT | Hugging-Face-API |
| Lizenz LFM Open License v1.0: kommerzielle Nutzung nur unter 10 Mio. USD Jahresumsatz (Auszug gelesen, Volltext nicht) | EXTERN BELEGT, Entscheidung beim Auftraggeber | LICENSE des Repositorys |
| Unveränderte Kaskade (LFM2.5-350M routet über die kompakte Grammatik, E2B schreibt): clean 13/30, human 41/57, dach 3/10, lab 75/160 | LOKAL REPRODUZIERT | Lauf 48397280451, `router-cascade.yml` |
| Router-Zeit: 894 erzeugte Tokens in 8 s, aber 477 s Prefill für 158.685 neue Prompt-Tokens (langer Anweisungsprompt je Katalog) | LOKAL REPRODUZIERT | derselbe Lauf, `tools/token_budget.py` |
| Feinabgestimmtes Routing-Modell erreicht die Qualität des Ausgangspfads | NICHT REPRODUZIERT | Training nicht gelaufen: Kaggle-Zugangsdaten fehlen im Repository (Lauf 48402079886); Colab-Notebook vorbereitet |
| Shellper-Ergebnisse 98,0 / 96,7 / 95,9 % | EXTERN BELEGT, Quellen widersprüchlich (GitHub-README beschreibt Qwen3-0.6B, HF-Karte und Blog LFM2.5-350M; Trainingsrezept, Hardware, Testsatzgröße nicht veröffentlicht; Repository ohne Lizenz) | Recherche 09.12.2026 |

## Referenz B: FunctionGemma 270M

| Aussage | Status | Beleg |
|---|---|---|
| Original gesperrt (`gated: manual`), Gemma-Bedingungen; Fine-Tuning-Anleitung mit TRL (lr 5e-5, 8 Epochen, Batch 4, max_length 512) | EXTERN BELEGT | Hugging-Face-API, Google-Dokumentation |
| 58 % → 85 % auf Mobile Actions nach Feinabstimmung; 125,9 tok/s Decode auf Samsung S25 Ultra (LiteRT) | EXTERN BELEGT | Modellkarte |
| Lauf mit llama.cpp | NICHT REPRODUZIERT | Blocker: Lizenzbestätigung bei Google ist Sache des Eigentümers; Drittanbieter-GGUF (unsloth `1de0f7fc…`) wäre ungated, die Gemma-Bedingungen gelten trotzdem; kein eigener Parser in llama.cpp (Format nur über Grammatik und Prompt) |

## Referenz C: E2B-AVX2-Engine (`dayaswaroopchavali/gemma4-e2b-laptop-cpu`, Commit `cbb49efe`)

| Aussage | Status | Beleg |
|---|---|---|
| 36,6 tok/s im Mittel auf Ryzen 7 7730U gegen 23,6 mit Ollama (8 Prompts, ein Gerät, Prompts privat, drei Commits einer Person) | EXTERN BELEGT, Gewicht des Belegs gering | README, RESULTS.md |
| Besonderheiten: AVX2-INT4-Kernel, int8-Decode (verlustbehaftet an Beinahe-Gleichstand-Tokens), Kopf-Screen (Argmax exakt), MTP-Drafter, Prompt-Lookup, Split-KV, Mehrfach-Prefix-Cache; kein Tool-Calling, nur Greedy | EXTERN BELEGT | Quelltext und METHOD.md |
| Bau und Messung auf einer Cloud-VM | NICHT REPRODUZIERT (Ursache eingegrenzt) | Lauf 48400951083: der eigene Benchmark hing über 100 Minuten, Ursache: die Kernliste `0,2,…,14` der Autoren (8 Kerne) existiert auf 4 vCPU nicht; zusätzlich fehlte `jinja2` in der Anleitung. Wiederholung Lauf 48488209527 (AMD EPYC 9V45, 2 echte Kerne, Kernliste `0,1`, Abweichung vermerkt): Bau und Lauf gelingen, aber nur 0,36 und 0,41 tok/s Decode bei 25,7 s Prefill für 149 Tokens, rund 65-mal langsamer als llama.cpp auf derselben VM (26,1 bis 27,1 tok/s mit 2 Threads). Die Rate passt zum Lesen der 8,3 GB großen, nur eingeblendeten Gewichtsdatei von der Platte (0,4 tok/s × 1,4 GB ≈ 0,6 GB/s): Seitencache der 16-GB-VM reicht nicht (HYPOTHESE, nicht mit Zählern belegt). Für den Vergleich ungeeignet; ein Vergleich braucht Hardware mit 16 GB freiem Seitencache oder `ENGINE_MLOCK=1` |
| llama.cpp auf derselben VM (EPYC 9V45): offizielle Q4_0 und eigene Datei, 1 / 2 / 4 Threads | LOKAL REPRODUZIERT | Lauf 48488209527: 18,5 / 27,1 / 26,5 und 18,6 / 27,1 / 25,2 tok/s: gleich schnell, Plateau ab 2 Threads (2 echte Kerne) |
| Lizenz Code MIT; Gewichte Apache-2.0 laut Hugging Face (README spricht von Gemma-Bedingungen) | EXTERN BELEGT, Widerspruch | API, README |

## Referenz D: bitnet.cpp und T-MAC

| Aussage | Status | Beleg |
|---|---|---|
| bitnet.cpp (Commit `0b341e58`, MIT) mit BitNet-b1.58-2B-4T (i2_s, 1,1 GiB, MIT): 10,0 / 18,7 / 21,5 tok/s Decode bei 1 / 2 / 4 Threads auf Xeon 6975P-C (2 echte Kerne) | LOKAL REPRODUZIERT | Lauf 48402050005, `ref-bitnet.yml` |
| Einordnung: je Thread rund 1,3- bis 1,6-mal schneller als unser E2B auf gleicher CPU-Sorte, aber anderes Modell mit weniger Bytes (1,1 gegen 1,41 GB je Token); effektive Bandbreite um 24 GB/s, also ebenfalls nahe an der VM-Grenze | LOKAL REPRODUZIERT, Folgerung HYPOTHESE | dieselbe Messung, Phase 1 |
| T-MAC: 48 tok/s mit 3B-BitNet auf vier Kernen eines Surface Laptop 7 | EXTERN BELEGT (Satz und Abbildung, keine Tabelle); auf x86 warnt die README selbst vor ausbleibendem Gewinn | README |
| T-MAC-Lauf | NICHT REPRODUZIERT | Blocker: TVM-Bau unter Python 3.8, andere Modelle (BitNet 3B, GPTQ), x86-Nutzen nicht belegt |

## Referenz E: LiteRT-LM (Commit `e6105845`, Paket `litert-lm` 0.20.1, Apache-2.0; Modell `litert-community/gemma-4-E2B-it-litert-lm`, Revision `2e12bfd8…`, Apache-2.0, nicht gesperrt)

| Aussage | Status | Beleg |
|---|---|---|
| Decode E2B auf CPU: Android S26 Ultra 46,9, M4 Max 41,6, Lunar Lake 29,8 tok/s; keine Linux-x86-Zeile | EXTERN BELEGT | Modellkarte |
| Auf derselben VM gegen llama.cpp, 4 Threads: LiteRT-LM 28,0 gegen 17,9 (Xeon 6975P-C), 17,5 gegen 14,1 (Xeon 8370C), 40,3 bis 41,8 gegen 24,5 (EPYC 9V45), 28,3 gegen 22,3 (Neoverse V3) tok/s | LOKAL REPRODUZIERT | Lauf 48403398142, `same-vm-engines.yml`, Artefakte `same-vm-*` |
| Prefill: LiteRT-LM schneller auf drei von vier VMs (Faktor 1,5 bis 2), llama.cpp auf dem Xeon 6975P-C | LOKAL REPRODUZIERT | dieselbe Messung |
| Spekulative Dekodierung der CLI: im Benchmark mit synthetischen Tokens 11,3 gegen 28,4 tok/s (aus) | LOKAL REPRODUZIERT; als Aussage über echte Texte ungeeignet | Lauf 48402416327 |
| Qualität als Schreib-Engine (Routing und Extraktion bleiben auf llama.cpp): clean 30/30, human 56/57, dach 10/10, lab 159/160, keine kritischen Fehler; ein früherer Aufbau ohne `--reasoning off` auf dem Routing-Server verfälschte die Extraktion | LOKAL REPRODUZIERT | Läufe 48409321522, 48411612323, 48416116816, `litert-writer.yml` |
| Einschränkungen: keine Grammatik, keine Schemaerzwingung, keine Löschung des Prompt-Zustands (`cache_isolation: not_assured`), anderer Container als die eigene Datei | Befund | `vyvy_core/llm.py` (`OpenAiServer`) |

## Referenz F: Messverfahren

Der Standardbefehl für den CPU-Decode, `llama-bench -ngl 0 -p 0 -n 128 -t 1,2,4 -r 5 -o json`, ist im gepinnten Commit `8387d233` geprüft (Parameter `-r`, `-t`-Listen, `-o json`, `--repack` vorhanden) und läuft in `phase1-baseline.yml` und `same-vm-engines.yml`. Prefill, Decode, akzeptierte spekulative Tokens und Mehrfachdurchsatz werden getrennt geführt (`tools/benchmark/schema.py`); es wird nichts über Anfragen summiert.

## Verworfene oder zurückgestellte Ansätze (mit Messung)

- **ik_llama.cpp als Erzeugungshebel:** E4B ABBA: −5,8 / −12,1 / +3,6 % bei 1 / 2 / 4 Threads, Prefill +25 bis +30 % (Lauf 48366504586, LOKAL REPRODUZIERT). Für lange Prompts offen.
- **Spekulation mit llama.cpp auf 2 echten Kernen:** E4B mtp1 −3 % bei 84 % Annahme (Lauf 48366531587). Auf Bandbreitenbegrenzung mit mindestens 6 echten Kernen nicht prüfbar (HYPOTHESE: dort hilft sie), nicht ausgeschlossen.
