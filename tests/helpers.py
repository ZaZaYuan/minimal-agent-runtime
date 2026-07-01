from __future__ import annotations

import json

from mini_agent.builtin_tools import build_default_registry
from mini_agent.context import ContextManager
from mini_agent.llm import ScriptedLLM
from mini_agent.runtime import AgentRuntime, RuntimeConfig
from mini_agent.storage import InMemorySessionStore
from mini_agent.tracing import MemoryTracer


def decision(payload: dict) -> str:
    return json.dumps(payload, ensure_ascii=False)


def final(answer: str) -> str:
    return decision({"type": "final", "answer": answer})


def tool_call(name: str, arguments: dict, reason: str = "需要调用工具") -> str:
    return decision(
        {
            "type": "tool_call",
            "reason": reason,
            "tool": {"name": name, "arguments": arguments},
        }
    )


def make_runtime(
    responses: list[str],
    *,
    max_steps: int = 8,
    parse_retries: int = 1,
    model_retries: int = 0,
    context: ContextManager | None = None,
):
    llm = ScriptedLLM(list(responses))
    sessions = InMemorySessionStore()
    tracer = MemoryTracer()
    runtime = AgentRuntime(
        llm=llm,
        tools=build_default_registry(),
        sessions=sessions,
        tracer=tracer,
        context=context,
        config=RuntimeConfig(
            max_steps_per_run=max_steps,
            parse_retries=parse_retries,
            model_retries=model_retries,
        ),
    )
    return runtime, llm, sessions, tracer

