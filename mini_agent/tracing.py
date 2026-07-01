"""Structured trace sinks for production logs and deterministic tests."""

from __future__ import annotations

import json
import threading
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any

from .models import utc_now

_SENSITIVE_KEYS = {
    "api_key",
    "apikey",
    "authorization",
    "password",
    "secret",
    "token",
}


def _redact(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            key: (
                "[REDACTED]"
                if key.lower() in _SENSITIVE_KEYS
                else _redact(child)
            )
            for key, child in value.items()
        }
    if isinstance(value, list):
        return [_redact(item) for item in value]
    return value


class Tracer(ABC):
    @abstractmethod
    def emit(self, event: str, **fields: Any) -> None:
        """Record one structured event."""


class NullTracer(Tracer):
    def emit(self, event: str, **fields: Any) -> None:
        del event, fields


class MemoryTracer(Tracer):
    def __init__(self) -> None:
        self.events: list[dict[str, Any]] = []
        self._lock = threading.Lock()

    def emit(self, event: str, **fields: Any) -> None:
        record = {"timestamp": utc_now(), "event": event, **_redact(fields)}
        with self._lock:
            self.events.append(record)


class JsonlTracer(Tracer):
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()

    def emit(self, event: str, **fields: Any) -> None:
        record = {"timestamp": utc_now(), "event": event, **_redact(fields)}
        line = json.dumps(record, ensure_ascii=False, default=str)
        with self._lock:
            with self.path.open("a", encoding="utf-8") as file:
                file.write(line + "\n")

