#!/usr/bin/env bash
# Einrichtung des privaten Cloud-Labors in einem Codespace (Entwicklung, kein Produktangebot). Läuft automatisch beim Anlegen (devcontainer.json). Baut nur Programme (Laufzeit am Commit der Profile,
# whisper.cpp) und stellt BEIDE eingefrorenen Modelldateien aus dem privaten Archiv wieder her (nur lesend, Teile werden zusammengesetzt, SHA-256 gegen das Betriebsprofil, Teile danach gelöscht;
# Edge und Professional in getrennten Ordnern). Die offizielle Gemma-Datei wird erst geholt, wenn der Vergleich mit dem Rohmodell gewählt wird. Ohne die bestätigte Leseberechtigung auf das Archiv
# endet der Wiederherstellungsschritt mit einer Anweisung; die Dateien können dann von Hand nach ~/lab-models/edge/ und ~/lab-models/professional/ gelegt werden.
set -uo pipefail
sudo apt-get update -qq && sudo apt-get install -y -qq ninja-build cmake tesseract-ocr tesseract-ocr-deu poppler-utils ffmpeg git
pip install --quiet pypdf==6.1.3 pillow "gradio>=5,<6"
read -r repo commit < <(python - <<PY
import sys
sys.path.insert(0, ".")
from vyvy_core import runtime_launcher as rl
p = rl.load_profile("edge-4gb/main/gemma-4-e2b-q40-ple-q3")
print(p["runtime"]["repo"], p["runtime"]["commit"])
PY
)
mkdir -p lab-build ~/lab-models/edge ~/lab-models/professional
[ -d lab-build/llama ] || { git clone -q "https://github.com/$repo" lab-build/llama && git -C lab-build/llama checkout -q "$commit"; }
cmake -S lab-build/llama -B lab-build/rt -G Ninja -DCMAKE_BUILD_TYPE=Release -DGGML_NATIVE=OFF -DGGML_AVX2=ON -DGGML_FMA=ON -DGGML_F16C=ON -DBUILD_SHARED_LIBS=OFF -DLLAMA_CURL=OFF -DLLAMA_BUILD_TESTS=OFF > /dev/null
cmake --build lab-build/rt -j4 --target llama-server 2>&1 | tail -2
[ -d lab-build/whisper ] || { git clone -q https://github.com/ggml-org/whisper.cpp lab-build/whisper && git -C lab-build/whisper checkout -q 86c489069618fb6e6cad02d0aa05f29e2e9a6726; }
cmake -S lab-build/whisper -B lab-build/wh -G Ninja -DCMAKE_BUILD_TYPE=Release -DGGML_NATIVE=OFF -DGGML_AVX2=ON -DGGML_FMA=ON -DGGML_F16C=ON -DBUILD_SHARED_LIBS=OFF -DWHISPER_BUILD_TESTS=OFF -DWHISPER_BUILD_SERVER=OFF > /dev/null
cmake --build lab-build/wh -j4 --target whisper-cli 2>&1 | tail -2
rev="$(python -c "import json,urllib.request; print(json.load(urllib.request.urlopen('https://huggingface.co/api/models/ggerganov/whisper.cpp'))['sha'])")"
python tools/hf_fetch_pinned.py --repo ggerganov/whisper.cpp --revision "$rev" --pattern ggml-small-q8_0.bin --out ~/lab-models --max-bytes 2000000000 --verify-sha --workers 1 | tail -1 | cut -c1-100
for pair in "edge:edge-4gb/main/gemma-4-e2b-q40-ple-q3" "professional:professional-8gb/main/gemma-4-e4b-q40-ple-q3"; do
  python tools/lab_models.py restore --profile "${pair#*:}" --dest ~/lab-models/"${pair%%:*}" || echo "Wiederherstellung (${pair%%:*}) nicht möglich: Leseberechtigung auf das Archiv bestätigen (Codespace neu anlegen) oder die Datei von Hand nach ~/lab-models/${pair%%:*}/ legen."
done
echo "Einrichtung fertig."
