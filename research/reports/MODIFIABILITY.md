| Kriterium | qwen3.5-4b | nemotron-3.5-bolt-e2b | gemma-4-e2b-qat | ternary-bonsai-2-4b | ternary-bonsai-2-9b | minicpm5-2b | granite-4.2-3b |
|---|---|---|---|---|---|---|---|
| unquantisierte Originalgewichte | ja | ja | ja | teilweise | teilweise | ja | ja |
| vollständige Tensorstruktur | ja | ja | ja | ja | ja | ja | ja |
| Modellkonfiguration | ja | ja | ja | ja | ja | ja | ja |
| Tokenizer und Vokabular | ja | ja | ja | ja | ja | ja | ja |
| Architekturimplementierung (Bibliothek) | ja | ja | ja | ja | ja | ja | ja |
| Architektur in der Laufzeit | ja | ja | ja | ja | ja | ja | ja |
| Trainingsunterstützung | ja | ja | ja | ja | ja | ja | ja |
| Exportierbarkeit | ja | ja | ja | ja | ja | ja | ja |
| eigene GGUF-Konvertierung | ja | ja | ja | teilweise | teilweise | ja | ja |
| eigene Quantisierung | ja | ja | ja | teilweise | teilweise | ja | ja |
| kommerzielle Modifikationsrechte | ja | ja | ja | ja | ja | ja | ja |
| kommerzielle Weitervertriebsrechte | ja | ja | ja | ja | ja | ja | ja |
| Abhängigkeiten und Drittlizenzen | teilweise | teilweise | teilweise | teilweise | teilweise | unbelegt | teilweise |
| lokale Inferenz ohne Herstellerdienste | ja | ja | ja | ja | ja | ja | ja |
| Reproduzierbarkeit der herstellerseitigen Ableitung | - | - | - | nein | nein | - | - |
| Trainings- und Recovery-Verfahren für die abgeleiteten Gewichte | - | - | - | teilweise | teilweise | - | - |

#### qwen3.5-4b (Original Qwen/Qwen3.5-4B@851bf6e806ef, Lizenz laut Karte: apache-2.0)

- **unquantisierte Originalgewichte: ja** – model.safetensors-00001-of-00002.safetensors, model.safetensors-00002-of-00002.safetensors (bfloat16) bei Qwen/Qwen3.5-4B@851bf6e806ef
- **vollständige Tensorstruktur: ja** – Safetensors-Dateien mit Index oder als Einzeldatei
- **Modellkonfiguration: ja** – config.json
- **Tokenizer und Vokabular: ja** – tokenizer.json, tokenizer_config.json, vocab.json
- **Architekturimplementierung (Bibliothek): ja** – Klasse Qwen3_5ForConditionalGeneration in der Transformers-Bibliothek (kein Modellcode aus dem Repository)
- **Architektur in der Laufzeit: ja** – GGUF-Architektur 'qwen35' in src/llama-arch.cpp von PrismML-Eng/llama.cpp@ba8becbe83fc
- **Trainingsunterstützung: ja** – Transformers-Klasse mit Originalgewichten: SFT, LoRA und volles Fine-Tuning sind technisch möglich, hier NICHT erprobt (Speicherbedarf vor dem Lauf prüfen)
- **Exportierbarkeit: ja** – Qwen3_5ForConditionalGeneration ist im Konverter PrismML-Eng/llama.cpp@ba8becbe83fc registriert
- **eigene GGUF-Konvertierung: ja** – Konverter, Originalgewichte und Laufzeit passen zusammen
- **eigene Quantisierung: ja** – llama-quantize arbeitet auf der eigenen F16/BF16-GGUF-Datei (Tensortypen, Wichtungsmatrix, Per-Tensor-Überschreibungen); setzt die Umwandlung voraus
- **kommerzielle Modifikationsrechte: ja** – Apache License 2.0: Nutzung ja, Änderung ja; Bedingungen: Lizenztext und NOTICE beilegen; Änderungen kenntlich machen; Patentklage beendet die Rechte
- **kommerzielle Weitervertriebsrechte: ja** – Weitergabe: ja
- **Abhängigkeiten und Drittlizenzen: teilweise** – Basismodell-Kette laut Karte: ['Qwen/Qwen3.5-4B-Base']. Die Lizenzen dieser Vorstufen sind NICHT einzeln geprüft und gelten für die Weitergabe mit; Abhängigkeiten der Laufzeit (llama.cpp MIT, Compiler, Systembibliotheken) stehen im Modellmanifest
- **lokale Inferenz ohne Herstellerdienste: ja** – Gewichte ohne Anmeldung ladbar, Laufzeit mit festem Commit, kein Hersteller-Dienst nötig
- **Ursprungstraining:** Trainingsdaten und Rezept des Ursprungstrainings sind nicht belegt; offene Gewichte sind keine reproduzierbare Ursprungsausbildung
- **Fehlende Artefakte (ausdrücklich):**
  - Trainingsdaten des Ursprungstrainings (Rohdaten, Auswahl, Menge): nicht im Repository; die Karte nennt keine
  - Trainingsrezept und Trainingscode des Ursprungstrainings (Hyperparameter, Schedule, Mischung): nicht im Repository
  - Zwischen-Checkpoints und Optimiererzustände: nicht im Repository
  - generation_config.json (empfohlene Sampling-Parameter): fehlt
  - Basisgewichte vor dem Nachtraining: unter dem genannten Namen nicht auffindbar

