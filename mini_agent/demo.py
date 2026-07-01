"""Offline multi-tool demonstration with no API key or network."""

from __future__ import annotations

import json

from .builtin_tools import build_default_registry
from .llm import ScriptedLLM
from .runtime import AgentRuntime
from .storage import InMemorySessionStore
from .tracing import MemoryTracer


def _json(payload: dict) -> str:
    return json.dumps(payload, ensure_ascii=False)


def main() -> None:
    llm = ScriptedLLM(
        [
            _json(
                {
                    "type": "tool_call",
                    "reason": "先查询上海天气",
                    "tool": {"name": "weather", "arguments": {"city": "上海"}},
                }
            ),
            _json(
                {
                    "type": "tool_call",
                    "reason": "根据天气添加待办",
                    "tool": {
                        "name": "todo",
                        "arguments": {"action": "add", "text": "出门带伞"},
                    },
                }
            ),
            _json(
                {
                    "type": "final",
                    "answer": "上海今天有小雨，已将“出门带伞”加入当前窗口的待办。",
                }
            ),
            _json(
                {
                    "type": "final",
                    "answer": "刚才查询到上海今天有小雨，建议带伞。",
                }
            ),
        ]
    )
    tracer = MemoryTracer()
    sessions = InMemorySessionStore()
    runtime = AgentRuntime(
        llm=llm,
        tools=build_default_registry(),
        sessions=sessions,
        tracer=tracer,
    )

    first = runtime.run(
        user_id="user-a",
        session_id="window-1",
        user_input="查一下上海天气，并根据天气帮我记一条待办",
    )
    print(f"User: 查一下上海天气，并根据天气帮我记一条待办")
    print(f"Agent: {first.answer}")

    follow_up = runtime.run(
        user_id="user-a",
        session_id="window-1",
        user_input="刚才天气怎么样？",
    )
    print("User: 刚才天气怎么样？")
    print(f"Agent: {follow_up.answer}")
    print(
        f"\nsteps={first.steps}, trace_events={len(tracer.events)}, "
        f"model_calls={len(llm.requests)}"
    )


if __name__ == "__main__":
    main()

