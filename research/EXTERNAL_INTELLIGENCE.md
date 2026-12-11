# Externe Erkenntnisse und Wiederverwendung (Stand 10.12.2026)

Auftrag: erst suchen, dann bauen. Entscheidungsreihenfolge: 1. unverändert integrieren, 2. konfigurieren, 3. anpassen, 4. einzelne bewährte Algorithmen übernehmen, 5. nur bei belegter Lücke selbst forschen.

**Quellenlage und Grenzen der Recherche.** Vier lesende Rechercheläufe (Subagenten) mit Web-Abruf und GitHub-API (nur lesen). Die Abrufdienste fassen Seiten über ein kleines Modell zusammen; Zeilennummern sind deshalb nicht belastbar, belegt sind Dateinamen, PR-/Issue-Nummern, Commits und Adressen. Geklont und selbst gelesen wurde kein fremder Quelltext (das Klonen war den Recherchelaufen gesperrt). Aussagen zu Quelltext sind daher **vom Subagenten gelesen, nicht von uns gegengeprüft**, wo nicht „LOKAL REPRODUZIERT“ steht. In den Suchen kamen keine internen Angaben vor; es wurde nichts veröffentlicht, kommentiert oder kontaktiert.

Kennzeichnung: **BEHAUPTUNG** (Autor sagt), **BELEGT IM CODE/PRIMÄRSEITE** (Subagent gelesen), **UNABHÄNGIG BESTÄTIGT** (zweite, vom Hersteller unabhängige Quelle), **LOKAL REPRODUZIERT** (eigener Lauf, Nummer genannt), **UNBELEGT**.

## 1. Entscheidungsübersicht

| # | Technik | Entscheidung | Kurzbegründung |
|---|---|---|---|
| 1 | Präfix-Wiederverwendung (Klon einer Vorlagen-Unterhaltung) in LiteRT-LM | **übernehmen** (eigene Messung) | Erstes Wort 5,0 s → 0,07 s bei 1849 Tokens Anweisung; Isolation geprüft; Ein-Engine-Nachschlagen 7,4 s → 2,2 s (Lauf 48496964840) |
| 2 | Feste Systemnachricht (Katalog in die Nutzernachricht) | **verworfen, Schalter bleibt aus** (gemessen, Lauf 48501786504) | Qualität schlechter (human 51/57, lab 148/160 mit zwölf Rückfrage-Fehlern L08) und kein Prefill-Gewinn (Routenaufruf p50 6,3 s gegen 5,4 s mit Klon allein); die Ursache des ausgebliebenen Gewinns wird mit der Probe der kalten Vorlage geklärt (Lauf 48507296268) |
| 3 | llama.cpp `--spec-type draft-mtp` (Gemma 4 E2B/E4B, PR 23398 und 24282) | **experimentell prüfen** | Gemergt, aber keine x86-CPU-Zahl; Annahmerate auf Handy 0,48 |
| 4 | llama.cpp n-gram-Spekulation (`ngram-mod` u. a.) | **experimentell prüfen** (Messfall) | Kein Zusatzmodell; Gewinn nur bei Wiederholung (Extraktion, Zusammenfassen) |
| 5 | MTP und Prompt-Lookup kombinieren | **experimentell prüfen** (nach 3 und 4) | In LiteRT-LM kein Prompt-Lookup belegt; in der externen E2B-Engine fest verdrahtet (`used_ng ? 0 : k`), ohne Einzelwert; für Annahmerate keine Zahl |
| 6 | OpenVINO GenAI als unabhängiger CPU-Pfad | **als Geschwindigkeitspfad verwerfen** (gemessen, Lauf 48502217858) | 9,7 bis 9,9 tok/s gegen 25 / 29 bei LiteRT-LM (2 / 4 Threads, gleiche VM); Entscheidungsregel (mindestens 1,2×) deutlich verfehlt; nur eine Einstellung geprüft |
| 7 | Kleinere Gewichte in llama.cpp (K-Quants Q2_K/Q3_K/IQ4_XS) | **verwerfen als Hebel** (gemessen, Lauf 48501657165) | Auf der VNNI-CPU 20 bis 37 % langsamer als Q4_0 trotz weniger Bits; die Lücke liegt im Kernel, nicht im Format |
| 7b | Eigener enger Low-Bit-Kernel (VNNI, int2/int4) | **zurückgestellt, kein Bedarf belegt** (Profil Lauf 48507063658) | Auf dem EPYC 9V45 (Zen 5) liegen beide Laufzeiten an der Speichergrenze (llama.cpp 25,3 tok/s × 1,41 GB = 35,7 GB/s gegen STREAM 34,9; LiteRT-LM 40 bis 42 tok/s × 0,778 GB = 31 bis 33 GB/s); die Lücke tritt nur auf dem Xeon 6975P-C auf. Ein Kernel lohnt erst, wenn eine Büro-CPU der Zielklasse die Lücke zeigt (Community-Paket) |
| 8 | Kleines `max_num_tokens` in LiteRT-LM | **übernehmen nach Messung** | Issue 2568: Decode fällt mit angelegter KV-Größe; kostenlos zu prüfen |
| 9 | YNNPACK in LiteRT-LM (x86) | **zurückstellen** | Bazel-Schalter seit PR 4925 (04.12.2026); das 0.20.1-Paket hat ihn nicht (eigene Messung); fertiges x86-Paket nicht gefunden |
| 10 | Satzvorlagen mit Slots als Vorstufe (Muster hassil / Home Assistant) | **anpassen** | Deterministisch, etwa 10 ms Zielwert; Abdeckung ist der Engpass |
| 11 | Zertifiziertes Kopf-Screening der externen E2B-Engine | **verwerfen für uns** (begründet in 3.1) | Nur Greedy, kein Gewinn bei bereits 4-Bit-Kopf, LiteRT geschlossen |
| 12 | Externe AVX2-int4-Kernel, int8-Decode, Split-KV | **verwerfen** | In llama.cpp längst vorhanden (Q4_0 mal Q8_0); Split-KV bei Kontext unter 8k ohne Nutzen |
| 13 | T-MAC, BitNet-Kernel (i2_s, TL1/TL2) | **verwerfen** | T-MAC seit Juni 2025 ohne Inhaltscommit; BitNet nur ternäre Modelle, AVX2 ohne VNNI |
| 14 | llamafile-Kernel, persistente Threadpools, Barrier-Synchronisation | **verwerfen** | In llama.cpp gemergt (2024) |
| 15 | PolyQ (Bit-Zuteilung je Kanal), Vec-LUT, RegLUT | **beobachten** | Nur Veröffentlichung; Code und Lizenz unbelegt |
| 16 | Embedding-Router (semantic-router) | **zurückgestellt** | Das Problem „fremde Daten gegen eigene“ liegt in der Namensangabe, nicht im Wortschatz (eigener Befund) |
| 17 | FunctionGemma 270M als Router | **zurückgestellt** | Deutsch-Genauigkeit unbelegt; Feinabstimmung blockiert (Trainingszugang); Gemma-Bedingungen bei Weitergabe |
| 18 | Maple Preview, Arch-Router als Fertigprodukt | **verwerfen** | Reasoning-Modell ohne CPU-Beleg; Arch-Router ohne CPU-Zahl und Sprachangabe |
| 19 | LocalScore (Datenbank, Einreichung) | **anpassen** | Wochen-Dump nutzbar als Referenz; Einreichen nur mit dem Fremdclient und Modellen Llama-3.x/Qwen, daher kein Ersatz |

