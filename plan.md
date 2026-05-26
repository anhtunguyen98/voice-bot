# Voicebot — Build Plan

A real-time voice assistant: browser mic → streaming ASR → LLM → streaming TTS → browser speaker, orchestrated by **LiveKit Agents** (LiveKit Cloud) with low-latency turn-taking and barge-in.

> **Orchestrator switched 2026-05-21:** Project was originally scaffolded on
> Pipecat through M5. Migrated to LiveKit Agents — local model stack (Whisper +
> Qwen + OmniVoice) kept and wrapped behind LiveKit plugin interfaces; Pipecat
> code was deleted. See README for current runtime layout.

---

## 1. Architecture

```
┌─────────────────────┐         WebSocket / WebRTC          ┌────────────────────────────────────────────┐
│  Frontend (browser) │ ◄────────── audio frames ─────────► │  Backend (Python, uv)                      │
│  - mic capture      │                                     │                                            │
│  - playback         │                                     │  Pipecat Pipeline                          │
│  - VAD indicator    │                                     │   ├─ Transport (WebSocket/Daily/SmallWebRTC)│
│  - transcript view  │                                     │   ├─ VAD (Silero)                          │
└─────────────────────┘                                     │   ├─ ASR  : Whisper streaming              │
                                                            │   ├─ LLM  : Qwen 3.5 (OpenAI-compatible)   │
                                                            │   ├─ TTS  : OmniVoice (k2-fsa)             │
                                                            │   └─ Context aggregator + interrupt logic  │
                                                            └────────────────────────────────────────────┘
```

**Data flow per turn**
1. Browser captures PCM/Opus, streams frames to backend.
2. Silero VAD gates audio into ASR.
3. Whisper streams partial + final transcripts.
4. On utterance-end, transcript flushed to Qwen 3.5 LLM.
5. LLM tokens stream into TTS, which streams audio frames back to browser.
6. New speech mid-response triggers barge-in: cancel TTS + LLM, restart cycle.

---

## 2. Tech Stack

