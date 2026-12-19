# Cloud-Serving-Blueprint, VRAM-Dimensionierung und Modell-Shortlist (P5, Stand 19.12.2026)

Grundlage: Eigentümerentscheidung 19.12.2026 (100 % eigener EU-Cloud-Dienst, Pilot-Stufe 16–24 GB VRAM zuerst, KMU-Stufe 24–48+ GB mitgedacht). **Nachweisstand dieses Dokuments: Konzipiert**; die Isolation ist Implementiert und gegen eine Attrappe getestet (Abschnitt 2). Nichts ist gemietet, keine Kosten ausgelöst, keine Secrets angelegt. Kennzeichnung: **[G]** im Repository gemessen, **[R]** rechnerisch aus gemessenen oder angegebenen Größen abgeleitet, **[X]** Angabe aus einer externen Quelle, in dieser Session gelesen, nicht von uns geprüft, **[E]** Einschätzung.

## 1. Architektur (eine Instanz, ein Modellserver, viele Sitzungen)

```
Partneranwendung (Host, authentifiziert) ──TLS──▶ Vyvy-Dienst (Container A)
     Mandant + Sitzung kommen NUR aus der Host-Sitzung            │ SessionRegistry: ein Assistent je Mandant und Sitzung
                                                                  │ SlotBroker: ein Slot je Sitzung (vyvy_core/slot_broker.py)
                                                                  ▼ Loopback (nur 127.0.0.1, `nur_lokal`)
                                                 llama-server mit CUDA (Container B, gleicher Netzraum)
                                                 -np N  --slot-save-path <tmpfs>  --cache-ram 0 --no-cache-idle-slots  -ngl 99  geprüfte, schreibgeschützte Gewichte
```
- **Server-Engine:** der gepinnte llama.cpp-Stand des Produkts (Commit `8387d233…`, in `core/operating_profiles.json`), für die GPU mit CUDA gebaut **[E]** (in dieser Session nicht gebaut; erster Bauversuch gehört in den Benchmark-Tag). Grund: dieselbe Engine, dieselben Slot-Aktionen, derselbe Prüfstand wie bisher; vLLM o. Ä. würde die Slot-Isolation neu belegen müssen.
- **Loopback bleibt:** `LlamaServer` lehnt jede andere Adresse als 127.0.0.1 ab (`nur_lokal`, Datenschutzregel DS-02). Dienst und Modellserver laufen im selben Netzraum; nach außen hört nur der Vyvy-Dienst hinter dem Gateway.
- **Ausgangsverkehr gesperrt** (C13): kein Weg nach außen für beide Container; Nachweis durch Netzregel und Messung am laufenden Dienst, nicht durch den Quelltext allein.
- **Überlastschutz** (C15): Warteschlange je Instanz begrenzt; `Overloaded` des Brokers → HTTP 503 mit Wiederholungshinweis; Rate-Limit je Mandant am Gateway; `/health` des Servers als Lebenszeichen.
- **Keine Inhalte in Protokollen** (C12): Server ohne Anfrageprotokoll, Slot-Verzeichnis auf einem flüchtigen Speicher (tmpfs), Telemetrie ohne Inhalte; Prüfung steht noch aus.
- **Container-Releases** (C15 b): ein Release = Image-Digest + Registry-Stand + Modell-SHA-256 + Serverflags, versioniert und rückverfolgbar; **geprüfte, unveränderliche Gewichte** (C15 a): die Datei wird beim Start gegen die SHA-256 des Betriebsprofils geprüft, das Volume ist schreibgeschützt. Der Vergleich beim Laden ist noch zu bauen (heute prüft das Profil nur, dass eine Prüfsumme und die Quellrevision eingetragen sind).

## 2. Mandanten-, Sitzungs- und Cache-Isolation (P4, Implementiert)

