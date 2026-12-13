# Gemma-Optimierungsprogramm (Direktive 14.12.2026): Modellfamilie bleibt, Produktartefakte bleiben eingefroren

Abgleich mit dem Fahrplan: **keine Abweichung in der Sache.** Gemma 4 E2B und E4B bleiben die Hauptmodelle (`core/model_registry.json`, `freeze`, bis 31.12.2026); Qwen3.5-4B bleibt Fallback; die Routerkandidaten bleiben Zusatzpfade. Die Direktive öffnet **Forschung an Ableitungen derselben Familie**, sie ändert kein eingefrorenes Produktartefakt. Drei Punkte sind abzugrenzen:

1. **Der Freeze schützt die Produktdateien, nicht die Forschung.** Neue Ableitungen (andere Quantisierung, QAT, Feinabstimmung, MTP) entstehen als getrennte, benannte Experimentdateien in der Cloud, nie unter dem Namen oder an der Stelle der eingefrorenen Datei (`q40-ple-q3`, Prüfsummen `eef9da96…` und `46257f3d…`). Ein Wechsel der Produktdatei braucht die Schwellen der Registry (`switch_criteria`: 25 % kürzere Aufgabenlaufzeit oder 20 % weniger Speicher oder höhere Büroqualität bei vergleichbaren Ressourcen, keine Verschlechterung, alle Tore) und die Freigabe des Eigentümers; das Fristende am 31.12. ist keine Freigabe. Umfangreiche Qualifikationsläufe im Freeze brauchen laut Registry eine begründete Ausnahme: diese Direktive des Eigentümers gilt als sie für **Messungen an Experimentdateien**, nicht für ihren Einsatz im Produkt.
2. **Die Bytes je Token sind nicht 0,83 GB, sondern 1,41 GB für unsere Produktdatei.** Die Zahl 0,78 bis 0,88 GB in `research/HARDWARE_ROOFLINE.md` gehört zu **Googles LiteRT-Container** (`gemma-4-E2B-it.litertlm`), nicht zu unserer GGUF-Datei. Für die eingefrorene Datei `q40-ple-q3` ist gemessen (Lauf 48396765562, `tools/benchmark/active_bytes.py`): **1,41 GB je Token** (58 % der 2,42 GB; die Nachschlagetabelle der Per-Layer-Embeddings, 1,01 GB, zählt als eine Zeile, die Ausgabeschicht liest die Einbettung voll). Mein früherer Wert (volle Dateigröße, 195 GB/s für 80 tok/s) war ebenfalls zu hoch; richtig ist die Rechnung unten.
3. **Gesamtquote.** Im Virtual-Office-Pilot (Edge, 68 Aufgaben, vor den Korrekturen) sind **54,4 % vollständig erledigt**, 5,9 % teilweise, 27,9 % ehrlich nicht unterstützt, 11,8 % falsch; „gut“ (88,2 %) schließt die ehrlichen Ablehnungen ein. Berichtet wird künftig die vollständig erledigte Quote zuerst.

## Bandbreitenmodell (berechnet, kein Benchmark)

Obergrenze = nutzbare Bandbreite ÷ gelesene Bytes je Token. Referenz Core i5-8500: 41,6 GB/s Spitze laut Hersteller (Zielhardware, **nicht gemessen**).

| Container | Bytes je Token | bei 100 % von 41,6 GB/s | bei 70 % | Erforderliche Bytes für 30 tok/s (70 %) | für 80 tok/s (100 % / 70 %) |
|---|---|---|---|---|---|
| llama.cpp, `q40-ple-q3` (Produktdatei) | 1,41 GB | 29,5 tok/s | 20,7 tok/s | ≤ 0,97 GB | ≤ 0,52 / ≤ 0,36 GB |
| LiteRT-LM, Googles Datei (kein Produktartefakt) | 0,78 bis 0,88 GB | 47 bis 53 tok/s | 33 bis 37 tok/s | | |