## 2. Eigene Messungen, die die Entscheidungen tragen (alle GitHub-VMs, 2 echte Kerne bei x86; Orientierung, keine Zielhardware)

| Befund | Zahl | Status | Lauf |
|---|---|---|---|
| Kernel-Ebene: einfache Leseschleife erreicht je Thread 19 GB/s, mit 2 Threads 37, mit 4 Threads 42 GB/s | 24 / 47 / 54 tok/s für 0,778 GB | LOKAL REPRODUZIERT | 48497234482 (Xeon 6975P-C) |
| Enge, selbst geschriebene AVX-512-VNNI-Kernel (exakt, gegen skalare Referenz geprüft) halten 93 bis 97 % dieser Grenze bei int2, int4 und int8 | gemischtes Modell (384/352/41 MB): 21,7 / 42,0 / 50,8 tok/s nur für die Matrix-Vektor-Arbeit | LOKAL REPRODUZIERT | 48497234482 |
| **Berichtigung der AVX2-Zeilen:** die ersten Kernel verschoben mit laufzeitvariabler Zählung (Fehler im Benchmark, auf dem Mac nach der Korrektur int4 +38 %, int8 +45 %). Mit konstanter Bitbreite (Läufe 48517954240, 48517971306, 48517963805), je Thread bei 2 Threads: **Xeon 6975P-C** int2 AVX2 13,5 bis 14,6 GB/s, AVX-VNNI (256 Bit) 13,3 bis 15,3, AVX-512-VNNI 24,4 bis 26,9; int4 AVX2 16,8 bis 19,7, AVX-VNNI 30,5, AVX-512 32,1 bis 33,4; int8 26,8 bis 33,1; Leseschleife 32,7 bis 34,5. **EPYC 9V45 (Zen 5):** alle Kernel (int2, int4, int8; AVX2, AVX-VNNI, AVX-512) bei 48 bis 52 GB/s, also an der Leseschleife (51,4). Gemischtes Modell (384/352/41 MB), nur Matrix-Vektor-Arbeit, 2 Threads, GERECHNET aus den Zeilen: Xeon mit AVX-512 etwa 37,6 tok/s, mit 256-Bit-Kerneln etwa 26 tok/s (Leseschleife 47). Befund: ein int2-Anteil kostet auf CPUs ohne AVX-512 (Intel Core 12. bis 14. Generation) Rechenzeit beim Entpacken; auf Zen 5 nicht. Hypothese zur Prüfung auf echten Büro-CPUs. Die frühere Aussage „Xeon-Werte unerklärt“ ist durch die Korrektur nur zur Hälfte erledigt: der Abstand 256 gegen 512 Bit bleibt, ist aber der doppelte Befehlsaufwand je Byte und kein Messfehler | | LOKAL REPRODUZIERT; Hypothese zu Büro-CPUs | 48517954240, 48517971306, 48517963805 |
| Laufzeit LiteRT-LM auf derselben CPU-Sorte | 14,0 / 24,4 / 28,2 tok/s (1 / 2 / 4 Threads), also 51 bis 57 % der Leseschleife | LOKAL REPRODUZIERT | 48494868326, 48495972698 |
| LiteRT-LM Befehle je Token | rund 340 Mio, unabhängig von der Threadzahl; IPC 1,14 bei 1 Thread, 0,69 bei 4 Threads; rund 400 Kontextwechsel je Token bei 4 Threads | LOKAL REPRODUZIERT | 48495972698 |
| Heiße Bereiche der Bibliothek (ohne Symbole): zwei Kernelfamilien (AVX2 mit GFNI, AVX-512-VNNI mit GFNI) je etwa 25 % der Zyklen, ein Warte-/Sperrbereich etwa 9 % | | LOKAL REPRODUZIERT; Zuordnung zu int2/int4 HYPOTHESE | 48495972698 |
| llama.cpp mit der eigenen Datei auf derselben CPU-Sorte (Xeon 6975P-C): 16,1 / 16,9 tok/s bei 2 / 4 Threads, also 22,7 GB/s bei 1,41 GB je Token = 66 % der Leseschleife (34,5 GB/s bei 2 Threads). **Berichtigung:** eine frühere Fassung dieser Zeile rechnete mit 27 tok/s einer anderen CPU (EPYC 9V45) und behauptete „an der Grenze“; das war ein Vergleich über zwei CPU-Sorten und ist falsch | | LOKAL REPRODUZIERT | 48501657165 |
| llama.cpp-Profil mit der eingefrorenen Datei auf dem EPYC 9V45 (Zen 5, 2 Threads, Symbole): 25,3 tok/s. Zyklen: 59,0 % im wiederverpackten Q4_0-Kernel (`gemv_q4_b32_8x8_q8_0_lut_avx`), 21,7 % in `ggml_vec_dot_q6_K_q8_K` (Ausgabekopf/Embedding in Q6_K, unverpackt, rund ein Viertel der Bytes), 6,6 % unaufgelöst (vermutlich OpenMP-Warten), alle übrigen Operatoren zusammen unter 8 %. Die Matrix-Vektor-Kernel tragen 80,7 % und lesen nahe der Speichergrenze; Hardwarezähler sind auf dieser AMD-VM nicht verfügbar | | LOKAL REPRODUZIERT, Bandbreitenrechnung GERECHNET | 48507063658 |
| llama.cpp Quantisierungsleiter, gleiche VM, 2 / 4 Threads: eigene Datei (Q4_0) 16,1 / 16,9; offizielle Q4_0 16,4 / 17,0; IQ4_XS 11,5 / 13,0; Q3_K_S 10,2 / 13,7; Q2_K (UD-Q2_K_XL) 10,6 / 12,9 tok/s. Kleinere Quantisierungen sind **langsamer**, nicht schneller: die K-Quant-Kernel sind entpackungsbegrenzt | | LOKAL REPRODUZIERT (Dateien sind Fremdquantisierungen, nur Kernelverhalten, keine Qualität) | 48501657165 |
| Klonen einer Vorlagen-Unterhaltung: erstes Wort 5,0 s → 0,07 s (1849 Tokens), 2,29 s → 0,07 s (771 Tokens); Antwort bitgleich zur frischen Unterhaltung; kein Leck in vier Sonden, Abbruch, Parallelität, Fehlerpfad; Speicher +89 MB nach 40 Klonen (offen) | | LOKAL REPRODUZIERT | 48496251971, 48496946194 |
| Ein-Engine mit Klon: Qualität unverändert (clean 30/30, human 53/57, dach 9/10, lab 160/160, 0 kritisch), Nachschlagen p50 7,36 → 2,16 s, Schreiben erstes Wort 4,55 → 1,93 s; Prefill-Anteil 88 → 85 %. **Aber:** der Prefill der Routenaufrufe sinkt nur von im Median 7,04 auf 5,41 s, obwohl die Anweisung 1549 der rund 1580 Tokens ausmacht (Promptgröße ohne Modell gemessen, `prompt_size_probe.py`, Zeichen/3,6 geschätzt); die Klonvorlagen werden also in den Suiten nur teilweise getroffen | | LOKAL REPRODUZIERT | 48489491724, 48496964840 |
| `enable_ynnpack=True` im Paket 0.20.1: Fehler „accelerator is not registered or linked“ | | LOKAL REPRODUZIERT | 48496946194 |

