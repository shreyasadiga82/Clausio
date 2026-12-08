"""Comprehensive tests for Authentication, RBAC isolation, SMTP OTP, OAuth2, SQLite persistence, and SSE sync."""

from __future__ import annotations

import asyncio
import json
import smtplib
from dataclasses import replace
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import httpx
from fastapi.testclient import TestClient

from clausio.api.auth import send_otp_email
from clausio.api.config import OAuthProviderSettings, SMTPSettings
from clausio.api.main import create_app


def _make_admin_and_user(
    tmp_path: Path,
    *,
    preload_corpus: bool = False,
) -> tuple[Any, TestClient, TestClient, list[tuple[str, str, str]]]:
    sent_emails: list[tuple[str, str, str]] = []
    db_file = tmp_path / "clausio_test.db"
    app = create_app(preload_corpus=preload_corpus, require_auth=True, db_path=db_file)
    app.state.clausio._custom_email_sender = lambda r, c, p: sent_emails.append((r, c, p))

    admin_client = TestClient(app)
    boot = admin_client.post(
        "/auth/bootstrap-admin",
        json={"email": "admin@clausio.org", "name": "Lead Admin", "password": "AdminSecret99!"},
    )
    assert boot.status_code in {200, 201}
    assert boot.json()["user"]["role"] == "admin"

    user_client = TestClient(app)
    reg = user_client.post(
        "/auth/register",
        json={"email": "student@clausio.org", "name": "Alex Student", "password": "UserSecret99!"},
    )
    assert reg.status_code in {200, 201}
    assert reg.json()["user"]["role"] == "user"
    return app, admin_client, user_client, sent_emails


def test_clean_boot_zero_demo_data_and_bootstrap_lockout(tmp_path: Path) -> None:
    db_file = tmp_path / "clean.db"
    app = create_app(preload_corpus=False, require_auth=True, db_path=db_file)
    client = TestClient(app)

    st = client.get("/auth/status").json()
    assert st["authenticated"] is False
    assert st["bootstrap_admin_required"] is True

    h = client.get("/health").json()
    assert h["documents"] == 0
    assert h["rules"] == 0
    assert h["facts"] == 0

    boot = client.post(
        "/auth/bootstrap-admin",
        json={"email": "first@clausio.org", "name": "First", "password": "Password123!"},
    )
    assert boot.status_code in {200, 201}

    second_boot = client.post(
        "/auth/bootstrap-admin",
        json={"email": "hijack@clausio.org", "name": "Hijack", "password": "Password123!"},
    )
    assert second_boot.status_code == 409


