"""SQLite persistence layer for users, OTPs, OAuth links, workspace KB, QA history, and sync state."""

from __future__ import annotations

import json
import sqlite3
import threading
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass
class UserRecord:
    """Persisted user account record."""

    id: str
    email: str
    name: str
    password_hash: str | None
    role: str  # "admin" | "user"
    email_verified: bool
    avatar_url: str | None
    created_at: float

    def to_public(self) -> dict[str, Any]:
        """Serialize public-safe user fields (never exposes password hash)."""
        return {
            "id": self.id,
            "email": self.email,
            "name": self.name,
            "role": self.role,
            "email_verified": self.email_verified,
            "avatar_url": self.avatar_url,
            "created_at": self.created_at,
        }


@dataclass
class OtpRecord:
    """Persisted hashed email OTP challenge."""

    id: str
    email: str
    purpose: str  # "verify" | "login" | "reset"
    code_hash: str
    expires_at: float
    attempts: int
    consumed: bool
    created_at: float


class ClausioStorage:
    """Thread-safe SQLite store backing Clausio auth, RBAC, KB persistence, and audit logs."""

    def __init__(self, db_path: Path | str) -> None:
        self.db_path = str(db_path)
        if self.db_path != ":memory:":
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def _init_schema(self) -> None:
        with self._lock:
            cur = self._conn.cursor()
            if self.db_path != ":memory:":
                cur.execute("PRAGMA journal_mode=WAL;")
            cur.executescript(
                """
                CREATE TABLE IF NOT EXISTS users (
                    id TEXT PRIMARY KEY,
                    email TEXT UNIQUE NOT NULL,
                    name TEXT NOT NULL,
                    password_hash TEXT,
                    role TEXT NOT NULL CHECK (role IN ('admin', 'user')),
                    email_verified INTEGER NOT NULL DEFAULT 0,
                    avatar_url TEXT,
                    created_at REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS oauth_accounts (
                    provider TEXT NOT NULL,
                    provider_user_id TEXT NOT NULL,
                    user_id TEXT NOT NULL,
                    email TEXT,
                    linked_at REAL NOT NULL,
                    PRIMARY KEY (provider, provider_user_id)
                );

                CREATE TABLE IF NOT EXISTS otp_tokens (
                    id TEXT PRIMARY KEY,
                    email TEXT NOT NULL,
                    purpose TEXT NOT NULL,
                    code_hash TEXT NOT NULL,
                    expires_at REAL NOT NULL,
                    attempts INTEGER NOT NULL DEFAULT 0,
                    consumed INTEGER NOT NULL DEFAULT 0,
                    created_at REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS documents (
                    doc_id TEXT PRIMARY KEY,
                    doc_json TEXT NOT NULL,
                    extraction_json TEXT NOT NULL,
                    uploaded_by TEXT,
                    updated_at REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS kb_state (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    facts_json TEXT NOT NULL,
                    rules_json TEXT NOT NULL,
                    history_json TEXT NOT NULL,
                    kb_version INTEGER NOT NULL,
                    updated_at REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS review_queue (
                    item_id TEXT PRIMARY KEY,
                    item_json TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS qa_history (
                    id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL,
                    session_id TEXT NOT NULL,
                    question TEXT NOT NULL,
                    verdict TEXT NOT NULL,
                    confidence REAL NOT NULL,
                    answer_json TEXT NOT NULL,
                    query_text TEXT NOT NULL,
                    bookmarked INTEGER NOT NULL DEFAULT 0,
                    created_at REAL NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_qa_history_user ON qa_history (user_id, created_at DESC);

                CREATE TABLE IF NOT EXISTS activity_log (
                    id TEXT PRIMARY KEY,
                    actor_id TEXT,
                    actor_role TEXT,
                    kind TEXT NOT NULL,
                    summary TEXT NOT NULL,
                    route TEXT NOT NULL,
                    doc_id TEXT,
                    timestamp REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS app_meta (
                    key TEXT PRIMARY KEY,
                    value_json TEXT NOT NULL
                );
                """
            )
            self._conn.commit()

    # ---------- Users & Auth ----------

    @staticmethod
    def _row_to_user(row: sqlite3.Row) -> UserRecord:
        return UserRecord(
            id=str(row["id"]),
            email=str(row["email"]),
            name=str(row["name"]),
            password_hash=row["password_hash"],
            role=str(row["role"]),
            email_verified=bool(row["email_verified"]),
            avatar_url=row["avatar_url"],
            created_at=float(row["created_at"]),
        )

    def count_admins(self) -> int:
        with self._lock:
            row = self._conn.execute(
                "SELECT COUNT(*) AS cnt FROM users WHERE role = 'admin'"
            ).fetchone()
            return int(row["cnt"]) if row else 0

    def get_user_by_id(self, user_id: str) -> UserRecord | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
            return self._row_to_user(row) if row else None

    def get_user_by_email(self, email: str) -> UserRecord | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM users WHERE email = ?", (email.strip().lower(),)
            ).fetchone()
            return self._row_to_user(row) if row else None

    def list_users(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT u.*, GROUP_CONCAT(o.provider) AS providers "
                "FROM users u LEFT JOIN oauth_accounts o ON u.id = o.user_id "
                "GROUP BY u.id ORDER BY u.created_at ASC"
            ).fetchall()
            out: list[dict[str, Any]] = []
            for r in rows:
                d = self._row_to_user(r).to_public()
                raw_p = r["providers"]
                d["providers"] = sorted({p for p in str(raw_p).split(",") if p}) if raw_p else []
                out.append(d)
            return out

    def get_user_providers(self, user_id: str) -> list[str]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT provider FROM oauth_accounts WHERE user_id = ?", (user_id,)
            ).fetchall()
            return sorted({str(r["provider"]) for r in rows})

    def create_user(
        self,
        *,
        email: str,
        name: str,
        password_hash: str | None,
        role: str = "user",
        email_verified: bool = False,
        avatar_url: str | None = None,
    ) -> UserRecord:
        norm_email = email.strip().lower()
        uid = f"usr_{uuid.uuid4().hex[:12]}"
        now = time.time()
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO users (id, email, name, password_hash, role, email_verified, avatar_url, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    uid,
                    norm_email,
                    name.strip() or norm_email.split("@")[0],
                    password_hash,
                    role,
                    int(email_verified),
                    avatar_url,
                    now,
                ),
            )
            self._conn.commit()
        user = self.get_user_by_id(uid)
        assert user is not None
        return user

    def update_user_role(self, user_id: str, role: str) -> UserRecord | None:
        with self._lock:
            self._conn.execute("UPDATE users SET role = ? WHERE id = ?", (role, user_id))
            self._conn.commit()
        return self.get_user_by_id(user_id)

    def mark_email_verified(self, email: str) -> None:
        with self._lock:
            self._conn.execute(
                "UPDATE users SET email_verified = 1 WHERE email = ?", (email.strip().lower(),)
            )
            self._conn.commit()

    def update_user_password(self, email: str, password_hash: str) -> None:
        with self._lock:
            self._conn.execute(
                "UPDATE users SET password_hash = ? WHERE email = ?",
                (password_hash, email.strip().lower()),
            )
            self._conn.commit()

    def delete_user(self, user_id: str) -> bool:
        with self._lock:
            self._conn.execute("DELETE FROM oauth_accounts WHERE user_id = ?", (user_id,))
            self._conn.execute("DELETE FROM qa_history WHERE user_id = ?", (user_id,))
            cur = self._conn.execute("DELETE FROM users WHERE id = ?", (user_id,))
            self._conn.commit()
            return cur.rowcount > 0

    def find_or_link_oauth_user(
        self,
        *,
        provider: str,
        provider_user_id: str,
        email: str,
        name: str,
        avatar_url: str | None,
        default_role: str,
        email_verified: bool,
    ) -> UserRecord:
        norm_email = email.strip().lower()
        now = time.time()
        with self._lock:
            link = self._conn.execute(
                "SELECT user_id FROM oauth_accounts WHERE provider = ? AND provider_user_id = ?",
                (provider, provider_user_id),
            ).fetchone()
            if link:
                existing = self.get_user_by_id(str(link["user_id"]))
                if existing:
                    if email_verified and not existing.email_verified:
                        self.mark_email_verified(existing.email)
                    return self.get_user_by_id(existing.id) or existing

            user = self.get_user_by_email(norm_email)
            if user is None:
                user = self.create_user(
                    email=norm_email,
                    name=name,
                    password_hash=None,
                    role=default_role,
                    email_verified=email_verified,
                    avatar_url=avatar_url,
                )
            elif email_verified and not user.email_verified:
                self.mark_email_verified(norm_email)

            self._conn.execute(
                """
                INSERT OR REPLACE INTO oauth_accounts (provider, provider_user_id, user_id, email, linked_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (provider, provider_user_id, user.id, norm_email, now),
            )
            self._conn.commit()
            return self.get_user_by_id(user.id) or user

    # ---------- OTP Tokens ----------

    def create_otp(
        self, *, email: str, purpose: str, code_hash: str, ttl_seconds: int = 600
    ) -> OtpRecord:
        norm_email = email.strip().lower()
        oid = f"otp_{uuid.uuid4().hex[:12]}"
        now = time.time()
        exp = now + ttl_seconds
        with self._lock:
            # Invalidate unconsumed prior tokens for same email & purpose
            self._conn.execute(
                "UPDATE otp_tokens SET consumed = 1 WHERE email = ? AND purpose = ? AND consumed = 0",
                (norm_email, purpose),
            )
            self._conn.execute(
                """
                INSERT INTO otp_tokens (id, email, purpose, code_hash, expires_at, attempts, consumed, created_at)
                VALUES (?, ?, ?, ?, ?, 0, 0, ?)
                """,
                (oid, norm_email, purpose, code_hash, exp, now),
            )
            self._conn.commit()
        return OtpRecord(oid, norm_email, purpose, code_hash, exp, 0, False, now)

    def get_latest_otp(self, *, email: str, purpose: str) -> OtpRecord | None:
        with self._lock:
            row = self._conn.execute(
                """
                SELECT * FROM otp_tokens
                WHERE email = ? AND purpose = ? AND consumed = 0
                ORDER BY created_at DESC LIMIT 1
                """,
                (email.strip().lower(), purpose),
            ).fetchone()
            if not row:
                return None
            return OtpRecord(
                id=str(row["id"]),
                email=str(row["email"]),
                purpose=str(row["purpose"]),
                code_hash=str(row["code_hash"]),
                expires_at=float(row["expires_at"]),
                attempts=int(row["attempts"]),
                consumed=bool(row["consumed"]),
                created_at=float(row["created_at"]),
            )

    def increment_otp_attempts(self, otp_id: str) -> int:
        with self._lock:
            self._conn.execute(
                "UPDATE otp_tokens SET attempts = attempts + 1 WHERE id = ?", (otp_id,)
            )
            self._conn.commit()
            row = self._conn.execute(
                "SELECT attempts FROM otp_tokens WHERE id = ?", (otp_id,)
            ).fetchone()
            return int(row["attempts"]) if row else 999

    def consume_otp(self, otp_id: str) -> None:
        with self._lock:
            self._conn.execute("UPDATE otp_tokens SET consumed = 1 WHERE id = ?", (otp_id,))
            self._conn.commit()

    # ---------- Workspace KB, Docs & Review Persistence ----------

    def save_document(
        self,
        doc_id: str,
        doc_dict: dict[str, Any],
        ext_dict: dict[str, Any],
        uploaded_by: str | None,
    ) -> None:
        with self._lock:
            self._conn.execute(
                """
                INSERT OR REPLACE INTO documents (doc_id, doc_json, extraction_json, uploaded_by, updated_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (doc_id, json.dumps(doc_dict), json.dumps(ext_dict), uploaded_by, time.time()),
            )
            self._conn.commit()

    def delete_document(self, doc_id: str) -> bool:
        with self._lock:
            cur = self._conn.execute("DELETE FROM documents WHERE doc_id = ?", (doc_id,))
            self._conn.commit()
            return cur.rowcount > 0

    def load_documents(self) -> list[tuple[dict[str, Any], dict[str, Any]]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT doc_json, extraction_json FROM documents ORDER BY updated_at ASC"
            ).fetchall()
            return [(json.loads(r["doc_json"]), json.loads(r["extraction_json"])) for r in rows]

    def clear_documents(self) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM documents")
            self._conn.commit()

    def save_kb_state(
        self,
        *,
        facts: list[dict[str, Any]],
        rules: list[dict[str, Any]],
        history: list[dict[str, Any]],
        kb_version: int,
    ) -> None:
        with self._lock:
            self._conn.execute(
                """
                INSERT OR REPLACE INTO kb_state (id, facts_json, rules_json, history_json, kb_version, updated_at)
                VALUES (1, ?, ?, ?, ?, ?)
                """,
                (
                    json.dumps(facts),
                    json.dumps(rules),
                    json.dumps(history),
                    kb_version,
                    time.time(),
                ),
            )
            self._conn.commit()

    def load_kb_state(self) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM kb_state WHERE id = 1").fetchone()
            if not row:
                return None
            return {
                "facts": json.loads(row["facts_json"]),
                "rules": json.loads(row["rules_json"]),
                "history": json.loads(row["history_json"]),
                "kb_version": int(row["kb_version"]),
            }

    def save_review_items(self, items: list[dict[str, Any]]) -> None:
        with self._lock:
            for item in items:
                self._conn.execute(
                    "INSERT OR REPLACE INTO review_queue (item_id, item_json) VALUES (?, ?)",
                    (str(item["id"]), json.dumps(item)),
                )
            self._conn.commit()

    def clear_review_items(self) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM review_queue")
            self._conn.commit()

    def load_review_items(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute("SELECT item_json FROM review_queue").fetchall()
            return [json.loads(r["item_json"]) for r in rows]

    # ---------- User QA History & Bookmarks ----------

    def add_qa_turn(
        self,
        *,
        user_id: str,
        session_id: str,
        question: str,
        verdict: str,
        confidence: float,
        answer_dict: dict[str, Any],
        query_text: str,
    ) -> dict[str, Any]:
        tid = f"qa_{uuid.uuid4().hex[:12]}"
        now = time.time()
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO qa_history (id, user_id, session_id, question, verdict, confidence, answer_json, query_text, bookmarked, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
                """,
                (
                    tid,
                    user_id,
                    session_id,
                    question,
                    verdict,
                    confidence,
                    json.dumps(answer_dict),
                    query_text,
                    now,
                ),
            )
            self._conn.commit()
        return {
            "id": tid,
            "user_id": user_id,
            "session_id": session_id,
            "question": question,
            "verdict": verdict,
            "confidence": confidence,
            "answer_card": answer_dict,
            "query_text": query_text,
            "bookmarked": False,
            "created_at": now,
        }

    def list_qa_history(self, user_id: str, limit: int = 100) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM qa_history WHERE user_id = ? ORDER BY created_at DESC LIMIT ?",
                (user_id, limit),
            ).fetchall()
            return [
                {
                    "id": str(r["id"]),
                    "user_id": str(r["user_id"]),
                    "session_id": str(r["session_id"]),
                    "question": str(r["question"]),
                    "verdict": str(r["verdict"]),
                    "confidence": float(r["confidence"]),
                    "answer_card": json.loads(r["answer_json"]),
                    "query_text": str(r["query_text"]),
                    "bookmarked": bool(r["bookmarked"]),
                    "created_at": float(r["created_at"]),
                }
                for r in rows
            ]

    def toggle_qa_bookmark(self, user_id: str, turn_id: str) -> bool | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT bookmarked FROM qa_history WHERE id = ? AND user_id = ?",
                (turn_id, user_id),
            ).fetchone()
            if not row:
                return None
            next_val = 0 if row["bookmarked"] else 1
            self._conn.execute(
                "UPDATE qa_history SET bookmarked = ? WHERE id = ? AND user_id = ?",
                (next_val, turn_id, user_id),
            )
            self._conn.commit()
            return bool(next_val)

    # ---------- Activity Log & Meta ----------

    def append_activity(
        self,
        *,
        kind: str,
        summary: str,
        route: str,
        actor_id: str | None = None,
        actor_role: str | None = None,
        doc_id: str | None = None,
    ) -> dict[str, Any]:
        aid = f"act_{uuid.uuid4().hex[:10]}"
        now = time.time()
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO activity_log (id, actor_id, actor_role, kind, summary, route, doc_id, timestamp)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (aid, actor_id, actor_role, kind, summary, route, doc_id, now),
            )
            self._conn.commit()
        return {
            "id": aid,
            "kind": kind,
            "summary": summary,
            "route": route,
            "doc_id": doc_id,
            "actor_role": actor_role,
            "timestamp": now,
        }

    def list_activity(self, *, role: str, limit: int = 30) -> list[dict[str, Any]]:
        with self._lock:
            if role == "admin":
                rows = self._conn.execute(
                    "SELECT * FROM activity_log ORDER BY timestamp DESC LIMIT ?", (limit,)
                ).fetchall()
            else:
                # Standard users only see global KB/document sync events (not admin settings/audit actions)
                rows = self._conn.execute(
                    "SELECT * FROM activity_log WHERE kind IN ('upload', 'rule', 'kb', 'sync', 'workspace') "
                    "ORDER BY timestamp DESC LIMIT ?",
                    (limit,),
                ).fetchall()
            return [
                {
                    "id": str(r["id"]),
                    "kind": str(r["kind"]),
                    "summary": str(r["summary"]),
                    "route": "/ask" if role != "admin" else str(r["route"]),
                    "doc_id": r["doc_id"],
                    "timestamp": float(r["timestamp"]),
                }
                for r in rows
            ]

    def set_meta(self, key: str, value: Any) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT OR REPLACE INTO app_meta (key, value_json) VALUES (?, ?)",
                (key, json.dumps(value)),
            )
            self._conn.commit()

    def get_meta(self, key: str, default: Any = None) -> Any:
        with self._lock:
            row = self._conn.execute(
                "SELECT value_json FROM app_meta WHERE key = ?", (key,)
            ).fetchone()
            if not row:
                return default
            return json.loads(row["value_json"])