## 3. Einzeleinträge

### 3.1 Externe E2B-AVX2-Engine (`dayaswaroopchavali/gemma4-e2b-laptop-cpu`, Commit `cbb49efe`, 01.11.2026)
- Lizenz Code MIT; Gewichte Gemma-Bedingungen (README) bzw. Apache-2.0 (HF-Angabe), widersprüchlich. Nur Gemma 4 E2B, x86 mit AVX2; ARM, AVX-512 und VNNI „untested“. Alles in einer 131-KB-Datei fest verdrahtet.
- **Behauptung:** 36,6 tok/s im Mittel (Ollama 23,6, vLLM 14,8) auf Ryzen 7 7730U, Mittel aus nur 2 Läufen, private Prompts, ein Gerät, Gerät driftet etwa 10 %. Keine unabhängige Bestätigung; keine Aufschlüsselung je Technik. Eigener Lauf: 0,36 bis 0,41 tok/s (Seitencache-Hypothese, 48488209527), also nicht reproduziert.
- **Kopf-Screening** (README „certified head screen“): int4-Kopie des Ausgabekopfs (226 MB statt 554 MB bf16) liefert Kandidaten; Radius je Zeile = ‖w − ŵ‖₂·‖h‖₂ (Cauchy-Schwarz); Überlebende werden exakt neu bewertet; Rückfall auf den vollen Kopf bei Überlauf. BELEGT IM CODE (Subagent): Schranke mathematisch richtig für reelle Arithmetik; die Rundungsreserve (1e-4·‖w‖) ist eine Heuristik ohne Beweis; der Lean-Beweis betrifft ein abstraktes Modell, nicht den C++-Code. **Gilt nur für Greedy**; mit Temperatur über null nicht anwendbar; für Grammatik-Einschränkung nicht implementiert (bei kleiner erlaubter Menge wäre das direkte Lesen der erlaubten Zeilen einfacher). Zahl der Überlebenden je Token unveröffentlicht; ein 3-Bit-Screen ließ 99,6 % durch.
- **Entscheidung: verwerfen für unseren Pfad.** Begründung (GERECHNET, Hypothese): Der Gewinn der Technik entsteht gegenüber einem bf16-Kopf. Unsere Pfade lesen den Kopf schon in 4 Bit oder weniger; ein 4-Bit-Screen spart dann keine Bytes. LiteRT-LM ist geschlossen (kein Zugriff auf den Kopf). Unser Routing und die Extraktion laufen ohnehin unter Grammatik mit kleiner erlaubter Menge. Wieder aufnehmen, wenn eine Messung zeigt, dass der Kopf in unserem Pfad mehr als 15 % der Bytes je Token liest und Greedy Pflicht ist.
- AVX2-int4-Kernel (`w4g32_avx2.h`, `w4a8_avx2.h`): `maddubs`/`madd`, das übliche Muster Q4 mal Q8; in llama.cpp vorhanden → **verwerfen**. int8-Decode: in llama.cpp Standard. Split-KV: ohne Beweis, bei Kontext unter 8k kein Nutzen → **verwerfen**. Mehrfach-Präfix-Cache: in llama.cpp (`--slots`) und LiteRT (Klon) vorhanden → **erledigt über 3.2**.
- MTP plus n-gram: Wenn ein n-Gramm trifft, wird der MTP-Entwurf übersprungen; Treffer des Drafters (Top-1) 59,8 %; Annahmerate im Betrieb UNBELEGT. → siehe Zeile 5 der Übersicht.

