Upstream-Referenz: https://github.com/ggml-org/llama.cpp/issues/32316 (ggml-org/llama.cpp#32316, Stand 2026-11-19, Status open)
Nachweisstufe der Quelle: Hypothese des Melders. Ein fremder Bericht belegt nicht, dass Vyvy betroffen ist; Fremdwerte sind keine Vyvy-Messwerte.
Betroffene Vyvy-Komponente: vyvy_core/context.py, vyvy_core/llm.py
Lizenz der Quelle: MIT
Gemeldete Revisionen: nicht erkennbar; unsere gepinnten: Fork ba8becbe8, Upstream 8387d233a.
Erkannte Bereiche: context, qwen35, tool, ttft (Punktzahl 19.5).

Auszug (unvertrauenswürdig, gekürzt):
> ### Hardware
> 
> MBP M1 Max 64GB
> 
> ### Models
> 
> Qwen 3.5 9B ; Qwen 3.8 27B
> 
> ### Problem description & steps to reproduce
> 
> When running llama-server with a Qwen3.5 model (IMROPE), `--cache-reuse` is silently
> disabled at boot, causing every follow-up turn to re-prefill the entire conversation
> (~42–48 s for ~20K tokens at ~460 tok/s). The KV cache is never reused between turns.
> 
> I srv load_model: initializing, n_slots = 1, n_ctx_slot = 65536, kv_unified = 'true' W srv load_model: cache_reuse is not supported by this context, it will be disabled
> 
> **Command:**
> ```shell
> llama-server --model Qwen3.5-9B-

Problemstellung: Prüfen, ob die gemeldete Wirkung auf der CPU-Runtime mit Qwen3.5-4B Q4_K_M auftritt.
Nächster Entwicklungsschritt (Reproduktion und Vergleichsbenchmark): tools/cache_repro.py: Folgeanfragen mit Qwen3.5-4B auf der CPU messen (Anteil aus dem Cache bedient)
Abnahmekriterien: Messwert gegen die eigene Referenz mit denselben Prompts und gepinnten Revisionen; Qualitätstor und Büroabnahme (Entwicklungssatz) ohne Verschlechterung; Ergebnis mit Lauf-ID in research/DECISIONS.md.
Ressourcenbedarf: ein GitHub-Lauf auf einem freien Läufer, keine GPU.
Rückfallstrategie: keine Übernahme; bisherige Runtime bleibt Referenz, llama.cpp-cpu bleibt Basis.
upstream-id: ggml-org/llama.cpp#32316
Labels (vorgesehen): context, performance, upstream
Zusatz: Die zusammenhängende Meldung ggml-org/llama.cpp#21903 (Werkzeugaufruf-Folgeanfragen, CUDA) wird mit derselben Messung (Variante t3/t4 in tools/cache_repro.py) geprüft und hier nachgeführt, kein eigenes Ticket. Messlauf: cache-repro.yml (Lauf 47824653174).
