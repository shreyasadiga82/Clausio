"""Authentication, SMTP Email OTP, Google & GitHub OAuth2, Admin User Management, and SSE stream routes."""

from __future__ import annotations

import asyncio
import json
import secrets
import time
from collections.abc import AsyncIterator
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import RedirectResponse, StreamingResponse
from pydantic import BaseModel, Field

from clausio.api.auth import (
    OAUTH_STATE_COOKIE,
    SESSION_COOKIE_NAME,
    SESSION_TTL_SECONDS,
    build_oauth_authorize_url,
    exchange_oauth_user,
    generate_otp_code,
    hash_otp_code,
    hash_password,
    sign_session_token,
    verify_password,
)
from clausio.api.deps import get_app_state, get_optional_user, require_admin, require_user
from clausio.api.storage import UserRecord

router = APIRouter(tags=["auth"])


class BootstrapAdminRequest(BaseModel):
    email: str = Field(..., min_length=4)
    name: str = Field(..., min_length=1, max_length=120)
    password: str = Field(..., min_length=8, max_length=128)


class RegisterRequest(BaseModel):
    email: str = Field(..., min_length=4)
    name: str = Field(..., min_length=1, max_length=120)
    password: str = Field(..., min_length=8, max_length=128)


class LoginRequest(BaseModel):
    email: str
    password: str


class OtpRequestPayload(BaseModel):
    email: str = Field(..., min_length=4)
    purpose: Literal["login", "verify", "reset"] = "login"


class OtpVerifyPayload(BaseModel):
    email: str = Field(..., min_length=4)
    code: str = Field(..., min_length=6, max_length=6)
    purpose: Literal["login", "verify", "reset"] = "login"
    name: str | None = None


class PasswordResetPayload(BaseModel):
    email: str = Field(..., min_length=4)
    code: str = Field(..., min_length=6, max_length=6)
    new_password: str = Field(..., min_length=8, max_length=128)


class RoleUpdatePayload(BaseModel):
    role: Literal["admin", "user"]


def _set_session_cookie(response: Response, user: UserRecord, secret_key: str) -> str:
    token = sign_session_token(user_id=user.id, role=user.role, secret_key=secret_key)
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="lax",
        max_age=SESSION_TTL_SECONDS,
        path="/",
    )
    return token


@router.get("/auth/status")
def auth_status(request: Request) -> dict[str, Any]:
    """Return current session authentication state, demo mode flag, OAuth/SMTP availability, and sync revision."""
    state = get_app_state(request)
    cfg = state.auth_config
    providers_payload = {
        "smtp": cfg.smtp.configured,
        "google": cfg.google.configured,
        "github": cfg.github.configured,
        "smtp_configured": cfg.smtp.configured,
        "google_configured": cfg.google.configured,
        "github_configured": cfg.github.configured,
    }
    if not state.require_auth:
        return {
            "demo_mode": True,
            "require_auth": False,
            "authenticated": True,
            "user": {
                "id": "usr_demo",
                "email": "demo@clausio.local",
                "name": "Clausio Demo",
                "role": "admin",
                "email_verified": True,
                "avatar_url": None,
                "created_at": 0.0,
                "providers": [],
            },
            "bootstrap_admin_required": False,
            "workspace_revision": state.sync.revision,
            "kb_version": state.kb.version,
            "providers": providers_payload,
        }

    user = get_optional_user(request)
    providers_linked = state.storage.get_user_providers(user.id) if user else []
    return {
        "demo_mode": False,
        "require_auth": True,
        "authenticated": user is not None,
        "user": {**user.to_public(), "providers": providers_linked} if user else None,
        "bootstrap_admin_required": state.storage.count_admins() == 0,
        "workspace_revision": state.sync.revision,
        "kb_version": state.kb.version,
        "providers": providers_payload,
    }


