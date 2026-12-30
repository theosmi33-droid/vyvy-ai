#!/usr/bin/env bash
# Einrichtung des privaten Cloud-Labors in einem Codespace (Entwicklung, kein Produktangebot). Läuft automatisch beim Anlegen (devcontainer.json).
# Reihenfolge aus Sicherheitsgründen: ERST die eingefrorenen Modelldateien aus dem privaten Archiv (nur lesend, nur gh und die Standardbibliothek von Python laufen, kein Paket Dritter), DANACH Pakete und
# Programme. Der lesende Token des Codespaces (Contents: read auf genau ein Archiv) steht allen Prozessen des Codespaces zur Verfügung; deshalb sind die Pakete mit festen Versionen angegeben.
# Beide Dateien (Edge und Professional) werden aus Teilen zusammengesetzt, gegen das Betriebsprofil geprüft (SHA-256, Größe), die Teile werden gelöscht; getrennte Ordner, weil beide q40-ple-q3.gguf heißen.
# Die offizielle Gemma-Datei wird erst geholt, wenn der Vergleich mit dem Rohmodell gewählt wird. Ohne die bestätigte Leseberechtigung endet der Wiederherstellungsschritt mit einer Anweisung.
set -uo pipefail
mkdir -p ~/lab-models/edge ~/lab-models/professional lab-build
for pair in "edge:edge-4gb/main/gemma-4-e2b-q40-ple-q3" "professional:professional-8gb/main/gemma-4-e4b-q40-ple-q3"; do
  python3 tools/lab_models.py restore --profile "${pair#*:}" --dest ~/lab-models/"${pair%%:*}" || echo "Wiederherstellung (${pair%%:*}) nicht möglich: Leseberechtigung auf das Archiv bestätigen (Codespace neu anlegen) oder die Datei von Hand nach ~/lab-models/${pair%%:*}/ legen."
done
sudo apt-get update -qq && sudo apt-get install -y -qq ninja-build cmake tesseract-ocr tesseract-ocr-deu poppler-utils ffmpeg git
pip install --quiet pypdf==6.21.4 pillow==11.3.0 pypdfium2==5.6.0 pytesseract==0.3.13 gradio==5.50.0 Babel==2.19.0 Pint==0.26.2 python-docx==1.2.0 openpyxl==3.1.5 reportlab==4.4.4 simpleeval==1.0.8 holidays==0.111 drafthorse==2025.2.0 lxml==6.2.1 python-dateutil==2.9.0.post0 pydantic==2.12.3 tzdata==2026.6
read -r repo commit < <(python3 - <<PY
import sys
sys.path.insert(0, ".")
from vyvy_core import runtime_launcher as rl
p = rl.load_profile("edge-4gb/main/gemma-4-e2b-q40-ple-q3")
print(p["runtime"]["repo"], p["runtime"]["commit"])
PY
)
[ -d lab-build/llama ] || { git clone -q "https://github.com/$repo" lab-build/llama && git -C lab-build/llama checkout -q "$commit"; }
cmake -S lab-build/llama -B lab-build/rt -G Ninja -DCMAKE_BUILD_TYPE=Release -DGGML_NATIVE=OFF -DGGML_AVX2=ON -DGGML_FMA=ON -DGGML_F16C=ON -DBUILD_SHARED_LIBS=OFF -DLLAMA_CURL=OFF -DLLAMA_BUILD_TESTS=OFF > /dev/null
cmake --build lab-build/rt -j4 --target llama-server 2>&1 | tail -2
[ -d lab-build/whisper ] || { git clone -q https://github.com/ggml-org/whisper.cpp lab-build/whisper && git -C lab-build/whisper checkout -q 86c489069618fb6e6cad02d0aa05f29e2e9a6726; }
cmake -S lab-build/whisper -B lab-build/wh -G Ninja -DCMAKE_BUILD_TYPE=Release -DGGML_NATIVE=OFF -DGGML_AVX2=ON -DGGML_FMA=ON -DGGML_F16C=ON -DBUILD_SHARED_LIBS=OFF -DWHISPER_BUILD_TESTS=OFF -DWHISPER_BUILD_SERVER=OFF > /dev/null
cmake --build lab-build/wh -j4 --target whisper-cli 2>&1 | tail -2
rev="$(python3 -c "import json,urllib.request; print(json.load(urllib.request.urlopen('https://huggingface.co/api/models/ggerganov/whisper.cpp'))['sha'])")"
python3 tools/hf_fetch_pinned.py --repo ggerganov/whisper.cpp --revision "$rev" --pattern ggml-medium-q5_0.bin --out ~/lab-models --max-bytes 2000000000 --verify-sha --workers 1 | tail -1 | cut -c1-100
echo "Einrichtung fertig."
