#!/usr/bin/env bash
# Startet das Cloud-Labor im Hintergrund (Codespace, bei jedem Öffnen; ein zweiter Aufruf startet nichts doppelt): Browseroberfläche auf Port 7860, nur über die private, angemeldete Portweiterleitung
# erreichbar. Das Modell (Edge oder Professional, eingefrorene Datei mit SHA-256-Prüfung gegen das Betriebsprofil, oder die offizielle Gemma-Datei) wird beim ersten Senden geladen und beim Wechsel
# vollständig entladen: immer genau ein Modell im Speicher.
set -euo pipefail
cd "$(dirname "$0")/.."
if [ -f lab-run.pid ] && ps -p "$(cat lab-run.pid)" > /dev/null 2>&1; then
  echo "Das Labor läuft bereits: Reiter „Ports“, Port 7860 öffnen."
  exit 0
fi
# a small loop keeps the lab running: when it ends (an update from the interface, an error), it starts again with the code of the day; nothing else restarts it
mkdir -p ~/lab-data
export VYVY_LAB_GEDAECHTNIS="$HOME/lab-data/gedaechtnis.sqlite"  # the personal memory (only what the person confirmed) survives a restart; it lies outside the repository
nohup bash -c 'while true; do git pull --ff-only -q > /dev/null 2>&1 || true; python tools/cloud_lab.py serve --server "$PWD/lab-build/rt/bin/llama-server" --models-dir ~/lab-models --whisper-cli "$PWD/lab-build/wh/bin/whisper-cli" --whisper-model ~/lab-models/ggml-medium-q5_0.bin --port 7860; sleep 3; done' > lab-run.log 2>&1 &
echo $! > lab-run.pid
echo "Labor startet (etwa 10 Sekunden). Dann: Reiter „Ports“, Port 7860 öffnen. Protokoll: lab-run.log"
