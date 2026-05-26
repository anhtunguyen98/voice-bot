"""LiveKit Agents worker — thin orchestrator over HTTP microservices.

Run with:  uv run python -m backend.agent dev

The agent joins each room LiveKit dispatches to it and runs the voice loop.
Heavy models live in containers (services/whisper, services/tts, services/vllm);
this process only does VAD locally and proxies the rest over HTTP.
"""

from __future__ import annotations

import logging

import structlog
from dotenv import load_dotenv
from livekit import agents
from livekit.agents import (
    Agent,
    AgentSession,
    JobContext,
    RoomInputOptions,
    TurnHandlingOptions,
    WorkerOptions,
    cli,
    stt,
)
from livekit.plugins import openai as lk_openai
from livekit.plugins import silero

from backend.config import settings
from backend.prompts import SYSTEM_PROMPT
from backend.services.stt_qwen_asr import HttpQwenASR
from backend.services.tts_omnivoice import HttpOmniVoiceTTS
from backend.tools import ALL_TOOLS

load_dotenv()

logging.basicConfig(level=getattr(logging, settings.log_level.upper(), logging.INFO))
log = structlog.get_logger()


class Assistant(Agent):
    def __init__(self) -> None:
        super().__init__(instructions=SYSTEM_PROMPT, tools=ALL_TOOLS)


def prewarm(proc: agents.JobProcess) -> None:
    """Run once per agent subprocess. Loads Silero VAD (the only in-process
    model) and pings the STT/TTS microservices until /healthz is green so
    sessions don't fight a cold start."""
    import asyncio
    import time

    log.info("agent.prewarm.start")
    t0 = time.perf_counter()

    # Tighter end-of-turn detection: default min_silence_duration is 0.55 s,
    # which means the bot waits more than half a second of dead air before
    # responding. 0.25 s feels responsive without false triggers mid-pause.
    # Less-twitchy VAD so background noise / breathing doesn't barge in:
    #   * min_speech_duration 0.25 s — needs continuous speech, not a tap
    #   * activation_threshold 0.7  — needs higher confidence than 0.5 default
    #   * min_silence_duration 0.30 s — slightly more patient end-of-turn
    proc.userdata["vad"] = silero.VAD.load(
        min_speech_duration=0.25,
        min_silence_duration=0.30,
        activation_threshold=0.7,
    )
    log.info("agent.prewarm.vad_ready", seconds=round(time.perf_counter() - t0, 2))

    async def _ping_services():
        stt_client = HttpQwenASR(
            base_url=settings.asr_base_url,
            language=settings.asr_language,
            allowed_languages=settings.asr_allowed_language_list,
        )
        tts_client = HttpOmniVoiceTTS(base_url=settings.tts_base_url)
        try:
            await stt_client.warmup_check()
            await tts_client.warmup_check()
        finally:
            await stt_client.aclose()
            await tts_client.aclose()

    asyncio.run(_ping_services())
    log.info("agent.prewarm.done", total_seconds=round(time.perf_counter() - t0, 2))


async def entrypoint(ctx: JobContext) -> None:
    log.info("agent.entrypoint", room=ctx.room.name)

    vad = ctx.proc.userdata.get("vad") or silero.VAD.load(
        min_speech_duration=0.25, min_silence_duration=0.30, activation_threshold=0.7,
    )

    qwen_asr = HttpQwenASR(
        base_url=settings.asr_base_url,
        language=settings.asr_language,
        allowed_languages=settings.asr_allowed_language_list,
    )
    streaming_stt = stt.StreamAdapter(stt=qwen_asr, vad=vad)

    qwen = lk_openai.LLM(
        model=settings.qwen_model,
        base_url=settings.qwen_base_url,
        api_key=settings.qwen_api_key,
        # Qwen3 family supports a chain-of-thought "thinking" mode that we DON'T
        # want for voice — it both burns tokens before the actual reply and would
        # be spoken aloud as gibberish. enable_thinking=False keeps replies direct.
        extra_body={"chat_template_kwargs": {"enable_thinking": False}},
    )

    omnivoice = HttpOmniVoiceTTS(base_url=settings.tts_base_url)
    await omnivoice.warmup_check()  # quick — service is already warm from agent prewarm()

    # Interruption tuning: require ~0.8 s of sustained speech before barging in
    # on the bot. Combined with stricter VAD, this kills almost all false triggers
    # from breaths, taps, and short backchannels ("uh-huh", "yeah").
    session = AgentSession(
        stt=streaming_stt,
        llm=qwen,
        tts=omnivoice,
        vad=vad,
        turn_handling=TurnHandlingOptions(
            interruption={
                "enabled": True,
                "min_duration": 0.8,
                "resume_false_interruption": True,
                "false_interruption_timeout": 2.0,
            },
        ),
    )
    await session.start(room=ctx.room, agent=Assistant(), room_input_options=RoomInputOptions())
    # Direct TTS greeting — `generate_reply` requires a user turn in Qwen3.6's
    # chat template, which we don't have on first connect.
    session.say(
        "Hello! I'm your voice assistant. I can speak English or Vietnamese — "
        "how can I help you today?",
        allow_interruptions=True,
    )


if __name__ == "__main__":
    cli.run_app(
        WorkerOptions(
            entrypoint_fnc=entrypoint,
            prewarm_fnc=prewarm,
            agent_name=settings.livekit_agent_name,
        )
    )