Folgerungen: (a) Die **30 tok/s sind mit der Produktdatei auf diesem Zielgerät rechnerisch nicht gesichert** (20,7 bei 70 % Wirkungsgrad): das Ziel braucht entweder weniger Bytes je Token (≤ 0,97 GB), einen besseren Wirkungsgrad (gemessen 58 % auf llama.cpp, 70 bis 79 % auf LiteRT) oder mehr Bandbreite. (b) **80 tok/s** brauchen ohne Mehrtokenverfahren ≤ 0,52 GB je Token bei voller Spitze, das ist rund ein Drittel der heutigen Produktdatei; mit einem Gewinn f durch Mehrtokenvorhersage gilt ≤ 0,52 · f GB. Ob irgendeine Variante das ohne Qualitätsverlust erreicht, ist offen. (c) Die Rechnung gilt nur, solange die Rate bandbreitengebunden ist; auf Hardware mit schwacher Rechenleistung (Neoverse N2: 26 % der Bandbreite) wird sie rechengebunden.

## Experimentmatrix (nur Cloud, nur getrennte Dateien, jede gegen die eingefrorene Referenz)

| Schritt | Inhalt | Bedingung | Maß |
|---|---|---|---|
| 1 Tensoranalyse | Tensoren je Klasse und Genauigkeit der beiden Produktdateien, Bytes je Token, Anteil Nachschlagetabelle | **erledigt** (E-118): E2B 1,407 GB je Token (Ausgabematrix Q6_K 330 MB = 23 %, FFN Q4_0 876 MB), **E4B 2,827 GB je Token** (höchstens 14,7 tok/s bei voller Spitze des i5-8500) | Tabellen in `tensors.json`, `active.json` |
| 2 Speicheraufteilung | die 1025 MB anonymer Speicher des Edge-Servers | **erklärt** (E-118): CPU_REPACK 999 MiB (umgepackte Q4_0-Gewichte), KV und Rechenpuffer zusammen 38 MiB; `-ctk q8_0` spart nur 17 MB. Offen: ob die Originalseiten der umgepackten Tensoren unter einer echten Speichergrenze entbehrlich sind | MB je Anteil |
| 3 Quantisierungsvarianten (`q40-ple-q2`, `q40-ple-mixed`, `q40-imatrix-ple-q3`, `q40-sensitive-q6`) | Requantisierung aus den **Originalgewichten** (`research/provenance/*unquantized*`), Rezepte in `tools/quant_recipe.py` | Experimentdateien, Pipeline `vyvy-quantize.yml` mit `keep` nur nach Entscheid des Eigentümers (Artefakte sind öffentlich, 7 Tage) | Bytes je Token, Clean, Human, Dach, Virtual Office, Safety, KL-Abstand zur Referenz |
| 4 QAT, LoRA, QLoRA | offizielle QAT-Checkpoints (die Originale der Pipeline sind bereits QAT-Gewichte `…-qat-q4_0-unquantized`), Eignung der Feinabstimmung für deutsche Büroarbeit mit Virtual-Office-Trainingswelten | **nur vorbereiten**: Datensätze, Trennung Training/Kalibrierung/Entwicklung/Abnahme, Pläne; kein Lauf außerhalb der autorisierten Grenzen; Cloud-Training kostenlos nur auf freien Läufern, daher klein | freie deutsche Textqualität getrennt von Werkzeugwahl |
| 5 Mehrtokenvorhersage | Googles Entwurfsmodelle `gemma-4-E2B/E4B-it-assistant` mit unseren Dateien | die Roofline nennt 41 MB je Entwurfsschritt; llama.cpp-Pfad: früher gemessene Annahme 84 % (E4B); Kompatibilität mit `q40-ple-q3` ungeprüft; bei freier Generierung kann MTP auf CPU langsamer sein (Herstellerhinweis) | Decode, angenommene Entwurfstoken, Prefill, RAM-Spitze, Textqualität, Safety |
| 6 Hardware | Messung auf Zielgeräten (Zeile 3 des Registers) | Geräte des Eigentümers | tok/s, Bandbreite |

Nicht geprüft (und nicht behauptet): die Messwerte der Hersteller zu LiteRT-LM auf Lunar Lake, M4, Telefonen, Raspberry Pi; die Apache-2.0-Aussage gilt laut Metadaten der Originalrevisionen, die Lizenzkette der Produktdateien bleibt offen (`research/LICENSE_CHAIN_GEMMA.md`).
