#!/usr/bin/env bash
# Praxistest unter Linux: einrichten (nur beim ersten Mal), starten, Seite öffnen. „bash praxistest.sh auswerten“ schreibt praxistest-auswertung.md, „bash praxistest.sh beenden“ hält Vyvy an.
set -euo pipefail
cd "$(dirname "$0")"
c() { docker compose -f compose.yaml -f compose.praxistest.yaml "$@"; }
docker info > /dev/null 2>&1 || { echo "Docker läuft nicht oder dieser Benutzer darf es nicht benutzen. Bitte Docker starten und noch einmal versuchen." >&2; exit 1; }
case "${1:-starten}" in
  starten)
    if ! docker image inspect vyvy-dienst > /dev/null 2>&1; then echo "Erste Einrichtung: Das Programm wird gebaut und das Modell geladen (7,5 GB). Bitte den Rechner eingeschaltet lassen."; c build; fi
    c run --rm einrichten
    c up -d
    for _ in $(seq 60); do curl -fsS -o /dev/null --max-time 2 "http://127.0.0.1:${VYVY_PORT:-8000}/health" 2> /dev/null && break; sleep 1; done  # der Weiterleiter hört erst kurz nach dem Start
    echo "Vyvy ist bereit: http://127.0.0.1:${VYVY_PORT:-8000}/"
    if command -v xdg-open > /dev/null; then xdg-open "http://127.0.0.1:${VYVY_PORT:-8000}/" > /dev/null 2>&1 || true; fi ;;
  auswerten)
    c run --rm auswerten > praxistest-auswertung.md
    echo "Gespeichert: $PWD/praxistest-auswertung.md" ;;
  beenden) c down ;;
  *) echo "Gültig: starten, auswerten, beenden" >&2; exit 2 ;;
esac
