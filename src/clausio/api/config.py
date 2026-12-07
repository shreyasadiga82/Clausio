"""Environment and configuration loader for Auth, SMTP OTP, OAuth2, and SQLite persistence."""

from __future__ import annotations

import os
import secrets
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def _load_dotenv_file(env_path: Path) -> dict[str, str]:
    """Read key=value pairs from `.env` without modifying process env if keys already exist."""
    loaded: dict[str, str] = {}
    if not env_path.is_file():
        return loaded
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, _, v = line.partition("=")
        key = k.strip()
        val = v.strip().strip('"').strip("'")
        if key:
            loaded[key] = val
    return loaded


def _get_cfg(name: str, dotenv: dict[str, str], default: str = "") -> str:
    return os.environ.get(name, dotenv.get(name, default)).strip()


@dataclass(frozen=True)
class SMTPSettings:
    """SMTP transport settings for Email OTP delivery."""

    host: str
    port: int
    user: str
    password: str
    sender: str
    tls_mode: str  # "starttls" | "ssl" | "none"

    @property
    def configured(self) -> bool:
        return bool(self.host and (self.sender or self.user))


@dataclass(frozen=True)
class OAuthProviderSettings:
    """OAuth 2.0 client settings for Google / GitHub."""

    client_id: str
    client_secret: str

    @property
    def configured(self) -> bool:
        return bool(self.client_id and self.client_secret)


@dataclass(frozen=True)
class AuthConfig:
    """Resolved application authentication and persistence configuration."""

    secret_key: str
    public_url: str
    api_url: str
    db_path: Path
    admin_emails: frozenset[str]
    smtp: SMTPSettings
    google: OAuthProviderSettings
    github: OAuthProviderSettings

    @classmethod
    def from_env(cls, *, db_path_override: Path | None = None) -> AuthConfig:
        """Load runtime configuration cleanly from environment and optional root `.env`."""
        dotenv = _load_dotenv_file(ROOT / ".env")
        raw_secret = _get_cfg("CLAUSIO_SECRET_KEY", dotenv)
        if not raw_secret or raw_secret == "replace-with-strong-random-hex-secret":
            # Stable per-process fallback so tests work while reminding admins to set CLAUSIO_SECRET_KEY
            raw_secret = _PROCESS_EPHEMERAL_SECRET

        raw_db = _get_cfg("CLAUSIO_DB_PATH", dotenv, str(ROOT / "data" / "clausio.db"))
        resolved_db = db_path_override if db_path_override is not None else Path(raw_db)
        if not resolved_db.is_absolute():
            resolved_db = ROOT / resolved_db

        admins = frozenset(
            e.strip().lower()
            for e in _get_cfg("CLAUSIO_ADMIN_EMAILS", dotenv).split(",")
            if e.strip()
        )
        port_str = _get_cfg("SMTP_PORT", dotenv, "587")
        try:
            smtp_port = int(port_str)
        except ValueError:
            smtp_port = 587

        smtp_user = _get_cfg("SMTP_USER", dotenv)
        smtp_from = _get_cfg("SMTP_FROM", dotenv) or smtp_user

        return cls(
            secret_key=raw_secret,
            public_url=_get_cfg("CLAUSIO_PUBLIC_URL", dotenv, "http://127.0.0.1:5173").rstrip("/"),
            api_url=_get_cfg("CLAUSIO_API_URL", dotenv, "http://127.0.0.1:8000").rstrip("/"),
            db_path=resolved_db,
            admin_emails=admins,
            smtp=SMTPSettings(
                host=_get_cfg("SMTP_HOST", dotenv),
                port=smtp_port,
                user=smtp_user,
                password=_get_cfg("SMTP_PASS", dotenv),
                sender=smtp_from,
                tls_mode=_get_cfg("SMTP_TLS", dotenv, "starttls").lower(),
            ),
            google=OAuthProviderSettings(
                client_id=_get_cfg("GOOGLE_CLIENT_ID", dotenv),
                client_secret=_get_cfg("GOOGLE_CLIENT_SECRET", dotenv),
            ),
            github=OAuthProviderSettings(
                client_id=_get_cfg("GITHUB_CLIENT_ID", dotenv),
                client_secret=_get_cfg("GITHUB_CLIENT_SECRET", dotenv),
            ),
        )


_PROCESS_EPHEMERAL_SECRET = secrets.token_hex(32)
