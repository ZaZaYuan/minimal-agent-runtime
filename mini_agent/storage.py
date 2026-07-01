"""Session persistence with in-memory and SQLite implementations."""

from __future__ import annotations

import json
import sqlite3
import threading
from abc import ABC, abstractmethod
from contextlib import closing
from pathlib import Path

from .models import SessionState, utc_now


class SessionStore(ABC):
    @abstractmethod
    def load(self, user_id: str, session_id: str) -> SessionState | None:
        """Load one session, or return None when it does not exist."""

    @abstractmethod
    def save(self, session: SessionState) -> None:
        """Persist the complete session state."""

    def load_or_create(self, user_id: str, session_id: str) -> SessionState:
        existing = self.load(user_id, session_id)
        return existing or SessionState(user_id=user_id, session_id=session_id)


class InMemorySessionStore(SessionStore):
    def __init__(self) -> None:
        self._sessions: dict[tuple[str, str], dict] = {}
        self._lock = threading.RLock()

    def load(self, user_id: str, session_id: str) -> SessionState | None:
        with self._lock:
            payload = self._sessions.get((user_id, session_id))
            if payload is None:
                return None
            # Serialize round-trip semantics prevent callers from mutating storage
            # without an explicit save.
            return SessionState.from_dict(json.loads(json.dumps(payload)))

    def save(self, session: SessionState) -> None:
        with self._lock:
            session.updated_at = utc_now()
            self._sessions[(session.user_id, session.session_id)] = (
                session.to_dict()
            )


class SQLiteSessionStore(SessionStore):
    def __init__(self, database_path: str | Path) -> None:
        self.database_path = str(database_path)
        Path(self.database_path).parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.database_path, timeout=10)
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("PRAGMA busy_timeout=5000")
        return connection

    def _initialize(self) -> None:
        with closing(self._connect()) as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS sessions (
                    user_id TEXT NOT NULL,
                    session_id TEXT NOT NULL,
                    payload TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY (user_id, session_id)
                )
                """
            )
            connection.commit()

    def load(self, user_id: str, session_id: str) -> SessionState | None:
        with closing(self._connect()) as connection:
            row = connection.execute(
                """
                SELECT payload
                FROM sessions
                WHERE user_id = ? AND session_id = ?
                """,
                (user_id, session_id),
            ).fetchone()
        if row is None:
            return None
        return SessionState.from_dict(json.loads(row[0]))

    def save(self, session: SessionState) -> None:
        session.updated_at = utc_now()
        payload = json.dumps(
            session.to_dict(),
            ensure_ascii=False,
            separators=(",", ":"),
        )
        with closing(self._connect()) as connection:
            connection.execute(
                """
                INSERT INTO sessions (user_id, session_id, payload, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(user_id, session_id)
                DO UPDATE SET
                    payload = excluded.payload,
                    updated_at = excluded.updated_at
                """,
                (
                    session.user_id,
                    session.session_id,
                    payload,
                    session.updated_at,
                ),
            )
            connection.commit()

    def list_session_ids(self, user_id: str) -> list[str]:
        with closing(self._connect()) as connection:
            rows = connection.execute(
                """
                SELECT session_id
                FROM sessions
                WHERE user_id = ?
                ORDER BY updated_at DESC
                """,
                (user_id,),
            ).fetchall()
        return [row[0] for row in rows]