| Layer        | Choice                                       | Why                                                                 |
| ------------ | -------------------------------------------- | ------------------------------------------------------------------- |
| Env / deps   | **uv** (`pyproject.toml`, `uv.lock`)         | Fast, reproducible, virtualenv-managed                              |
| Orchestrator | **Pipecat** (`pipecat-ai`)                   | Pipeline framework, handles VAD/turn-taking/interruption out of box |
| Transport    | Pipecat `SmallWebRTCTransport` (or WebSocket)| Built-in browser-friendly transport; WebSocket fallback for dev     |
| VAD          | **Silero VAD**                               | Default in Pipecat, low-latency                                     |
| ASR          | **faster-whisper** (CTranslate2) + streaming | GPU-friendly, supports incremental decoding                         |
| LLM          | **Qwen3-8B / Qwen2.5-7B-Instruct** via vLLM  | OpenAI-compatible server → use Pipecat `OpenAILLMService`           |
| TTS          | **OmniVoice** ([k2-fsa/OmniVoice](https://github.com/k2-fsa/OmniVoice)) | Zero-shot multilingual TTS (600+ langs), diffusion-LM, RTF ~0.025, voice cloning |
| Frontend     | **Vite + React + TypeScript**                | Fast dev loop, simple WebRTC/WebSocket client                       |
| Audio (FE)   | Web Audio API + `MediaRecorder` / WebRTC     | Mic capture, PCM resample to 16 kHz                                 |

---

## 3. Repository Layout

```
voicebot/
├── plan.md
├── README.md
├── pyproject.toml              # uv-managed
├── uv.lock
├── .python-version             # pinned (3.11)
├── .env.example
├── backend/
│   ├── __init__.py
│   ├── main.py                 # FastAPI app + Pipecat runner
│   ├── pipeline.py             # build_pipeline() — VAD→ASR→LLM→TTS
│   ├── services/
│   │   ├── asr_whisper.py      # faster-whisper streaming service
│   │   ├── llm_qwen.py         # Qwen via OpenAI-compatible endpoint
│   │   └── tts_omnivoice.py    # OmniVoice (k2-fsa) TTS service
│   ├── transport.py            # WebRTC/WebSocket transport setup
│   ├── prompts.py              # system prompt(s)
│   └── config.py               # pydantic settings
├── models/                     # local weight cache (gitignored)
├── frontend/
│   ├── package.json
│   ├── index.html
│   └── src/
│       ├── main.tsx
│       ├── App.tsx
│       ├── lib/
│       │   ├── audio.ts        # mic capture, resample, PCM frames
│       │   └── transport.ts    # WebRTC/WebSocket client
│       └── components/
│           ├── CallButton.tsx
│           ├── Transcript.tsx
│           └── Visualizer.tsx
└── scripts/
    ├── run_backend.sh
    ├── run_frontend.sh
    └── serve_qwen_vllm.sh      # boots local vLLM with Qwen weights
```

---

## 4. Milestones

### M0 — Environment & scaffolding
- [ ] `uv init voicebot && cd voicebot`
- [ ] Pin Python 3.11, add base deps: `pipecat-ai[silero,webrtc]`, `fastapi`, `uvicorn`, `faster-whisper`, `omnivoice`, `openai`, `pydantic-settings`.
- [ ] `frontend/` scaffolded with Vite React-TS.
- [ ] `.env.example` with `QWEN_BASE_URL`, `WHISPER_MODEL`, `OMNIVOICE_MODEL`, `OMNIVOICE_REF_AUDIO`, `OMNIVOICE_REF_TEXT`, `LOG_LEVEL`.
- [ ] Healthcheck endpoint `/healthz` returns 200.
- [ ] Pre-download OmniVoice weights (`k2-fsa/OmniVoice`) into `models/`.

### M1 — Echo loop (transport sanity)
- [ ] Browser ↔ backend WebRTC/WebSocket connection.
- [ ] Echo received audio back to client; verify <300 ms RTT locally.
- [ ] Frontend shows "Connected / Speaking" indicators.

### M2 — ASR streaming
- [ ] Wire Silero VAD + `faster-whisper` (small.en initially) into Pipecat pipeline.
- [ ] Stream partial transcripts to frontend over a data channel; final transcripts shown in transcript pane.
- [ ] Confirm interim hypothesis update <500 ms after speech.

### M3 — LLM integration
- [ ] Start local Qwen via vLLM (`scripts/serve_qwen_vllm.sh`) exposing OpenAI API on `:8001`.
- [ ] Configure Pipecat `OpenAILLMService(base_url=...)`.
- [ ] Add system prompt + context aggregator; first text-only round-trip working.

### M4 — TTS (OmniVoice) streaming
- [ ] Implement `tts_omnivoice.py` Pipecat `TTSService` wrapping `OmniVoice.from_pretrained("k2-fsa/OmniVoice", device_map="cuda:0")`.
- [ ] Pick a default reference voice: ship a 5–8 s `ref.wav` + ref transcript under `backend/voices/default/`.
- [ ] Sentence-chunk LLM output (split on `.?!`) and synthesize per chunk; push 20 ms PCM frames to Pipecat as each chunk finishes (OmniVoice generate() returns a full waveform — chunking is how we approximate streaming).
- [ ] If/when an incremental decode API is exposed, swap to true streaming.
- [ ] Browser plays audio with low jitter (AudioWorklet ring buffer).
- [ ] End-to-end voice loop: speak → response audio in <1.5 s first-byte.

### M5 — Turn-taking & barge-in
- [ ] Configure Pipecat interruption strategies; mid-response speech cancels TTS + LLM.
- [ ] Tune VAD `start/stop_secs` to balance responsiveness vs. false triggers.
- [ ] Add per-turn metrics: VAD→ASR-final, ASR→LLM-first-token, LLM→TTS-first-byte.

### M6 — Frontend polish
- [ ] Call/Hangup button, mic permission flow, mute toggle.
- [ ] Live transcript with partial-vs-final styling.
- [ ] Audio level visualizer for both user and bot.
- [ ] Error states (mic denied, server offline, model loading).

### M7 — Session control & hardening
- [ ] Multi-session support keyed by session ID; cleanup on disconnect.
- [ ] Configurable max session duration, idle timeout.
- [ ] Structured logging (`structlog`) + per-session log files.
- [ ] Basic load test: 5 concurrent sessions on a single GPU.

### M8 — Optional extensions (post-MVP)
- [ ] Tool/function calling via Qwen function-calling spec.
- [ ] Persistent conversation memory.
- [ ] Voice selection (multiple TTS voices).
- [ ] Deployment: Dockerfile + compose (backend + vLLM + frontend).

---

## 5. Environment Setup (uv)

```bash
# Python
uv python install 3.11
uv init --python 3.11

# Core deps
uv add "pipecat-ai[silero,webrtc,openai]" \
       fastapi "uvicorn[standard]" \
       faster-whisper \
       omnivoice \
       pydantic-settings python-dotenv \
       structlog

# Dev deps
uv add --dev ruff pytest pytest-asyncio

# Run
uv run uvicorn backend.main:app --host 0.0.0.0 --port 8000 --reload
```

**Frontend**
```bash
cd frontend
npm create vite@latest . -- --template react-ts
npm install
npm run dev
```

---

## 6. Key Design Decisions

1. **Pipecat as the spine.** It already implements VAD, frame routing, interruption, and OpenAI-compatible LLM/ASR/TTS service interfaces — we avoid reinventing turn-taking logic.
2. **Qwen via OpenAI-compatible server (vLLM).** Lets us reuse `OpenAILLMService` without writing a custom client; trivial to swap to hosted Qwen later.
3. **Whisper streaming via faster-whisper.** CTranslate2 backend is the fastest local Whisper; we slice audio into chunks and re-decode the active window for partials.
4. **OmniVoice TTS as a sentence-chunked Pipecat service.** k2-fsa/OmniVoice's `generate()` returns a full waveform per call, so we approximate streaming by splitting LLM output into sentences/clauses and synthesizing each as soon as the LLM produces its terminator (`.?!`, comma after N tokens, or newline). First audio frame goes out as soon as the first chunk finishes — given RTF ~0.025, a 2 s sentence synthesizes in ~50 ms. Voice identity comes from a pre-bundled reference clip + transcript (zero-shot cloning).
5. **WebRTC over WebSocket where possible.** Lower latency + jitter handling. WebSocket kept as a dev fallback because debugging is easier.
6. **Single-GPU dev assumption.** vLLM + Whisper share the GPU; if VRAM is tight, run Whisper on CPU (`compute_type=int8`) and reserve GPU for Qwen + TTS.

---

## 7. Risks & Mitigations

| Risk                                              | Mitigation                                                            |
| ------------------------------------------------- | --------------------------------------------------------------------- |
| OmniVoice has no native streaming decode          | Sentence-chunk LLM output and synth per chunk (RTF ~0.025 keeps it fast enough) |
| OmniVoice voice cloning needs a good reference clip | Curate a clean 5–8 s `ref.wav` + accurate transcript; ship under `backend/voices/default/` |
| GPU memory contention (Qwen + Whisper + TTS)      | Run Whisper int8/CPU; quantize Qwen (AWQ/GPTQ) if needed              |
| WebRTC NAT traversal in non-local deployment      | Use Pipecat Daily transport in prod; SmallWebRTC fine for LAN/dev     |
| End-to-end latency budget overrun (>1.5 s)        | Measure each stage from M2 onward; budget: VAD 50 + ASR 300 + LLM 400 + TTS 300 ms |
| Interruption races (TTS keeps playing after stop) | Use Pipecat's built-in interruption frames; flush playback buffer FE-side |

---

## 8. Definition of Done (MVP)

- Speak into the browser, get a spoken Qwen response in <1.5 s first-byte.
- Interrupting mid-response cancels TTS within ~200 ms.
- Live partial + final transcript visible.
- Single command to start: `uv run` for backend, `npm run dev` for frontend.
- README explains setup, model downloads, and how to run.

---

## 9. Open Questions (resolve before M3)

- Exact Qwen variant: **Qwen3-8B-Instruct** vs **Qwen2.5-7B-Instruct**? (Defaults to Qwen3-8B if available on Hugging Face for the target GPU.)
- OmniVoice mode: **Voice Cloning** (bundled `ref.wav` + ref text) vs **Voice Design** (specify gender/age/pitch attributes) vs **Auto Voice**? Default plan assumes Voice Cloning with a single bundled reference.
- Transport: stick with Pipecat `SmallWebRTCTransport`, or use Daily (requires API key)? Default: SmallWebRTC for dev, Daily optional.