### 3.2 LiteRT-LM (`google-ai-edge/LiteRT-LM`, Paket 0.20.1 vom 03.12.2026, Apache-2.0)
- Modellkarte (BEHAUPTUNG, 1024 Prefill / 256 Decode, 4 Threads): Linux-ARM 35,0, Intel Lunar Lake 29,8, Raspberry Pi 5 7,6, Handy-CPU 46,9 tok/s. Keine Linux-x86-Zeile. Unsere 28 tok/s auf 2 echten Kernen liegen im Rahmen.
- MTP-Drafter (UNABHÄNGIG BESTÄTIGT per Google-Blog): 4 Schichten, Hidden 256, teilt den KV-Cache des Zielmodells, 170 MB bf16; Zahlen nur auf Metal-GPU (1,7 bis 1,9×) und Handy-CPU (Zusammenfassen 47,5 gegen 40,7). Offene Fehler: Issue 4475 (CPU, int8-KV: Verifikation und Einzeldecode weichen ab, Greedy kippt), 4290 (Maske am Kontextende).
- Prompt-Lookup in LiteRT-LM: UNBELEGT (nichts gefunden). Thread-Pool und int2/int4-Kernel: UNBELEGT (Suche teilweise mit HTTP 403 gescheitert).
- Klon und Präfix: Issue 2352 (Session-Klon in Python, offen), 4933 (CPU: jeder Konversationswechsel kopiert den KV-Zustand tief; Patch liegt vor, offen), 3606 (Präfix-Cache im Server, offen). Eigene Messung: Klon funktioniert und ist isoliert (Abschnitt 2).
- YNNPACK: PR 4925 (04.12.2026, Commit `e887faef`) schaltet es für Linux im Bazel-Bau ein; PRs 4842/4882 stellen Auto für Gemma ab, also braucht Gemma 4 ausdrücklich `enable_ynnpack=true`. Das Paket 0.20.1 liegt vor diesem Stand. **Korrektur an der Recherche:** Sie nannte für v0.20.2 ein `linux_x86_64`-Programm; die Anlagen der Veröffentlichung (selbst per API gelesen) sind nur `litert_lm_macos_arm64.tar.gz` und `litert_lm_main.android_x86_64`. Ein fertiges x86-Linux-Paket mit YNNPACK ist damit nicht belegt. Quellbau mit Bazel wäre mehrstündig und ungewiss → **zurückstellen**, bei jedem neuen Paket mit dem vorhandenen Befehl prüfen.
- Kleines `max_num_tokens`: Issue 2568 (i5-1035G1, E4B: 6,28 → 1,40 tok/s bei Kontext 2048 → 65536, Ursache angelegte KV-Größe laut Community). Kostenlos messbar → **übernehmen nach Messung**.

### 3.3 OpenVINO GenAI (`openvinotoolkit/openvino.genai`, Version 2026.5.1.0 vom 09.12.2026, Apache-2.0)
- Gemma 4 E2B/E4B auf CPU (Issue 3653 per PR 3644 geschlossen); MTP-Spekulation seit 2026.4.0, Präfix-Cache für MTP seit 2026.5.0, AVX2 als Minimum (BELEGT, Primärseite). Fertiges Modell `OpenVINO/gemma-4-E2B-it-int4-ov` (Apache-2.0, INT4 asymmetrisch, Gruppe 128; Dateien rund 4,4 GB, davon Per-Layer-Embeddings 2,35 GB, Sprachmodell 1,38 GB). INT2: nicht belegt.
- Prompt-Lookup: `LLMPipeline(dir, "CPU", prompt_lookup=True)`, nicht mit Beam-Suche kombinierbar; mit Gemma 4 UNBELEGT. Strukturierte Ausgabe (xgrammar) auf CPU mit Gemma 4 nicht verifiziert.
- Veröffentlichte CPU-Zahlen für Gemma 4: keine gefunden. Randwerte (nicht Gemma, Einzelquellen): Core Ultra 9 285K 17,6 gegen 14,1 tok/s für llama.cpp.
- **Eigene Messung (Lauf 48502217858, Xeon 6975P-C, Paket 2026.5.1.0, Modell `OpenVINO/gemma-4-E2B-it-int4-ov`, Revision `81a7dc38`):** Die Text-Pipeline (`LLMPipeline`) lädt das Modell, scheitert aber am ersten Aufruf („Model should have 3 or 4 inputs … you have '5' inputs“, Per-Layer-Eingänge); es läuft nur über `VLMPipeline`. Decode 9,7 bis 9,9 tok/s bei 2 **und** 4 Threads (die Threadzahl blieb wirkungslos; ob `INFERENCE_NUM_THREADS` in dieser Pipeline greift, ist UNBELEGT), LiteRT-LM auf derselben VM 25,0 bis 25,3 (2 Threads) und 29,2 bis 30,1 (4 Threads). Erste Anfrage 3,9 s (Übersetzen/Aufwärmen), Spitzenspeicher 3,7 GB (4,7 GB mit 2048 Token Kontext), Prefill 2048 Token in 9,4 s (218 tok/s; spätere Aufrufe zeigen 0,2 s, weil die Pipeline den Verlauf wiederverwendet, nicht vergleichbar). Mit `prompt_lookup` bei einer Abschreibaufgabe 15,6 bis 15,7 gegen 9,7 tok/s (+60 %), ob die Einstellung die Pipeline wirklich erreichte, ist wegen der Meldung „Unsupported prop“ beim Textzweig UNBELEGT. Entscheidung: kein Geschwindigkeitsgewinn gegenüber LiteRT-LM, deshalb kein Weg; als Zweitmeinung zur n-gram-Wirkung (Zeile 4) nur Hinweis. Ein späterer Versuch mit den üblichen Leistungseinstellungen (`PERFORMANCE_HINT`) bleibt offen und gering priorisiert.

