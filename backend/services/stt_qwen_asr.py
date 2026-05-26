"""LiveKit STT plugin that calls the Qwen3-ASR microservice over HTTP.

Same shape as the previous Whisper plugin — the agent ships raw PCM16 to
/transcribe and gets back a final transcript. Nothing in-process here.
"""

from __future__ import annotations

import asyncio
import logging

import httpx
from livekit import rtc
from livekit.agents import APIConnectOptions, APIConnectionError, stt, utils
from livekit.agents.types import DEFAULT_API_CONNECT_OPTIONS, NOT_GIVEN, NotGivenOr

log = logging.getLogger("voicebot.stt")

_TARGET_SR = 16000


class HttpQwenASR(stt.STT):
    """Calls a Qwen3-ASR microservice (services/asr) for each utterance."""

    def __init__(
        self,
        *,
        base_url: str,
        language: str = "",  # "" → server auto-detects
        allowed_languages: list[str] | None = None,
        timeout: float = 20.0,
    ):
        super().__init__(
            capabilities=stt.STTCapabilities(streaming=False, interim_results=False),
        )
        self._base_url = base_url.rstrip("/")
        self._language = language
        # Coerce ASR-detected language to one of these. First entry is the default.
        self._allowed = [a.strip().lower() for a in (allowed_languages or []) if a.strip()]
        self._client = httpx.AsyncClient(
            base_url=self._base_url,
            timeout=httpx.Timeout(timeout, connect=5.0),
            limits=httpx.Limits(max_keepalive_connections=4, max_connections=8),
        )

    @property
    def model(self) -> str:
        return "qwen-asr"

    async def aclose(self) -> None:
        await self._client.aclose()

    async def warmup_check(self) -> None:
        for _ in range(180):
            try:
                r = await self._client.get("/healthz")
                if r.status_code == 200:
                    log.info("asr-svc ready: %s", r.json())
                    return
            except httpx.HTTPError:
                pass
            await asyncio.sleep(1)
        log.warning("asr-svc did not become ready in 180s; continuing anyway")

    async def _recognize_impl(
        self,
        buffer: utils.AudioBuffer,
        *,
        language: NotGivenOr[str] = NOT_GIVEN,
        conn_options: APIConnectOptions = DEFAULT_API_CONNECT_OPTIONS,
    ) -> stt.SpeechEvent:
        lang = language if isinstance(language, str) and language else self._language

        merged = utils.audio.merge_frames(buffer)
        if merged.sample_rate != _TARGET_SR:
            resampler = rtc.AudioResampler(
                input_rate=merged.sample_rate,
                output_rate=_TARGET_SR,
                num_channels=1,
            )
            chunks = resampler.push(merged) + resampler.flush()
            if not chunks:
                return _empty_event(lang)
            merged = utils.audio.merge_frames(chunks)

        try:
            payload = bytes(merged.data)  # memoryview → bytes (httpx AsyncClient needs this)
            r = await self._client.post(
                "/transcribe",
                params={"rate": _TARGET_SR, "language": lang or ""},
                content=payload,
                headers={"Content-Type": "application/octet-stream"},
            )
            r.raise_for_status()
        except httpx.HTTPError as e:
            raise APIConnectionError(f"asr-svc unreachable: {e}") from e

        body = r.json()
        text = (body.get("text") or "").strip()
        detected = (body.get("language") or lang or "en").lower()

        # Constrain to allow-list: anything else coerces to the first allowed
        # entry (typically "en") so the LLM still gets a sensible language hint.
        if self._allowed and detected not in self._allowed:
            log.info("asr.lang_coerce detected=%s into=%s", detected, self._allowed[0])
            detected = self._allowed[0]

        return stt.SpeechEvent(
            type=stt.SpeechEventType.FINAL_TRANSCRIPT,
            alternatives=[stt.SpeechData(language=detected, text=text)],
        )


def _empty_event(language: str) -> stt.SpeechEvent:
    return stt.SpeechEvent(
        type=stt.SpeechEventType.FINAL_TRANSCRIPT,
        alternatives=[stt.SpeechData(language=language or "en", text="")],
    )
