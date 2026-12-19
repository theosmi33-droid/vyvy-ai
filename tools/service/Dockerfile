# Abbild des Dienstes (Phase 5, Eigentümer 19.12.2026): Modellserver (llama.cpp auf dem festen Stand von core/live_start.json, nur CPU) und vyvy_core/dienst.py in einem Container.
# Bauen aus der Wurzel:   docker build -f tools/service/Dockerfile -t vyvy-dienst .
# Das Modell ist NICHT im Abbild (keine Gewichte in Abbildern): es liegt als Volume unter /modelle und wird vor dem Start gegen Größe und SHA-256 geprüft.
# Start (Beispiel, ohne Netz, Wurzel schreibgeschützt, alles Flüchtige im Arbeitsspeicher):
#   docker run -d --network none --read-only --tmpfs /run/vyvy:uid=10001,mode=0700,size=256m --tmpfs /dev/shm/vyvy-slots:uid=10001,mode=0700,size=512m --tmpfs /tmp:size=64m \
#     -v <Ordner mit dem Modell>:/modelle:ro vyvy-dienst
# Mit veröffentlichtem Port: VYVY_DIENST_HOST=0.0.0.0 und VYVY_DIENST_TOKEN setzen (der Dienst startet sonst nicht). Die Gesundheitsprüfung fragt /health (Dienst UND Modell).
# Der Stand des Servers steht hier UND in core/live_start.json; tests/test_vyvy_container.py prüft, dass beide übereinstimmen.

ARG LLAMA_COMMIT=8387d233a5c1024f236c53ce6d9dea8087deb535

FROM ubuntu:24.04 AS bau
ARG LLAMA_COMMIT
RUN apt-get update -qq && apt-get install -y -qq --no-install-recommends git cmake ninja-build build-essential ca-certificates && apt-get clean
WORKDIR /src
RUN git init -q . && git remote add origin https://github.com/ggml-org/llama.cpp \
 && git fetch -q --depth 1 origin ${LLAMA_COMMIT} && git checkout -q FETCH_HEAD \
 && test "$(git rev-parse HEAD)" = "${LLAMA_COMMIT}"
RUN cmake -S . -B build -G Ninja -DCMAKE_BUILD_TYPE=Release -DGGML_NATIVE=OFF -DGGML_AVX2=ON -DGGML_FMA=ON -DGGML_F16C=ON \
    -DBUILD_SHARED_LIBS=OFF -DLLAMA_CURL=OFF -DLLAMA_BUILD_TESTS=OFF -DLLAMA_BUILD_EXAMPLES=OFF \
 && cmake --build build -j"$(nproc)" --target llama-server

FROM ubuntu:24.04 AS dienst
RUN apt-get update -qq && apt-get install -y -qq --no-install-recommends python3 python3-venv libgomp1 ca-certificates && apt-get clean
COPY requirements.txt /tmp/requirements.txt
RUN python3 -m venv /opt/venv \
 && grep '==' /tmp/requirements.txt | grep -v -E '^(llama-cpp-python|huggingface_hub)==' > /tmp/pins.txt \
 && /opt/venv/bin/pip install --no-cache-dir -r /tmp/pins.txt
COPY --from=bau /src/build/bin/llama-server /opt/llama/llama-server
RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin vyvy && mkdir -p /run/vyvy /modelle && chown vyvy /run/vyvy
WORKDIR /app
COPY core /app/core
COPY vyvy_core /app/vyvy_core
COPY tools/live /app/tools/live
COPY tools/service /app/tools/service
COPY tools/hf_fetch_pinned.py /app/tools/hf_fetch_pinned.py
ENV VYVY_LIVE_DIR=/run/vyvy VYVY_SERVER_BIN=/opt/llama/llama-server VYVY_MODELL_ORDNER=/modelle PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
USER vyvy
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=5s --start-period=600s --retries=3 \
  CMD ["/opt/venv/bin/python", "-c", "import sys, urllib.request; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4).status == 200 else 1)"]
ENTRYPOINT ["/opt/venv/bin/python", "tools/service/entry.py"]

# Nur für die Prüfung im Arbeitsablauf service-check.yml: dieselbe Umgebung plus pytest und die Vertragstests (nicht das Abbild, das ausgeliefert wird).
FROM dienst AS pruefung
USER root
RUN /opt/venv/bin/pip install --no-cache-dir pytest==8.3.3
COPY tests /app/tests
USER vyvy
