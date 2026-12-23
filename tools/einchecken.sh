#!/bin/bash
# Einchecken und Landen nur nach der Schutzprüfung (Eigentümer 23.12.2026). Geprüft wird der Stand, der in den Commit geht, und jeder Zwischenstand seit origin/main: Ein Treffer, der später ersetzt wird, bliebe sonst im Verlauf.
#   bash tools/einchecken.sh "Betreff" ["Text"]      vorgemerkte Änderungen prüfen und einchecken
#   bash tools/einchecken.sh --vor-dem-landen        alle Commits seit origin/main prüfen
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
if [ "${1:-}" = --vor-dem-landen ]; then
  git fetch -q origin main
  exec python3 tools/protect_guard.py check-range origin/main HEAD
fi
[ $# -ge 1 ] || { echo "Betreff fehlt" >&2; exit 2; }
git diff --cached --quiet && { echo "nichts vorgemerkt" >&2; exit 2; }
python3 tools/protect_guard.py check-tree "$(git write-tree)"
git commit -q -m "$1" ${2:+-m "$2"}
python3 tools/protect_guard.py check-range origin/main HEAD
