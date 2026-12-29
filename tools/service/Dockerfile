# Abbild des Dienstes (Phase 5, Eigentümer 19.12.2026): Modellserver (llama.cpp auf dem festen Stand von core/live_start.json, nur CPU) und vyvy_core/dienst.py in einem Container.
# Bauen aus der Wurzel:   docker build -f tools/service/Dockerfile -t vyvy-dienst .
# Das Modell ist NICHT im Abbild (keine Gewichte in Abbildern): es liegt als Volume unter /modelle und wird vor dem Start gegen Größe und SHA-256 geprüft.
# Start im Büro: compose.yaml in diesem Ordner. Von Hand ohne Netz (so prüft es service-check.yml, der Dienst ist dann nur im Container erreichbar):
#   docker run -d --network none --read-only --tmpfs /run/vyvy:uid=10001,mode=0700,size=256m --tmpfs /dev/shm/vyvy-slots:uid=10001,mode=0700,size=1280m --tmpfs /tmp:size=64m \
#     -v <Ordner mit dem Modell>:/modelle:ro vyvy-dienst
# Die Gesundheitsprüfung fragt /health (Dienst UND Modell).
# Der Stand des Servers steht hier UND in core/live_start.json; tests/test_vyvy_container.py prüft, dass beide übereinstimmen.

ARG LLAMA_COMMIT=8387d233a5c1024f236c53ce6d9dea8087deb535

FROM ubuntu:24.04 AS quelle
ARG LLAMA_COMMIT
RUN apt-get update -qq && apt-get install -y -qq --no-install-recommends git cmake ninja-build build-essential ca-certificates && apt-get clean
WORKDIR /src
RUN git init -q . && git remote add origin https://github.com/ggml-org/llama.cpp \
 && git fetch -q --depth 1 origin ${LLAMA_COMMIT} && git checkout -q FETCH_HEAD \
 && test "$(git rev-parse HEAD)" = "${LLAMA_COMMIT}"

FROM quelle AS bau
# Auf einem fremden Rechner (arm64-Mac, der amd64 nachbildet) stürzt der Compiler bei voller Parallelität ab (Messung 21.12.2026: „internal compiler error: Segmentation fault“ in cc1plus bei -j8): dort --build-arg BAU_JOBS=2
ARG BAU_JOBS
# Die Rechenkerne aller CPU-Generationen (x86: SSE4.2 bis AVX-512, AVX-VNNI, AMX; arm64: ab Armv8) liegen als eigene Bibliotheken im Abbild, der Server wählt beim Start den passenden. gcc-14: der Rechenkern
# für Armv9.2 braucht ihn (wie im Release von llama.cpp)
RUN apt-get update -qq && apt-get install -y -qq --no-install-recommends gcc-14 g++-14 && apt-get clean
RUN cmake -S . -B build -G Ninja -DCMAKE_BUILD_TYPE=Release -DCMAKE_C_COMPILER=gcc-14 -DCMAKE_CXX_COMPILER=g++-14 -DGGML_NATIVE=OFF -DBUILD_SHARED_LIBS=ON -DGGML_BACKEND_DL=ON -DGGML_CPU_ALL_VARIANTS=ON \
    -DCMAKE_BUILD_WITH_INSTALL_RPATH=ON -DCMAKE_INSTALL_RPATH='$ORIGIN' -DLLAMA_CURL=OFF -DLLAMA_BUILD_TESTS=OFF -DLLAMA_BUILD_EXAMPLES=OFF \
 && cmake --build build -j"${BAU_JOBS:-$(nproc)}" --target llama-server

FROM ubuntu:24.04 AS dienst
# tesseract-ocr und tesseract-ocr-deu (Apache-2.0): lokale Systemvoraussetzung der Texterkennung für PDF-Seiten ohne Textschicht (vyvy_core/buerodatei.py), ohne Netz zur Laufzeit
RUN apt-get update -qq && apt-get install -y -qq --no-install-recommends python3 python3-venv libgomp1 ca-certificates tzdata tesseract-ocr tesseract-ocr-deu && apt-get clean
COPY requirements.txt tools/schriften_beschneiden.py /tmp/
RUN python3 -m venv /opt/venv \
 && grep '==' /tmp/requirements.txt | grep -v -E '^(llama-cpp-python|huggingface_hub)==' > /tmp/pins.txt \
 && /opt/venv/bin/pip install --no-cache-dir -r /tmp/pins.txt \
 && /opt/venv/bin/python /tmp/schriften_beschneiden.py
