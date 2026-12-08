"""Authentication helpers: scrypt password hashing, HMAC session cookies, SMTP OTP, and OAuth2."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import smtplib
import time
from email.message import EmailMessage
from typing import Any
from urllib.parse import urlencode

import httpx

from clausio.api.config import AuthConfig, SMTPSettings

SESSION_COOKIE_NAME = "clausio_session"
OAUTH_STATE_COOKIE = "clausio_oauth_state"
SESSION_TTL_SECONDS = 7 * 24 * 3600


def hash_password(password: str) -> str:
    """Hash a plaintext password using scrypt with a random 16-byte salt."""
    salt = secrets.token_bytes(16)
    dk = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2**14, r=8, p=1, dklen=32)
    return f"scrypt${base64.b64encode(salt).decode()}${base64.b64encode(dk).decode()}"


def verify_password(password: str, stored_hash: str | None) -> bool:
    """Verify password against stored scrypt hash in constant time."""
    if not stored_hash:
        return False
    parts = stored_hash.split("$")
    if len(parts) != 3 or parts[0] != "scrypt":
        return False
    try:
        salt = base64.b64decode(parts[1])
        expected = base64.b64decode(parts[2])
    except Exception:
        return False
    actual = hashlib.scrypt(
        password.encode("utf-8"), salt=salt, n=2**14, r=8, p=1, dklen=len(expected)
    )
    return hmac.compare_digest(actual, expected)


def hash_otp_code(email: str, purpose: str, code: str, secret_key: str) -> str:
    """Compute keyed HMAC-SHA256 digest of a 6-digit OTP bound to email & purpose."""
    msg = f"{email.strip().lower()}|{purpose}|{code.strip()}".encode()
    return hmac.new(secret_key.encode("utf-8"), msg, hashlib.sha256).hexdigest()


def generate_otp_code() -> str:
    """Return a cryptographically random 6-digit OTP code."""
    return f"{secrets.randbelow(900000) + 100000}"


def sign_session_token(
    *,
    user_id: str,
    role: str,
    secret_key: str,
    ttl_seconds: int = SESSION_TTL_SECONDS,
) -> str:
    """Create a signed URL-safe token encoding user id, role, and expiry."""
    now = int(time.time())
    payload = {"sub": user_id, "role": role, "iat": now, "exp": now + ttl_seconds}
    raw = base64.urlsafe_b64encode(
        json.dumps(payload, separators=(",", ":")).encode("utf-8")
    ).rstrip(b"=")
    sig = hmac.new(secret_key.encode("utf-8"), raw, hashlib.sha256).digest()
    sig_b64 = base64.urlsafe_b64encode(sig).rstrip(b"=")
    return f"{raw.decode('ascii')}.{sig_b64.decode('ascii')}"


def verify_session_token(token: str, secret_key: str) -> dict[str, Any] | None:
    """Verify signed session token and return payload if valid and unexpired."""
    if not token or "." not in token:
        return None
    raw_part, _, sig_part = token.partition(".")
    expected_sig = hmac.new(
        secret_key.encode("utf-8"), raw_part.encode("ascii"), hashlib.sha256
    ).digest()
    expected_b64 = base64.urlsafe_b64encode(expected_sig).rstrip(b"=").decode("ascii")
    if not hmac.compare_digest(sig_part, expected_b64):
        return None
    try:
        padded = raw_part + "=" * ((4 - len(raw_part) % 4) % 4)
        payload: dict[str, Any] = json.loads(base64.urlsafe_b64decode(padded))
    except Exception:
        return None
    if int(payload.get("exp", 0)) < int(time.time()):
        return None
    return payload


def send_otp_email(smtp_cfg: SMTPSettings, recipient: str, code: str, purpose: str) -> None:
    """Dispatch a real OTP email over SMTP (STARTTLS, SSL, or plain)."""
    if not smtp_cfg.configured:
        raise RuntimeError(
            "SMTP is not configured. Set SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASS, and SMTP_FROM in .env."
        )

    purpose_title = {
        "verify": "Verify your Clausio email address",
        "login": "Your Clausio sign-in code",
        "reset": "Reset your Clausio password",
    }.get(purpose, "Your Clausio verification code")

    msg = EmailMessage()
    msg["Subject"] = f"{purpose_title}: {code}"
    msg["From"] = smtp_cfg.sender
    msg["To"] = recipient
    msg.set_content(
        f"Hello,\n\nYour 6-digit Clausio one-time verification code is:\n\n"
        f"    {code}\n\n"
        f"This code expires in 10 minutes. If you did not request it, please ignore this email.\n"
    )
    msg.add_alternative(
        f"""
        <div style="font-family:Inter,Arial,sans-serif;background:#0A0A0C;color:#F5F5F7;padding:28px;border-radius:12px;">
          <h2 style="margin:0 0 8px;color:#5EEAD4;">Clausio Verification</h2>
          <p style="margin:0 0 16px;color:#B4B4BC;">{purpose_title}</p>
          <div style="font-family:monospace;font-size:28px;letter-spacing:6px;font-weight:700;background:#18181C;border:1px solid rgba(255,255,255,0.12);padding:14px 20px;border-radius:10px;display:inline-block;color:#F5F5F7;">
            {code}
          </div>
          <p style="margin:16px 0 0;font-size:12px;color:#8E8E98;">Expires in 10 minutes.</p>
        </div>
        """,
        subtype="html",
    )

    if smtp_cfg.tls_mode == "ssl":
        with smtplib.SMTP_SSL(smtp_cfg.host, smtp_cfg.port, timeout=12) as server:
            if smtp_cfg.user and smtp_cfg.password:
                server.login(smtp_cfg.user, smtp_cfg.password)
            server.send_message(msg)
    else:
        with smtplib.SMTP(smtp_cfg.host, smtp_cfg.port, timeout=12) as server:
            server.ehlo()
            if smtp_cfg.tls_mode == "starttls":
                server.starttls()
                server.ehlo()
            if smtp_cfg.user and smtp_cfg.password:
                server.login(smtp_cfg.user, smtp_cfg.password)
            server.send_message(msg)


def build_oauth_authorize_url(provider: str, cfg: AuthConfig, state: str) -> str:
    """Build OAuth2 consent URL for Google or GitHub."""
    redirect_uri = f"{cfg.api_url}/auth/oauth/{provider}/callback"
    if provider == "google":
        if not cfg.google.configured:
            raise RuntimeError("Google OAuth is not configured in .env")
        params = {
            "client_id": cfg.google.client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": "openid email profile",
            "state": state,
            "access_type": "online",
            "prompt": "select_account",
        }
        return f"https://accounts.google.com/o/oauth2/v2/auth?{urlencode(params)}"

    if provider == "github":
        if not cfg.github.configured:
            raise RuntimeError("GitHub OAuth is not configured in .env")
        params = {
            "client_id": cfg.github.client_id,
            "redirect_uri": redirect_uri,
            "scope": "read:user user:email",
            "state": state,
        }
        return f"https://github.com/login/oauth/authorize?{urlencode(params)}"

    raise ValueError(f"Unsupported OAuth provider: {provider}")


def exchange_oauth_user(
    provider: str,
    cfg: AuthConfig,
    code: str,
    *,
    http_client: httpx.Client | None = None,
) -> dict[str, Any]:
    """Exchange OAuth2 authorization code for verified user identity fields."""
    redirect_uri = f"{cfg.api_url}/auth/oauth/{provider}/callback"
    own_client = http_client is None
    client = http_client or httpx.Client(timeout=12.0)

    try:
        if provider == "google":
            tok_res = client.post(
                "https://oauth2.googleapis.com/token",
                data={
                    "code": code,
                    "client_id": cfg.google.client_id,
                    "client_secret": cfg.google.client_secret,
                    "redirect_uri": redirect_uri,
                    "grant_type": "authorization_code",
                },
            )
            tok_res.raise_for_status()
            access_token = tok_res.json().get("access_token")
            if not access_token:
                raise RuntimeError("Google token exchange returned no access_token")

            info_res = client.get(
                "https://openidconnect.googleapis.com/v1/userinfo",
                headers={"Authorization": f"Bearer {access_token}"},
            )
            info_res.raise_for_status()
            info = info_res.json()
            email = str(info.get("email") or "").strip().lower()
            if not email:
                raise RuntimeError("Google profile did not provide an email address")
            return {
                "provider_user_id": str(info["sub"]),
                "email": email,
                "name": str(info.get("name") or email.split("@")[0]),
                "avatar_url": info.get("picture"),
                "email_verified": bool(info.get("email_verified", False)),
            }

        if provider == "github":
            tok_res = client.post(
                "https://github.com/login/oauth/access_token",
                headers={"Accept": "application/json"},
                data={
                    "client_id": cfg.github.client_id,
                    "client_secret": cfg.github.client_secret,
                    "code": code,
                    "redirect_uri": redirect_uri,
                },
            )
            tok_res.raise_for_status()
            access_token = tok_res.json().get("access_token")
            if not access_token:
                raise RuntimeError("GitHub token exchange returned no access_token")

            gh_headers = {
                "Authorization": f"Bearer {access_token}",
                "Accept": "application/vnd.github+json",
            }
            prof = client.get("https://api.github.com/user", headers=gh_headers)
            prof.raise_for_status()
            pdata = prof.json()

            email = str(pdata.get("email") or "").strip().lower()
            email_verified = False
            emails_res = client.get("https://api.github.com/user/emails", headers=gh_headers)
            if emails_res.status_code == 200:
                elist = emails_res.json()
                primary = next((e for e in elist if e.get("primary") and e.get("verified")), None)
                fallback = next((e for e in elist if e.get("verified")), None)
                chosen = primary or fallback
                if chosen and chosen.get("email"):
                    email = str(chosen["email"]).strip().lower()
                    email_verified = bool(chosen.get("verified", True))

            if not email:
                raise RuntimeError("GitHub account has no accessible email address")

            return {
                "provider_user_id": str(pdata["id"]),
                "email": email,
                "name": str(pdata.get("name") or pdata.get("login") or email.split("@")[0]),
                "avatar_url": pdata.get("avatar_url"),
                "email_verified": email_verified,
            }

        raise ValueError(f"Unsupported OAuth provider: {provider}")
    finally:
        if own_client:
            client.close()
