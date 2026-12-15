# Kandidaten für Audio, Vision und Einbettungen (Stand 15.12.2026, Prüfung der Metadaten, nichts übernommen)

Zweck: eine Liste kompakter, kostenlos nutzbarer Modelle, die die fehlenden Hilfsdienste des Produkts abdecken könnten. **Nichts davon ist in die eingefrorene Produktlinie übernommen; jede Übernahme braucht die Zustimmung des Eigentümers.** Quelle der Angaben: die Metadaten der Modellseiten bei Hugging Face (Lizenzfeld, Parameterzahl in Safetensors, Sperrkennzeichen), gelesen am 15.12.2026. Die Lizenzspalte ist die **Eigenlesart des Metadatenfelds, keine Rechtsprüfung**; „gesperrt“ bedeutet, dass die Seite vor dem Abruf eine Zustimmung verlangt (Zugang durch den Eigentümer nötig). Messwerte (Speicher, Tempo, deutsche Qualität) stehen nur dort, wo sie in einem Lauf gemessen sind; sonst UNBELEGT.

## Audio (Spracherkennung)

| Modell | Lizenz laut Metadaten | gesperrt | Parameter (Safetensors) | Deutsch/mehrsprachig vermerkt | Revision |
|---|---|---|---:|---|---|
| `openai/whisper-small` | apache-2.0 | nein | 242 Mio. | de | 973afd24 |
| `openai/whisper-large-v3-turbo` | mit | nein | 809 Mio. | de | 41f01f3f |
| `ggerganov/whisper.cpp` | mit | nein | UNBELEGT | nicht vermerkt | 5359861c |
| `primeline/whisper-large-v3-turbo-german` | apache-2.0 | nein | 809 Mio. | de | 9e7012da |
| `nvidia/canary-1b-flash` | cc-by-4.0 | nein | 811 Mio. | de | 2b6e4d2d |
| `nvidia/parakeet-tdt-0.6b-v3` | cc-by-4.0 | nein | 627 Mio. | de | 541d1f99 |
| `alphacep/vosk-model-de-0.21` | nicht abrufbar (401) | – | UNBELEGT | nicht vermerkt |  |
| `kyutai/stt-1b-en_fr` | cc-by-4.0 | nein | 989 Mio. | nicht vermerkt | 1c34c6b4 |
| `CohereLabs/cohere-transcribe-03-2026` | apache-2.0 | ja | 2066 Mio. | de | 938b61f3 |

## Vision (Bild)

| Modell | Lizenz laut Metadaten | gesperrt | Parameter (Safetensors) | Deutsch/mehrsprachig vermerkt | Revision |
|---|---|---|---:|---|---|
| `HuggingFaceTB/SmolVLM2-500M-Video-Instruct` | apache-2.0 | nein | 507 Mio. | nicht vermerkt | 4cde9d20 |
| `HuggingFaceTB/SmolVLM-256M-Instruct` | apache-2.0 | nein | 256 Mio. | nicht vermerkt | d039ab0d |
| `microsoft/Florence-2-base` | mit | nein | 232 Mio. | nicht vermerkt | 5ca5edf5 |
| `vikhyatk/moondream2` | apache-2.0 | nein | 1927 Mio. | nicht vermerkt | 5d6c926f |
| `ibm-granite/granite-vision-3.2-2b` | apache-2.0 | nein | 2975 Mio. | nicht vermerkt | ec894191 |
| `Qwen/Qwen2.5-VL-3B-Instruct` | ? | nein | 3755 Mio. | nicht vermerkt | 66285546 |
| `openbmb/MiniCPM-V-2_6` | ? | ja | 8099 Mio. | multilingual | 6c04d9e3 |
| `google/gemma-4-E2B-it` | apache-2.0 | nein | 5123 Mio. | nicht vermerkt | 4adf1574 |
| `google/paligemma2-3b-pt-224` | gemma | ja | 3032 Mio. | nicht vermerkt | 96eeb174 |

## Einbettungen

| Modell | Lizenz laut Metadaten | gesperrt | Parameter (Safetensors) | Deutsch/mehrsprachig vermerkt | Revision |
|---|---|---|---:|---|---|
| `intfloat/multilingual-e5-small` | mit | nein | 118 Mio. | multilingual, de | 614241f6 |
| `intfloat/multilingual-e5-base` | mit | nein | 278 Mio. | multilingual, de | d1287505 |
| `BAAI/bge-m3` | mit | nein | UNBELEGT | nicht vermerkt | 5617a9f6 |
| `google/embeddinggemma-300m` | gemma | ja | 303 Mio. | nicht vermerkt | 57c266a7 |
| `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` | apache-2.0 | nein | 118 Mio. | multilingual, de | e8f8c211 |
| `Alibaba-NLP/gte-multilingual-base` | apache-2.0 | nein | 305 Mio. | multilingual, de | 6dde5e2e |
| `jinaai/jina-embeddings-v3` | cc-by-nc-4.0 | nein | 572 Mio. | multilingual, de | ab036b02 |