@router.post("/auth/bootstrap-admin")
def bootstrap_admin(
    payload: BootstrapAdminRequest,
    request: Request,
    response: Response,
) -> dict[str, Any]:
    """Create the initial Admin account strictly when zero admins exist in the database."""
    state = get_app_state(request)
    if state.storage.count_admins() > 0:
        raise HTTPException(
            status_code=409,
            detail="An administrator account already exists. Ask an existing admin to promote you.",
        )
    email = payload.email.strip().lower()
    if "@" not in email or "." not in email.split("@")[-1]:
        raise HTTPException(status_code=422, detail="Enter a valid email address")
    if state.storage.get_user_by_email(email) is not None:
        raise HTTPException(status_code=409, detail="Email is already registered")

    user = state.storage.create_user(
        email=email,
        name=payload.name,
        password_hash=hash_password(payload.password),
        role="admin",
        email_verified=not state.auth_config.smtp.configured,
    )
    token = _set_session_cookie(response, user, state.auth_config.secret_key)
    state.record_activity(
        "auth",
        f"Initial admin account registered: {user.email}",
        "/admin/users",
        actor_id=user.id,
        actor_role="admin",
        sync=False,
    )
    return {"user": {**user.to_public(), "providers": []}, "access_token": token}


@router.post("/auth/register")
def register_user(
    payload: RegisterRequest,
    request: Request,
    response: Response,
) -> dict[str, Any]:
    """Register a standard User account (assigned admin only if in CLAUSIO_ADMIN_EMAILS)."""
    state = get_app_state(request)
    email = payload.email.strip().lower()
    if "@" not in email or "." not in email.split("@")[-1]:
        raise HTTPException(status_code=422, detail="Enter a valid email address")
    if state.storage.get_user_by_email(email) is not None:
        raise HTTPException(status_code=409, detail="An account with this email already exists")

    role = "admin" if email in state.auth_config.admin_emails else "user"
    user = state.storage.create_user(
        email=email,
        name=payload.name,
        password_hash=hash_password(payload.password),
        role=role,
        email_verified=False,
    )

    otp_sent = False
    if state.auth_config.smtp.configured:
        code = generate_otp_code()
        code_hash = hash_otp_code(email, "verify", code, state.auth_config.secret_key)
        state.storage.create_otp(email=email, purpose="verify", code_hash=code_hash)
        try:
            state.dispatch_otp_email(email, code, "verify")
            otp_sent = True
        except Exception:
            otp_sent = False

    token = _set_session_cookie(response, user, state.auth_config.secret_key)
    return {
        "user": {**user.to_public(), "providers": []},
        "access_token": token,
        "otp_sent": otp_sent,
    }


@router.post("/auth/login")
def login_password(
    payload: LoginRequest,
    request: Request,
    response: Response,
) -> dict[str, Any]:
    """Authenticate an existing account with email and password."""
    state = get_app_state(request)
    user = state.storage.get_user_by_email(payload.email)
    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid email or password")

    token = _set_session_cookie(response, user, state.auth_config.secret_key)
    providers = state.storage.get_user_providers(user.id)
    return {"user": {**user.to_public(), "providers": providers}, "access_token": token}


@router.post("/auth/logout")
def logout(response: Response) -> dict[str, str]:
    """Clear active authentication cookie."""
    response.delete_cookie(SESSION_COOKIE_NAME, path="/")
    return {"status": "logged_out"}


@router.post("/auth/otp/request")
def request_email_otp(payload: OtpRequestPayload, request: Request) -> dict[str, Any]:
    """Generate and dispatch a 6-digit one-time passcode to the email via configured SMTP."""
    state = get_app_state(request)
    email = payload.email.strip().lower()
    if "@" not in email:
        raise HTTPException(status_code=422, detail="Enter a valid email address")
    if not state.auth_config.smtp.configured and not state.has_custom_email_sender:
        raise HTTPException(
            status_code=503,
            detail="SMTP is not configured on the server. Set SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASS, and SMTP_FROM in .env.",
        )

    latest = state.storage.get_latest_otp(email=email, purpose=payload.purpose)
    if latest and (time.time() - latest.created_at) < 30.0:
        raise HTTPException(
            status_code=429, detail="Please wait 30 seconds before requesting another OTP."
        )

    code = generate_otp_code()
    code_hash = hash_otp_code(email, payload.purpose, code, state.auth_config.secret_key)
    state.storage.create_otp(email=email, purpose=payload.purpose, code_hash=code_hash)
    try:
        state.dispatch_otp_email(email, code, payload.purpose)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"SMTP delivery failed: {exc}") from exc

    return {"sent": True, "email": email, "purpose": payload.purpose, "expires_in_seconds": 600}


