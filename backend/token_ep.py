"""FastAPI /token endpoint — mints LiveKit room access tokens for the browser.

The browser POSTs (or GETs) /token, gets back { token, url, room }, and uses
them with livekit-client to join the room. The agent worker (backend/agent.py)
will be automatically dispatched to that room by LiveKit.
"""

from __future__ import annotations

import secrets
from datetime import timedelta

import structlog
from fastapi import APIRouter, HTTPException
from livekit import api
from pydantic import BaseModel

from backend.config import settings

log = structlog.get_logger()

router = APIRouter()


class TokenResponse(BaseModel):
    token: str
    url: str
    room: str
    identity: str


@router.get("/token")
async def issue_token(identity: str | None = None, room: str | None = None) -> TokenResponse:
    if not settings.livekit_url or not settings.livekit_api_key or not settings.livekit_api_secret:
        raise HTTPException(
            status_code=503,
            detail="LIVEKIT_URL / LIVEKIT_API_KEY / LIVEKIT_API_SECRET not configured",
        )

    ident = identity or f"user-{secrets.token_hex(4)}"
    room_name = room or f"{settings.livekit_room_prefix}{secrets.token_hex(4)}"

    grants = api.VideoGrants(
        room_join=True,
        room=room_name,
        can_publish=True,
        can_subscribe=True,
        can_publish_data=True,
    )

    at = (
        api.AccessToken(settings.livekit_api_key, settings.livekit_api_secret)
        .with_identity(ident)
        .with_name(ident)
        .with_grants(grants)
        .with_ttl(timedelta(seconds=settings.max_session_seconds))
    )

    log.info("token.issued", room=room_name, identity=ident)
    return TokenResponse(
        token=at.to_jwt(),
        url=settings.livekit_url,
        room=room_name,
        identity=ident,
    )
