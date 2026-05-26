"""FastAPI app — exposes /healthz and /token for the browser.

The voice loop itself runs in a separate process (`backend/agent.py`) that joins
each LiveKit room when a participant connects.
"""

from __future__ import annotations

import logging

import structlog
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.config import settings
from backend.token_ep import router as token_router

structlog.configure(
    wrapper_class=structlog.make_filtering_bound_logger(
        logging.getLevelName(settings.log_level.upper())
    ),
    processors=[
        structlog.processors.add_log_level,
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.processors.JSONRenderer(),
    ],
)
log = structlog.get_logger()

app = FastAPI(title="voicebot", version="0.2.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(token_router)


@app.get("/healthz")
async def healthz() -> dict[str, object]:
    return {
        "status": "ok",
        "livekit_configured": bool(
            settings.livekit_url
            and settings.livekit_api_key
            and settings.livekit_api_secret
        ),
    }


@app.get("/")
async def root() -> dict[str, str]:
    return {"name": "voicebot", "version": "0.2.0", "docs": "/docs"}


@app.on_event("startup")
async def on_startup() -> None:
    log.info(
        "voicebot.start",
        host=settings.host,
        port=settings.port,
        livekit_url=settings.livekit_url or "(not set)",
    )
