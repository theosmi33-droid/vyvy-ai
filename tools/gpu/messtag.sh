#!/usr/bin/env bash
# Messtag auf der EU-GPU-Instanz: ein Aufruf je Schritt. Nur synthetische Daten; Instanz danach löschen (research/reports/MESSTAG_L40S_RUNBOOK.md).
#
#   bash messtag.sh bauen            Stand holen, Abbild bauen (einmal, etwa 10-20 min)
#   bash messtag.sh pruefen          Vorabprüfung: GPU im Container, Platz, Plan, Flags
#   bash messtag.sh vergleich        laden, vier Läufe, Wahl, Zusammenfassung (3,6 h); startet KEINEN Dauerlauf
#   bash messtag.sh dauerlauf        120 min NUR am klaren Sieger des Vergleichs; erreicht kein Modell C06 und C07, startet nichts
#   bash messtag.sh alles            vergleich, dann dauerlauf, ohne Pause dazwischen
#   bash messtag.sh schritt <args>   ein einzelner Befehl von tools/gpu_messtag.py (z. B. lauf qwen35-9b)
#
# Umgebung: MESSTAG_COMMIT (Pflicht für "bauen": der geprüfte Commit des Repositories, 40 Zeichen), MESSTAG_DIR (Standard ~/messtag).
set -uo pipefail

ROOT="${MESSTAG_DIR:-$HOME/messtag}"
REPO_URL="https://github.com/theosmi33-droid/vyvy-ai"
IMAGE="vyvy-messtag"
mkdir -p "$ROOT/modelle" "$ROOT/ergebnis"

# Das Slot-Verzeichnis des Servers liegt im Arbeitsspeicher (tmpfs): selbst wenn je ein Slot gespeichert würde, bliebe nichts auf der Platte (C12).
werkzeug() {
  docker run --rm --gpus all --ipc=host --tmpfs /app/slots:rw,mode=0700,size=256m \
    -v "$ROOT/modelle:/modelle" -v "$ROOT/ergebnis:/ergebnis" \
    "$IMAGE" "$@"
}

bauen() {
  set -e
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

vergleich() {
  local keys k lader
  keys="$(werkzeug schluessel)" || { echo "Plan nicht lesbar" >&2; exit 2; }
  [[ -n "$keys" ]] || { echo "Plan nennt keine Modelle" >&2; exit 2; }
  werkzeug pruefen || { echo "Vorabprüfung nicht bestanden: nichts gestartet" >&2; exit 1; }
  # Alle Modelle laden, während das erste läuft; "lauf" wartet auf die Marke des jeweiligen Modells.
  docker run --rm --ipc=host -v "$ROOT/modelle:/modelle" -v "$ROOT/ergebnis:/ergebnis" "$IMAGE" laden alle > "$ROOT/ergebnis/laden.log" 2>&1 &
  lader=$!
  : > "$ROOT/ergebnis/FEHLGESCHLAGEN.txt"
  for k in $keys; do
    # Ein durchgefallenes Modell hält die übrigen nicht auf; es steht danach in FEHLGESCHLAGEN.txt.
    werkzeug lauf "$k" 2>&1 | tee -a "$ROOT/ergebnis/messtag.log"
    if [[ "${PIPESTATUS[0]}" != 0 ]]; then
      echo "$k" >> "$ROOT/ergebnis/FEHLGESCHLAGEN.txt"
      echo "!! $k fehlgeschlagen (ergebnis/$k/server.log); weiter mit dem nächsten Modell" | tee -a "$ROOT/ergebnis/messtag.log"
    fi
  done
  wait "$lader" || echo "!! Laden meldet einen Fehler, siehe ergebnis/laden.log" | tee -a "$ROOT/ergebnis/messtag.log"
  werkzeug waehle 2>&1 | tee -a "$ROOT/ergebnis/messtag.log"
  werkzeug zusammenfassung 2>&1 | tee -a "$ROOT/ergebnis/messtag.log"
  echo "Vergleich fertig. Bis hierher laufen etwa 3,6 Stunden. Ergebnisse: $ROOT/ergebnis/ZUSAMMENFASSUNG.md"
  [[ -s "$ROOT/ergebnis/FEHLGESCHLAGEN.txt" ]] && echo "Fehlgeschlagen: $(tr '\n' ' ' < "$ROOT/ergebnis/FEHLGESCHLAGEN.txt")"
  return 0
}

dauerlauf() {
  local wahl
  werkzeug waehle 2>&1 | tee -a "$ROOT/ergebnis/messtag.log"
  if [[ "${PIPESTATUS[0]}" == 3 ]]; then
    echo "Kein Modell erreicht C06 und C07: KEIN Dauerlauf gestartet. Der Eigentümer entscheidet, ob und an welchem Modell er trotzdem läuft (bash messtag.sh schritt dauerlauf <schluessel>)." | tee -a "$ROOT/ergebnis/messtag.log"
    return 0
  fi
  wahl="$(werkzeug wahl-schluessel)" || { echo "keine Wahl vorhanden" >&2; exit 1; }
  werkzeug dauerlauf "$wahl" 2>&1 | tee -a "$ROOT/ergebnis/messtag.log"
  werkzeug zusammenfassung 2>&1 | tee -a "$ROOT/ergebnis/messtag.log"
  echo "Fertig. Ergebnisse jetzt abholen ($ROOT/ergebnis), dann die Instanz LÖSCHEN."
}

case "${1:-}" in
  bauen) bauen ;;
  pruefen) werkzeug pruefen ;;
  vergleich) vergleich ;;
  dauerlauf) dauerlauf ;;
  alles) vergleich && dauerlauf ;;
  schritt) shift; werkzeug "$@" ;;
  *) sed -n '2,14p' "$0"; exit 2 ;;
esac