# reportlab bringt die Schrift DarkGarden unter GPL-2 und ungeprüfte Type-1-Schriften mit, die das Produkt nicht nutzt (core/lieferumfang.json): nur Bitstream Vera kommt ins Abbild.
# der Server und seine Bibliotheken (Rechenkerne je CPU-Generation) liegen zusammen: er sucht sie neben sich
COPY --from=bau /src/build/bin/ /opt/llama/
# Lizenztexte reisen mit: MIT von llama.cpp neben dem Programm, die eigene Lizenz und NOTICE unter /app
COPY --from=bau /src/LICENSE /opt/llama/LICENSE
RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin vyvy && mkdir -p /run/vyvy /modelle /cache && chown vyvy /run/vyvy /modelle /cache
# /praxistest: nur mit compose.praxistest.yaml ein beschreibbares Volume
RUN mkdir /praxistest && chown vyvy /praxistest
WORKDIR /app
COPY LICENSE NOTICE /app/
COPY core /app/core
COPY vyvy_core /app/vyvy_core
COPY tools/live /app/tools/live
COPY tools/service /app/tools/service
COPY tools/hf_fetch_pinned.py tools/hf_preflight.py /app/tools/
# /cache: Platten-Kopie des allgemeinen Vorspanns, nur mit eingehängtem Volume beschreibbar; sonst läuft der Dienst ohne sie
ENV VYVY_LIVE_DIR=/run/vyvy VYVY_SERVER_BIN=/opt/llama/llama-server VYVY_MODELL_ORDNER=/modelle VYVY_VORSPANN_ORDNER=/cache VYVY_OCR_PFLICHT=1 PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
USER vyvy
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=5s --start-period=1800s --retries=3 \
  CMD ["/opt/venv/bin/python", "-c", "import sys, urllib.request; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4).status == 200 else 1)"]
ENTRYPOINT ["/opt/venv/bin/python", "tools/service/entry.py"]

# Nur für die Prüfung im Arbeitsablauf service-check.yml: dieselbe Umgebung plus pytest und die Vertragstests (nicht das Abbild, das ausgeliefert wird).
FROM dienst AS pruefung
USER root
RUN /opt/venv/bin/pip install --no-cache-dir pytest==8.3.3
COPY tests /app/tests
USER vyvy

# Nur für den Nachweis der Texterkennung im Container (kein ausgeliefertes Abbild): dieselben Systempakete und dieselben Pins wie der Dienst, ohne Modellserver. Bauen und Lauf:
#   docker build -f tools/service/Dockerfile --target ocr_nachweis -t vyvy-ocr-nachweis .
#   docker run --rm --network none --read-only --tmpfs /tmp:uid=10001,mode=0700,size=64m --cap-drop ALL vyvy-ocr-nachweis
# lauf.py baut ein synthetisches Scan-PDF, liest es per OCR und prüft Netzsperre (nur lo, keine Verbindung, keine Namensauflösung), Schreibschutz der Wurzel und leeren flüchtigen Speicher danach.
FROM ubuntu:24.04 AS ocr_nachweis
RUN apt-get update -qq && apt-get install -y -qq --no-install-recommends python3 python3-venv libgomp1 ca-certificates tesseract-ocr tesseract-ocr-deu && apt-get clean
COPY requirements.txt /tmp/requirements.txt
RUN python3 -m venv /opt/venv \
 && grep '==' /tmp/requirements.txt | grep -v -E '^(llama-cpp-python|huggingface_hub)==' > /tmp/pins.txt \
 && /opt/venv/bin/pip install --no-cache-dir -r /tmp/pins.txt
RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin vyvy
WORKDIR /app
COPY core /app/core
COPY vyvy_core /app/vyvy_core
COPY tools/ocr_nachweis /app/tools/ocr_nachweis
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
USER vyvy
ENTRYPOINT ["/opt/venv/bin/python", "tools/ocr_nachweis/lauf.py"]

# Wahlweise (Eigentümerauftrag 22.12.2026, kein Standard): Vulkan für integrierte Intel-Grafik als eine zusätzliche Bibliothek neben dem Server, nur für Linux (Start: compose.grafik.yaml).
# Ohne nutzbares Gerät, ohne Rechte an /dev/dri oder nach einem Absturz damit rechnet derselbe Server auf der CPU (entry.py: genau ein Rückfall, eine Zeile „Grafik: …“ im Protokoll des Containers).
# Unter Windows findet der Intel-Treiber im Container kein Gerät: WSL2 reicht die Grafik nur als /dev/dxg durch.
# Nachweisstand: gebaut, Start ohne Vulkan-Gerät geprüft; am echten Büro-PC ungemessen (Tempo, Speicher, Antwortqualität).
FROM bau AS bau_vulkan
# glslc, libvulkan-dev, spirv-headers sind nur Bauwerkzeug und kommen nicht ins Dienstabbild
RUN apt-get update -qq && apt-get install -y -qq --no-install-recommends glslc libvulkan-dev spirv-headers && apt-get clean
RUN cmake -S . -B build -DGGML_VULKAN=ON && cmake --build build -j"${BAU_JOBS:-$(nproc)}" --target ggml-vulkan
# Aus dem Mesa-Paket kommt nur der Intel-Treiber (MIT). Der AMD-Treiber hängt an libelf (LGPL-3+ oder GPL-2+) und LLVM; LI-03 lässt das ohne Freigabe des Eigentümers nicht zu
RUN mkdir /treiber && cd /tmp && apt-get update -qq && apt-get download mesa-vulkan-drivers && dpkg-deb -x mesa-vulkan-drivers_*.deb /tmp/mesa \
 && mkdir -p /treiber/usr/lib /treiber/usr/share/vulkan/icd.d /treiber/usr/share/doc/mesa-vulkan-drivers \
 && (cd /tmp/mesa/usr/lib && find . -name 'libvulkan_intel.so' -exec cp --parents {} /treiber/usr/lib/ \;) \
 && cp /tmp/mesa/usr/share/vulkan/icd.d/intel_icd*.json /treiber/usr/share/vulkan/icd.d/ && cp /tmp/mesa/usr/share/doc/mesa-vulkan-drivers/copyright /treiber/usr/share/doc/mesa-vulkan-drivers/

FROM dienst AS dienst_vulkan
USER root
RUN apt-get update -qq && apt-get install -y -qq --no-install-recommends libvulkan1 libdrm2 libexpat1 libwayland-client0 libx11-xcb1 libxcb1 libxcb-dri3-0 libxcb-present0 libxcb-randr0 libxcb-shm0 libxcb-sync1 libxcb-xfixes0 libxshmfence1 libzstd1 zlib1g && apt-get clean
COPY --from=bau_vulkan /treiber/ /
COPY --from=bau_vulkan /src/build/bin/libggml-vulkan.so /opt/llama/
# Bricht den Bau ab, wenn dem Treiber eine Bibliothek fehlt oder eine ausgeschlossene dazukommt
RUN t="$(find /usr/lib -name libvulkan_intel.so)" && ldd "$t" > /tmp/ldd.txt && ! grep -E 'not found|libelf|LLVM' /tmp/ldd.txt && rm /tmp/ldd.txt && /opt/llama/llama-server --list-devices
USER vyvy

# Die letzte Stufe ist die Auslieferung: ein Bau ohne --target (docker build -f tools/service/Dockerfile -t vyvy-dienst .) liefert den Dienst, nicht die Prüf- oder Nachweisstufe.
# Für Büro-Mini-PCs und KMU-Server (Intel/AMD): --platform linux/amd64; der Server wählt den Rechenkern beim Start (AVX2, AVX-VNNI, AVX-512, ohne -march=native), das Abbild ist auf arm64 ebenso baubar.
FROM dienst AS auslieferung
