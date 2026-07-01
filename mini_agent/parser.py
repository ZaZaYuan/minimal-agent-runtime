"""Parse model text into the runtime's two possible decisions."""

from __future__ import annotations

import json
from typing import Any

from .errors import DecisionParseError
from .models import AgentDecision, ToolCall


class DecisionParser:
    """Extract a JSON decision even when it is wrapped in Markdown prose."""

    def __init__(self, max_rationale_chars: int = 500) -> None:
        self.max_rationale_chars = max_rationale_chars

    def parse(self, raw_output: str) -> AgentDecision:
        payload = self._extract_object(raw_output)
        decision_type = payload.get("type")

        if decision_type == "final":
            answer = payload.get("answer")
            if not isinstance(answer, str) or not answer.strip():
                raise DecisionParseError("final decision requires a non-empty answer")
            return AgentDecision(kind="final", answer=answer.strip())

        if decision_type == "tool_call":
            tool = payload.get("tool")
            if not isinstance(tool, dict):
                raise DecisionParseError("tool_call decision requires a tool object")
            name = tool.get("name")
            arguments = tool.get("arguments")
            if not isinstance(name, str) or not name.strip():
                raise DecisionParseError("tool.name must be a non-empty string")
            if not isinstance(arguments, dict):
                raise DecisionParseError("tool.arguments must be a JSON object")

            reason = payload.get("reason", payload.get("thought", ""))
            if not isinstance(reason, str):
                reason = str(reason)
            reason = reason.strip()[: self.max_rationale_chars]
            call_id = tool.get("call_id")
            call = ToolCall(name=name.strip(), arguments=arguments)
            if isinstance(call_id, str) and call_id.strip():
                call.call_id = call_id.strip()[:100]
            return AgentDecision(
                kind="tool_call",
                rationale=reason,
                tool_call=call,
            )

        raise DecisionParseError(
            "decision type must be exactly 'tool_call' or 'final'"
        )

    @staticmethod
    def _extract_object(raw_output: str) -> dict[str, Any]:
        if not isinstance(raw_output, str) or not raw_output.strip():
            raise DecisionParseError("model returned an empty response")

        text = raw_output.strip()
        if text.startswith("```"):
            lines = text.splitlines()
            if lines and lines[0].startswith("```"):
                lines = lines[1:]
            if lines and lines[-1].strip() == "```":
                lines = lines[:-1]
            text = "\n".join(lines).strip()

        decoder = json.JSONDecoder()
        for index, character in enumerate(text):
            if character != "{":
                continue
            try:
                payload, _ = decoder.raw_decode(text[index:])
            except json.JSONDecodeError:
                continue
            if isinstance(payload, dict):
                return payload

        raise DecisionParseError("no valid JSON object found in model response")

