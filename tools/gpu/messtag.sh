#!/usr/bin/env bash
# Messtag auf der EU-GPU-Instanz: ein Aufruf je Schritt. Nur synthetische Daten; Instanz danach löschen (research/reports/MESSTAG_L40S_RUNBOOK.md).
#
#   bash messtag.sh bauen            Stand holen, Abbild bauen (einmal, etwa 10-20 min)
#   bash messtag.sh pruefen          Vorabprüfung: GPU im Container, Platz, Plan, Flags
#   bash messtag.sh alles [ohne-dauerlauf]
#                                    laden, vier Läufe, Wahl, Dauerlauf, Zusammenfassung (4-6 h)
#   bash messtag.sh schritt <args>   ein einzelner Befehl von tools/gpu_messtag.py (z. B. lauf qwen35-9b)
#
# Umgebung: MESSTAG_COMMIT (Pflicht für "bauen": der geprüfte Commit des Repositories, 40 Zeichen), MESSTAG_DIR (Standard ~/messtag).
set -euo pipefail

ROOT="${MESSTAG_DIR:-$HOME/messtag}"
REPO_URL="https://github.com/theosmi33-droid/vyvy-ai"
IMAGE="vyvy-messtag"
mkdir -p "$ROOT/modelle" "$ROOT/ergebnis"

werkzeug() {
  docker run --rm --gpus all --ipc=host \
    -v "$ROOT/modelle:/modelle" -v "$ROOT/ergebnis:/ergebnis" \
    "$IMAGE" "$@"
}

bauen() {
  : "${MESSTAG_COMMIT:?MESSTAG_COMMIT fehlt (40 Zeichen, vom Auftraggeber genannt)}"
  [[ "$MESSTAG_COMMIT" =~ ^[0-9a-f]{40}$ ]] || { echo "MESSTAG_COMMIT muss 40 Hex-Zeichen haben" >&2; exit 2; }
  if [[ ! -d "$ROOT/repo/.git" ]]; then
    git init -q "$ROOT/repo"
    git -C "$ROOT/repo" remote add origin "$REPO_URL"
  fi
  git -C "$ROOT/repo" fetch -q --depth 1 origin "$MESSTAG_COMMIT"
  git -C "$ROOT/repo" checkout -q --detach FETCH_HEAD
  [[ "$(git -C "$ROOT/repo" rev-parse HEAD)" == "$MESSTAG_COMMIT" ]] || { echo "ausgecheckter Stand weicht ab" >&2; exit 2; }
  (cd "$ROOT/repo" && DOCKER_BUILDKIT=1 docker build -f tools/gpu/Dockerfile -t "$IMAGE" .)
  echo "$MESSTAG_COMMIT" > "$ROOT/ergebnis/COMMIT"
}

alles() {
  local dauerlauf=1
  [[ "${1:-}" == "ohne-dauerlauf" ]] && dauerlauf=0
  local keys
  keys="$(werkzeug schluessel)"
  [[ -n "$keys" ]] || { echo "Plan nennt keine Modelle" >&2; exit 2; }
  werkzeug pruefen
  # Alle Modelle laden, während das erste läuft; "lauf" wartet auf die Marke des jeweiligen Modells.
  docker run --rm --ipc=host -v "$ROOT/modelle:/modelle" -v "$ROOT/ergebnis:/ergebnis" "$IMAGE" laden alle > "$ROOT/ergebnis/laden.log" 2>&1 &
  local lader=$!
  local k
  for k in $keys; do
    werkzeug lauf "$k" 2>&1 | tee -a "$ROOT/ergebnis/messtag.log"
  done
  wait "$lader" || { echo "Laden fehlgeschlagen, siehe ergebnis/laden.log" >&2; exit 1; }
  werkzeug waehle | tee -a "$ROOT/ergebnis/messtag.log"
  if [[ "$dauerlauf" == 1 ]]; then
    local wahl
    wahl="$(werkzeug wahl-schluessel)"
    werkzeug dauerlauf "$wahl" 2>&1 | tee -a "$ROOT/ergebnis/messtag.log"
  fi
  werkzeug zusammenfassung | tee -a "$ROOT/ergebnis/messtag.log"
  echo "Fertig. Ergebnisse: $ROOT/ergebnis (ZUSAMMENFASSUNG.md). Jetzt abholen, dann die Instanz LÖSCHEN."
}

case "${1:-}" in
  bauen) bauen ;;
  pruefen) werkzeug pruefen ;;
  alles) shift; alles "$@" ;;
  schritt) shift; werkzeug "$@" ;;
  *) sed -n '2,12p' "$0"; exit 2 ;;
esac