def _verify_stored_otp(state: Any, email: str, purpose: str, code: str) -> None:
    rec = state.storage.get_latest_otp(email=email, purpose=purpose)
    if rec is None:
        raise HTTPException(status_code=400, detail="No active OTP found. Request a new code.")
    if time.time() > rec.expires_at:
        state.storage.consume_otp(rec.id)
        raise HTTPException(status_code=400, detail="OTP has expired. Request a new code.")
    if rec.attempts >= 5:
        state.storage.consume_otp(rec.id)
        raise HTTPException(status_code=429, detail="Too many failed attempts. Request a new OTP.")

    expected = hash_otp_code(email, purpose, code, state.auth_config.secret_key)
    import hmac

    if not hmac.compare_digest(expected, rec.code_hash):
        state.storage.increment_otp_attempts(rec.id)
        raise HTTPException(status_code=401, detail="Incorrect OTP verification code")
    state.storage.consume_otp(rec.id)


@router.post("/auth/otp/verify")
def verify_email_otp(
    payload: OtpVerifyPayload,
    request: Request,
    response: Response,
) -> dict[str, Any]:
    """Verify a 6-digit email OTP to verify email or sign in cleanly."""
    state = get_app_state(request)
    email = payload.email.strip().lower()
    _verify_stored_otp(state, email, payload.purpose, payload.code)

    user = state.storage.get_user_by_email(email)
    if user is None:
        if payload.purpose == "login":
            role = "admin" if email in state.auth_config.admin_emails else "user"
            user = state.storage.create_user(
                email=email,
                name=payload.name or email.split("@")[0],
                password_hash=None,
                role=role,
                email_verified=True,
            )
        else:
            raise HTTPException(status_code=404, detail="Account not found for email")
    else:
        state.storage.mark_email_verified(email)
        user = state.storage.get_user_by_id(user.id) or user

    token = _set_session_cookie(response, user, state.auth_config.secret_key)
    providers = state.storage.get_user_providers(user.id)
    return {
        "verified": True,
        "user": {**user.to_public(), "providers": providers},
        "access_token": token,
    }


@router.post("/auth/password/reset")
def reset_password_via_otp(payload: PasswordResetPayload, request: Request) -> dict[str, str]:
    """Reset account password after validating SMTP email OTP."""
    state = get_app_state(request)
    email = payload.email.strip().lower()
    user = state.storage.get_user_by_email(email)
    if user is None:
        raise HTTPException(status_code=404, detail="Account not found")
    _verify_stored_otp(state, email, "reset", payload.code)
    state.storage.update_user_password(email, hash_password(payload.new_password))
    return {"status": "password_updated"}


@router.get("/auth/oauth/{provider}/login")
def oauth_login(provider: Literal["google", "github"], request: Request) -> RedirectResponse:
    """Redirect browser to Google or GitHub OAuth2 authorization screen."""
    state = get_app_state(request)
    csrf_state = secrets.token_urlsafe(24)
    try:
        url = build_oauth_authorize_url(provider, state.auth_config, csrf_state)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    redir = RedirectResponse(url=url, status_code=302)
    redir.set_cookie(
        key=OAUTH_STATE_COOKIE,
        value=csrf_state,
        httponly=True,
        samesite="lax",
        max_age=600,
        path="/",
    )
    return redir


@router.get("/auth/oauth/{provider}/callback")
def oauth_callback(
    provider: Literal["google", "github"],
    code: str,
    request: Request,
    state_param: str = "",
) -> RedirectResponse:
    """Handle Google/GitHub OAuth callback, verify CSRF state, link/create account, and set session."""
    app_state = get_app_state(request)
    # Starlette query param is named `state`; read cleanly from request.query_params
    q_state = request.query_params.get("state", state_param)
    cookie_state = request.cookies.get(OAUTH_STATE_COOKIE, "")
    if not cookie_state or not q_state or not secrets.compare_digest(q_state, cookie_state):
        raise HTTPException(status_code=400, detail="Invalid OAuth CSRF state parameter")

    try:
        ident = exchange_oauth_user(
            provider,
            app_state.auth_config,
            code,
            http_client=app_state.oauth_http_client,
        )
    except Exception as exc:
        err_redir = RedirectResponse(
            url=f"{app_state.auth_config.public_url}/?auth_error={str(exc)[:120]}",
            status_code=302,
        )
        err_redir.delete_cookie(OAUTH_STATE_COOKIE, path="/")
        return err_redir

    role = "admin" if ident["email"] in app_state.auth_config.admin_emails else "user"
    user = app_state.storage.find_or_link_oauth_user(
        provider=provider,
        provider_user_id=ident["provider_user_id"],
        email=ident["email"],
        name=ident["name"],
        avatar_url=ident.get("avatar_url"),
        default_role=role,
        email_verified=ident["email_verified"],
    )

    redir = RedirectResponse(url=f"{app_state.auth_config.public_url}/", status_code=302)
    redir.delete_cookie(OAUTH_STATE_COOKIE, path="/")
    _set_session_cookie(redir, user, app_state.auth_config.secret_key)
    return redir


