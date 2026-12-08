"""Real-time workspace synchronization broker pushing updates via Server-Sent Events (SSE)."""

from __future__ import annotations

import asyncio
import contextlib
import threading
import time
from typing import Any


class SyncBroker:
    """Thread-safe pub/sub broker delivering workspace revision updates to connected clients."""

    def __init__(self, initial_revision: int = 1) -> None:
        self._lock = threading.Lock()
        self._revision = initial_revision
        self._subscribers: set[tuple[asyncio.Queue[dict[str, Any]], asyncio.AbstractEventLoop]] = (
            set()
        )

    @property
    def revision(self) -> int:
        with self._lock:
            return self._revision

    def subscribe(
        self,
    ) -> tuple[asyncio.Queue[dict[str, Any]], asyncio.AbstractEventLoop]:
        """Register an SSE client queue bound to the caller's asyncio loop."""
        loop = asyncio.get_running_loop()
        q: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=32)
        with self._lock:
            self._subscribers.add((q, loop))
        return q, loop

    def unsubscribe(
        self, sub: tuple[asyncio.Queue[dict[str, Any]], asyncio.AbstractEventLoop]
    ) -> None:
        with self._lock:
            self._subscribers.discard(sub)

    def publish(self, kind: str, summary: str, *, kb_version: int = 0) -> dict[str, Any]:
        """Advance workspace revision and broadcast event safely across threads."""
        with self._lock:
            self._revision += 1
            event: dict[str, Any] = {
                "event": "workspace_sync",
                "revision": self._revision,
                "kb_version": kb_version,
                "kind": kind,
                "summary": summary,
                "timestamp": time.time(),
            }
            subs = list(self._subscribers)

        for q, loop in subs:
            if loop.is_closed():
                continue

            def _put(
                target_q: asyncio.Queue[dict[str, Any]] = q, payload: dict[str, Any] = event
            ) -> None:
                if target_q.full():
                    with contextlib.suppress(asyncio.QueueEmpty):
                        target_q.get_nowait()
                target_q.put_nowait(payload)

            with contextlib.suppress(RuntimeError):
                loop.call_soon_threadsafe(_put)

        return event