| Regel | Umsetzung | Beleg |
|---|---|---|
| Nie alle Slots löschen | `LlamaServer.reset_cache()` ist auf einem geteilten Server gesperrt (`shared`) | tests/test_slot_broker.py |
| Bindung Sitzung → Slot, Löschen NUR des neu zugewiesenen oder eigenen Slots | `SlotBroker.lease` / `release`; Rechte- oder Personenwechsel ruft `Assistant._bind` → `SlotChat.reset_cache` → nur der eigene Slot | tests/test_slot_broker.py, tests/test_cloud_sessions.py |
| Lässt sich nicht löschen: `cache_prompt: false` als harter Standard | Lease mit `cache=False`, Antwort trägt `cache_isolation: not_assured` | test_scheitert_das_loeschen… |
| Laufende Antworten nie abbrechen | belegte Slots werden weder zugewiesen noch gelöscht; sonst Warten, dann `Overloaded` | test_eine_neue_sitzung_loescht_nur… |
| Kein Server je Mandant | ein geteilter Server, ein Slot je Sitzung | Entscheid 19.12.2026 |
| Mandant und Sitzung aus der Host-Sitzung, nie aus den Worten | `SessionRegistry.ask` weist eine Identität eines anderen Mandanten vor der ersten Frage ab | tests/test_cloud_sessions.py |
| Anhangs-Prüfwert und Rechteentzug | Kennung mit Inhaltsprüfwert (tests/test_vyvy_attachment_binding.py); Rechteentzug → Sitzung zurücksetzen | Zwei-Mandanten-Test gegen die Attrappe |

