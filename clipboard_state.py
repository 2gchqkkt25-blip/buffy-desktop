"""Multi-window handoff: carry text between focused controls across window switches.

This is lighter than full macro recording. The user says "copy the search field
and paste it into the next Edit I focus", and the connector remembers the text
until it's consumed. A small in-memory history keeps the most recent values.
"""
from __future__ import annotations

from collections import deque
import threading
import time
from typing import Any


HISTORY_LIMIT = 20


class ClipboardState:
    """Thread-safe clipboard that tracks when it was last written and consumed."""

    def __init__(self, history_limit: int = HISTORY_LIMIT):
        self._lock = threading.Lock()
        self._text: str | None = None
        self._written_at: float | None = None
        self._consumed_at: float | None = None
        self._source_tool: str | None = None
        self._history: deque[tuple[str, float, str]] = deque(maxlen=history_limit)

    def store(self, text: str, source_tool: str) -> None:
        with self._lock:
            self._text = text
            self._written_at = time.time()
            self._consumed_at = None
            self._source_tool = source_tool
            self._history.append((text, self._written_at, source_tool))

    def consume(self) -> str | None:
        with self._lock:
            if self._text is None:
                return None
            text = self._text
            self._text = None
            self._consumed_at = time.time()
            return text

    def peek(self) -> tuple[str | None, float | None, str | None]:
        """Return (text, written_at, source_tool) without consuming."""
        with self._lock:
            return self._text, self._written_at, self._source_tool

    def history(self, limit: int = 10) -> list[tuple[str, float, str]]:
        """Return the most recent stored values, newest first."""
        with self._lock:
            items = list(self._history)
        items.reverse()
        return items[:max(0, limit)]

    @property
    def age_seconds(self) -> float | None:
        with self._lock:
            if self._written_at is None:
                return None
            return time.time() - self._written_at

    def clear(self) -> None:
        with self._lock:
            self._text = None
            self._written_at = None
            self._consumed_at = None
            self._source_tool = None
            self._history.clear()


# Module-level instance used by the connector.
clipboard = ClipboardState()
