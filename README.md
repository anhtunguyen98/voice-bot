# voicebot

Real-time voice assistant orchestrated by **LiveKit Agents** (LiveKit Cloud
transport). Heavy models — Qwen LLM, Qwen3-ASR, OmniVoice TTS — run as
**containerized HTTP microservices**. The agent itself is a thin Python
process that does Silero VAD locally and proxies the rest over HTTP.

## Architecture

```
                                  LiveKit Cloud Room
                                          │
   Browser ─────── WebRTC ─────────────────┴─────────── WebRTC ──── Agent worker (host)
      │                                                                  │
      │   GET /token                                              ┌──────┴───────┐
      ▼                                                           │ Silero VAD   │
   FastAPI (host) :8000                                           └──┬──┬────┬───┘
      - /healthz                                                     │  │    │
      - /token                                                       │  │    │
                                                              ┌──────┘  │    └──────┐
                                                              ▼         ▼           ▼
                                                          ASR :8002   LLM :8001   TTS :8003
                                                          (Qwen3-ASR) (vLLM)      (OmniVoice)
                                                              ────────containers──────────
                                                                      shared L40S GPU
```

Five processes:
- **vLLM container** (`services/vllm/` via official image) — Qwen on `:8001`, OpenAI-compat.
- **ASR container** (`services/asr/`) — Qwen3-ASR-1.7B (transformers backend) on `:8002`. 52 languages, auto-detect.
- **OmniVoice container** (`services/tts/`) — k2-fsa/OmniVoice on `:8003`.
- **FastAPI on host** — `/healthz` + `/token`.
- **LiveKit agent on host** — VAD + glue, no GPU model loading.

## Setup

```bash
# 1. Env file
cp .env.example .env
# Fill LIVEKIT_URL / LIVEKIT_API_KEY / LIVEKIT_API_SECRET
# (from cloud.livekit.io → project → Settings → Keys)

# 2. Optional voice reference for OmniVoice
#   backend/voices/default/ref.wav    5–8 s clean clip
#   backend/voices/default/ref.txt    exact transcript
# Without these, OmniVoice runs in auto-voice mode.

# 3. Build + start the GPU services (one-time build, then auto-restart)
docker compose up -d --build
docker compose logs -f         # watch first-time model downloads

# 4. Host processes (FastAPI + agent + Vite)
uv sync                        # installs only the light host deps
./start.sh
```

Visit <http://localhost:5173>, click **Call**.

## Daily run

```bash
docker compose up -d           # bring up vllm/asr/tts if not already running
./start.sh                     # host processes — prints which services are reachable
```

To stop everything:
```bash
# Ctrl+C in the start.sh terminal stops host processes
docker compose down            # stops the GPU services
```

## Layout

```
docker-compose.yml             vllm + asr + tts, all GPU
services/
  vllm/                        (config only — uses official vllm/vllm-openai image)
  asr/                         Dockerfile + FastAPI + qwen-asr (Qwen3-ASR-1.7B)
    Dockerfile  app.py  requirements.txt
  tts/                         Dockerfile + FastAPI + OmniVoice
    Dockerfile  app.py  requirements.txt
backend/
  main.py                      FastAPI (/healthz, /token)
  token_ep.py                  mints LiveKit room JWTs
  agent.py                     LiveKit Agent worker (VAD + HTTP plugins)
  services/
    stt_qwen_asr.py            httpx client to asr container
    tts_omnivoice.py           httpx client to tts container
  voices/default/              ref.wav + ref.txt (mounted into tts container)
frontend/                      Vite + React + livekit-client
start.sh                       run FastAPI + agent + Vite together
```

## Why microservices

- **Isolation**: vLLM or OmniVoice can crash without taking the agent process down.
- **Restart granularity**: change a model? `docker compose restart asr` (or vllm / tts).
- **GPU sharing**: three containers share the L40S; `--gpu-memory-utilization` keeps vLLM polite (0.45).
- **Slim host env**: no torch/qwen-asr/omnivoice in the agent's uv venv.

Trade-off: each STT/TTS call adds an HTTP hop (~3-10 ms on localhost). Worth
the operational simplicity for everything that isn't sub-100 ms voice.

## Troubleshooting

- **`backend: down`** — FastAPI not running. `logs/backend.log`.
- **`livekit: not configured`** — `.env` is missing LiveKit keys.
- **start.sh prints `✗ vllm/asr/tts not reachable`** — bring them up: `docker compose up -d`.
- **`failed to generate LLM completion`** — vLLM container down/loading; `docker compose logs vllm`.
- **`asr-svc unreachable`** — `docker compose logs asr`.
- **`tts-svc unreachable`** — `docker compose logs tts`.
- **Robotic pitch** — the agent aligns to the TTS service's reported sample rate; if the bot still sounds wrong, check `X-Sample-Rate` header coming back from `/synthesize`.