Nachweisstand: **Attrappe** (echte Sockets und Threads, bildet das Leck von llama.cpp #27148 nach) und **Echtes Modell** (Referenzmodell Qwen3.5-4B Q4_K_M, CPU-Läufer, `tools/mandanten_parallel.py`, Workflow `mandanten-parallel.yml`, Lauf 50498088182, je 4 Wellen mit zwei Mandanten):

| Prüfung | `default` (Flags des Produkts) | `gehaertet` (`--cache-ram 0 --no-cache-idle-slots`) |
|---|---|---|
| parallel_kanarienwort (kein fremdes Codewort) | bestanden | bestanden |
| zwischenspeicher (eigene Sitzung warm, fremde bei 0) | **nicht bestanden**: fremde Sitzung cache_n 769 | bestanden (eigene 769, fremde 0) |
| laufende_antwort (nie abgebrochen) | bestanden | bestanden |
| rechteentzug (nur der eigene Slot gelöscht) | bestanden | bestanden |
| anhangspruefwert (anderer Mandant) | bestanden | bestanden |

**Befund:** Das Löschen des Slots allein genügt mit den Standardflags nicht: der Zwischenspeicher des Servers (`--cache-ram`, `--cache-idle-slots`) stellt den Vorspann der früheren Sitzung in den frisch gelöschten Slot zurück. Hier war es ein gemeinsamer Systemvorspann, aber derselbe Weg trägt jeden früheren Zustand (llama.cpp #27148). Die gehärteten Flags sind deshalb **Pflicht** im Cloud-Betrieb (`core/operating_profiles.json`, `cloud_stufen`), und `tools/mandanten_parallel.py` ist das Gate vor jeder Freigabe einer Serverkonfiguration. Kein fremdes Codewort trat in einer Antwort auf, in keiner Variante; das Modell nannte sein eigenes Codewort nur in 2 von 8 Fällen (Modellqualität des Referenzmodells, kein Kriterium). Noch nicht gedeckt: Verhalten bei mehr Slots als Sitzungen unter GPU-Last, und der Host-Teil bei ersetzten Dateien und Rechteänderung während der Sitzung (`docs/product-interfaces.md`).

## 3. VRAM-Dimensionierung

**Formel [R]:** VRAM ≈ Gewichte + Slots × KV-Speicher je Slot + Rechenpuffer (rund 1–2 GB). Gewichte ≈ Parameter × Bit je Gewicht / 8 (Q4_K_M etwa 4,85, Q6_K 6,56, Q8_0 8,5 Bit). Der KV-Speicher je Slot hängt von Schichtzahl, KV-Köpfen und Kontext des gewählten Modells ab und ist nur mit dessen Konfiguration zu rechnen; er wird im Benchmark gemessen. Messanker **[G]** (CPU, ein Slot): E4B (Q4_0, 4,05 GB Datei) braucht bei Kontext 8192 eine Serverspitze von 6972 MB, also rund 2,9 GB über den Gewichten; E2B bei Kontext 4096 3816 MB.

| Stufe | Nutzer | VRAM | Auslegung |
|---|---|---|---|
| **Pilot** (Eigentümer, erste echte Messung) | 1–10, gleichzeitig 2–4 | 16–24 GB | Modell bis etwa 8 GB Gewichte (Q4/Q6 eines 9B-Modells) oder ein MoE-Modell bis etwa 16 GB; 4 Slots × 8192 Kontext; Reserve ≥ 2 GB |
| **KMU** (später) | Mehrbenutzerbetrieb, 8–20 gleichzeitig | 24–48+ GB | Modell bis etwa 20 GB Gewichte (24–31B Q4) oder MoE bis 35B; 8–16 Slots; KV-Cache quantisiert prüfen |

**Tempo je Strom [R]:** Bei der Erzeugung liest die Karte pro Token (grob) alle aktiven Gewichte einmal; sichtbare Token/s je Strom ≈ Speicherbandbreite × Wirkungsgrad ÷ aktive Gewichte. Mit 70 % Wirkungsgrad **[E]** und den Bandbreiten der Datenblätter (RTX PRO 4000 Blackwell SFF 432 GB/s **[X]**, RTX PRO 6000 Blackwell Max-Q 1792 GB/s **[X]**, L4 300 GB/s und L40S 864 GB/s **[E]**, aus dem Gedächtnis, vor der Anmietung zu prüfen):

| Modell (Gewichte) | RTX PRO 4000 SFF (24 GB) | L4 (24 GB) | L40S (48 GB) | RTX PRO 6000 Max-Q (96 GB) |
|---|---|---|---|---|
| Qwen3.5-9B Q4_K_M (5,9 GB) | 52 | 36 | 103 | 214 |
| Qwen3.5-9B Q6_K (7,9 GB) | 38 | 27 | 76 | 159 |
| Qwen3.5-9B Q8_0 (10,3 GB) | 29 | 20 | 59 | 122 |
| Mistral-Small-3.2-24B Q4_K_M (14,6 GB) | 21 | 14 | 42 | 86 |
| Qwen3.8-27B Q4_K_M (16,8 GB) | 18 | 12 | 36 | 74 |
| Gemma-4-31B-it Q4_K_M (19,0 GB) | 16 | 11 | 32 | 66 |
| Gemma-4-26B-A4B Q4_K_M (MoE, 15,6 GB, 2,4 GB aktiv) | 125 | 87 | 249 | 517 |
| Qwen3.5-35B-A3B Q4_K_M (MoE, 20,9 GB, 1,8 GB aktiv) | 166 | 115 | 333 | 690 |

Lesart: Das Ziel **40 sichtbare Token/s je Strom (C07)** erreichen dichte Modelle nur, wenn Bandbreite ÷ Gewichte hoch genug ist: auf der 24-GB-Karte mit 432 GB/s nur das 9B-Modell in Q4 (und Q6 knapp darunter), auf der 48-GB-Karte ein 24B-Modell gerade so, 27–31B nicht. MoE-Modelle lesen weniger je Token; bei mehreren gleichzeitigen Strömen wählen verschiedene Ströme verschiedene Experten, der Vorteil schrumpft **[E]**. Die Zeit bis zum ersten Inhalt (C06) hängt an der Rechenleistung der Vorbefüllung (Gewichte × 2 Operationen je Prompt-Token) und wird gemessen, nicht geschätzt. Alle Werte dieser Tabelle ersetzt der Benchmark-Lauf.

## 4. Open-Weight-Shortlist für den ersten GPU-Lauf

Signal: deutsche EuroEval-Rangliste (abgerufen 19.12.2026, `research/upstream/eval_signals.json`), kleinerer Wert = besser. **Vorauswahl, kein Beleg** (Rang über viele Aufgaben, nicht über Vyvy-Büroaufgaben; Denkmodelle 🤔 wurden mit Denken bewertet, das Produkt läuft ohne Denken). Lizenz: „Repo“ = in `core/model_packs.json` eingetragen (eigene Lesart, keine Rechtsberatung); „offen“ = vor der Aufnahme am Modell-Repository zu prüfen.

| Rolle | Modell | Signal | Gewichte (Q4_K_M) | Lizenz | Stufe |
|---|---|---|---|---|---|
| Referenzwert | Gemma 4 E2B (eingefroren) | 3,04 | 2,4 GB **[G]** | Apache-2.0 (Repo) | Baseline |
| Basis | Gemma 4 E4B | 2,67 | 4,05 GB **[G]** | Apache-2.0 (Repo) | Baseline |
| Basis | Qwen3.5-4B | 2,26 | 3,5 GB (Q6_K) **[G]** | Apache-2.0 (Repo) | Baseline |
| Kandidat 1 | **Qwen3.5-9B** (🤔) | 1,90 | 5,9 GB **[R]** | Apache-2.0 (Repo) | Pilot |
| Kandidat 2 | Gemma-4-26B-A4B-it (MoE) | 2,20 | 15,6 GB **[R]** | offen (Gemma-4-Pakete im Repo: Apache-2.0) | Pilot (24 GB knapp) / KMU |
| Kandidat 3 | Mistral-Small-3.2-24B-Instruct | 2,17 | 14,6 GB **[R]** | offen | KMU (Pilot nur auf 24 GB mit kleinem KV) |
| Kandidat 4 | Gemma-4-31B-it | 1,82 | 19,0 GB **[R]** | offen | KMU |
| Kandidat 5 | Qwen3.5-35B-A3B (MoE, 🤔) | 1,73 | 20,9 GB **[R]** | offen (Qwen3.5-Pakete im Repo: Apache-2.0) | KMU |
| Kandidat 6 | Qwen3.8-27B (🤔) | 1,69 | 16,8 GB **[R]** | offen | KMU |
| Kontrolle | granite-4.2-8b | – | 5 GB **[E]** | Apache-2.0 (Repo) | Pilot, nur wenn Platz im Lauf |

Die bisherigen Gemma-Wahlen (E2B, E4B) liegen im EuroEval-Signal deutlich hinter den größeren Kandidaten (3,04 / 2,67 gegen 1,69–2,20); das ist **ein externes Signal**, kein Ergebnis auf den Vyvy-Sätzen. Erst der Lauf auf derselben Suite (Paare, Gespräche, Kontrast, Auswahl, Varianten, Varianten2) entscheidet. Kein Kandidat wird vor dieser Messung gesetzt (`core/model_registry.json`: Klassen `cloud-pilot` und `cloud-kmu` bleiben ohne Rollen). Lizenz „offen“ heißt: nicht aufnehmen, bevor der Lizenztext des Modell-Repositorys gelesen und in `research/license_terms.json` eingetragen ist; Aufnahme ins Produkt braucht die Rechtsprüfung des Eigentümers (C14).

## 5. Welche EU-GPU-Umgebung als Nächstes bereitzustellen ist

Quellen **[X]** (abgerufen 19.12.2026, Preise ohne Mehrwertsteuer, nicht vertraglich geprüft): [Hetzner GPU-Server](https://www.hetzner.com/dedicated-rootserver/matrix-gpu/) – GEX45: RTX PRO 4000 Blackwell SFF, 24 GB, Intel i5-13500, 64 GB RAM, 214 € je Monat, 209 € Einrichtung, Standort Helsinki; GEX131: RTX PRO 6000 Blackwell Max-Q, 96 GB, 24 Kerne, ab 256 GB RAM, ab 1.499 € je Monat, 1.499 € Einrichtung, Standorte Falkenstein (Deutschland) und Helsinki. Scaleway (Paris, Warschau; Preise laut Drittquellen, nicht auf scaleway.com geprüft): L4 24 GB rund 0,79 € je Stunde, L40S 48 GB rund 1,47 € je Stunde, H100 PCIe 80 GB rund 2,87 € je Stunde ([Übersicht](https://www.qovery.com/blog/european-gpu-cloud-alternatives-aws-azure-comparison)).

**Empfehlung für den ersten Lauf: eine einzelne Scaleway-Instanz mit L40S (48 GB), stundenweise, Standort Paris (EU).**
- Sie deckt Pilot (alle Kandidaten, die in 24 GB passen) **und** KMU (bis 48 GB) in einem Lauf ab; ein Messtag von etwa 8–10 Stunden kostet bei 1,47 €/h rund 12–15 € **[R]** (Preis zu bestätigen); keine Vertragsbindung, die Instanz wird danach gelöscht.
- Die Bandbreite (864 GB/s **[E]**) liegt über der 24-GB-Pilotkarte (432 GB/s); die Pilotwerte werden darum nicht übernommen, sondern mit einem auf 24 GB begrenzten Modell und der Bandbreite der 24-GB-Karte (Tabelle in Abschnitt 3) rechnerisch eingeordnet. Soll der Pilot-Betrieb auf Hetzner GEX45 laufen, ist ein zweiter, kurzer Lauf dort die Bestätigung (Einrichtung 209 € fällt an; vorher klären, ob eine Kündigung vor Ablauf gebührenfrei ist).
- Für den dauerhaften KMU-Betrieb in Deutschland kommt nach der Messung Hetzner GEX131 (Falkenstein, 96 GB) in Frage; sonst stundenweise Instanzen.
- Rechtlich zu klären **vor** der Anmietung (C14, Eigentümer und Fachpersonal): Auftragsverarbeitungsvertrag mit dem Hoster, Unterauftragsverarbeiter, Standort der Daten, Löschung der Platten nach dem Lauf. Für den Benchmark-Tag mit synthetischen Daten (keine Kundendaten) ist das Risiko klein; trotzdem dort keine Partner- oder Kundendaten ablegen.

**Was ich am Messtag brauche:** eine Instanz mit Ubuntu LTS, SSH-Zugang des Eigentümers (kein Secret an mich), CUDA-Treiber; ich liefere die Befehlsfolge, der Eigentümer führt sie aus und gibt die Ergebnisdateien zurück (`gpu-benchmark.json`, Qualitätsdateien). Kein Zugriff meinerseits auf den Hoster, keine Schlüssel in diesem Repository.

## 6. Der eine standardisierte Benchmark-Lauf (vorbereitet)

Auf der Instanz, neben dem Modellserver (Befehle in dieser Reihenfolge):
1. Server starten (Beispiel): `llama-server -m <Datei> -c <N×Kontext> -np <N> -ngl 99 --slot-save-path slots --jinja --reasoning off --host 127.0.0.1 --port 8080` plus `--cache-ram 0 --no-cache-idle-slots` (Pflicht, siehe Abschnitt 2).
2. `python tools/gpu_benchmark.py --url http://127.0.0.1:8080 --streams 1,2,4,8 --parallel 4 --mandanten --dauer-min 120 --qualitaet paare,gespraech,kontrast,auswahl,varianten,varianten2 --klasse professional --meta '{"modell": "...", "sha256": "...", "gpu": "L40S"}' --out gpu-benchmark.json`
   - **Tempo und TTFT** je Parallelität (C06, C07), **Grafikspeicher** über den ganzen Lauf (`nvidia-smi`), **Dauerlauf** mit gleichzeitigen Sitzungen und eigenen Codewörtern (C09, 120 Minuten), **Mandanten-Isolation** am laufenden Server (C10, C11) und **Qualität** über `tools/cloud_lab.py suite --extern` (neuer Anschluss für einen laufenden Server; C01, C02, C04, C05, C08 mit P95 je Satz).
3. Das Urteil je Kriterium steht in der Ergebnisdatei: erreicht, verfehlt oder nicht gemessen; es wird nie geschätzt. Der Lauf ist erst ein **EU-GPU-Test**, wenn er auf der freigegebenen Instanz lief; gegen die Attrappe (tests/test_gpu_benchmark.py) ist er nur eine **Attrappe**.

Noch zu bauen, sobald die Instanz feststeht: CUDA-Bau des gepinnten Servers samt Image; Prüfsummenvergleich beim Laden der Gewichte (C15 a); Gateway mit Rate-Limit; die Zuordnung der Aufgabenarten zu den zwei P95-Grenzen (15 s und 30 s) in der Auswertung (C08); Zwei-Slot-Last-Test mit mehr Sitzungen als Slots auf der GPU.