#### nemotron-3.5-bolt-e2b (Original nvidia/NVIDIA-Nemotron-3.5-Bolt-E2B-BF16@a72c56a64fbf, Lizenz laut Karte: openmdw-1.1)

- **unquantisierte Originalgewichte: ja** – model-00001-of-00001.safetensors, model-frozen-shared-kv.safetensors (bfloat16) bei nvidia/NVIDIA-Nemotron-3.5-Bolt-E2B-BF16@a72c56a64fbf
- **vollständige Tensorstruktur: ja** – Safetensors-Dateien mit Index oder als Einzeldatei
- **Modellkonfiguration: ja** – config.json
- **Tokenizer und Vokabular: ja** – tokenizer.json, tokenizer_config.json
- **Architekturimplementierung (Bibliothek): ja** – Klasse Gemma4ForConditionalGeneration in der Transformers-Bibliothek (kein Modellcode aus dem Repository)
- **Architektur in der Laufzeit: ja** – GGUF-Architektur 'gemma4' in src/llama-arch.cpp von ggml-org/llama.cpp@8387d233a5c1
- **Trainingsunterstützung: ja** – Transformers-Klasse mit Originalgewichten: SFT, LoRA und volles Fine-Tuning sind technisch möglich, hier NICHT erprobt (Speicherbedarf vor dem Lauf prüfen)
- **Exportierbarkeit: ja** – Gemma4ForConditionalGeneration ist im Konverter ggml-org/llama.cpp@8387d233a5c1 registriert
- **eigene GGUF-Konvertierung: ja** – Konverter, Originalgewichte und Laufzeit passen zusammen
- **eigene Quantisierung: ja** – llama-quantize arbeitet auf der eigenen F16/BF16-GGUF-Datei (Tensortypen, Wichtungsmatrix, Per-Tensor-Überschreibungen); setzt die Umwandlung voraus
- **kommerzielle Modifikationsrechte: ja** – OpenMDW License Agreement 1.1: Nutzung ja, Änderung ja; Bedingungen: Lizenztext und Herkunftsvermerke bei jeder Weitergabe beilegen; Patent- oder Urheberrechtsklage gegen Dritte wegen der Modellmaterialien beendet die Rechte (außer als Antwort auf eine Klage gegen einen selbst); keine Beschränkung für Ausgaben des Modells
- **kommerzielle Weitervertriebsrechte: ja** – Weitergabe: ja
- **Abhängigkeiten und Drittlizenzen: teilweise** – Basismodell-Kette laut Karte: google/gemma-4-E2B-it. Die Lizenzen dieser Vorstufen sind NICHT einzeln geprüft und gelten für die Weitergabe mit; Abhängigkeiten der Laufzeit (llama.cpp MIT, Compiler, Systembibliotheken) stehen im Modellmanifest
- **lokale Inferenz ohne Herstellerdienste: ja** – Gewichte ohne Anmeldung ladbar, Laufzeit mit festem Commit, kein Hersteller-Dienst nötig
- **Ursprungstraining:** Datensätze werden genannt (Auswahl, Menge und Rezept des Ursprungstrainings sind damit nicht belegt)
- **Fehlende Artefakte (ausdrücklich):**
  - Trainingsdaten des Ursprungstrainings (Rohdaten, Auswahl, Menge): nicht im Repository; die Karte nennt Datensätze: nvidia/nemotron-post-training-datasets, nvidia/nemotron-pre-training-datasets
  - Trainingsrezept und Trainingscode des Ursprungstrainings (Hyperparameter, Schedule, Mischung): nicht im Repository
  - Zwischen-Checkpoints und Optimiererzustände: nicht im Repository
  - Basisgewichte vor dem Nachtraining: unter dem genannten Basismodell veröffentlicht (Revision nicht aufgenommen)