### 3.4 llama.cpp (Stand b13132, 09.12.2026, MIT; unser gepinnter Commit `8387d233`)
- MTP: PR 22673 (gemergt 16.05.), 23398 „Gemma4 MTP“ (07.06., `--spec-type draft-mtp`; BEHAUPTUNG: dicht etwa 2×, nur GPU- und DGX-Zahlen), 24282 „gemma-4 E2B/E4B assistants“ (08.06.; Handy 1 bis 2 tok/s Gewinn bei Annahme 0,48, Jetson 19,7 → 27,7). Keine x86-CPU-Zahl. Offene Fehler 31482, 30698; 33126 geschlossen (Annahme halbiert). Der MTP-Drafter wird per `masked_embedding` mit geordnetem Kopf geliefert; PR 24282 filtert diese Tensoren beim Umwandeln heraus.
- n-gram: `ngram-simple`, `ngram-map-k`, `ngram-map-k4v`, `ngram-mod`, `ngram-cache` (PRs 5479, 6828, 6848), `--spec-default` schaltet `ngram-mod` ein; Annahmebeispiele (0,70), keine Geschwindigkeitszahl. Adaptive Suffix-Entwürfe: offene PRs 33352, 33856.
- Kernel: Repack für Q4_0 (4×4, 4×8, 8×8), Q4_K, Q5_K, Q6_K, Q2_K (8×8), IQ4_NL, MXFP4 sichtbar; x86-LUT mit AVX2/AVX-512, `dpbusd` (VNNI und AVX-VNNI). Q2_K-Repack und AMX auf x86: UNBELEGT. GFNI-Entpacker: in keiner Quelle gefunden → wäre Eigenentwicklung (nur nach Profilbeleg).
- Threads: persistente Pools (PR 8672) und Barrier (7993) gemergt; Futex-Spin ist damit kein Hebel in llama.cpp. Für LiteRT-LM bleibt unser Befund (rund 9 % in einem Warte-/Sperrbereich, 400 Kontextwechsel je Token) ohne Zugriff auf den Quelltext der Bibliothek offen.
- Gemma-4-Per-Layer-Embedding: zeilenweises Lesen mit Vorabruf (`src/models/gemma4.cpp`) – bandbreitenfreundlich, bestätigt unsere Rechnung.

### 3.5 Low-Bit-Forschung
- **T-MAC** (MIT): letzter Inhaltscommit `7042f8f7` (03.06.2025). Deckt W4A16, W2A16, W1.58A8; Gemma nicht erwähnt. 48 tok/s mit BitNet 3B auf vier Kernen eines Snapdragon-Laptops (BEHAUPTUNG; Vergleichsstand b2794, alt). README warnt vor ausbleibendem Gewinn auf älteren x86-Systemen mit wenig Bandbreite. llama.cpp-PRs 10181 und 13206 offen. → **verwerfen als Direktübernahme.** Unsere eigene Kernel-Messung zeigt zudem: Auf VNNI-Hardware ist der Entpackaufwand nicht der Engpass (Abschnitt 2); LUT-Kernel sind dort nicht nötig.
- **BitNet** (MIT, Commit `0b341e58`, 27.07.2026): ternäre Modelle; x86 nur AVX2 (`maddubs`), kein VNNI/GFNI. Eigene Messung: 21,5 tok/s mit 1,1 GB (Lauf 48402050005). → **verwerfen für Gemma.**
- **PolyQ** (arXiv 2607.14618, ICCAD 2026): Bit-Zuteilung je Kanal aus {2,3,4,8,16}; behauptet bis 70,8 % weniger Umordnungsverkehr. Code/Lizenz UNBELEGT → **beobachten**.
- Vec-LUT (2512.06443, Prefill), RegLUT (2612.08817, Prefill): nur Prefill → für unser Decode-Ziel **verwerfen**. FR-Spec, VocabTrim, NanoSpec: nur für den Kopf des Entwurfsmodells → **anpassen erst nach MTP-Messung**.
- Hybrid Spark (2611.05611, Entwurfsmodell plus n-gram, GPU-Serving, 1,10 bis 1,62×): für CPU nicht untersucht → Hypothese, wird mit Zeile 5 gemessen.

