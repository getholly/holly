"""Per-mission bearer token for the in-container REST API (port 8090).

The container REST API (hilly/rest_mcp_client) exposes git/file/conversation
operations that act with the mission's GitHub credentials, so it must not be
open to anyone who can reach the published port. The container enforces
``REST_MCP_API_TOKEN`` when present (see rest_mcp_client/auth.py).

The token is derived via HMAC from the JWT signing secret instead of being
stored in the database: it is unique per mission, recomputable by the backend
at any time, and never persisted. It is injected into the container at start
time and sent by every backend caller in ``container_api_headers``.
"""

from __future__ import annotations

import hashlib
import hmac
from typing import Any

from django.conf import settings


def container_api_token(mission_id: Any) -> str:
    """Derive the container API bearer token for a mission."""
    key = str(settings.NINJA_JWT.get("SIGNING_KEY") or settings.SECRET_KEY)
    message = f"container-api:{mission_id}".encode()
    return hmac.new(key.encode(), message, hashlib.sha256).hexdigest()


def container_api_headers(mission_id: Any) -> dict[str, str]:
    """Authorization headers for calls to a mission's container REST API."""
    return {"Authorization": f"Bearer {container_api_token(mission_id)}"}
