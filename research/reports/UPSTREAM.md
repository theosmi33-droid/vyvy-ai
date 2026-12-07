# Upstream-Bericht

Erzeugt von `tools/upstream_triage.py report`. Quellen und Cursor: `research/upstream/`. Fremdwerte sind keine Vyvy-Messwerte.

## Offene Vyvy-Tickets aus Upstream-Funden

- docling-project/docling#4705 → Vyvy-Ticket 40: Threaded PDF pipeline renders pages far ahead of the models, so peak memory grows with document length (reproduziert) – Ergebnis: siehe 4706
- docling-project/docling#4706 → Vyvy-Ticket 40: Upstream: perf(pdf): bound pages in flight in the threaded pipeline (docling-project/docling#4706) (reproduziert) – Ergebnis: Lauf 47834059256: Spitzenspeicher bei 500 Seiten 8,0 GiB vorher, 2,6 GiB nachher (2,3 mit Grenze 4); Zeit je Seite +40 bis 70 %; kein Seitenverlust in 12 Läufen. Übernahme ab Commit cefbff1b3 mit Grenze 4 auf Edge.
- ggml-org/llama.cpp#20436 → Vyvy-Ticket intern: Fused GDN kernel: column-wise state access causes cache thrashing on Metal/CUDA/CPU (behoben vor unserer Revision) – Ergebnis: Korrektur 'graph : remove redundant GDN state transposes' (#20443, Merge e30f1fdf7, 13.03.2026) ist in unserem Fork-Stand ba8becbe8 und im Upstream-Stand 8387d233a enthalten (Vergleich über die GitHub-Schnittstelle: beide 'ahead'). Der Transpositions-PR #20437 selbst wurde nicht gemergt. Kein Handlungsbedarf; Fremdwerte (Metal) gelten nicht für die CPU.
- ggml-org/llama.cpp#21903 → Vyvy-Ticket 38: Eval bug: Tool calling on qwen3.5 often triggers a promp reprocessing in the next turn (nicht betroffen) – Ergebnis: Werkzeugaufruf-Folgeanfragen (t3/t4) werden mit Standardflags aus dem Cache bedient (66 bzw. 92 neue Token von 3146 bzw. 3172).
- ggml-org/llama.cpp#26827 → Vyvy-Ticket intern: fix(mtp): serialize multi-ubatch decode execution (nicht betroffen) – Ergebnis: Fehler liegt im Tensor-Split der GPU-Backends bei MTP-Vorbefüllung (CUDA, zwei GPUs); die CPU-Runtime und Qwen3.5-4B auf einem Gerät sind nicht beteiligt. Wiedervorlage, sobald MTP für unsere Basis eingeführt wird.
- ggml-org/llama.cpp#31951 → Vyvy-Ticket intern: Feature Request: backport ik_llama.cpp speed improvements. (nicht reproduziert) – Ergebnis: Der Melder nahm die Beschleunigung nach eigener Nachmessung als Fehlalarm zurück (zufällige CPUs der Läufer). Eigene Messung (Lauf 47808187598, Qwen3.5-4B Q4_K_M, 4 Threads): Prism-Fork 11,3, aktuelles llama.cpp 8,9, ik_llama.cpp 8,9 Token/s: kein Vorteil von ik_llama.cpp auf diesem Läufer. Läufer-CPUs wechseln; Wiederholung nur auf fester Zielhardware.
- ggml-org/llama.cpp#32316 → Vyvy-Ticket 38: Upstream: Server bug: cache reuse disabled for IMROPE models (Qwen3.5), full re-prefill on every fol (ggml-org/llama.cpp#32316) (nicht betroffen) – Ergebnis: Auf der CPU nur mit --ctx-checkpoints 0 reproduzierbar (Lauf 47824653174): Standardflags 98,6 % aus dem Cache, Folgeanfrage 3 s gegen 80 s; mit Checkpoints aus wertet jede Runde alles neu aus. Fork und Upstream gleich. Regressionstest tests/test_runtime_flags.py.
- ggml-org/llama.cpp#32776 → Vyvy-Ticket intern: Eval bug: draft-model speculative decoding ~2.2–2.4× slower on Qwen3.5 (Gated DeltaNet hybrid), CUDA — non-hybrid Qwen3 control loses only 10–18% at same acceptance (reproduziert) – Ergebnis: Auf der CPU bestätigt: Qwen3.5-4B mit Qwen3.5-0.8B als Entwurf läuft mit dem 0,15- bis 0,45-fachen der Basisgeschwindigkeit (Lauf 47817119944, Annahme 8 bis 35 %), bei Entwurfslänge 4 und 8 weichen die Antworttexte ab. Entscheidung: kein Entwurfsmodell im Produktpfad (research/DECISIONS.md, 07.12.2026). Fremdwerte (CUDA) werden nicht übernommen.
- ggml-org/whisper.cpp#3923 → Vyvy-Ticket intern: ggml-org/whisper.cpp#3923 (nicht reproduziert) – Ergebnis: Zu kurze Aufnahmen (100 und 4 Float-Samples) ergeben im gepinnten whisper-cli keinen Sanitizer-Fund; PR 3925 nicht gemergt, Gate verlangt mindestens 0,1 s.
- ggml-org/whisper.cpp#4113 → Vyvy-Ticket intern: whisper_full: the VAD time mapping of one call is applied to a later call made without VAD (whisper-server returns shifted timestamps) (nicht betroffen) – Ergebnis: Betrifft nur einen langlebigen Kontext, der Aufrufe mit und ohne VAD mischt (whisper-server). Vyvy startet je Datei einen eigenen Prozess (whisper-cli) ohne VAD; kein Handlungsbedarf, Wiedervorlage falls ein Dauerserver oder VAD eingeführt wird.
- ggml-org/whisper.cpp#4122 → Vyvy-Ticket 39: ggml-org/whisper.cpp#4122 (behoben vor unserer Revision) – Ergebnis: PR 4122 (284029c07) ist Vorfahre von 86c489069; Anfragen mit wechselnden VAD-Einstellungen liefern gleiche Zeiten wie ein frischer Server (Lauf 47833271254).
- ggml-org/whisper.cpp#4229 → Vyvy-Ticket 39: Upstream: Heap buffer overflow in remote, unauthenticated request using diarize via read_audio_from_ (ggml-org/whisper.cpp#4229) (reproduziert) – Ergebnis: Mit Sanitizer im gepinnten Stand 86c489069 reproduziert (Lauf 47834164229): RF64-Anspruch 2^63+1 Bilder, Diarisierungspfad heap-buffer-overflow, einfacher Pfad std::length_error-Abbruch. Alle anderen 12 Fälle ohne Sanitizer-Fund. Abgesichert durch vyvy_core/audio_guard.py (nur einfaches RIFF/WAVE), keine Diarisierung, kein whisper-server im Produktpfad.

