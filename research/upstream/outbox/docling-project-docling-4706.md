Upstream-Referenz: https://github.com/docling-project/docling/pull/4706 (docling-project/docling#4706, Stand 2026-12-07, Status closed, gemergt)
Nachweisstufe der Quelle: gemergte Implementierung. Ein fremder Bericht belegt nicht, dass Vyvy betroffen ist; Fremdwerte sind keine Vyvy-Messwerte.
Betroffene Vyvy-Komponente: vyvy_core/inputs.py (Dokumentadapter)
Lizenz der Quelle: MIT
Gemeldete Revisionen: nicht erkennbar; unsere gepinnten: keine eingebunden.
Erkannte Bereiche: cpu, docs, ram, ttft (Punktzahl 11.5).

Auszug (unvertrauenswürdig, gekürzt):
> The producer in `StandardPdfPipeline._build_document` fed pages as fast as the first stage accepted them. On CPU the preprocess stage renders pages far ahead of the layout/table/OCR stages, so up to `queue_max_size` pages per queue wait with their rendered images and peak memory grows with the document length.
> 
> This adds `max_pages_in_flight` to `PdfPipelineOptions`. The producer takes a slot before handing a page to the first stage, and the slot is released when the page comes out of the output queue (successful or failed). A producer waiting for a slot stops when the pipeline closes, so time

Problemstellung: Prüfen, ob die gemeldete Wirkung auf der CPU-Runtime mit Qwen3.5-4B Q4_K_M auftritt.
Nächster Entwicklungsschritt (Reproduktion und Vergleichsbenchmark): Dokumentadapter: Spitzenspeicher und Zeit je Seite an synthetischen PDFs messen
Abnahmekriterien: Messwert gegen die eigene Referenz mit denselben Prompts und gepinnten Revisionen; Qualitätstor und Büroabnahme (Entwicklungssatz) ohne Verschlechterung; Ergebnis mit Lauf-ID in research/DECISIONS.md.
Ressourcenbedarf: ein GitHub-Lauf auf einem freien Läufer, keine GPU.
Rückfallstrategie: keine Übernahme; bisherige Runtime bleibt Referenz, llama.cpp-cpu bleibt Basis.
upstream-id: docling-project/docling#4706
Labels (vorgesehen): context, performance, upstream
