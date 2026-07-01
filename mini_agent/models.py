"""Core data structures for messages, sessions, decisions and runs."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Literal
from uuid import uuid4


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass(slots=True)
class Message:
    role: Literal["user", "assistant", "tool", "system"]
    content: str
    name: str | None = None
    tool_call_id: str | None = None
    created_at: str = field(default_factory=utc_now)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Message":
        return cls(
            role=data["role"],
            content=data["content"],
            name=data.get("name"),
            tool_call_id=data.get("tool_call_id"),
            created_at=data.get("created_at", utc_now()),
        )


@dataclass(slots=True)
class SessionState:
    user_id: str
    session_id: str
    messages: list[Message] = field(default_factory=list)
    summary: str = ""
    tool_state: dict[str, Any] = field(default_factory=dict)
    compression_count: int = 0
    created_at: str = field(default_factory=utc_now)
    updated_at: str = field(default_factory=utc_now)

    def add_message(
        self,
        role: Literal["user", "assistant", "tool", "system"],
        content: str,
        *,
        name: str | None = None,
        tool_call_id: str | None = None,
    ) -> Message:
        message = Message(
            role=role,
            content=content,
            name=name,
            tool_call_id=tool_call_id,
        )
        self.messages.append(message)
        self.updated_at = utc_now()
        return message

    def to_dict(self) -> dict[str, Any]:
        return {
            "user_id": self.user_id,
            "session_id": self.session_id,
            "messages": [message.to_dict() for message in self.messages],
            "summary": self.summary,
            "tool_state": self.tool_state,
            "compression_count": self.compression_count,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "SessionState":
        return cls(
            user_id=data["user_id"],
            session_id=data["session_id"],
            messages=[
                Message.from_dict(message) for message in data.get("messages", [])
            ],
            summary=data.get("summary", ""),
            tool_state=data.get("tool_state", {}),
            compression_count=data.get("compression_count", 0),
            created_at=data.get("created_at", utc_now()),
            updated_at=data.get("updated_at", utc_now()),
        )


@dataclass(slots=True)
class ToolCall:
    name: str
    arguments: dict[str, Any]
    call_id: str = field(default_factory=lambda: f"call_{uuid4().hex[:12]}")


@dataclass(slots=True)
class AgentDecision:
    kind: Literal["tool_call", "final"]
    rationale: str = ""
    tool_call: ToolCall | None = None
    answer: str | None = None

    def to_message_content(self) -> str:
        import json

        if self.kind == "final":
            payload = {"type": "final", "answer": self.answer or ""}
        else:
            assert self.tool_call is not None
            payload = {
                "type": "tool_call",
                "reason": self.rationale,
                "tool": {
                    "name": self.tool_call.name,
                    "arguments": self.tool_call.arguments,
                    "call_id": self.tool_call.call_id,
                },
            }
        return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


@dataclass(slots=True)
class ToolExecutionResult:
    call_id: str
    tool_name: str
    success: bool
    output: Any = None
    error: str | None = None
    duration_ms: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class RunResult:
    run_id: str
    user_id: str
    session_id: str
    answer: str
    steps: int
    stop_reason: Literal[
        "completed", "max_steps", "parse_error", "model_error", "runtime_error"
    ]


@dataclass(slots=True)
class ToolContext:
    user_id: str
    session_id: str
    run_id: str
    session: SessionState

