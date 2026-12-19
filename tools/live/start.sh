#!/usr/bin/env bash
# Der eine Befehl für den Live-Start (Codespace oder Linux-Rechner): richtet beim ersten Mal ein (Programme, Modellserver bauen, Modell laden und prüfen) und startet dann Modellserver und Dienst.
#   bash tools/live/start.sh            einrichten (wenn nötig) und starten
#   bash tools/live/start.sh stop       beenden, Slots löschen
#   bash tools/live/start.sh status
set -euo pipefail
cd "$(dirname "$0")/../.."
befehl="${1:-start}"
if [ "$befehl" = "start" ]; then
  if ! command -v cmake > /dev/null || ! command -v ninja > /dev/null; then
    sudo apt-get update -qq && sudo apt-get install -y -qq build-essential cmake ninja-build git
  fi
  python3 tools/live/live.py einrichten
fi
exec python3 tools/live/live.py "$befehl"
