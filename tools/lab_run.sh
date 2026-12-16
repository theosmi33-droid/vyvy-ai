#!/usr/bin/env bash
# Startet das Cloud-Labor (Codespace): Produktstartweg mit SHA-256-Prüfung der eingefrorenen Datei, zweiter Server mit der offiziellen Datei, Browseroberfläche auf Port 7860 (privat weitergeleitet).
set -euo pipefail
PROFILE="${VYVY_LAB_PROFILE:-edge-4gb/main/gemma-4-e2b-q40-ple-q3}"
[ -f ~/lab-models/q40-ple-q3.gguf ] || { echo "Die eingefrorene Datei fehlt: ~/lab-models/q40-ple-q3.gguf (Herkunft: Arbeitsablauf lab-probe.yml oder privates Archiv des Eigentümers)"; exit 2; }
exec python tools/cloud_lab.py serve --profile "$PROFILE" --server "$PWD/lab-build/rt/bin/llama-server" --model ~/lab-models/q40-ple-q3.gguf --official-model ~/lab-models/gemma-4-E2B_q4_0-it.gguf \
  --whisper-cli "$PWD/lab-build/wh/bin/whisper-cli" --whisper-model ~/lab-models/ggml-small-q8_0.bin --port 7860
