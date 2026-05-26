"""LiveKit TTS plugin that calls the OmniVoice microservice over HTTP.

Each sentence the AgentSession aggregates becomes one POST /synthesize. The
service returns raw PCM16 mono and an `X-Sample-Rate` header — we push that
straight to LiveKit's AudioEmitter, chunked at ~200 ms for clean barge-in.
"""

from __future__ import annotations

import asyncio
import logging

import httpx
from livekit.agents import APIConnectOptions, APIConnectionError, tts, utils
from livekit.agents.types import DEFAULT_API_CONNECT_OPTIONS

log = logging.getLogger("voicebot.tts")


class HttpOmniVoiceTTS(tts.TTS):
    """Calls an OmniVoice microservice (services/tts) for each sentence."""

    def __init__(
        self,
        *,
        base_url: str,
        sample_rate: int = 24000,
        timeout: float = 30.0,
    ):
        super().__init__(
            capabilities=tts.TTSCapabilities(streaming=False),
            sample_rate=sample_rate,
            num_channels=1,
        )
        self._base_url = base_url.rstrip("/")
        self._client = httpx.AsyncClient(
            base_url=self._base_url,
            timeout=httpx.Timeout(timeout, connect=5.0),
            limits=httpx.Limits(max_keepalive_connections=4, max_connections=8),
        )

    async def aclose(self) -> None:
        await self._client.aclose()

    async def warmup_check(self) -> None:
        """Wait for /healthz, and align our advertised sample rate to the model.
        (Named `warmup_check` instead of `prewarm` so it doesn't collide with
        the slot LiveKit's TTS base class auto-invokes synchronously.)"""
        for _ in range(120):
            try:
                r = await self._client.get("/healthz")
                if r.status_code == 200:
                    info = r.json()
                    log.info("tts-svc ready: %s", info)
                    svc_sr = int(info.get("sampling_rate") or 0)
                    if svc_sr and svc_sr != self._sample_rate:
                        log.info(
                            "tts-svc sample_rate=%d (was %d) — aligning",
                            svc_sr, self._sample_rate,
                        )
                        self._sample_rate = svc_sr
                    return
            except httpx.HTTPError:
                pass
            await asyncio.sleep(1)
        log.warning("tts-svc did not become ready in 120s; continuing anyway")

    def synthesize(
        self,
        text: str,
        *,
        conn_options: APIConnectOptions = DEFAULT_API_CONNECT_OPTIONS,
    ) -> tts.ChunkedStream:
        return _OmniChunkedStream(tts=self, input_text=text, conn_options=conn_options)


class _OmniChunkedStream(tts.ChunkedStream):
    def __init__(self, *, tts: HttpOmniVoiceTTS, input_text: str, conn_options: APIConnectOptions):
        super().__init__(tts=tts, input_text=input_text, conn_options=conn_options)
        self._omni: HttpOmniVoiceTTS = tts

    async def _run(self, output_emitter: tts.AudioEmitter) -> None:
        text = self._input_text.strip()
        if not text:
            return

        try:
            r = await self._omni._client.post(
                "/synthesize",
                json={"text": text},
            )
            r.raise_for_status()
        except httpx.HTTPError as e:
            raise APIConnectionError(f"tts-svc unreachable: {e}") from e

        pcm = r.content
        if not pcm:
            return

        # Trust the service-reported sample rate if it differs from what we cached.
        svc_sr = int(r.headers.get("X-Sample-Rate") or self._omni.sample_rate)

        output_emitter.initialize(
            request_id=utils.shortuuid(),
            sample_rate=svc_sr,
            num_channels=1,
            mime_type="audio/pcm",
        )

        # Push ~200 ms chunks so interruption can drop in-flight audio quickly.
        chunk_samples = int(svc_sr * 0.2)
        chunk_bytes = chunk_samples * 2  # 16-bit mono
        for i in range(0, len(pcm), chunk_bytes):
            output_emitter.push(pcm[i : i + chunk_bytes])
        output_emitter.flush()
