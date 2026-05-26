from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=REPO_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # --- HTTP server (FastAPI for /healthz + /token) ---
    host: str = "0.0.0.0"
    port: int = 8000
    log_level: str = "INFO"
    cors_origins: str = "http://localhost:5173"

    # --- LiveKit Cloud ---
    livekit_url: str = ""           # wss://<project>.livekit.cloud
    livekit_api_key: str = ""
    livekit_api_secret: str = ""
    livekit_room_prefix: str = "voicebot-"
    # Leave empty for **auto-dispatch** (any worker picks up any room in the
    # project — what you want for a single-agent deployment). Set a non-empty
    # name only if you want **explicit dispatch** AND wire the agent_name into
    # the /token RoomConfiguration accordingly.
    livekit_agent_name: str = ""

    # --- Qwen LLM (vLLM container, OpenAI-compatible) ---
    qwen_base_url: str = "http://localhost:8001/v1"
    qwen_api_key: str = "EMPTY"
    qwen_model: str = "Qwen/Qwen2.5-1.5B-Instruct"

    # --- ASR (services/asr container — Qwen3-ASR-1.7B) ---
    asr_base_url: str = "http://localhost:8002"
    # "" means auto-detect language per utterance.
    asr_language: str = ""
    # Comma-separated allow-list. If auto-detection returns anything outside this
    # set, we coerce it to the first entry. Empty string disables the filter.
    asr_allowed_languages: str = "en,vi"
    asr_model: str = "Qwen/Qwen3-ASR-1.7B"

    @property
    def asr_allowed_language_list(self) -> list[str]:
        return [p.strip().lower() for p in self.asr_allowed_languages.split(",") if p.strip()]

    # --- OmniVoice TTS (services/tts container) ---
    tts_base_url: str = "http://localhost:8003"
    omnivoice_model: str = "k2-fsa/OmniVoice"
    omnivoice_device: str = "cuda:0"
    omnivoice_ref_audio: Path = REPO_ROOT / "backend" / "voices" / "default" / "ref.wav"
    omnivoice_ref_text_file: Path = REPO_ROOT / "backend" / "voices" / "default" / "ref.txt"

    # --- Session ---
    max_session_seconds: int = 600

    @field_validator("cors_origins")
    @classmethod
    def _strip_origins(cls, v: str) -> str:
        return ",".join(part.strip() for part in v.split(",") if part.strip())

    @property
    def cors_origin_list(self) -> list[str]:
        return [part for part in self.cors_origins.split(",") if part]


settings = Settings()