### 3.6 Weitere externe Repositories
- `iprajax/gemma4-mtp` (MIT): Messsammlung ohne Motorcode. Metal-GPU: E4B 44,6 → 82,8 tok/s, E2B 84,2 → 144,3 (je Zelle ein Lauf, „kein statistischer Versuch“). CPU nicht gemessen. Ausgaben bei Temperatur 0 oft abweichend. → nur als Beleg für die Drafter-Architektur.
- `ljupco/cpu-only-inference-models` (HF, MIT): keine Gewichte, ein Gerät (i5-8350U); Gemma kommt nicht vor; Randbefund: auf alter Hardware sind 4 Threads schneller als 8. → **verwerfen** (nicht übertragbar).
- `YuvrajSinghBhadoria2/llm-cpu-inference-optimization`: keine Lizenzdatei; Qwen 0,5 bis 3B; Ergebnis: Threads gleich physische Kerne, Entwurfsmodell-Spekulation auf CPU ohne verlässlichen Gewinn; Zahlen schwanken zwischen Sitzungen bis 2×. → bestätigt unsere Beobachtung (2 Kerne, Spekulation bringt nichts bei freier Erzeugung), sonst nichts übernehmbar.
- `mozilla-ai/llamafile` (Apache-2.0, v0.10.8): Wrapper um llama.cpp; Kernel-Beiträge dort aufgegangen → **verwerfen**.
- `cjpais/LocalScore` (Apache-2.0): Messungen mit Llama-3.2-1B, Llama-3.1-8B, Qwen2.5-14B (Q4_K_M); kein öffentlicher Abfragedienst, aber wöchentlicher SQLite-Dump; Einreichen nur mit dem Fremdclient. → als Referenz für Büro-CPUs nutzbar, eine Einreichung wäre eine externe Veröffentlichung und braucht Ihre Freigabe.

### 3.7 Routing
- **Home Assistant Assist** (hassil Apache-2.0, Intent-Daten CC-BY-4.0): lokale Satzvorlagen zuerst, nur Unverstandenes geht an das Sprachmodell; Vorlagen mit Alternativen, Optionalem, Listen, Zahlbereichen; jede Vorlage braucht einen Testsatz; 42 deutsche Intent-Ordner. Eine Einzelmessung (Blog, niedrige Verlässlichkeit): 85 % lokal behandelt. Bei sehr vielen Permutationen wurde der Regex-Vorfilter langsam (bis 53 s auf schwacher Hardware). → **anpassen:** das Muster (Vorlage, Slot, Testsatz, Skip-Wörter, Fallback an das Modell) für unsere deterministische Vorstufe `T.fast_route`; die Intent-Daten selbst sind Smart-Home-Wortschatz, nicht übernehmen.
- **FunctionGemma 270M** (Gemma-Bedingungen, gesperrt): 58 → 85 % auf der Google-Aufgabe Mobile Actions (englisch, Hersteller); 125,9 tok/s Decode auf Handy-CPU (BEHAUPTUNG). Deutsch UNBELEGT. → **zurückgestellt**.
- **Arch-Router-1.5B**: 93,17 % Routing, 51 ms auf GPU; keine CPU-Zahl, Sprache nicht genannt, eigene Lizenz → **verwerfen als Fertigprodukt**, Methode (Routen als Text beschreiben) bekannt.
- **semantic-router** (MIT): Einbettungen plus Schwelle, keine Zahlen auf der Projektseite. Eigener Befund: Das n-Gramm-Modell scheitert an der Namensangabe, nicht am Wortschatz (Zusatz in `BOTTLENECK_ANALYSIS.md`); Einbettungen lösen das nicht → **zurückgestellt**.
- **Maple Preview** (vermutlich DeepGrove, MIT): ternäres MoE-Reasoning-Modell, 20,2 B gesamt / 1,49 B aktiv; veröffentlichte Gewichte als bf16 ohne gepackte Kernel (Fremdquelle) → **verwerfen** (falls etwas anderes gemeint ist, bitte nennen).

### 3.8 Community-Messdaten für Büro-CPUs (Fremdquellen, Einzelautoren, mittlere bis niedrige Verlässlichkeit)

| CPU | Modell / Quant | Threads | Decode tok/s | Prefill tok/s | Quelle |
|---|---|---|---|---|---|
| Ryzen 5 7530U (6 Kerne) | Gemma 4 E2B Q4_0, llama-bench | 6 / 12 | 25,7 / 21,4 | 113 / 118 | dev.to (GDE), 5 Wiederholungen |
| Core i5-1335U | Gemma 4 E2B Q4_0, llama-bench | 4 / 6 / 12 | 22,1 / 24,6 / 26,0 | 77 / 78 / 98 | dev.to (GDE), 3 Wiederholungen |
| Athlon 3000G (2 Kerne) | Gemma 4 E2B QAT Q4_K_XL | 3 | etwa 6,6 | – | dev.to, nur erkundend |
| i7-13700K, Core Ultra 9 285HX u. a. | Llama 3.2 1B Q4_K_M | – | 26 bis 68 | 122 bis 341 | localscore.ai (Tests 4327, 4513, 4477 u. a.) |

Ableitung (GERECHNET): E2B-Q4 läuft auf Büro-CPUs mit etwa 20 bis 26 tok/s; der Prefill von 77 bis 118 tok/s ist die Zeit, die man spürt (1000 Token Anweisung kosten 9 bis 13 s ohne Präfix-Wiederverwendung). Das stützt die Richtung der Punkte 1 und 2 der Übersicht. Für Intel Core der 12. bis 14. Generation und Ryzen 7000 mit 2- bis 5-B-Modellen fand die Recherche keine belastbare Quelle; die Zielhardware bleibt unvermessen.

## 4. Was daraus folgt (rational, nach Wert je Aufwand)