def test_strict_rbac_and_history_isolation(tmp_path: Path) -> None:
    app, admin_client, user_client, _ = _make_admin_and_user(tmp_path, preload_corpus=True)

    # Admin-only endpoints MUST return 403 to standard users
    admin_only_calls = [
        ("GET", "/kb", None),
        ("GET", "/rules", None),
        ("PUT", "/rules", {"dsl_text": "rule X priority=5: IF a(S) THEN b(S, yes)"}),
        (
            "POST",
            "/rules/test",
            {"dsl_text": "rule X priority=5: IF a(S) THEN b(S, yes)", "goal_query": "?- b(me, X)."},
        ),
        ("GET", "/extraction/report", None),
        ("GET", "/review", None),
        ("GET", "/kb/export", None),
        ("POST", "/kb/import", {"facts": [], "rules": []}),
        ("POST", "/workspace/reset", None),
        ("DELETE", "/documents/academic_regulations", None),
        ("GET", "/consistency", None),
        ("GET", "/eval/results", None),
        ("POST", "/eval/run", None),
        ("GET", "/eval/report-pack.zip", None),
        ("GET", "/settings", None),
        ("PUT", "/settings", {"abstention_threshold": 0.45}),
        ("GET", "/admin/users", None),
        ("POST", "/admin/smtp/test", None),
    ]
    for method, path, body in admin_only_calls:
        res = user_client.request(method, path, json=body)
        assert res.status_code == 403, (
            f"Expected 403 for user on {method} {path}, got {res.status_code}"
        )

    # User CAN access documents, askable summary, ask, whatif, explain, history, activity
    assert user_client.get("/documents").status_code == 200
    assert user_client.get("/documents/academic_regulations").status_code == 200
    askable = user_client.get("/kb/askable")
    assert askable.status_code == 200
    assert "askable_concepts" in askable.json()

    # Separate QA turns & bookmark ownership
    a_ask = admin_client.post("/ask", json={"question": "What is the re-evaluation fee?"})
    u_ask = user_client.post("/ask", json={"question": "What is the minimum attendance?"})
    assert a_ask.status_code == 200 and u_ask.status_code == 200
    admin_tid = a_ask.json()["turn_id"]
    user_tid = u_ask.json()["turn_id"]
    assert admin_tid and user_tid

    u_hist = user_client.get("/history").json()
    assert len(u_hist) == 1
    assert u_hist[0]["id"] == user_tid

    # User cannot bookmark Admin's QA turn
    assert user_client.post(f"/history/{admin_tid}/bookmark").status_code == 404
    bm = user_client.post(f"/history/{user_tid}/bookmark")
    assert bm.status_code == 200 and bm.json()["bookmarked"] is True

    # Standard user cannot see admin audit activity ("eval"/"settings"/"auth"), only KB/doc sync
    admin_client.put("/settings", json={"abstention_threshold": 0.4})
    user_act = user_client.get("/activity").json()
    assert all(ev["kind"] in {"upload", "rule", "kb", "sync", "workspace"} for ev in user_act)

    # Admin user management: promote, demote, guard against removing last admin
    users = admin_client.get("/admin/users").json()
    assert len(users) == 2
    student_id = next(u["id"] for u in users if u["email"] == "student@clausio.org")
    admin_id = next(u["id"] for u in users if u["email"] == "admin@clausio.org")

    assert (
        admin_client.patch(f"/admin/users/{admin_id}/role", json={"role": "user"}).status_code
        == 400
    )
    prom = admin_client.patch(f"/admin/users/{student_id}/role", json={"role": "admin"})
    assert prom.status_code == 200 and prom.json()["role"] == "admin"
    assert user_client.get("/kb").status_code == 200
    dem = admin_client.patch(f"/admin/users/{student_id}/role", json={"role": "user"})
    assert dem.status_code == 200 and dem.json()["role"] == "user"
    assert user_client.get("/kb").status_code == 403


