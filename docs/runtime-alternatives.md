# Rechenkerne: Alternativen zu Strata und die Frage Eigenbau

Stand 07.12.2026. Alle Angaben zu Lizenz und Aktivität am 07.12.2026 auf GitHub gelesen; Leistungsaussagen stehen hier nicht, sie werden gemessen (`.github/workflows/runtime-compare.yml`).

## Befund zu Strata

Die Engine hat zwar Code für die Qwen3.5-Architektur, aber für große Mixture-of-Experts-Modelle (Expertenspeicher, `hybrid_fit`, `expert_info`). Der Name Qwen3.5-4B kommt im Repository nicht vor, die dokumentierte Hardware ist durchweg Grafikkarte oder Apple Silicon. Für Edge (Bürorechner ohne Grafikkarte) ist es ungeeignet. Es bleibt in der Runtime-Verwaltung als zurückgestellter Kandidat (`parked`): nie automatisch gewählt, nicht in der Auswertung, solange keine Machbarkeitsmessung einen Produktvorteil zeigt.

## Alternativen

| Kandidat | Lizenz | Befund | Rolle |
|---|---|---|---|
| llama.cpp mit seinen ggml-Rechenkernen | MIT | enthält die Kerne CPU, BLAS, ZenDNN (AMD), Vulkan (integrierte und andere Grafik), OpenVINO (Intel CPU, Grafik, NPU), SYCL, CUDA, HIP, Metal, OpenCL, WebGPU, Hexagon; gleiche GGUF-Datei, gleiche Schnittstelle | Standard und Rückfall; die breiteste Hardware-Abdeckung ohne zweite Engine |
| ik_llama.cpp | MIT | Fork mit zusätzlichen CPU-Kernen und Quantisierungen, heute aktualisiert | CPU-Geschwindigkeitskandidat, gleiche Schnittstelle; nur Standard-GGUF-Typen des Pakets zählen |
| OpenVINO GenAI | Apache-2.0 | eigene Laufzeit für Intel; der Weg über den OpenVINO-Kern von llama.cpp vermeidet ein zweites Format | über llama.cpp prüfen, nicht als eigene Engine |
| MLC LLM | Apache-2.0 | Compiler-basiert, GPU-lastig, eigenes Modellformat | zurückgestellt |
| Ollama | MIT | verwaltet und startet llama.cpp, kein eigener Rechenkern | nicht nötig |
| BitNet.cpp | MIT | nur für 1-Bit-Modelle dieser Familie | nicht für Qwen3.5 |
| llamafile | Lizenz nicht eindeutig angegeben | Verpackung um llama.cpp | zurückgestellt, Lizenz ungeklärt |

## Eigenbau, lizenz- und anbieterfrei

Eine eigene Inferenz-Engine von Grund auf ist bis zum Q1-Termin kein realistischer Weg: Format, Kerne für jede Quantisierung, die hybride Qwen3.5-Architektur, Sampling, Server und Pflege sind Jahre an Arbeit, und das Ergebnis müsste die Messlatte der vorhandenen Kerne erst erreichen. Unabhängigkeit erreicht man anders:

- Alles Eingesetzte ist MIT oder Apache-2.0 und offen; das Modellformat GGUF ist offen.
- Der Quelltext wird aus festem Commit gebaut und als Archiv mit Prüfsumme in der eigenen privaten Ablage gespiegelt; Vyvy hängt damit an keinem laufenden Anbieter.
- Eigen sind: die Quantisierungs-Pipeline, die Importance-Matrix, die Abnahme und, wo eine Messung einen Engpass zeigt, einzelne Kerne als Patch (der geprüfte ternäre AVX2-Kern liegt vor). Das ist Eigenbau der heißen Stellen, nicht der Engine.
- Die Engine von Vyvy hängt nur an der OpenAI-kompatiblen Schnittstelle; jeder Kern ist austauschbar (`vyvy_core/runtime_manager.py`).