## Befund: die eingefrorene Modellfamilie kann selbst Bild und Audio

`google/gemma-4-E2B-it` (Apache-2.0) ist bei Hugging Face als `any-to-any` ausgewiesen (Text, Bild, Audio). Für llama.cpp gibt es den eigenen Projektor (`mmproj`) in `ggml-org/gemma-4-E2B-it-GGUF` (Q8_0: 557 368 096 Byte, BF16: 987 MB) und in `ggml-org/gemma-4-E4B-it-GGUF` (Q8_0: 560 MB, BF16: 992 MB). Die eingefrorenen Dateien `q40-ple-q3` enthalten nur den Text; der Projektor liegt getrennt und lässt sich zusätzlich laden. Das würde für Bild und Audio **kein zweites Modell** brauchen. Offene Fragen, die die Evaluation `multimodal-eval.yml` beantwortet: arbeitet der Projektor mit der eigenen Quantisierung der Textgewichte, versteht der festgelegte Laufzeit-Commit Bild- und Audioeingabe, wie gut ist das Deutsch, und was kostet es an Speicher und Zeit. Rechnerisch (nicht gemessen): Edge 3813 MB (Clean-Suite) + 557 MB Projektor liegt über 4000 MB, Professional 6934 MB + 560 MB liegt knapp unter 8000 MB.

## Bisherige Messungen mit anderen Mitteln (Entwicklungsdaten, Cloud)

- Spracherkennung auf der CPU (whisper.cpp, Lauf 47817635127, FLEURS Deutsch, 60 Äußerungen): `base q5_1` 16,7 % Wortfehler, 202 MiB; `small q5_1` 9,5 %, 469 MiB; `small q8_0` 9,8 %, 540 MiB; `medium q5_0` 5,6 %, 1128 MiB (langsamer als Echtzeit auf dem Läufer).
- Bildlesen mit einem 4B-Textmodell samt Projektor (Lauf 47817457233): 34 von 36 Feldern richtig, aber etwa 5 GiB und 88,7 s je Bild; deshalb der schnelle Weg mit Tesseract (6 von 6 Rechnungsfeldern, 37 MB, Lauf 49570928992).
- Gesamtspeicher mit OCR und PDF neben dem geladenen Edge-Modell: Spitze 3855 MB gegen 4000 MB (Reserve 145 MB).

## Messwerte der Evaluation `multimodal-eval.yml` (15.12.2026, Cloud-VM, eingefrorene Datei aus dem Nachbau, Projektor Q8_0, Kontext 4096)

| | Edge (E2B, Lauf 49584223197) | Professional (E4B, Lauf 49584232086) |
|---|---|---|
| Serverstart mit Projektor | 3,0 s | 3,0 s |
| Speicher des Serverprozesses (PSS) | **4445 MB** (Grenze 4000 MB: zu viel) | **7400 MB** (Grenze 8000 MB, Reserve 600 MB) |
| Bild (synthetische Rechnung) | Nummer und Betrag richtig, 13,9 s | Betrag richtig, Nummer ohne Bindestrich, 27,4 s |
| Audio, drei FLEURS-Aufnahmen | Wortfehler 9,7 %, 4,3 %, 12,5 %; 3,9 bis 8,1 s | Wortfehler 3,2 %, 4,3 %, 0 %; 11 bis 23 s |

Zum Vergleich der Wechselbetrieb mit whisper.cpp small q8_0 auf Edge (Lauf 49584241487, acht Aufnahmen): Wortfehlerrate 5,8 %, Echtzeitfaktor 0,52, 539 MiB, Gesamtspitze 3796 MB (Textmodell währenddessen entladen). Entwicklungsdaten, Cloud, kleine Stichprobe (drei bis acht Aufnahmen, eine Rechnung); eine Übernahme verlangt größere Mengen und die Zustimmung des Eigentümers.

## Nächste Schritte (ohne Übernahme)

1. Ergebnisse von `multimodal-eval.yml` (Edge und Professional) eintragen.
2. Ein Kandidat je Funktion nur dann messen, wenn der eigene Projektor ausfällt: Audio `whisper small q8_0` (MIT), Bild `Florence-2-base` oder `SmolVLM2-500M` (MIT, Apache-2.0), Einbettungen `multilingual-e5-small` (MIT).
3. Bedarfsgesteuertes Laden: der `ModelHost` muss das Textmodell vor einem Hilfsmodell entladen, wenn beide nicht zusammen unter das Budget passen (gemessen mit Stand-in und echter Spracherkennung, siehe `research/DECISIONS.md`).