def test_smtp_otp_verify_login_and_password_reset(tmp_path: Path, monkeypatch: Any) -> None:
    app, admin_client, user_client, sent_emails = _make_admin_and_user(tmp_path)

    # Request email verification OTP
    r_req = user_client.post(
        "/auth/otp/request", json={"email": "student@clausio.org", "purpose": "verify"}
    )
    assert r_req.status_code == 200
    assert len(sent_emails) == 1
    code_verify = sent_emails[-1][1]
    assert len(code_verify) == 6

    # Cooldown rejects immediate second OTP request
    r_cool = user_client.post(
        "/auth/otp/request", json={"email": "student@clausio.org", "purpose": "verify"}
    )
    assert r_cool.status_code == 429

    # Wrong OTP decrements attempts
    r_bad = user_client.post(
        "/auth/otp/verify",
        json={"email": "student@clausio.org", "code": "000000", "purpose": "verify"},
    )
    assert r_bad.status_code == 401

    # Correct OTP verifies account
    r_ok = user_client.post(
        "/auth/otp/verify",
        json={"email": "student@clausio.org", "code": code_verify, "purpose": "verify"},
    )
    assert r_ok.status_code == 200
    assert r_ok.json()["user"]["email_verified"] is True

    # OTP login with fresh anonymous client
    anon = TestClient(app)
    assert (
        anon.post(
            "/auth/otp/request", json={"email": "student@clausio.org", "purpose": "login"}
        ).status_code
        == 200
    )
    code_login = sent_emails[-1][1]
    r_login = anon.post(
        "/auth/otp/verify",
        json={"email": "student@clausio.org", "code": code_login, "purpose": "login"},
    )
    assert r_login.status_code == 200
    assert r_login.json()["user"]["email"] == "student@clausio.org"
    assert anon.get("/auth/status").json()["authenticated"] is True

    # OTP Password reset
    assert (
        anon.post(
            "/auth/otp/request", json={"email": "student@clausio.org", "purpose": "reset"}
        ).status_code
        == 200
    )
    code_reset = sent_emails[-1][1]
    r_reset = anon.post(
        "/auth/password/reset",
        json={
            "email": "student@clausio.org",
            "code": code_reset,
            "new_password": "BrandNewPassword99!",
        },
    )
    assert r_reset.status_code == 200

    # Old password fails, new password succeeds
    fresh = TestClient(app)
    assert (
        fresh.post(
            "/auth/login", json={"email": "student@clausio.org", "password": "UserSecret99!"}
        ).status_code
        == 401
    )
    assert (
        fresh.post(
            "/auth/login", json={"email": "student@clausio.org", "password": "BrandNewPassword99!"}
        ).status_code
        == 200
    )

    # Verify real SMTP helper composes MIME email cleanly using a mock SMTP server
    sent_mime: list[str] = []

    class FakeSMTP:
        def __init__(self, host: str, port: int, timeout: int = 15) -> None:
            self.host, self.port = host, port

        def __enter__(self) -> FakeSMTP:
            return self

        def __exit__(self, *args: object) -> None:
            pass

        def ehlo(self) -> None:
            pass

        def starttls(self) -> None:
            pass

        def login(self, user: str, password: str) -> None:
            assert user == "smtp@clausio.org" and password == "smtppass"

        def send_message(self, msg: Any) -> None:
            sent_mime.append(msg.as_string())

    monkeypatch.setattr(smtplib, "SMTP", FakeSMTP)
    send_otp_email(
        SMTPSettings(
            host="smtp.example.com",
            port=587,
            user="smtp@clausio.org",
            password="smtppass",
            sender="no-reply@clausio.org",
            tls_mode="starttls",
        ),
        "student@clausio.org",
        "654321",
        "login",
    )
    assert len(sent_mime) == 1
    assert "654321" in sent_mime[0]
    assert admin_client.post("/admin/smtp/test").status_code == 200


