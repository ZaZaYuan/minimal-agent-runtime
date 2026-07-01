"""Interactive command-line entry point."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from uuid import uuid4

from .builtin_tools import build_default_registry
from .config import load_env_file
from .errors import ConfigurationError
from .llm import OpenAICompatibleLLM
from .runtime import AgentRuntime, RuntimeConfig
from .storage import SQLiteSessionStore
from .tracing import JsonlTracer


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Minimal Agent Runtime")
    parser.add_argument("--user", default="local-user", help="User identifier")
    parser.add_argument(
        "--session",
        default=None,
        help="Session/window identifier; generated when omitted",
    )
    parser.add_argument(
        "--db",
        default=".data/sessions.db",
        help="SQLite session database",
    )
    parser.add_argument(
        "--trace",
        default=".data/trace.jsonl",
        help="JSONL trace file",
    )
    parser.add_argument(
        "--max-steps",
        type=int,
        default=8,
        help="Maximum model/tool loop steps per user request",
    )
    parser.add_argument(
        "--once",
        default=None,
        metavar="TEXT",
        help="Process one input and exit instead of opening an interactive shell",
    )
    return parser


def main() -> int:
    args = build_parser().parse_args()
    load_env_file()
    session_id = args.session or f"session-{uuid4().hex[:8]}"
    try:
        llm = OpenAICompatibleLLM.from_env()
    except ConfigurationError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        print(
            "Set LLM_BASE_URL, LLM_MODEL and optionally LLM_API_KEY. "
            "An offline demo is available with: python -m mini_agent.demo",
            file=sys.stderr,
        )
        return 2

    runtime = AgentRuntime(
        llm=llm,
        tools=build_default_registry(),
        sessions=SQLiteSessionStore(Path(args.db)),
        tracer=JsonlTracer(Path(args.trace)),
        config=RuntimeConfig(max_steps_per_run=args.max_steps),
    )

    print(f"user={args.user} session={session_id}")
    if args.once is not None:
        result = runtime.run(
            user_id=args.user,
            session_id=session_id,
            user_input=args.once,
        )
        print(result.answer)
        return 0 if result.stop_reason == "completed" else 1

    print("输入 :quit 退出。使用相同 --user/--session 可恢复当前窗口。")
    while True:
        try:
            user_input = input("You> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if not user_input:
            continue
        if user_input in {":quit", ":exit"}:
            break
        result = runtime.run(
            user_id=args.user,
            session_id=session_id,
            user_input=user_input,
        )
        print(f"Agent> {result.answer}")
        if result.stop_reason != "completed":
            print(f"[stop_reason={result.stop_reason}]")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