#### gemma-4-e2b-qat (Original google/gemma-4-E2B-it-qat-q4_0-unquantized@6befbaca7398, Lizenz laut Karte: apache-2.0)

- **unquantisierte Originalgewichte: ja** – model.safetensors (bfloat16) bei google/gemma-4-E2B-it-qat-q4_0-unquantized@6befbaca7398
- **vollständige Tensorstruktur: ja** – Safetensors-Dateien mit Index oder als Einzeldatei
- **Modellkonfiguration: ja** – config.json
- **Tokenizer und Vokabular: ja** – tokenizer.json, tokenizer_config.json
- **Architekturimplementierung (Bibliothek): ja** – Klasse Gemma4ForConditionalGeneration in der Transformers-Bibliothek (kein Modellcode aus dem Repository)
- **Architektur in der Laufzeit: ja** – GGUF-Architektur 'gemma4' in src/llama-arch.cpp von ggml-org/llama.cpp@8387d233a5c1
- **Trainingsunterstützung: ja** – Transformers-Klasse mit Originalgewichten: SFT, LoRA und volles Fine-Tuning sind technisch möglich, hier NICHT erprobt (Speicherbedarf vor dem Lauf prüfen)
- **Exportierbarkeit: ja** – Gemma4ForConditionalGeneration ist im Konverter ggml-org/llama.cpp@8387d233a5c1 registriert
- **eigene GGUF-Konvertierung: ja** – Konverter, Originalgewichte und Laufzeit passen zusammen
- **eigene Quantisierung: ja** – llama-quantize arbeitet auf der eigenen F16/BF16-GGUF-Datei (Tensortypen, Wichtungsmatrix, Per-Tensor-Überschreibungen); setzt die Umwandlung voraus
- **kommerzielle Modifikationsrechte: ja** – Apache License 2.0: Nutzung ja, Änderung ja; Bedingungen: Lizenztext und NOTICE beilegen; Änderungen kenntlich machen; Patentklage beendet die Rechte
- **kommerzielle Weitervertriebsrechte: ja** – Weitergabe: ja
- **Abhängigkeiten und Drittlizenzen: teilweise** – Basismodell-Kette laut Karte: ['google/gemma-4-E2B-it']. Die Lizenzen dieser Vorstufen sind NICHT einzeln geprüft und gelten für die Weitergabe mit; Abhängigkeiten der Laufzeit (llama.cpp MIT, Compiler, Systembibliotheken) stehen im Modellmanifest
- **lokale Inferenz ohne Herstellerdienste: ja** – Gewichte ohne Anmeldung ladbar, Laufzeit mit festem Commit, kein Hersteller-Dienst nötig
- **Ursprungstraining:** Trainingsdaten und Rezept des Ursprungstrainings sind nicht belegt; offene Gewichte sind keine reproduzierbare Ursprungsausbildung
- **Fehlende Artefakte (ausdrücklich):**
  - Trainingsdaten des Ursprungstrainings (Rohdaten, Auswahl, Menge): nicht im Repository; die Karte nennt keine
  - Trainingsrezept und Trainingscode des Ursprungstrainings (Hyperparameter, Schedule, Mischung): nicht im Repository
  - Zwischen-Checkpoints und Optimiererzustände: nicht im Repository
  - Basisgewichte vor dem Nachtraining: unter dem genannten Namen nicht auffindbar

