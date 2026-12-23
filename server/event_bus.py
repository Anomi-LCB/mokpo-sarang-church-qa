from __future__ import annotations

import asyncio
import threading
import time
from typing import Any


class RealtimeEventBus:
    """Thread-safe in-memory asyncio pub/sub bus for instant Group Chat & Standardization live updates."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._subscribers: dict[asyncio.Queue[dict[str, Any]], asyncio.AbstractEventLoop] = {}

    def subscribe(self) -> asyncio.Queue[dict[str, Any]]:
        q: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=64)
        loop = asyncio.get_running_loop()
        with self._lock:
            self._subscribers[q] = loop
        return q

    def unsubscribe(self, q: asyncio.Queue[dict[str, Any]]) -> None:
        with self._lock:
            self._subscribers.pop(q, None)

    @staticmethod
    def _enqueue(q: asyncio.Queue[dict[str, Any]], evt: dict[str, Any]) -> None:
        try:
            q.put_nowait(evt)
        except asyncio.QueueFull:
            try:
                q.get_nowait()
                q.put_nowait(evt)
            except Exception:
                pass

    def publish(self, event_type: str, **payload: Any) -> None:
        evt = {"type": event_type, "ts": int(time.time() * 1000), **payload}
        with self._lock:
            subs = list(self._subscribers.items())
        try:
            running_loop: asyncio.AbstractEventLoop | None = asyncio.get_running_loop()
        except RuntimeError:
            running_loop = None
        for q, loop in subs:
            if loop.is_closed():
                self.unsubscribe(q)
                continue
            if running_loop is loop:
                self._enqueue(q, evt)
            else:
                try:
                    loop.call_soon_threadsafe(self._enqueue, q, evt)
                except RuntimeError:
                    self.unsubscribe(q)
