#!/usr/bin/env bash
# VYVY Community-Benchmark (Linux, macOS). Nur lokal: kein Netzwerkzugriff, keine Installation, kein Hintergrunddienst.
set -euo pipefail
if [ "$#" -ne 5 ]; then echo "Aufruf: $0 <llama-bench> <modell.gguf> <sha256> <modellname> <quantisierung>"; exit 2; fi
BENCH="$1"; MODEL="$2"; SHA="$3"; NAME="$4"; QUANT="$5"
HERE="$(cd "$(dirname "$0")" && pwd)"
command -v python3 >/dev/null || { echo "Python 3 fehlt"; exit 1; }
[ -x "$BENCH" ] || { echo "llama-bench nicht ausführbar: $BENCH"; exit 1; }
ACTUAL="$(python3 -c "import hashlib,sys; h=hashlib.sha256(); f=open(sys.argv[1],'rb'); [h.update(c) for c in iter(lambda: f.read(1<<22), b'')]; print(h.hexdigest())" "$MODEL")"
[ "$ACTUAL" = "$SHA" ] || { echo "Die Prüfsumme der Modelldatei stimmt nicht. Abbruch."; exit 1; }
CORES="$(python3 -c "import os; print(os.cpu_count() or 1)")"
python3 "$HERE/../run_benchmark.py" --bench "$BENCH" --model "$MODEL" --model-name "$NAME" --quantisation "$QUANT" --provider community --runner-type volunteer \
  --threads "1,2,4,$CORES" --bandwidth --out "$HERE/result"
echo "Fertig. Ergebnis: $HERE/result/summary.json (es wurde nichts gesendet)."
