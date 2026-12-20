#!/usr/bin/env bash
# Der eine Befehl für den Live-Start (Codespace oder Linux-Rechner): richtet beim ersten Mal ein (Programme, vorgebautes Modellserver-Release laden, Modell laden und prüfen) und startet dann Modellserver und Dienst.
#   bash tools/live/start.sh            einrichten (wenn nötig) und starten; Sekunden für den Server, dazu der Modell-Download (2,7 GB)
#   bash tools/live/start.sh --bauen    Modellserver aus dem Quelltext bauen (nur Ausweichweg, im Codespace 30 bis 45 Minuten)
#   bash tools/live/start.sh stop       beenden, Slots löschen
#   bash tools/live/start.sh status
set -euo pipefail
cd "$(dirname "$0")/../.."
befehl="start"
bauen=""
for a in "$@"; do
  case "$a" in
    --bauen) bauen="--bauen" ;;
    *) befehl="$a" ;;
  esac
done
if [ "$befehl" = "start" ]; then
  if [ -n "$bauen" ] && { ! command -v cmake > /dev/null || ! command -v ninja > /dev/null; }; then
    sudo apt-get update -qq && sudo apt-get install -y -qq build-essential cmake ninja-build git
  fi
  python3 tools/live/live.py einrichten $bauen
fi
exec python3 tools/live/live.py "$befehl"
