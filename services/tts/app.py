"""OmniVoice TTS microservice.

POST /synthesize  { "text": "...", "voice": "default" }
                  → application/octet-stream: PCM16 mono @ model.sampling_rate
                    sample rate echoed in `X-Sample-Rate` header.

POST /v1/audio/speech (OpenAI-compatible)
                  { input, voice, response_format }
                  → audio/wav

GET /healthz      → {"status": "ok", "sampling_rate": ...} once loaded.
"""

from __future__ import annotations

import io
import logging
import os
import time
import wave

import numpy as np
import soundfile as sf  # noqa: F401  (kept in case future formats need it)
from fastapi import FastAPI, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("tts-svc")

MODEL_NAME = os.environ.get("OMNIVOICE_MODEL", "k2-fsa/OmniVoice")
DEVICE = os.environ.get("OMNIVOICE_DEVICE", "cuda:0")
REF_AUDIO = os.environ.get("OMNIVOICE_REF_AUDIO", "")
REF_TEXT_FILE = os.environ.get("OMNIVOICE_REF_TEXT_FILE", "")

# Number of diffusion denoising steps. Default in OmniVoice is 32. 16 ≈ 2x faster
# with a tiny quality drop; tune via env if you want to push to 8 (very fast,
# noticeable quality loss).
NUM_STEP = int(os.environ.get("OMNIVOICE_NUM_STEP", "16"))

app = FastAPI(title="tts-svc", version="0.1.0")
_state: dict = {
    "model": None,
    "ref_text": None,
    # Pre-encoded reference voice. Built once at startup so generate() doesn't
    # re-encode the ref audio on every call.
    "voice_prompt": None,
    "gen_config": None,
}


def _load_ref_text() -> str | None:
    if not REF_TEXT_FILE or not os.path.exists(REF_TEXT_FILE):
        return None
    with open(REF_TEXT_FILE, encoding="utf-8") as f:
        return f.read().strip() or None


@app.on_event("startup")
def _load_model() -> None:
    from omnivoice import OmniVoice, OmniVoiceGenerationConfig

    t0 = time.perf_counter()
    log.info("loading omnivoice model=%s device=%s num_step=%d", MODEL_NAME, DEVICE, NUM_STEP)
    model = OmniVoice.from_pretrained(MODEL_NAME, device_map=DEVICE)
    _state["model"] = model
    _state["ref_text"] = _load_ref_text()
    _state["gen_config"] = OmniVoiceGenerationConfig(num_step=NUM_STEP)

    # Pre-build the voice-clone prompt so per-call ref encoding is skipped.
    if REF_AUDIO and _state["ref_text"] and os.path.exists(REF_AUDIO):
        try:
            _state["voice_prompt"] = model.create_voice_clone_prompt(
                ref_audio=REF_AUDIO,
                ref_text=_state["ref_text"],
                preprocess_prompt=True,
            )
            log.info("voice clone prompt cached")
        except Exception as e:
            log.warning("failed to pre-encode voice clone prompt: %s", e)

    log.info(
        "omnivoice ready (%.2fs) sr=%s clone=%s",
        time.perf_counter() - t0,
        getattr(model, "sampling_rate", "?"),
        bool(_state["voice_prompt"]),
    )


@app.get("/healthz")
def healthz():
    if _state["model"] is None:
        raise HTTPException(503, "loading")
    return {
        "status": "ok",
        "sampling_rate": int(_state["model"].sampling_rate),
        "voice_clone": _state["voice_prompt"] is not None,
        "num_step": NUM_STEP,
    }


class SynthRequest(BaseModel):
    text: str
    voice: str | None = "default"


def _generate(text: str) -> np.ndarray:
    model = _state["model"]
    gen = _state["gen_config"]
    prompt = _state["voice_prompt"]
    if prompt is not None:
        audios = model.generate(text=text, voice_clone_prompt=prompt, generation_config=gen)
    elif REF_AUDIO and _state["ref_text"] and os.path.exists(REF_AUDIO):
        # Fallback if prompt pre-encoding failed at startup.
        audios = model.generate(
            text=text, ref_audio=REF_AUDIO, ref_text=_state["ref_text"], generation_config=gen,
        )
    else:
        audios = model.generate(text=text, generation_config=gen)
    if not audios:
        raise RuntimeError("OmniVoice returned no audio")
    return audios[0]


def _to_pcm16(waveform: np.ndarray) -> bytes:
    if waveform.dtype not in (np.float32, np.float64):
        waveform = waveform.astype(np.float32)
    return (np.clip(waveform, -1.0, 1.0) * 32767.0).astype(np.int16).tobytes()


@app.post("/synthesize")
def synthesize(req: SynthRequest):
    text = (req.text or "").strip()
    if not text:
        return Response(content=b"", media_type="application/octet-stream")
    if _state["model"] is None:
        raise HTTPException(503, "loading")

    t0 = time.perf_counter()
    wav = _generate(text)
    pcm = _to_pcm16(wav)
    log.info("synth ok chars=%d ms=%.1f bytes=%d", len(text), (time.perf_counter() - t0) * 1000, len(pcm))

    sr = int(_state["model"].sampling_rate)
    return Response(
        content=pcm,
        media_type="application/octet-stream",
        headers={
            "X-Sample-Rate": str(sr),
            "X-Num-Channels": "1",
            "X-Format": "pcm_s16le",
        },
    )


class OpenAISpeechRequest(BaseModel):
    input: str
    voice: str | None = "default"
    model: str | None = None
    response_format: str = "wav"


@app.post("/v1/audio/speech")
def openai_speech(req: OpenAISpeechRequest):
    text = (req.input or "").strip()
    if not text:
        return Response(content=b"", media_type="audio/wav")
    if _state["model"] is None:
        raise HTTPException(503, "loading")

    wav = _generate(text)
    pcm = _to_pcm16(wav)
    sr = int(_state["model"].sampling_rate)

    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm)
    return Response(content=buf.getvalue(), media_type="audio/wav")
