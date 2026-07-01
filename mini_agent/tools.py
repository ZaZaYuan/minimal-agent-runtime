"""Tool registration, schema exposure, validation and bounded execution."""

from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeoutError
from dataclasses import dataclass
from typing import Any, Callable

from .errors import (
    SchemaValidationError,
    ToolNotFoundError,
    ToolRegistrationError,
)
from .models import ToolCall, ToolContext, ToolExecutionResult
from .schema import validate_json_schema

ToolHandler = Callable[[dict[str, Any], ToolContext], Any]


@dataclass(frozen=True, slots=True)
class ToolSpec:
    name: str
    description: str
    parameters: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "parameters": self.parameters,
        }


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, tuple[ToolSpec, ToolHandler]] = {}

    def register(self, spec: ToolSpec, handler: ToolHandler) -> None:
        if not spec.name or not spec.name.replace("_", "").isalnum():
            raise ToolRegistrationError(
                "tool name must contain only letters, numbers and underscores"
            )
        if spec.name in self._tools:
            raise ToolRegistrationError(f"tool {spec.name!r} is already registered")
        if not callable(handler):
            raise ToolRegistrationError(f"handler for {spec.name!r} is not callable")
        if spec.parameters.get("type") != "object":
            raise ToolRegistrationError(
                f"tool {spec.name!r} parameters must use an object schema"
            )
        self._tools[spec.name] = (spec, handler)

    def tool(
        self,
        *,
        name: str,
        description: str,
        parameters: dict[str, Any],
    ) -> Callable[[ToolHandler], ToolHandler]:
        """Decorator-based registration for user-defined tools."""

        def decorator(handler: ToolHandler) -> ToolHandler:
            self.register(
                ToolSpec(
                    name=name,
                    description=description,
                    parameters=parameters,
                ),
                handler,
            )
            return handler

        return decorator

    def schemas(self) -> list[dict[str, Any]]:
        return [
            self._tools[name][0].to_dict()
            for name in sorted(self._tools)
        ]

    def names(self) -> list[str]:
        return sorted(self._tools)

    def execute(
        self,
        call: ToolCall,
        context: ToolContext,
        *,
        timeout_seconds: float = 10.0,
    ) -> ToolExecutionResult:
        started = time.perf_counter()
        if call.name not in self._tools:
            return ToolExecutionResult(
                call_id=call.call_id,
                tool_name=call.name,
                success=False,
                error=str(ToolNotFoundError(f"unknown tool: {call.name}")),
                duration_ms=self._duration_ms(started),
            )

        spec, handler = self._tools[call.name]
        try:
            validate_json_schema(call.arguments, spec.parameters)
        except SchemaValidationError as exc:
            return ToolExecutionResult(
                call_id=call.call_id,
                tool_name=call.name,
                success=False,
                error=f"invalid arguments: {exc}",
                duration_ms=self._duration_ms(started),
            )

        executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="agent-tool")
        future = executor.submit(handler, call.arguments, context)
        try:
            output = future.result(timeout=timeout_seconds)
        except FutureTimeoutError:
            future.cancel()
            return ToolExecutionResult(
                call_id=call.call_id,
                tool_name=call.name,
                success=False,
                error=f"tool timed out after {timeout_seconds:g}s",
                duration_ms=self._duration_ms(started),
            )
        except Exception as exc:  # Tools are an explicit fault boundary.
            return ToolExecutionResult(
                call_id=call.call_id,
                tool_name=call.name,
                success=False,
                error=f"{type(exc).__name__}: {exc}",
                duration_ms=self._duration_ms(started),
            )
        finally:
            executor.shutdown(wait=False, cancel_futures=True)

        return ToolExecutionResult(
            call_id=call.call_id,
            tool_name=call.name,
            success=True,
            output=output,
            duration_ms=self._duration_ms(started),
        )

    @staticmethod
    def _duration_ms(started: float) -> float:
        return round((time.perf_counter() - started) * 1000, 3)

