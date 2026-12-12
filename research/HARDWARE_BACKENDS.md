# Wiederverwendbare Laufzeiten: Windows ML, ONNX Runtime (GenAI), Foundry Local (Stand 12.12.2026)

**Herkunft und Verlässlichkeit:** Bericht einer lesenden Websuche (Microsoft Learn, GitHub, onnxruntime.ai, einzelne Drittquellen), vom Forschungsleiter **nicht selbst nachgeprüft**. Evidenzklassen wie im Bericht: B = belegt (offizielle Doku oder Lizenztext), A = abgeleitet, U = unbelegt. Zeilen mit Drittquellen (Modellkatalog, Gemma-4-Umwandlung) haben niedrige bis mittlere Verlässlichkeit; Lizenz- und Betriebssystemzeilen hohe. Webinhalte wurden als Daten behandelt. Es wurde nichts installiert, heruntergeladen oder ausgeführt.

**Rahmen:** Die Modellbasis (Gemma-4-E2B und E4B, Rückfall Qwen3.5-4B) ist bis 31.12.2026 eingefroren, der Freeze-Ablauf ist keine Genehmigung eines Wechsels. Das ist eine Belegsammlung für spätere Entscheidungen, keine Migrationsvorbereitung. Die qualifizierten Pfade (llama.cpp, LiteRT-LM) bleiben Referenz.

| Punkt | Windows ML | ONNX Runtime (ORT) und GenAI | Foundry Local |
|---|---|---|---|
| Lizenz | U (Windows ML selbst); ist laut Doku die von Windows unterstützte Kopie von ORT; die zusätzlichen Ausführungsanbieter haben eigene Lizenzen | B: MIT, Copyright Microsoft; Verkauf und Weitergabe erlaubt, Hinweis beibehalten; GenAI ebenfalls MIT | B: SDK MIT, CLI unter den Microsoft Software License Terms, jedes Modell mit eigenen Bedingungen; U: Lizenz des Runtime-Pakets |
| Betriebssystem | B: Windows mit Windows App SDK, x64 oder ARM64; CPU und DirectML überall, NPU-/GPU-Anbieter erst ab Windows 11 24H2; Python 3.10 bis 3.13; nur Windows | B: keine Liste auf der Installationsseite; verlangt VC++-2019-Runtime und Locale en_US.UTF-8; Linux und macOS üblich, hier nicht ausdrücklich bestätigt | B: Windows, macOS (nur Apple Silicon), Linux; Python ab 3.11; U: Mindestversion Windows |
| CPU allein | B: ja, ohne weitere Einrichtung | B/A: ja (CPU-INT4-Beispiel) | B: Rückfall auf CPU bei fehlender Beschleunigung |
| Offline nach Installation | B: läuft ohne Internet, Erweiterungen werden bei Bedarf geladen (nur Windows 11 24H2); U: Konto, Telemetrie | A: lokale Bibliothek, Modelle lokal; U: Telemetrie | B: kein Azure-Abo, Prompts bleiben lokal; Internet für Modell- und Anbieter-Downloads, optional Diagnosedaten; U: Telemetriepflicht |
| Größe, Abhängigkeiten | B: geteilt oder eigenständig; U: Größe | B: Pakete `onnxruntime`, `onnxruntime-genai`; U: Größe | B: Runtime etwa 20 MB; Anbieterpakete können groß sein |
| Gemma-4, Qwen | B: nur ONNX; U: Gemma 4 und Qwen nicht dokumentiert | B/A: Gemma 4 laut Release-Notes ab v0.14.0, Qwen3.5 ab v0.16.0; Umwandlung nötig; Drittquelle: E2B und E4B nur manuell konvertierbar (möglicherweise veraltet); U: E2B und E4B auf CPU lauffähig; GGUF wird nicht gelesen (A) | A (Drittquellen): Qwen3.5 0,8B bis 9B laut Maintainer-Diskussion vom 24.06.2026, Gemma-4-E2B (6,0 GB) in einer Drittquelle; U: E4B; nur kuratierter ONNX-Katalog |
| INT4 auf CPU | U | B: CPU-Variante für Phi-3-mini; für Gemma 4 und Qwen3.5 U | Modelle „quantisiert“; U: Bitbreite je Modell |
| Speicher im Betrieb | U | U | U (nur Dateigrößen aus Drittquelle) |
| Reifegrad | B: Doku aktuell (09.12.2026); CG-Anbieter experimentell; U: GA-Datum | B: v0.20.0 vom 14.11.2026; GenAI-API laut Doku „preview“ | B: CLI öffentliche Vorschau; SDK 2.2.1; U: SDK-Status |
| Integration in Python mit eigener Oberfläche | A: Python-Anbindung hängt am Windows App SDK, unter Linux und macOS nicht nutzbar, ein zweiter Pfad wäre nötig | A: `pip install onnxruntime-genai` genügt; Aufwand für Gemma-4-Umwandlung und Tests kommt dazu | A: `pip install foundry-local-sdk`, läuft im Prozess; Katalog kuratiert, eigene Modelle eingeschränkt |
| Bekannte Einschränkungen | Anbieter-Download nur Windows 11 24H2; auf Windows 10 bleibt CPU/DirectML | Gemma 4 jung: ältere Builds scheiterten (Issue #2062: Per-Layer-Embeddings, variable Kopfdimensionen, KV-Cache-Sharing); offizielle Doku nennt Gemma 4 nicht | Modelle nur per Download (Vorinstallation offline unbelegt); kein Mehrbenutzer-Serverbetrieb vorgesehen |

## Was eine Migration allein wegen theoretischer Vorteile nicht rechtfertigt

1. NPU-/GPU-Anbieter betreffen nur Windows 11 24H2 und neuer mit passender Hardware, nicht die Legacy-Geräte mit 4 bis 8 GB RAM, um die es geht.
2. Windows ML bindet an Windows; llama.cpp und LiteRT-LM laufen auf allen Zielsystemen.
3. Für die eingefrorenen Modelle gibt es bei ORT GenAI keine offiziell dokumentierte, validierte Unterstützung (nur Release-Notes und Pull-Requests), bei Foundry Local nicht belegt E4B.
4. Die MIT-Lizenz von ORT ist ein Gleichstand zu llama.cpp, kein Vorteil.
5. Der Speicherbedarf im Betrieb ist bei keiner der drei Laufzeiten belegt; ein Vorteil gegenüber GGUF Q4 ist nicht nachgewiesen.

## Offene Fragen (nur durch eigene Messung oder Rückfrage zu klären)

1. Läuft Gemma-4-E2B/E4B als ONNX INT4 auf CPU mit GenAI v0.20, und wie hoch ist der RAM-Bedarf? (selbst messen, nicht übernehmen)
2. Lizenz des Foundry-Local-Runtime-Pakets und Weitergabe in kommerzieller Software.
3. Telemetrie- oder Kontopflicht bei Foundry Local und Windows ML; vollständig offline vorinstallierbarer Modellkatalog.
4. Lizenz des Windows-ML-NuGet-Pakets und Download-Größe der Laufzeit.
5. Stand von Qwen3.5-4B und Gemma-4-E4B im Foundry-Local-Katalog (lokal prüfen).

**Entscheidung:** keine Migration, kein Eigenbau. Eine Messung des Speicherbedarfs von ORT GenAI mit den eingefrorenen Modellen wäre der nächste Beleg, ist aber erst nach dem Freeze und mit Eigentümerentscheid sinnvoll.
