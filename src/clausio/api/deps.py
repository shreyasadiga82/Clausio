"""FastAPI authentication and role-based access control (RBAC) dependencies."""

from __future__ import annotations

from fastapi import HTTPException, Request

from clausio.api.auth import SESSION_COOKIE_NAME, verify_session_token
from clausio.api.state import AppState
from clausio.api.storage import UserRecord


def get_app_state(request: Request) -> AppState:
    """Retrieve shared AppState instance from FastAPI app state."""
    return request.app.state.clausio  # type: ignore[no-any-return]


def _extract_token(request: Request) -> str | None:
    auth_header = request.headers.get("Authorization", "")
    if auth_header.lower().startswith("bearer "):
        tok = auth_header[7:].strip()
        if tok:
            return tok
    cookie_tok = request.cookies.get(SESSION_COOKIE_NAME)
    return cookie_tok.strip() if cookie_tok else None


def get_optional_user(request: Request) -> UserRecord | None:
    """Resolve authenticated UserRecord from session cookie/Bearer token, or None."""
    state = get_app_state(request)
    token = _extract_token(request)
    if not token:
        return None
    payload = verify_session_token(token, state.auth_config.secret_key)
    if not payload:
        return None
    uid = str(payload.get("sub") or "")
    if not uid:
        return None
    return state.storage.get_user_by_id(uid)


def require_user(request: Request) -> UserRecord:
    """Require any valid authenticated account (`user` or `admin`)."""
    state = get_app_state(request)
    user = get_optional_user(request)
    if user is not None:
        return user
    if not state.require_auth:
        return UserRecord(
            id="usr_test_bypass",
            email="test@local",
            name="Test User",
            password_hash=None,
            role="admin",
            email_verified=True,
            avatar_url=None,
            created_at=0.0,
        )
    raise HTTPException(status_code=401, detail="Authentication required")


def require_admin(request: Request) -> UserRecord:
    """Require an authenticated `admin` user; returns 403 for standard `user` accounts."""
    user = require_user(request)
    if user.role != "admin":
        raise HTTPException(status_code=403, detail="Admin privileges required")
    return user