# ---------- Admin User Management & SMTP Check ----------


@router.get("/admin/users")
def list_all_users(
    request: Request,
    _admin: Annotated[UserRecord, Depends(require_admin)],
) -> list[dict[str, Any]]:
    """List all registered accounts and linked OAuth providers (Admin only)."""
    return get_app_state(request).storage.list_users()


@router.patch("/admin/users/{user_id}/role")
def update_user_role(
    user_id: str,
    payload: RoleUpdatePayload,
    request: Request,
    admin: Annotated[UserRecord, Depends(require_admin)],
) -> dict[str, Any]:
    """Promote or demote a user between `user` and `admin` roles."""
    state = get_app_state(request)
    target = state.storage.get_user_by_id(user_id)
    if target is None:
        raise HTTPException(status_code=404, detail="User not found")
    if target.role == "admin" and payload.role == "user" and state.storage.count_admins() <= 1:
        raise HTTPException(
            status_code=400, detail="Cannot demote the last remaining administrator"
        )
    if target.id == admin.id and payload.role != "admin":
        raise HTTPException(status_code=400, detail="Cannot demote your own active admin account")

    updated = state.storage.update_user_role(user_id, payload.role)
    assert updated is not None
    state.record_activity(
        "auth",
        f"Role changed for {updated.email} -> {updated.role}",
        "/admin/users",
        actor_id=admin.id,
        actor_role="admin",
        sync=False,
    )
    return updated.to_public()


@router.delete("/admin/users/{user_id}")
def delete_user_account(
    user_id: str,
    request: Request,
    admin: Annotated[UserRecord, Depends(require_admin)],
) -> dict[str, str]:
    """Delete a non-self user account (Admin only)."""
    state = get_app_state(request)
    target = state.storage.get_user_by_id(user_id)
    if target is None:
        raise HTTPException(status_code=404, detail="User not found")
    if target.id == admin.id:
        raise HTTPException(status_code=400, detail="Cannot delete your own active account")
    if target.role == "admin" and state.storage.count_admins() <= 1:
        raise HTTPException(
            status_code=400, detail="Cannot delete the last remaining administrator"
        )

    state.storage.delete_user(user_id)
    return {"status": "deleted", "user_id": user_id}


@router.post("/admin/smtp/test")
def test_smtp_delivery(
    request: Request,
    admin: Annotated[UserRecord, Depends(require_admin)],
) -> dict[str, Any]:
    """Dispatch a test verification email to the current Admin's email address."""
    state = get_app_state(request)
    if not state.auth_config.smtp.configured and not state.has_custom_email_sender:
        raise HTTPException(status_code=503, detail="SMTP settings are not configured in .env")
    code = generate_otp_code()
    try:
        state.dispatch_otp_email(admin.email, code, "verify")
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"SMTP send error: {exc}") from exc
    return {"status": "sent", "recipient": admin.email}


# ---------- Real-Time SSE Workspace Sync Stream ----------


@router.get("/events/stream")
async def stream_workspace_events(
    request: Request,
    _user: Annotated[UserRecord, Depends(require_user)],
) -> StreamingResponse:
    """Server-Sent Events stream keeping Admin and User workspaces continuously synced."""
    state = get_app_state(request)
    sub = state.sync.subscribe()
    queue, _loop = sub

    async def event_gen() -> AsyncIterator[str]:
        try:
            hello = {
                "event": "hello",
                "revision": state.sync.revision,
                "kb_version": state.kb.version,
            }
            yield f"event: hello\ndata: {json.dumps(hello)}\n\n"
            while True:
                if await request.is_disconnected():
                    break
                try:
                    ev = await asyncio.wait_for(queue.get(), timeout=18.0)
                    yield f"event: workspace_sync\ndata: {json.dumps(ev)}\n\n"
                except TimeoutError:
                    yield ": keepalive\n\n"
        finally:
            state.sync.unsubscribe(sub)

    return StreamingResponse(
        event_gen(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
