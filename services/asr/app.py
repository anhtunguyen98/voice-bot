"""Qwen3-ASR microservice (qwen-asr + vLLM backend).

Endpoints:
- POST /transcribe          fast path. Body = raw PCM16 little-endian mono.
                            Query: rate (default 16000), language (None for auto-detect).
                            Returns: {text, language, ms}.
- GET  /healthz             200 once the model is ready.

The model itself handles resampling, so we just hand it the PCM array and SR.
"""

from __future__ import annotations

import logging
import os
import time

import numpy as np
from fastapi import FastAPI, HTTPException, Query, Request

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("asr-svc")

MODEL_NAME = os.environ.get("ASR_MODEL", "Qwen/Qwen3-ASR-1.7B")
BACKEND = os.environ.get("ASR_BACKEND", "vllm").lower()  # "vllm" or "transformers"
GPU_MEM_UTIL = float(os.environ.get("ASR_GPU_MEM_UTIL", "0.35"))
DEFAULT_LANGUAGE = os.environ.get("ASR_LANGUAGE", "")  # "" → auto-detect

app = FastAPI(title="asr-svc", version="0.1.0")
_state: dict = {"model": None, "backend": BACKEND}


@app.on_event("startup")
def _load_model() -> None:
    from qwen_asr import Qwen3ASRModel

    t0 = time.perf_counter()
    log.info("loading qwen-asr model=%s backend=%s", MODEL_NAME, BACKEND)

    if BACKEND == "vllm":
        # qwen-asr ships its own vLLM wrapper at .LLM(...).
        _state["model"] = Qwen3ASRModel.LLM(
            model=MODEL_NAME,
            gpu_memory_utilization=GPU_MEM_UTIL,
            max_inference_batch_size=8,
            max_new_tokens=256,
        )
    else:
        import torch

        _state["model"] = Qwen3ASRModel.from_pretrained(
            MODEL_NAME,
            dtype=torch.bfloat16,
            device_map="cuda:0",
            max_inference_batch_size=8,
            max_new_tokens=256,
        )

    log.info("qwen-asr ready (%.2fs)", time.perf_counter() - t0)


@app.get("/healthz")
def healthz():
    if _state["model"] is None:
        raise HTTPException(503, "loading")
    return {"status": "ok", "model": MODEL_NAME, "backend": BACKEND}


def _transcribe(audio: np.ndarray, sample_rate: int, language: str | None) -> tuple[str, str]:
    """Run Qwen3-ASR on a mono float32 [-1, 1] array."""
    results = _state["model"].transcribe(
        audio=(audio, sample_rate),
        language=language or None,
    )
    if not results:
        return "", language or ""
    r = results[0]
    text = (getattr(r, "text", "") or "").strip()
    lang = getattr(r, "language", "") or (language or "")
    return text, lang


@app.post("/transcribe")
async def transcribe_pcm(
    request: Request,
    rate: int = Query(16000, ge=8000, le=48000),
    language: str = Query(DEFAULT_LANGUAGE),
):
    raw = await request.body()
    if not raw:
        return {"text": "", "language": language, "ms": 0}

    pcm = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    if pcm.size == 0:
        return {"text": "", "language": language, "ms": 0}

    t0 = time.perf_counter()
    text, lang = _transcribe(pcm, rate, language or None)
    return {
        "text": text,
        "language": lang,
        "ms": round((time.perf_counter() - t0) * 1000, 1),
    }
