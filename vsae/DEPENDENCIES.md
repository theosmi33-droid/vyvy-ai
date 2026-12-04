# Abhängigkeiten von Vyvy (VSAE und Forschung)

Jede Abhängigkeit mit Zweck, Lizenz, Austauschbarkeit und Risiko. Neue Einträge gehören mit dem Commit hierher, der sie einführt.

| Paket | Version | Zweck | Lizenz | Quellcode | Austausch | Risiko | Eigene Alternative |
|---|---|---|---|---|---|---|---|
| pypdf | 6.1.3 (fest) | Text und Seitenstruktur aus PDF (`vsae/documents/pdf.py`, einzige Importstelle) | BSD-3-Clause | ja, reines Python | hinter `ingest`: PDFium, PDFBox oder Docling möglich | feindliche Dateien können einen reinen Python-Leser verlangsamen; kein Ausführen von Inhalten; Isolation im Dokumentprozess fehlt noch | nein, ein PDF-Leser ist sicherheitskritisch und groß; Eigenbau erst mit Nachweis |
| llama-cpp-python | 0.3.16 (Produkt), 0.3.38 (Kandidat) | Inferenz für GGUF (`vsae/runtime/llama_cpp_backend.py`, einzige Importstelle neben compat) | MIT | ja | hinter `Backend`: native llama.cpp, ONNX Runtime, bitnet.cpp | neue Architekturen erst in späteren Versionen; Kandidatenspur, bis eine Kontrollmessung regressionsfrei ist | eigene Kernel später, nicht jetzt |
| gguf | 0.17.1 (nur Forschung) | Schreiben der GGUF-Datei beim Export des MicroMoE | MIT | ja | eigener Schreiber möglich (das Format ist offen) | nur Export, nicht in der Produktlaufzeit | ja, klein |
| torch (CPU) | 2.9.1 (nur Forschung) | Training und Referenzrechnung des MicroMoE | BSD-3-Clause | ja | ONNX als zweiter Weg geplant | groß, nur in der Cloud | nein |
| transformers | 4.57.6 (nur Forschung) | Basismodelle laden, Tokenizer | Apache-2.0 | ja | – | – | nein |
| safetensors | (nur Forschung) | Gewichtsformat ohne Pickle | Apache-2.0 | ja | – | – | Kopfleser in `vsae/model/spec.py` liest ohne die Bibliothek |