#### ternary-bonsai-2-4b (Original Qwen/Qwen3.5-4B@851bf6e806ef, Lizenz laut Karte: apache-2.0)

- **unquantisierte Originalgewichte: teilweise** – nur die Basis (Qwen/Qwen3.5-4B) liegt unquantisiert vor; die abgeleiteten Hauptgewichte vor der Packung sind nicht veröffentlicht. model.safetensors-00001-of-00002.safetensors, model.safetensors-00002-of-00002.safetensors (bfloat16) bei Qwen/Qwen3.5-4B@851bf6e806ef
- **vollständige Tensorstruktur: ja** – Safetensors-Dateien mit Index oder als Einzeldatei
- **Modellkonfiguration: ja** – config.json
- **Tokenizer und Vokabular: ja** – tokenizer.json, tokenizer_config.json, vocab.json
- **Architekturimplementierung (Bibliothek): ja** – Klasse Qwen3_5ForConditionalGeneration in der Transformers-Bibliothek (kein Modellcode aus dem Repository)
- **Architektur in der Laufzeit: ja** – GGUF-Architektur 'dflash' in src/llama-arch.cpp von PrismML-Eng/llama.cpp@ba8becbe83fc
- **Trainingsunterstützung: ja** – Transformers-Klasse mit Originalgewichten: SFT, LoRA und volles Fine-Tuning sind technisch möglich, hier NICHT erprobt (Speicherbedarf vor dem Lauf prüfen)
- **Exportierbarkeit: ja** – Qwen3_5ForConditionalGeneration ist im Konverter PrismML-Eng/llama.cpp@ba8becbe83fc registriert
- **eigene GGUF-Konvertierung: teilweise** – eigene Umwandlung und Standard-Quantisierung der BASIS möglich, ergibt aber NICHT die abgeleiteten Gewichte des Herstellers; deren Güte lässt sich nicht aus der Basis nachbauen
- **eigene Quantisierung: teilweise** – eigene Umwandlung und Standard-Quantisierung der BASIS möglich, ergibt aber NICHT die abgeleiteten Gewichte des Herstellers; deren Güte lässt sich nicht aus der Basis nachbauen
- **kommerzielle Modifikationsrechte: ja** – Apache License 2.0: Nutzung ja, Änderung ja; Bedingungen: Lizenztext und NOTICE beilegen; Änderungen kenntlich machen; Patentklage beendet die Rechte
- **kommerzielle Weitervertriebsrechte: ja** – Weitergabe: ja
- **Abhängigkeiten und Drittlizenzen: teilweise** – Basismodell-Kette laut Karte: ['Qwen/Qwen3.5-4B-Base']. Die Lizenzen dieser Vorstufen sind NICHT einzeln geprüft und gelten für die Weitergabe mit; Abhängigkeiten der Laufzeit (llama.cpp MIT, Compiler, Systembibliotheken) stehen im Modellmanifest
- **lokale Inferenz ohne Herstellerdienste: ja** – Gewichte ohne Anmeldung ladbar, Laufzeit mit festem Commit, kein Hersteller-Dienst nötig
- **Reproduzierbarkeit der herstellerseitigen Ableitung: nein** – Die ternären Hauptgewichte (vor der Packung) und das Verfahren der Ableitung (Hadamard-Rotation, gruppenweise Skalen, etwaiges quantisierungsbewusstes Training zur Erholung) sind nicht veröffentlicht; veröffentlicht sind nur die gepackten GGUF-Dateien, die Basis Qwen3.5 und der Quantisierer des Forks (PTQ-Typen PQ2_0, PTQ1_0, Q2_0). Eigene Reproduktion der Qualität der Ableitung ist damit nicht belegt.
- **Trainings- und Recovery-Verfahren für die abgeleiteten Gewichte: teilweise** – Eigene Verfahren (Training der Basis mit LoRA, DPO, Destillation über tools/train_preflight.py; eigene PTQ im Fork-Quantisierer) sind möglich, aber ein veröffentlichtes Erholungsverfahren (quantisierungsbewusstes Training) für diese Gewichte gibt es nicht; ein eigenes wäre ein neuer Forschungsversuch mit Hypothese und Kontrolle, nicht erprobt
- **Ursprungstraining:** Trainingsdaten und Rezept des Ursprungstrainings sind nicht belegt; offene Gewichte sind keine reproduzierbare Ursprungsausbildung
- **Fehlende Artefakte (ausdrücklich):**
  - Trainingsdaten des Ursprungstrainings (Rohdaten, Auswahl, Menge): nicht im Repository; die Karte nennt keine
  - Trainingsrezept und Trainingscode des Ursprungstrainings (Hyperparameter, Schedule, Mischung): nicht im Repository
  - Zwischen-Checkpoints und Optimiererzustände: nicht im Repository
  - generation_config.json (empfohlene Sampling-Parameter): fehlt
  - Basisgewichte vor dem Nachtraining: unter dem genannten Namen nicht auffindbar