1. **Spürbare Wartezeit zuerst:** Präfix-Wiederverwendung plus feste Systemnachricht (Zeilen 1 und 2) wirkt auf Nachschlagen, Rückfrage und erstes Wort beim Schreiben, ist gemessen isoliert und braucht keinen neuen Fremdcode. Vorstufe aus Satzvorlagen (Zeile 10) nimmt Anfragen ganz am Modell vorbei.
2. **Decode-Tokens je Sekunde:** Die Lücke zwischen Laufzeit und enger Kernelschleife beträgt etwa 1,7× bei 2 Threads auf dem Xeon (24,4 gegen 42) und etwa 1,3× auf dem EPYC 7763 (26,8 gegen 35,4); die Kernelzahl betrifft nur die Matrix-Vektor-Arbeit, ist also eine obere Schranke, und Lücke und Rang hängen von der CPU ab. Das Profil (Zeile 7b) ergänzt: Auf einer Zen-5-VM liegen llama.cpp und LiteRT-LM beide an der Speichergrenze, der Hebel dort sind also die Bytes je Token (LiteRT 0,778 GB gegen 1,41 GB) und die Bandbreite, nicht die Kernel; der Ausgabekopf in Q6_K ist rund ein Viertel der Bytes von llama.cpp (ein 4-Bit-Kopf spart GERECHNET höchstens etwa 7 % und ändert die eingefrorene Datei, also eigene Qualifizierung). Die Leiter (Zeile 7) zeigt: ein kleineres Format allein hilft in llama.cpp nicht, weil dessen Kernel für Q2_K/Q3_K/IQ4_XS entpackungsbegrenzt sind (16,1 tok/s mit Q4_0 gegen 10 bis 13 mit den kleineren). Bleiben: enge Kernel (Zeile 7b) oder die Gegenmessung mit OpenVINO (Zeile 6, läuft). OpenVINO liefert den fertigen Pfad nicht (Zeile 6). Bevor ein Kernel gebaut wird, wird gemessen, wo die Zyklen von llama.cpp mit der eingefrorenen Datei liegen (Profillauf `llama-profile.yml`): liegen die Matrix-Vektor-Kernel schon an der Speichergrenze, lohnt kein neuer Kernel.
3. **Nur mit AVX2:** Die Kernelstudie liefert hier zwei verschiedene Bilder (Xeon: int2 begrenzt das Entpacken; EPYC Zen 3: AVX2-Kernel erreichen bei 2 Threads 75 % (int2) bis 95 % (int8) der Leseschleife). Allgemein gilt also nur: AVX2 reicht nicht automatisch, aber auch nicht automatisch nicht; das ist je CPU zu messen. Die 256-Bit-AVX-VNNI-Variante ist im Kernel-Benchmark ergänzt, lief aber noch auf keiner CPU, die sie hat (der zweite Lauf traf eine reine AVX2-CPU).
4. **Bandbreitenrechnung für das Ziel (GERECHNET):** 50 tok/s mit 0,778 GB je Token brauchen mindestens 39 GB/s tatsächlich gelesene Bytes. Die VMs liefern 35 bis 38 GB/s (Leseschleife); ein Büro-PC mit Zweikanal-DDR5 hat laut Spezifikation ein Mehrfaches davon, ob die Laufzeit es nutzt, ist ungemessen. Das Ziel ist damit auf passender Hardware nicht ausgeschlossen, auf den Cloud-VMs aber nicht belegbar.
5. **50 tok/s bleibt Ziel:** Die Leseschleife dieser VM-Klasse erlaubt für 0,778 GB je Token höchstens etwa 47 tok/s bei 2 Threads. Das Ziel ist auf dieser Klasse nur mit weniger Bytes je Token oder mehr Bandbreite erreichbar; auf Büro-Hardware mit schnellerem Speicher fehlt die Messung (Blocker: keine eigene Hardware).

## 5. Offene Fragen an Maintainer (vorbereitet, nicht gesendet; jede Veröffentlichung braucht Ihre Freigabe)

- LiteRT-LM: Ist YNNPACK im nächsten x86-Linux-Paket (PyPI) enthalten, und gibt es eine empfohlene Einstellung für Gemma 4 auf x86 (2 bis 4 Kerne)? Sind Verlauf und Zeitpunkt von Issue 4933 (tiefe Kopie beim Konversationswechsel auf der CPU) bekannt?
- llama.cpp: Messdaten für `draft-mtp` mit Gemma 4 E2B auf x86-CPU (Annahmerate je Aufgabenart) – es gibt bisher nur Handy- und Jetson-Zahlen in PR 24282.
- Alle Fragen enthalten nur öffentliche, technische Angaben (Modell, CPU-Klasse, Paketversion); nichts aus unseren Anwendungen.

## 5. Nachtrag 11.12.2026: Laufzeitfehler, Lizenzen und Datenquellen (Primärseiten gelesen, nicht zusammengefasst)

Die Beobachtungsliste (`research/upstream/sources.json`) enthielt llama.cpp, Qwen, Docling und weitere, aber **nicht die Laufzeit des Produkts**. Ergänzt: google-ai-edge/LiteRT-LM (mit den vier angehefteten Meldungen unten), LiteRT, mlx, executorch, XNNPACK, peft, trl, osv-scanner, Kaggle/kaggle-cli, SWE-bench (nur Methode). Lizenz von executorch und XNNPACK meldet GitHub als NOASSERTION: BSD-artig, nicht geprüft.

### 5.1 LiteRT-LM: bekannte Meldungen gegen unsere Messungen (E-075 bis E-078)