def test_google_and_github_oauth_flow(tmp_path: Path) -> None:
    app, _admin, _user, _ = _make_admin_and_user(tmp_path)
    state_obj = app.state.clausio
    state_obj.auth_config = replace(
        state_obj.auth_config,
        google=OAuthProviderSettings(client_id="g_cid", client_secret="g_sec"),
        github=OAuthProviderSettings(client_id="gh_cid", client_secret="gh_sec"),
        admin_emails={"boss@clausio.org"},
    )

    def mock_handler(req: httpx.Request) -> httpx.Response:
        url = str(req.url)
        if "oauth2.googleapis.com/token" in url:
            return httpx.Response(200, json={"access_token": "g_tok"})
        if "openidconnect.googleapis.com" in url:
            return httpx.Response(
                200,
                json={
                    "sub": "g_sub_1",
                    "email": "boss@clausio.org",
                    "name": "Boss Google",
                    "email_verified": True,
                },
            )
        if "github.com/login/oauth/access_token" in url:
            return httpx.Response(200, json={"access_token": "gh_tok"})
        if "api.github.com/user/emails" in url:
            return httpx.Response(
                200, json=[{"email": "dev@github.test", "primary": True, "verified": True}]
            )
        if "api.github.com/user" in url:
            return httpx.Response(200, json={"id": 991122, "login": "ghdev", "name": "GitHub Dev"})
        return httpx.Response(404)

    state_obj.oauth_http_client = httpx.Client(transport=httpx.MockTransport(mock_handler))

    # Google flow (email in admin_emails -> granted admin role)
    c_google = TestClient(app)
    r_go = c_google.get("/auth/oauth/google/login", follow_redirects=False)
    assert r_go.status_code in {302, 307}
    loc = urlparse(r_go.headers["location"])
    oauth_state = parse_qs(loc.query)["state"][0]

    # CSRF state mismatch rejected
    assert (
        c_google.get(
            "/auth/oauth/google/callback?code=c1&state=wrong", follow_redirects=False
        ).status_code
        == 400
    )

    cb_g = c_google.get(
        f"/auth/oauth/google/callback?code=c1&state={oauth_state}", follow_redirects=False
    )
    assert cb_g.status_code in {302, 307}
    st_g = c_google.get("/auth/status").json()
    assert st_g["authenticated"] is True
    assert st_g["user"]["email"] == "boss@clausio.org"
    assert st_g["user"]["role"] == "admin"

    # GitHub flow (standard user)
    c_gh = TestClient(app)
    r_gh = c_gh.get("/auth/oauth/github/login", follow_redirects=False)
    gh_state = parse_qs(urlparse(r_gh.headers["location"]).query)["state"][0]
    cb_gh = c_gh.get(
        f"/auth/oauth/github/callback?code=ghcode&state={gh_state}", follow_redirects=False
    )
    assert cb_gh.status_code in {302, 307}
    st_gh = c_gh.get("/auth/status").json()
    assert st_gh["authenticated"] is True
    assert st_gh["user"]["email"] == "dev@github.test"
    assert st_gh["user"]["role"] == "user"


def test_sqlite_persistence_and_live_sse_sync(tmp_path: Path) -> None:
    db_file = tmp_path / "persist_sync.db"
    app1 = create_app(preload_corpus=False, require_auth=True, db_path=db_file)
    c_admin = TestClient(app1)
    c_admin.post(
        "/auth/bootstrap-admin",
        json={"email": "admin@clausio.org", "name": "Admin", "password": "AdminSecret99!"},
    )

    # Subscribe directly on SyncBroker to observe real-time broadcast events
    loop = asyncio.new_event_loop()
    q: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=16)
    sub = (q, loop)
    app1.state.clausio.sync._subscribers.add(sub)
    rev_before = app1.state.clausio.sync.revision

    doc_path = tmp_path / "sync_policy.txt"
    doc_path.write_text(
        "# Sync Policy\n1. Eligibility\n"
        "1.1 A student whose attendance is below 75% shall NOT be eligible to appear in the Grant Exam.\n",
        encoding="utf-8",
    )
    with doc_path.open("rb") as fh:
        up = c_admin.post("/documents", files={"file": ("sync_policy.txt", fh, "text/plain")})
    assert up.status_code == 200
    assert app1.state.clausio.sync.revision > rev_before

    loop.run_until_complete(asyncio.sleep(0.01))
    assert not q.empty()
    ev = q.get_nowait()
    assert ev["kind"] == "upload"
    assert ev["revision"] == app1.state.clausio.sync.revision
    app1.state.clausio.sync.unsubscribe(sub)
    loop.close()

    # Restart completely fresh App instance pointing at same SQLite file
    app2 = create_app(preload_corpus=False, require_auth=True, db_path=db_file)
    c_restarted = TestClient(app2)
    assert c_restarted.get("/auth/status").json()["bootstrap_admin_required"] is False
    login = c_restarted.post(
        "/auth/login", json={"email": "admin@clausio.org", "password": "AdminSecret99!"}
    )
    assert login.status_code == 200
    docs = c_restarted.get("/documents").json()
    assert any(d["id"] == "sync_policy" for d in docs)
    assert app2.state.clausio.sync.revision >= ev["revision"]
    kb = c_restarted.get("/kb").json()
    assert len(kb["rules"]) >= 1
    assert json.loads(json.dumps(kb["doc_ids"])) == ["sync_policy"]