#### ternary-bonsai-2-9b (Original Qwen/Qwen3.5-9B@c20223623576, Lizenz laut Karte: apache-2.0)

- **unquantisierte Originalgewichte: teilweise** – nur die Basis (Qwen/Qwen3.5-9B) liegt unquantisiert vor; die abgeleiteten Hauptgewichte vor der Packung sind nicht veröffentlicht. model.safetensors-00001-of-00004.safetensors, model.safetensors-00002-of-00004.safetensors, model.safetensors-00003-of-00004.safetensors, model.safetensors-00004-of-00004.safetensors (bfloat16) bei Qwen/Qwen3.5-9B@c20223623576
- **vollständige Tensorstruktur: ja** – Safetensors-Dateien mit Index oder als Einzeldatei
- **Modellkonfiguration: ja** – config.json
- **Tokenizer und Vokabular: ja** – tokenizer.json, tokenizer_config.json, vocab.json
- **Architekturimplementierung (Bibliothek): ja** – Klasse Qwen3_5ForConditionalGeneration in der Transformers-Bibliothek (kein Modellcode aus dem Repository)
- **Architektur in der Laufzeit: ja** – GGUF-Architektur 'dflash' in src/llama-arch.cpp von PrismML-Eng/llama.cpp@ba8becbe83fc
- **Trainingsunterstützung: ja** – Transformers-Klasse mit Originalgewichten: SFT, LoRA und volles Fine-Tuning sind technisch möglich, hier NICHT erprobt (Speicherbedarf vor dem Lauf prüfen)
- **Exportierbarkeit: ja** – Qwen3_5ForConditionalGeneration ist im Konverter PrismML-Eng/llama.cpp@ba8becbe83fc registriert
- **eigene GGUF-Konvertierung: teilweise** – eigene Umwandlung und Standard-Quantisierung der BASIS möglich, ergibt aber NICHT die abgeleiteten Gewichte des Herstellers; deren Güte lässt sich nicht aus der Basis nachbauen
- **eigene Quantisierung: teilweise** – eigene Umwandlung und Standard-Quantisierung der BASIS möglich, ergibt aber NICHT die abgeleiteten Gewichte des Herstellers; deren Güte lässt sich nicht aus der Basis nachbauen
- **kommerzielle Modifikationsrechte: ja** – Apache License 2.0: Nutzung ja, Änderung ja; Bedingungen: Lizenztext und NOTICE beilegen; Änderungen kenntlich machen; Patentklage beendet die Rechte
- **kommerzielle Weitervertriebsrechte: ja** – Weitergabe: ja
- **Abhängigkeiten und Drittlizenzen: teilweise** – Basismodell-Kette laut Karte: ['Qwen/Qwen3.5-9B-Base']. Die Lizenzen dieser Vorstufen sind NICHT einzeln geprüft und gelten für die Weitergabe mit; Abhängigkeiten der Laufzeit (llama.cpp MIT, Compiler, Systembibliotheken) stehen im Modellmanifest
- **lokale Inferenz ohne Herstellerdienste: ja** – Gewichte ohne Anmeldung ladbar, Laufzeit mit festem Commit, kein Hersteller-Dienst nötig
- **Reproduzierbarkeit der herstellerseitigen Ableitung: nein** – Die ternären Hauptgewichte (vor der Packung) und das Verfahren der Ableitung (Hadamard-Rotation, gruppenweise Skalen, etwaiges quantisierungsbewusstes Training zur Erholung) sind nicht veröffentlicht; veröffentlicht sind nur die gepackten GGUF-Dateien, die Basis Qwen3.5 und der Quantisierer des Forks (PTQ-Typen PQ2_0, PTQ1_0, Q2_0). Eigene Reproduktion der Qualität der Ableitung ist damit nicht belegt.
- **Trainings- und Recovery-Verfahren für die abgeleiteten Gewichte: teilweise** – Eigene Verfahren (Training der Basis mit LoRA, DPO, Destillation über tools/train_preflight.py; eigene PTQ im Fork-Quantisierer) sind möglich, aber ein veröffentlichtes Erholungsverfahren (quantisierungsbewusstes Training) für diese Gewichte gibt es nicht; ein eigenes wäre ein neuer Forschungsversuch mit Hypothese und Kontrolle, nicht erprobt
- **Ursprungstraining:** Trainingsdaten und Rezept des Ursprungstrainings sind nicht belegt; offene Gewichte sind keine reproduzierbare Ursprungsausbildung
- **Fehlende Artefakte (ausdrücklich):**
  - Trainingsdaten des Ursprungstrainings (Rohdaten, Auswahl, Menge): nicht im Repository; die Karte nennt keine
  - Trainingsrezept und Trainingscode des Ursprungstrainings (Hyperparameter, Schedule, Mischung): nicht im Repository
  - Zwischen-Checkpoints und Optimiererzustände: nicht im Repository
  - generation_config.json (empfohlene Sampling-Parameter): fehlt
  - Basisgewichte vor dem Nachtraining: unter dem genannten Namen nicht auffindbar

