# Qwen4: archiviert

Stand 07.12.2026 (Entscheidung des Nutzers): Qwen4 ist aus dem Produktpfad ausgeschlossen und abgeschaltet. Das Basismodell ist Qwen3.5-4B.

Abgeschaltet: die vier Workflows (Metadatenimport, Shard-Ingest, Kandidatenbau, gestreamte Messung) liegen in `workflows/` statt in `.github/workflows/` und können nicht mehr gestartet werden. Es laufen keine Qwen4-Läufe.

Erhalten, nichts gelöscht: der Code (`tools/qwen4_*.py`, `research/qwen4/`, `research/moe/qwen4_lite.py`) mit Tests, die Messberichte (`research/reports/QWEN4_*`), die Entscheidungen (`research/DECISIONS.md`) und die gesicherten Gewichte in der privaten Modellablage (`research/models/registry.json`, Eintrag `qwen4-c16-nople-r849378c8`). Die Messdaten helfen einer späteren größeren Klasse.

Wiederinbetriebnahme nur auf ausdrückliche Anweisung des Eigentümers: die Workflow-Dateien zurück nach `.github/workflows/` verschieben.