| Meldung | Stand (gelesen 11.12.2026) | Bedeutung für uns | Entscheidung |
|---|---|---|---|
| Issue 2991, Klone derselben Quelle sind nicht unabhängig | offen; Fehler auf 0.14.0 (GPU, WebGPU) gemessen; der Hersteller konnte ihn auf 0.20.0 mit GPU nicht mehr nachstellen (alle vier Zeilen gleich). Die Meldung betont: ein Klon einer Quelle, die **nie etwas erzeugt hat**, entspricht exakt einer frischen Unterhaltung | Unser Klonpfad nutzt eine Vorlage, die erzeugt hat (Aufwärmnachricht), weil eine unberührte Vorlage in 0.20.1 den Prefill nicht hielt (eigene Messung, litert-prefix). Der gemeldete Geschwister-Effekt erklärt W3-000 nicht belegt: er ist in 0.20.x nicht mehr nachgestellt, und unsere Fehler treten mit drei verschiedenen Aufwärmnachrichten gleich auf | BEOBACHTEN; Hypothese „Klonzustand nach Erzeugung“ bleibt ungetestet |
| Issue 4406, Sitzungswechsel kopiert den KV-Cache einer geschlossenen oder unberührten Sitzung | geschlossen 04.11.2026 | Betrifft Speicher und Latenz beim Wechsel, nicht die Qualität | TEST_ONLY: Speicherspitze des Klonpfads (Peak-RAM) in die Qualifizierung aufnehmen |
| Issue 4527, Zustand einer Sitzung in Datei speichern und in neue Engine laden | offen, Wunsch | Würde den Prefill des Routing-Anweisungstextes beim Programmstart einsparen; heute nicht verfügbar | DEFER, Quelle beobachten |
| Issue 3949, Checkpoints und Rücksetzen auf Unterhaltungsebene (C++ und C) | offen, Wunsch | Würde das Zurücksetzen auf den Stand nach der Anweisung ohne Aufwärmnachricht erlauben | DEFER |
| Präfix-Cache und CachedSession (`runtime/core/prefix_cache.*`, `cached_session.*`) | im Quelltext der Laufzeit; in der Python- und C-Schnittstelle des Pakets 0.20.1 **nicht angebunden** (Codesuche: nur `runtime/core`) | Der native Weg der Präfix-Wiederverwendung ist für das Produkt heute nicht erreichbar | DEFER; nur über einen C++-Bau (litert_lm_main) erreichbar, 0.20.2 bringt nur Bau-Korrekturen (Metal, MSVC), nichts zum Cache |

### 5.2 Lizenzprüfung vor jeder Trainingsinvestition (verbindlich)

| Modell | Lizenz (Modellkarte und LICENSE gelesen) | Entscheidung |
|---|---|---|
| LiquidAI/LFM2.5-350M | LFM Open License v1.0: gewerbliche Nutzung nur, solange die Rechtseinheit samt verbundenen Unternehmen unter 10 Mio. USD Jahresumsatz bleibt (Abschnitt 5); jedes Weiterreichen gibt die Bedingung an die Empfänger | **TR-001 gesperrt**, Entscheidung beim Eigentümer (Kundenkreis über der Schwelle) |
| ibm-granite/granite-4.0-350m | Apache-2.0, mehrsprachig, 352 Mio. Parameter, Architektur GraniteMoeHybrid | **TR-002 Ersatz** (Revision bd8a1497); Abbruch, wenn die Architektur nicht in ein lesbares Format umgewandelt werden kann |
| Qwen/Qwen3-0.6B | Apache-2.0, 0,75 Mrd. Parameter | Reserve (Speicher bei Vollfeinabstimmung knapp) |
| HuggingFaceTB/SmolLM2-360M-Instruct | Apache-2.0, 362 Mio. Parameter, Deutsch schwach | Reserve |
| google/functiongemma-270m-it | Gemma-Bedingungen, Zugang manuell (gated) | blockiert bis Zugang; Bedingungen bei Weitergabe prüfen |

### 5.3 Öffentliche Datensätze (Lizenz je Datensatzkarte gelesen)

| Datensatz | Lizenz | Nutzen | Entscheidung |
|---|---|---|---|
| AmazonScience/massive (MASSIVE 1.1, de-DE) | CC-BY-4.0, Namensnennung | Deutsche Äußerungen mit 60 Absichten (Kalender abfragen, setzen, löschen; E-Mail abfragen und senden; Wetter; Smalltalk): echte Negativ- und Ablehnungsfälle für die Lücke S09 und die Satzrollen | **ADAPT**: grobe Zuordnung `research/screening/massive_intent_map.json`, zunächst nur Zählung und externe Prüfmenge (`dataset-import.yml`); die Testpartition bleibt unabhängig, nie ins Training |
| Salesforce/xlam-function-calling-60k | CC-BY-4.0, Zugang `gated=auto` (Bedingungen müssen angenommen werden) | Englische Funktionsaufrufe | **DEFER**: Annahme der Bedingungen ist eine Entscheidung des Eigentümers; Deutsch fehlt |
| Team-ACE/ToolACE | Apache-2.0 | Mehrstufige Funktionsaufrufe (en, zh) | DEFER (Struktur, keine deutsche Sprache) |
| gorilla-llm/Berkeley-Function-Calling-Leaderboard | Apache-2.0 | Bewertungsmethode für Funktionsauswahl und Ablehnung | TEST_ONLY (Methode, nicht Daten) |
| glaiveai/glaive-function-calling-v2, NousResearch/hermes-function-calling-v1 | Apache-2.0 | Englische Funktionsaufrufe | DEFER |
| argilla/apigen-function-calling | CC-BY-4.0 | Englische Funktionsaufrufe | DEFER |

Regel: fremde Funktionsaufrufe werden nie unverändert übernommen; eine Funktion, die VYVY nicht hat, ergibt das Trainingsziel `decline|nicht_unterstuetzt` oder `none`, nie ein Werkzeug. Ein Datensatz ohne Lizenzdatei oder ohne Zustimmung zu seinen Bedingungen wird nicht verwendet.