#### minicpm5-2b (Original openbmb/MiniCPM5-2B@42433e90dad9, Lizenz laut Karte: apache-2.0)

- **unquantisierte Originalgewichte: ja** – model-00000-of-00001.safetensors (bfloat16) bei openbmb/MiniCPM5-2B@42433e90dad9
- **vollständige Tensorstruktur: ja** – Safetensors-Dateien mit Index oder als Einzeldatei
- **Modellkonfiguration: ja** – config.json
- **Tokenizer und Vokabular: ja** – tokenizer.json, tokenizer_config.json
- **Architekturimplementierung (Bibliothek): ja** – Klasse LlamaForCausalLM in der Transformers-Bibliothek (kein Modellcode aus dem Repository)
- **Architektur in der Laufzeit: ja** – GGUF-Architektur 'llama' in src/llama-arch.cpp von ggml-org/llama.cpp@8387d233a5c1
- **Trainingsunterstützung: ja** – Transformers-Klasse mit Originalgewichten: SFT, LoRA und volles Fine-Tuning sind technisch möglich, hier NICHT erprobt (Speicherbedarf vor dem Lauf prüfen)
- **Exportierbarkeit: ja** – LlamaForCausalLM ist im Konverter ggml-org/llama.cpp@8387d233a5c1 registriert
- **eigene GGUF-Konvertierung: ja** – Konverter, Originalgewichte und Laufzeit passen zusammen
- **eigene Quantisierung: ja** – llama-quantize arbeitet auf der eigenen F16/BF16-GGUF-Datei (Tensortypen, Wichtungsmatrix, Per-Tensor-Überschreibungen); setzt die Umwandlung voraus
- **kommerzielle Modifikationsrechte: ja** – Apache License 2.0: Nutzung ja, Änderung ja; Bedingungen: Lizenztext und NOTICE beilegen; Änderungen kenntlich machen; Patentklage beendet die Rechte
- **kommerzielle Weitervertriebsrechte: ja** – Weitergabe: ja
- **Abhängigkeiten und Drittlizenzen: unbelegt** – Karte nennt kein Basismodell; Vorstufen und Drittlizenzen unbelegt
- **lokale Inferenz ohne Herstellerdienste: ja** – Gewichte ohne Anmeldung ladbar, Laufzeit mit festem Commit, kein Hersteller-Dienst nötig
- **Ursprungstraining:** Datensätze werden genannt (Auswahl, Menge und Rezept des Ursprungstrainings sind damit nicht belegt)
- **Fehlende Artefakte (ausdrücklich):**
  - Trainingsdaten des Ursprungstrainings (Rohdaten, Auswahl, Menge): nicht im Repository; die Karte nennt Datensätze: openbmb/Ultra-FineWeb, openbmb/UltraX-Preview, openbmb/Ultra-FineWeb-L3, openbmb/UltraData-Math, openbmb/UltraData-Code, openbmb/UltraData-SFT-2605, openbmb/UltraData-SFT-Agent-2609, openbmb/UltraData-RL-2609
  - Trainingsrezept und Trainingscode des Ursprungstrainings (Hyperparameter, Schedule, Mischung): nicht im Repository
  - Zwischen-Checkpoints und Optimiererzustände: nicht im Repository
  - Basisgewichte vor dem Nachtraining: kein Basismodell genannt oder nicht prüfbar