## Höchste Punktzahlen (noch ohne Ticket)

| Punkte | Quelle | Art | Nachweis | Titel |
|---|---|---|---|---|
| 16.5 | QwenLM/Qwen3.5#238 | issue | hypothesis | Tamil (agglutinative-language) quality regression vs Qwen3.6-27B, not fixed by better Delt |
| 15.0 | PrismML-Eng/llama.cpp#501 | pr | proposed_fix | cuda: don't skip GET_ROWS when the GDN state cache may be reused |
| 15.0 | PrismML-Eng/llama.cpp#520 | issue | hypothesis | Misc. bug: qwen35 MTP chain assert checks ubatch.embd instead of embd_state → SIGABRT with |
| 15.0 | ggml-org/llama.cpp#33697 | pr | merged | sycl : Add GGML_OP_TOP_K_MASK support |
| 14 | PrismML-Eng/llama.cpp#282 | issue | report | Vulkan BC-250 results: packed FP16 PQ2_0 prefill and GDN state-copy fusion |
| 14.0 | PrismML-Eng/llama.cpp#485 | pr | proposed_fix | sycl: run Hadamard-hinted MUL_MAT with src1 broadcast over ne[3] on the FWHT kernel |
| 14.0 | guidance-ai/llguidance#431 | pr | proposed_fix | Fix overflow in signed 64-bit integer ranges |
| 13.5 | PrismML-Eng/llama.cpp#426 | issue | hypothesis | Eval bug: LLAMA_MTP_CHAIN=1 aborts in build_chain() for any --spec-draft-n-max >= 2 |
| 13.0 | ikawrakow/ik_llama.cpp#2544 | pr | closed_unmerged | docs : add tested GPU configuration to parameters.md |
| 12.5 | PrismML-Eng/llama.cpp#506 | issue | report | Misc. bug: HIP segfaults in hipStreamCreateWithFlags on gfx1201 (RX 9070 XT) for every Bon |
| 12.5 | PrismML-Eng/llama.cpp@prism-b12178-03ec600 | release | release | prism-b12178-03ec600 |
| 11.5 | ikawrakow/ik_llama.cpp#3084 | pr | merged | DSV4: stop per-token KV cell scans at used_max |
| 11.5 | unslothai/unsloth@v0.1.923-beta | release | release | Inkling 1.9x faster inference + Training |
| 11.0 | ggml-org/llama.cpp#33946 | pr | proposed_fix | llama : layer-wise prefill for host MoE experts |
| 11.0 | guidance-ai/llguidance#461 | pr | proposed_fix | Add an opt-in named-key policy for root JSON objects |
| 11.0 | ikawrakow/ik_llama.cpp#3093 | pr | proposed_fix | MoE cache: direct expert-id lookups for the overlap path (LLAMA_MOE_DIRECT_IDS) |
| 10.5 | PrismML-Eng/llama.cpp#522 | pr | proposed_fix | qwen35: fix MTP chain abort when batch has no embeddings |
| 10.5 | PrismML-Eng/llama.cpp@prism-b12220-41c86f7 | release | release | prism-b12220-41c86f7 |
| 10 | PrismML-Eng/llama.cpp#319 | pr | proposed_fix | llama/cuda: tiered KV cache (--kv-vram-cells): VRAM head, pinned-host tail in one VMM rang |
| 10 | docling-project/docling.rs#1270 | pr | merged | fix(chunker): honor use_markdown_tables — Markdown table chunks with repeated headers |
