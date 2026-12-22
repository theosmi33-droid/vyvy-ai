# Messtag-Abbild (Eigentümerentscheidung 19.12.2026): llama.cpp-Server mit CUDA auf dem festen Stand des Plans plus die Messwerkzeuge dieses Repositories.
# Bauen aus der Wurzel des Repositories:  docker build -f tools/gpu/Dockerfile -t vyvy-messtag .
# Start nur über tools/gpu/messtag.sh (Pflicht-Flags und Ablauf stehen in research/gpu_messtag_plan.json).
# Der Stand des Servers steht hier UND im Plan; tests/test_gpu_messtag.py prüft, dass beide übereinstimmen.

ARG CUDA_ARCH=89

FROM nvidia/cuda:12.4.1-devel-ubuntu22.04 AS bau
ARG CUDA_ARCH
ARG LLAMA_COMMIT=8387d233a5c1024f236c53ce6d9dea8087deb535
RUN apt-get update -qq && apt-get install -y -qq --no-install-recommends git cmake ninja-build ca-certificates && rm -rf /var/lib/apt/lists/*
WORKDIR /src
RUN git init -q . && git remote add origin https://github.com/ggml-org/llama.cpp \
 && git fetch -q --depth 1 origin ${LLAMA_COMMIT} && git checkout -q FETCH_HEAD \
 && test "$(git rev-parse HEAD)" = "${LLAMA_COMMIT}"
RUN cmake -S . -B build -G Ninja -DCMAKE_BUILD_TYPE=Release -DGGML_CUDA=ON -DCMAKE_CUDA_ARCHITECTURES=${CUDA_ARCH} \
    -DBUILD_SHARED_LIBS=OFF -DLLAMA_CURL=OFF -DLLAMA_BUILD_TESTS=OFF -DLLAMA_BUILD_EXAMPLES=OFF \
 && cmake --build build -j"$(nproc)" --target llama-server

FROM nvidia/cuda:12.4.1-runtime-ubuntu22.04
# Die Bibliotheken des Repositories sind auf Python 3.12 festgelegt (Pint 0.26.2 gibt es für das 3.10 dieses Grundabbilds nicht): uv holt ein festes 3.12 in eine eigene Umgebung.
RUN apt-get update -qq && apt-get install -y -qq --no-install-recommends python3 python3-pip ca-certificates libgomp1 && rm -rf /var/lib/apt/lists/*
ENV UV_PYTHON_INSTALL_DIR=/opt/python UV_LINK_MODE=copy
RUN pip3 install --no-cache-dir uv==0.14.0 \
 && uv venv --python 3.12 /opt/venv \
 && uv pip install --python /opt/venv/bin/python pypdf==6.21.4 pillow==11.3.0 Babel==2.19.0 Pint==0.26.2 python-docx==1.2.0 openpyxl==3.1.5 reportlab==4.4.4 simpleeval==1.0.8 holidays==0.111 drafthorse==2025.2.0 lxml==6.2.1 python-dateutil==2.9.0.post0 pydantic==2.12.3
COPY --from=bau /src/build/bin/llama-server /opt/llama/llama-server
WORKDIR /app
COPY . /app
ENV VYVY_MODELLE=/modelle VYVY_ERGEBNIS=/ergebnis VYVY_SERVER=/opt/llama/llama-server PYTHONUNBUFFERED=1
VOLUME ["/modelle", "/ergebnis"]
ENTRYPOINT ["/opt/venv/bin/python", "tools/gpu_messtag.py"]