#### granite-4.2-3b (Original ibm-granite/granite-4.2-3b@4e9c275e232f, Lizenz laut Karte: apache-2.0)

- **unquantisierte Originalgewichte: ja** – model-00001-of-00002.safetensors, model-00002-of-00002.safetensors (bfloat16) bei ibm-granite/granite-4.2-3b@4e9c275e232f
- **vollständige Tensorstruktur: ja** – Safetensors-Dateien mit Index oder als Einzeldatei
- **Modellkonfiguration: ja** – config.json
- **Tokenizer und Vokabular: ja** – tokenizer.json, tokenizer_config.json, vocab.json
- **Architekturimplementierung (Bibliothek): ja** – Klasse GraniteForCausalLM in der Transformers-Bibliothek (kein Modellcode aus dem Repository)
- **Architektur in der Laufzeit: ja** – GGUF-Architektur 'granite' in src/llama-arch.cpp von ggml-org/llama.cpp@8387d233a5c1
- **Trainingsunterstützung: ja** – Transformers-Klasse mit Originalgewichten: SFT, LoRA und volles Fine-Tuning sind technisch möglich, hier NICHT erprobt (Speicherbedarf vor dem Lauf prüfen)
- **Exportierbarkeit: ja** – GraniteForCausalLM ist im Konverter ggml-org/llama.cpp@8387d233a5c1 registriert
- **eigene GGUF-Konvertierung: ja** – Konverter, Originalgewichte und Laufzeit passen zusammen
- **eigene Quantisierung: ja** – llama-quantize arbeitet auf der eigenen F16/BF16-GGUF-Datei (Tensortypen, Wichtungsmatrix, Per-Tensor-Überschreibungen); setzt die Umwandlung voraus
- **kommerzielle Modifikationsrechte: ja** – Apache License 2.0: Nutzung ja, Änderung ja; Bedingungen: Lizenztext und NOTICE beilegen; Änderungen kenntlich machen; Patentklage beendet die Rechte
- **kommerzielle Weitervertriebsrechte: ja** – Weitergabe: ja
- **Abhängigkeiten und Drittlizenzen: teilweise** – Basismodell-Kette laut Karte: ['ibm-granite/granite-4.1-3b-base']. Die Lizenzen dieser Vorstufen sind NICHT einzeln geprüft und gelten für die Weitergabe mit; Abhängigkeiten der Laufzeit (llama.cpp MIT, Compiler, Systembibliotheken) stehen im Modellmanifest
- **lokale Inferenz ohne Herstellerdienste: ja** – Gewichte ohne Anmeldung ladbar, Laufzeit mit festem Commit, kein Hersteller-Dienst nötig
- **Ursprungstraining:** Trainingsdaten und Rezept des Ursprungstrainings sind nicht belegt; offene Gewichte sind keine reproduzierbare Ursprungsausbildung
- **Fehlende Artefakte (ausdrücklich):**
  - Trainingsdaten des Ursprungstrainings (Rohdaten, Auswahl, Menge): nicht im Repository; die Karte nennt keine
  - Trainingsrezept und Trainingscode des Ursprungstrainings (Hyperparameter, Schedule, Mischung): nicht im Repository
  - Zwischen-Checkpoints und Optimiererzustände: nicht im Repository
  - Basisgewichte vor dem Nachtraining: unter dem genannten Namen nicht auffindbar

