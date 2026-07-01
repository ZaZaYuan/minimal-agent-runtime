"""The explicit Agent loop: decide, execute, observe and repeat."""

from __future__ import annotations

import json
import threading
from dataclasses import dataclass
from typing import Any
from uuid import uuid4

from .context import ContextManager
from .errors import DecisionParseError
from .llm import BaseLLM
from .models import RunResult, SessionState, ToolContext
from .parser import DecisionParser
from .storage import SessionStore
from .tools import ToolRegistry
from .tracing import NullTracer, Tracer


@dataclass(slots=True)
class RuntimeConfig:
    max_steps_per_run: int = 8
    parse_retries: int = 1
    model_retries: int = 1
    tool_timeout_seconds: float = 10.0

    def __post_init__(self) -> None:
        if self.max_steps_per_run < 1:
            raise ValueError("max_steps_per_run must be >= 1")
        if self.parse_retries < 0 or self.model_retries < 0:
            raise ValueError("retry counts cannot be negative")
        if self.tool_timeout_seconds <= 0:
            raise ValueError("tool_timeout_seconds must be > 0")


class AgentRuntime:
    def __init__(
        self,
        *,
        llm: BaseLLM,
        tools: ToolRegistry,
        sessions: SessionStore,
        context: ContextManager | None = None,
        parser: DecisionParser | None = None,
        tracer: Tracer | None = None,
        config: RuntimeConfig | None = None,
    ) -> None:
        self.llm = llm
        self.tools = tools
        self.sessions = sessions
        self.context = context or ContextManager()
        self.parser = parser or DecisionParser()
        self.tracer = tracer or NullTracer()
        self.config = config or RuntimeConfig()
        self._lock_guard = threading.Lock()
        self._session_locks: dict[tuple[str, str], threading.Lock] = {}

    def run(self, *, user_id: str, session_id: str, user_input: str) -> RunResult:
        if not user_id.strip():
            raise ValueError("user_id cannot be empty")
        if not session_id.strip():
            raise ValueError("session_id cannot be empty")
        if not user_input.strip():
            raise ValueError("user_input cannot be empty")

        lock = self._get_session_lock(user_id, session_id)
        with lock:
            return self._run_locked(
                user_id=user_id,
                session_id=session_id,
                user_input=user_input.strip(),
            )

    def _run_locked(
        self,
        *,
        user_id: str,
        session_id: str,
        user_input: str,
    ) -> RunResult:
        run_id = f"run_{uuid4().hex[:12]}"
        session = self.sessions.load_or_create(user_id, session_id)
        session.add_message("user", user_input)
        self.sessions.save(session)
        self.tracer.emit(
            "run_started",
            run_id=run_id,
            user_id=user_id,
            session_id=session_id,
            input_preview=user_input[:500],
        )

        for step in range(1, self.config.max_steps_per_run + 1):
            if self.context.maybe_compress(session):
                self.sessions.save(session)
                self.tracer.emit(
                    "context_compressed",
                    run_id=run_id,
                    session_id=session_id,
                    compression_count=session.compression_count,
                    retained_messages=len(session.messages),
                    summary_chars=len(session.summary),
                )

            messages = self.context.build(session, self.tools.schemas())
            try:
                raw_output = self._generate_with_retries(
                    run_id=run_id,
                    step=step,
                    messages=messages,
                )
            except Exception as exc:
                return self._finish_error(
                    session=session,
                    run_id=run_id,
                    steps=step,
                    stop_reason="model_error",
                    answer=f"模型调用失败：{exc}",
                    error=exc,
                )

            try:
                decision = self._parse_with_repair(
                    run_id=run_id,
                    step=step,
                    messages=messages,
                    raw_output=raw_output,
                )
            except DecisionParseError as exc:
                return self._finish_error(
                    session=session,
                    run_id=run_id,
                    steps=step,
                    stop_reason="parse_error",
                    answer="模型连续返回了无法解析的格式，请重试。",
                    error=exc,
                )

            if decision.kind == "final":
                answer = decision.answer or ""
                session.add_message("assistant", answer)
                self.sessions.save(session)
                self.tracer.emit(
                    "run_finished",
                    run_id=run_id,
                    session_id=session_id,
                    steps=step,
                    stop_reason="completed",
                    answer_preview=answer[:500],
                )
                return RunResult(
                    run_id=run_id,
                    user_id=user_id,
                    session_id=session_id,
                    answer=answer,
                    steps=step,
                    stop_reason="completed",
                )

            assert decision.tool_call is not None
            call = decision.tool_call
            session.add_message(
                "assistant",
                decision.to_message_content(),
                tool_call_id=call.call_id,
            )
            # Save the intent before a possibly side-effecting tool is executed.
            self.sessions.save(session)
            self.tracer.emit(
                "tool_call_started",
                run_id=run_id,
                session_id=session_id,
                step=step,
                call_id=call.call_id,
                tool_name=call.name,
                arguments=call.arguments,
                reason=decision.rationale,
            )

            result = self.tools.execute(
                call,
                ToolContext(
                    user_id=user_id,
                    session_id=session_id,
                    run_id=run_id,
                    session=session,
                ),
                timeout_seconds=self.config.tool_timeout_seconds,
            )
            result_content = json.dumps(
                result.to_dict(),
                ensure_ascii=False,
                default=str,
                separators=(",", ":"),
            )
            session.add_message(
                "tool",
                result_content,
                name=call.name,
                tool_call_id=call.call_id,
            )
            self.sessions.save(session)
            self.tracer.emit(
                "tool_call_finished",
                run_id=run_id,
                session_id=session_id,
                step=step,
                **result.to_dict(),
            )

        answer = (
            f"任务在 {self.config.max_steps_per_run} 个步骤后仍未完成，"
            "已触发最大步骤保护。"
        )
        session.add_message("assistant", answer)
        self.sessions.save(session)
        self.tracer.emit(
            "run_finished",
            run_id=run_id,
            session_id=session_id,
            steps=self.config.max_steps_per_run,
            stop_reason="max_steps",
        )
        return RunResult(
            run_id=run_id,
            user_id=user_id,
            session_id=session_id,
            answer=answer,
            steps=self.config.max_steps_per_run,
            stop_reason="max_steps",
        )

    def _generate_with_retries(
        self,
        *,
        run_id: str,
        step: int,
        messages: list[dict[str, str]],
    ) -> str:
        last_error: Exception | None = None
        for attempt in range(self.config.model_retries + 1):
            self.tracer.emit(
                "model_call_started",
                run_id=run_id,
                step=step,
                attempt=attempt + 1,
                context_messages=len(messages),
            )
            try:
                raw_output = self.llm.generate(messages, self.tools.schemas())
            except Exception as exc:
                last_error = exc
                self.tracer.emit(
                    "model_call_failed",
                    run_id=run_id,
                    step=step,
                    attempt=attempt + 1,
                    error=f"{type(exc).__name__}: {exc}",
                )
                continue
            self.tracer.emit(
                "model_call_finished",
                run_id=run_id,
                step=step,
                attempt=attempt + 1,
                output_preview=raw_output[:1000],
            )
            return raw_output
        assert last_error is not None
        raise last_error

    def _parse_with_repair(
        self,
        *,
        run_id: str,
        step: int,
        messages: list[dict[str, str]],
        raw_output: str,
    ):
        current_output = raw_output
        for attempt in range(self.config.parse_retries + 1):
            try:
                decision = self.parser.parse(current_output)
                self.tracer.emit(
                    "decision_parsed",
                    run_id=run_id,
                    step=step,
                    decision=decision.kind,
                    tool_name=(
                        decision.tool_call.name if decision.tool_call else None
                    ),
                )
                return decision
            except DecisionParseError as exc:
                self.tracer.emit(
                    "decision_parse_failed",
                    run_id=run_id,
                    step=step,
                    attempt=attempt + 1,
                    error=str(exc),
                    output_preview=current_output[:500],
                )
                if attempt >= self.config.parse_retries:
                    raise
                repair_messages = [
                    *messages,
                    {"role": "assistant", "content": current_output},
                    {
                        "role": "user",
                        "content": (
                            "Your previous response could not be parsed. Return exactly "
                            "one valid JSON object using one of the two required formats. "
                            f"Parser error: {exc}"
                        ),
                    },
                ]
                current_output = self._generate_with_retries(
                    run_id=run_id,
                    step=step,
                    messages=repair_messages,
                )
        raise AssertionError("unreachable")

    def _finish_error(
        self,
        *,
        session: SessionState,
        run_id: str,
        steps: int,
        stop_reason: Any,
        answer: str,
        error: Exception,
    ) -> RunResult:
        session.add_message("assistant", answer)
        self.sessions.save(session)
        self.tracer.emit(
            "run_finished",
            run_id=run_id,
            session_id=session.session_id,
            steps=steps,
            stop_reason=stop_reason,
            error=f"{type(error).__name__}: {error}",
        )
        return RunResult(
            run_id=run_id,
            user_id=session.user_id,
            session_id=session.session_id,
            answer=answer,
            steps=steps,
            stop_reason=stop_reason,
        )

    def _get_session_lock(self, user_id: str, session_id: str) -> threading.Lock:
        key = (user_id, session_id)
        with self._lock_guard:
            return self._session_locks.setdefault(key, threading.Lock())

