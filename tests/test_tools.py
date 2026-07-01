from __future__ import annotations

import time
import unittest

from mini_agent.builtin_tools import build_default_registry
from mini_agent.errors import ToolRegistrationError
from mini_agent.models import SessionState, ToolCall, ToolContext
from mini_agent.tools import ToolRegistry, ToolSpec


def context(session_id: str = "s1") -> ToolContext:
    return ToolContext(
        user_id="u1",
        session_id=session_id,
        run_id="run-test",
        session=SessionState(user_id="u1", session_id=session_id),
    )


class ToolRegistryTests(unittest.TestCase):
    def test_default_registry_exposes_four_schemas(self) -> None:
        registry = build_default_registry()
        self.assertEqual(
            registry.names(), ["calculator", "search", "todo", "weather"]
        )
        self.assertTrue(
            all(schema["parameters"]["type"] == "object" for schema in registry.schemas())
        )

    def test_duplicate_registration_is_rejected(self) -> None:
        registry = ToolRegistry()
        spec = ToolSpec("echo", "Echo", {"type": "object"})
        registry.register(spec, lambda args, ctx: args)
        with self.assertRaises(ToolRegistrationError):
            registry.register(spec, lambda args, ctx: args)

    def test_decorator_registration(self) -> None:
        registry = ToolRegistry()

        @registry.tool(
            name="echo",
            description="Echo input",
            parameters={
                "type": "object",
                "properties": {"text": {"type": "string"}},
                "required": ["text"],
            },
        )
        def echo(arguments, tool_context):
            del tool_context
            return arguments["text"]

        result = registry.execute(
            ToolCall(name="echo", arguments={"text": "hello"}), context()
        )
        self.assertTrue(result.success)
        self.assertEqual(result.output, "hello")

    def test_unknown_tool_returns_structured_error(self) -> None:
        result = build_default_registry().execute(
            ToolCall(name="missing", arguments={}), context()
        )
        self.assertFalse(result.success)
        self.assertIn("unknown tool", result.error)

    def test_invalid_arguments_return_structured_error(self) -> None:
        result = build_default_registry().execute(
            ToolCall(name="calculator", arguments={"expression": 123}), context()
        )
        self.assertFalse(result.success)
        self.assertIn("invalid arguments", result.error)

    def test_handler_exception_is_contained(self) -> None:
        registry = ToolRegistry()
        registry.register(
            ToolSpec("broken", "Always fails", {"type": "object"}),
            lambda args, ctx: 1 / 0,
        )
        result = registry.execute(
            ToolCall(name="broken", arguments={}), context()
        )
        self.assertFalse(result.success)
        self.assertIn("ZeroDivisionError", result.error)

    def test_timeout_is_contained(self) -> None:
        registry = ToolRegistry()

        def slow(arguments, tool_context):
            del arguments, tool_context
            time.sleep(0.05)
            return "late"

        registry.register(
            ToolSpec("slow", "Sleeps", {"type": "object"}), slow
        )
        result = registry.execute(
            ToolCall(name="slow", arguments={}),
            context(),
            timeout_seconds=0.005,
        )
        self.assertFalse(result.success)
        self.assertIn("timed out", result.error)


class BuiltinToolTests(unittest.TestCase):
    def setUp(self) -> None:
        self.registry = build_default_registry()
        self.context = context()

    def execute(self, name: str, arguments: dict):
        return self.registry.execute(
            ToolCall(name=name, arguments=arguments), self.context
        )

    def test_calculator(self) -> None:
        result = self.execute("calculator", {"expression": "23 * 19"})
        self.assertTrue(result.success)
        self.assertEqual(result.output["result"], 437)

    def test_calculator_does_not_execute_python(self) -> None:
        result = self.execute(
            "calculator", {"expression": "__import__('os').getcwd()"}
        )
        self.assertFalse(result.success)
        self.assertIn("unsupported expression", result.error)

    def test_search_is_deterministic(self) -> None:
        result = self.execute("search", {"query": "Agent Runtime", "limit": 2})
        self.assertTrue(result.success)
        self.assertGreaterEqual(result.output["count"], 1)
        self.assertEqual(result.output["results"][0]["title"], "Agent Runtime")

    def test_weather(self) -> None:
        result = self.execute("weather", {"city": "上海", "date": "2026-06-29"})
        self.assertTrue(result.success)
        self.assertEqual(result.output["condition"], "小雨")
        self.assertEqual(result.output["date"], "2026-06-29")

    def test_todo_mutates_only_current_session_state(self) -> None:
        added = self.execute("todo", {"action": "add", "text": "带伞"})
        self.assertTrue(added.success)
        listed = self.execute("todo", {"action": "list"})
        self.assertEqual(listed.output["total"], 1)
        self.assertEqual(listed.output["todos"][0]["text"], "带伞")

        other_context = context("s2")
        other = self.registry.execute(
            ToolCall(name="todo", arguments={"action": "list"}),
            other_context,
        )
        self.assertEqual(other.output["total"], 0)


if __name__ == "__main__":
    unittest.main()

