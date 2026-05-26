FROM nvidia/cuda:12.4.1-cudnn-runtime-ubuntu22.04

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

# NVIDIA's CUDA apt repo occasionally returns stale Packages.gz checksums and
# breaks `apt-get update`. We don't need anything from it — the base image
# already has the CUDA runtime libs.
RUN rm -f /etc/apt/sources.list.d/cuda*.list && \
    apt-get update && apt-get install -y --no-install-recommends \
    python3.11 python3.11-venv python3.11-dev python3-pip \
    ffmpeg libsndfile1 curl ca-certificates git build-essential \
    && rm -rf /var/lib/apt/lists/*

RUN python3.11 -m venv /opt/venv
ENV PATH="/opt/venv/bin:${PATH}"

# Pin torch + torchvision + torchaudio for CUDA 12.4 BEFORE qwen-asr so its
# transitive accelerate/transformers can't downgrade us into a CPU build.
RUN pip install --upgrade pip setuptools wheel
RUN pip install --index-url https://download.pytorch.org/whl/cu124 \
    torch==2.5.1 torchvision==0.20.1 torchaudio==2.5.1

# qwen-asr (transformers backend — no [vllm] extra so we don't downgrade torch).
# PyYAML pinned to ensure wheel-only install.
RUN pip install \
    "PyYAML>=6.0.1" \
    "fastapi==0.115.6" \
    "uvicorn[standard]==0.34.0" \
    "numpy<2" \
    "soundfile>=0.12" \
    "qwen-asr>=0.0.6"

WORKDIR /app
COPY app.py .

EXPOSE 8000
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8000"]
