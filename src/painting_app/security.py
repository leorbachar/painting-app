"""Anonymous ownership and request-forgery protection."""

from __future__ import annotations

import hmac
import secrets

from flask import request, session

OWNER_SESSION_KEY = "painting_owner_id"
CSRF_SESSION_KEY = "painting_csrf_token"


def owner_session_id(*, create: bool) -> str | None:
    """Return the opaque owner ID, creating it only when requested."""

    owner_id = session.get(OWNER_SESSION_KEY)
    if isinstance(owner_id, str) and owner_id:
        return owner_id
    if not create:
        return None
    owner_id = secrets.token_urlsafe(32)
    session[OWNER_SESSION_KEY] = owner_id
    return owner_id


def csrf_token() -> str:
    """Return the current session's CSRF token, creating one if absent."""

    token = session.get(CSRF_SESSION_KEY)
    if not isinstance(token, str) or not token:
        token = secrets.token_urlsafe(32)
        session[CSRF_SESSION_KEY] = token
    return token


def valid_csrf_request() -> bool:
    """Check a mutation request's token without timing leakage."""

    expected = session.get(CSRF_SESSION_KEY)
    supplied = request.headers.get("X-CSRF-Token")
    return (
        isinstance(expected, str)
        and isinstance(supplied, str)
        and hmac.compare_digest(expected, supplied)
    )
