# Fremde Open-Source-Bausteine: Herkunft, Lizenz, Stand

Stand 09.12.2026. Zweck: für jeden fremden Baustein, den die Beschleunigung nutzt oder geprüft hat, Herkunft, Lizenz und Status an einer Stelle. Lizenzangaben stammen aus den Repositorys der Projekte und sind vor einer Auslieferung mit der Stückliste (`research/sbom/`) und `NOTICE` abzugleichen; eine rechtliche Prüfung ersetzt das nicht (Register: `legal_review`). „Gemessen“ heißt: auf der Cloud-Maschine des GitHub-Läufers, nicht auf Zielhardware.

| Baustein | Herkunft | Lizenz | Rolle | Status |
|---|---|---|---|---|
| llama.cpp (Commit `8387d233a`) | ggml-org | MIT | Laufzeit des Produkts (`llama-server`), Spekulationsarten, Grammatik | im Produkt; Spekulation (N-Gramm, Gemma-MTP) gemessen, auf der 2-Kern-Maschine nicht schneller, Standard aus |
| ggml | ggml-org | MIT | Rechenkerne unter llama.cpp | im Produkt über llama.cpp |
| ik_llama.cpp (Commit `6a5d03ca8`) | ikawrakow | MIT | Vergleichslaufzeit mit eigenen CPU-Kernen | nur Experiment; Server lehnt das Produkt-Flag `--lazy-mode` ab (belegt im Protokoll des Laufs 48364037952), Experiment-Hülle entfernt dieses eine Flag; Messung steht aus |
| Gemma-4-Assistenten (MTP-Entwurfsmodell) | Google | Apache-2.0 | Entwurfsmodell für `draft-mtp` | gemessen, nicht im Produkt |
| LiteRT-LM | Google | Apache-2.0 | Alternative Laufzeit | nur gelesen, nicht gebaut; Binärdownload braucht Freigabe des Eigentümers |
| OpenVINO GenAI | Intel | Apache-2.0 | Alternative Laufzeit | nur gelesen, nicht gebaut |
| XGrammar | mlc-ai | Apache-2.0 | Grammatikbeschränkte Ausgabe | nicht eingebunden; die GBNF-Grammatik von llama.cpp genügt (`vyvy_core/route_schema.py`) |
| LLMLingua | Microsoft | MIT | Prompt-Kompression | nicht eingebunden; Prompt-Cache (98 % Treffer) macht den Prefill billig |
| SGLang, vLLM | LMSYS, vLLM-Projekt | Apache-2.0 | Serving-Laufzeiten für Grafikkarten | nicht geeignet (nur CPU); nicht geprüft |

## Hinweise zur Belegbarkeit

Die Aussagen zu ik_llama.cpp, LiteRT-LM und OpenVINO GenAI beruhen auf gelesenem Quelltext über ein Hilfswerkzeug ohne Zeilennummern; wo ein Beleg nur Datei und Symbol nennt, ist die Aussage vor einer Entscheidung am Commit nachzuprüfen. Was dort nicht belegt ist, steht in den Berichten als UNBELEGT.

## Regel

Ein fremder Baustein kommt erst ins Produkt, wenn (1) Lizenz und Herkunft hier und in `NOTICE` stehen, (2) der Quellcommit festgelegt und im Bauschlüssel enthalten ist, (3) eine ABBA-Messung auf derselben Maschine einen Gewinn ohne Qualitätsverlust zeigt und (4) ein Schalter mit Rückweg besteht.
