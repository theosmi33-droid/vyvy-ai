# Prüfung der tatsächlich verwendeten Bibliotheksversionen

Quelle: OSV (api.osv.dev). Geprüft wird die genau festgelegte Version oder der genau festgelegte Commit; eine Anforderung ohne Version wird gemeldet, nicht geraten.

Einträge: 28, ohne festgelegte Version: 1, mit Befund: 7 (178 Meldungen). Davon Produkt (Anforderungsdatei der Anwendung und Laufzeit): 7 Einträge, 0 mit Befund; der Rest sind Test-, Mess- und Forschungsumgebungen (`ci`), die nicht ausgeliefert werden.

| Bereich | Art | Name | Version | Stand | Meldungen | Fundort |
|---|---|---|---|---|---|---|
| product | git | ggml-org/llama.cpp | 6a5d03ca8e7db71cac7dd60e3c2e3bd9f768e29f | none_known | - | .github/workflows/backend-ab.yml |
| product | git | ggml-org/llama.cpp | 8387d233a5c1024f236c53ce6d9dea8087deb535 | none_known | - | .github/workflows/bandwidth-ladder.yml, .github/workflows/compute-matrix.yml |
| product | git | ggml-org/llama.cpp | 9921cd4d82c0e3986887aa4b376f9446729ef8a3 | none_known | - | .github/workflows/router-train.yml |
| product | git | PrismML-Eng/llama.cpp | ba8becbe83fc7026ead9775f9f9696b576f64417 | none_known | - | .github/workflows/acceptance.yml, .github/workflows/bonsai-bench.yml |
| product | pypi | cryptography | 51.0.1 | none_known | - | .github/workflows/product-lifecycle.yml, .github/workflows/tests-platform.yml |
| ci | pypi | datasets | 5.2.0 | none_known | - | .github/workflows/export-preflight.yml, .github/workflows/granite-preflight.yml |
| ci | pypi | gguf | 0.17.1 | none_known | - | .github/workflows/research-model.yml, .github/workflows/research-worker.yml |
| product | pypi | huggingface_hub | 0.36.2 | none_known | - | .github/workflows/archive-to-private.yml, .github/workflows/bench-client.yml |
| ci | pypi | hypothesis | 6.170.32 | none_known | - | .github/workflows/tests-platform.yml, .github/workflows/tests.yml |
| ci | pypi | kaggle | 2.2.5 | none_known | - | .github/workflows/collect.yml, .github/workflows/kaggle-diag.yml |
| ci | pypi | litert-lm-api | 0.20.1 | none_known | - | .github/workflows/composed-bench.yml, .github/workflows/engine-pair.yml |
| ci | pypi | litert-torch | 0.11.1 | none_known | - | .github/workflows/litert-export.yml |
| product | pypi | llama-cpp-python | 0.3.16 | none_known | - | requirements.txt |
| ci | pypi | llama-cpp-python | 0.3.38 | none_known | - | research/requirements-runtime-next.txt |
| ci | pypi | numpy | - | unpinned | - | tools/semantic-kernel-requirements.txt, tools/semantic-requirements.txt |
| ci | pypi | openvino-genai | 2026.5.1.0 | none_known | - | .github/workflows/openvino-compare.yml |
| ci | pypi | peft | 0.17.1 | none_known | - | .github/workflows/research-model.yml |
| ci | pypi | psutil | 7.1.3 | none_known | - | .github/workflows/product-real-platforms.yml |
| ci | pypi | pypdf | 6.1.3 | findings | GHSA-23w6-3w8w-8484, GHSA-248m-82v9-q6g6, GHSA-2q4j-m29v-hq73, GHSA-2rw7-x74f-jg35, GHSA-39mj-jf6j-2qj3, GHSA-3crg-w4f6-42mx | .github/workflows/litert-export.yml, .github/workflows/product-check.yml |
| ci | pypi | pytest | 8.3.3 | findings | GHSA-6w46-j5rx-g56g, PYSEC-2026-1845 | .github/workflows/tests-platform.yml, .github/workflows/tests.yml |
| ci | pypi | sentence-transformers | 5.1.2 | findings | GHSA-jhr6-gm9c-rqjv, PYSEC-2026-4164 | tools/semantic-kernel-requirements.txt, tools/semantic-requirements.txt |
| ci | pypi | six | 1.17.0 | none_known | - | .github/workflows/collect.yml, .github/workflows/kaggle-diag.yml |
| ci | pypi | torch | 2.4.1 | findings | GHSA-3749-ghw9-m3mg, GHSA-53q9-r3pm-6pq6, GHSA-63cw-57p8-fm3p, GHSA-887c-mr87-cxwp, GHSA-c678-jfcj-6jmf, GHSA-f4hp-rmr7-r7v8 | tools/semantic-requirements.txt |
| ci | pypi | torch | 2.6.0 | findings | GHSA-3749-ghw9-m3mg, GHSA-63cw-57p8-fm3p, GHSA-887c-mr87-cxwp, GHSA-c678-jfcj-6jmf, GHSA-f4hp-rmr7-r7v8, GHSA-qfhq-4f3w-5fph | tools/semantic-kernel-requirements.txt |
| ci | pypi | torch | 2.9.1 | findings | GHSA-63cw-57p8-fm3p, GHSA-qfhq-4f3w-5fph, GHSA-rrmf-rvhw-rf47, PYSEC-2026-139, PYSEC-2026-2286 | .github/workflows/research-model.yml, .github/workflows/research-worker.yml |
| ci | pypi | transformers | 4.57.6 | findings | GHSA-29pf-2h5f-8g72, GHSA-69w3-r845-3855, GHSA-fgcw-684q-jj6r, GHSA-x9r9-c232-4q39, GHSA-xrqw-3rrv-vx5w, PYSEC-2025-217 | .github/workflows/research-model.yml, .github/workflows/research-worker.yml |
| ci | pypi | transformers | 5.27.0 | none_known | - | .github/workflows/export-preflight.yml, .github/workflows/granite-preflight.yml |
| ci | pypi | trl | 1.20.0 | none_known | - | .github/workflows/export-preflight.yml, .github/workflows/granite-preflight.yml |
