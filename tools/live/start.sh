#!/usr/bin/env bash
# Der eine Befehl für den Start (Codespace, Linux-Rechner oder Mac): richtet beim ersten Mal ein (Programme, Modellserver, Modell laden und prüfen) und startet dann Modellserver und Dienst.
#   bash tools/live/start.sh                    Referenzmodell (Qwen3.5-4B Q4_K_M, 2,7 GB), vorgebauter Modellserver auf Linux x86_64
#   bash tools/live/start.sh --profil alltag    Qwen3.5-9B Q6_K (7,5 GB), das Modell für Alltag und Büro-Box
#   bash tools/live/start.sh --vulkan           integrierte Grafik über Vulkan (Linux x86_64, wahlweise, am echten Büro-PC ungemessen); ohne Gerät läuft es auf der CPU
#   bash tools/live/start.sh --bauen            Modellserver aus dem Quelltext bauen (Ausweichweg; auf dem Mac und auf arm64 immer, mit Metal beziehungsweise nativ)
#   bash tools/live/start.sh stop               beenden, Slots löschen
#   bash tools/live/start.sh status
# Auf dem Mac läuft alles in einer eigenen Python-Umgebung unter ~/vyvy-live/venv (Homebrew-Python verbietet Pakete im System).
set -euo pipefail
cd "$(dirname "$0")/../.."
befehl="start"
bauen=""
while [ "$#" -gt 0 ]; do
  case "$1" in
    --bauen) bauen="--bauen" ;;
    --vulkan) export VYVY_VULKAN=1 ;;
    --profil) shift; export VYVY_PROFIL="${1:?--profil braucht einen Namen, zum Beispiel alltag}" ;;
    *) befehl="$1" ;;
  esac
  shift
done
python=python3
if [ "$(uname -s)" = Darwin ]; then
  bauen="--bauen"
  venv="${VYVY_LIVE_DIR:-$HOME/vyvy-live}/venv"
  if [ "$befehl" = "start" ]; then
    command -v brew > /dev/null || { echo "Homebrew fehlt (https://brew.sh); ohne Homebrew lassen sich cmake, ninja und tesseract nicht einrichten." >&2; exit 2; }
    base="$(command -v python3.12 || command -v python3)"
    [ -x "$venv/bin/python" ] || "$base" -m venv "$venv"
  fi
  [ -x "$venv/bin/python" ] && python="$venv/bin/python"
elif [ "$(uname -m)" != x86_64 ]; then
  bauen="--bauen"  # das vorgebaute Release gilt nur für Linux x86_64
fi
if [ "$befehl" = "start" ]; then
  if [ -n "$bauen" ] && { ! command -v cmake > /dev/null || ! command -v ninja > /dev/null; }; then
    if [ "$(uname -s)" = Darwin ]; then
      brew install cmake ninja git
    else
      sudo apt-get update -qq && sudo apt-get install -y -qq build-essential cmake ninja-build git
    fi
  fi
  "$python" tools/live/live.py einrichten $bauen
fi
exec "$python" tools/live/live.py "$befehl"
