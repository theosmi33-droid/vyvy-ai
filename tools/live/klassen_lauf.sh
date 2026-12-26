#!/usr/bin/env bash
# RAM-Klassen und Laufzeiten am Prüfstand (Eigentümer 26.12.2026): eine Stufe auf dieser Maschine, durch die unveränderte Hülle, mit Plattenordner für den vorgerechneten Systemtext.
# Nur in einem Prüflauf auf GitHub (.github/workflows/last-und-browser.yml, Umfang klassen). Alle Stufen eines Teils laufen nacheinander auf derselben Maschine.
#   bash tools/live/klassen_lauf.sh <stufe> <paket aus core/model_registry.json> [ik]
set -euo pipefail
stufe=$1 motor=$2 laufzeit=${3:-llama}
aus=aus/$stufe
live=$HOME/vyvy-live
mkdir -p "$aus"
python tools/live/live.py stop || true
rm -f "$live"/logs/*.log
git checkout -q core/live_start.json
python tools/live/pruefstand.py einsetzen --motor "$motor"
python tools/live/live.py einrichten
if [ "$laufzeit" = ik ]; then
  # ik_llama.cpp kennt --no-cache-idle-slots nicht; sonst startet tools/live/live.py ihn mit denselben Einstellungen wie llama.cpp
  cat > "$RUNNER_TEMP/ik-server" <<'IK'
#!/usr/bin/env bash
args=(); for a in "$@"; do [ "$a" = --no-cache-idle-slots ] || args+=("$a"); done
exec "$HOME/ik/build/bin/llama-server" "${args[@]}"
IK
  chmod +x "$RUNNER_TEMP/ik-server"
  export VYVY_SERVER_BIN="$RUNNER_TEMP/ik-server"
fi
if ! python tools/live/live.py start; then
  tail -n 60 "$live/logs/modell.log" | tee "$aus/startet-nicht.txt"
  exit 1
fi
kill "$(cat "$live/dienst.pid")"
sleep 5
if [ "$laufzeit" = ik ]; then
  grep -m1 -o 'AVX = .*' "$live/logs/modell.log" | tee "$aus/befehlssatz.txt"
  grep -q 'AVX512 = 0' "$aus/befehlssatz.txt" || { echo "ik_llama.cpp rechnet nicht nachweislich ohne AVX-512"; exit 1; }
fi
pid=$(cat "$live/modell.pid")
mkdir -p /dev/shm/vyvy-slots && find /dev/shm/vyvy-slots -type f -delete
code=0
python tools/live/pruefstand.py qualifizierung --motor "$motor" --vor-freigabe "RAM-Klassen und Laufzeiten, Eigentümer 26.12.2026" --teil "$TEIL" \
  --vorspann-ordner "$RUNNER_TEMP/vorspann-$stufe" --vorspann-stand "$live/modell.stand" --out "$aus/teil.json" || code=$?
{ grep -m1 'model name' /proc/cpuinfo; grep -ho 'Rechenkern: .*' "$live"/logs/*.log | tail -n 1; grep -h 'Vorspann ohne' "$aus"/*.txt "$live"/logs/*.log || true
  grep -E 'VmHWM|VmRSS|RssAnon|RssFile|VmSwap' "/proc/$pid/status" | sed 's/^/Modellserver /'; free -m | head -n 2; } | tee "$aus/rechner.txt" || true
python tools/live/live.py stop || true
rm -rf "$RUNNER_TEMP/vorspann-$stufe"
exit "$code"
