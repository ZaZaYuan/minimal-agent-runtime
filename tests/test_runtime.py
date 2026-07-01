from __future__ import annotations

import json
import unittest

from tests.helpers import final, make_runtime, tool_call


class RuntimeTests(unittest.TestCase):
    def test_direct_answer_does_not_call_tool(self) -> None:
        runtime, llm, sessions, tracer = make_runtime([final("你好！")])
        result = runtime.run(user_id="u", session_id="s", user_input="你好")

        self.assertEqual(result.stop_reason, "completed")
        self.assertEqual(result.steps, 1)
        self.assertEqual(result.answer, "你好！")
        self.assertEqual(len(llm.requests), 1)
        self.assertFalse(
            any(event["event"] == "tool_call_started" for event in tracer.events)
        )
        self.assertEqual(len(sessions.load("u", "s").messages), 2)

    def test_calculator_tool_then_final(self) -> None:
        runtime, _, sessions, tracer = make_runtime(
            [
                tool_call("calculator", {"expression": "23 * 19"}),
                final("23 × 19 = 437"),
            ]
        )
        result = runtime.run(
            user_id="u", session_id="math", user_input="23乘19等于多少？"
        )

        self.assertEqual(result.answer, "23 × 19 = 437")
        self.assertEqual(result.steps, 2)
        session = sessions.load("u", "math")
        tool_messages = [message for message in session.messages if message.role == "tool"]
        payload = json.loads(tool_messages[0].content)
        self.assertEqual(payload["output"]["result"], 437)
        self.assertTrue(
            any(event["event"] == "tool_call_finished" for event in tracer.events)
        )

    def test_weather_then_todo_multi_tool_loop(self) -> None:
        runtime, _, sessions, _ = make_runtime(
            [
                tool_call("weather", {"city": "上海"}, "先查天气"),
                tool_call(
                    "todo",
                    {"action": "add", "text": "出门带伞"},
                    "天气有雨，添加待办",
                ),
                final("上海有小雨，已添加带伞待办。"),
            ]
        )
        result = runtime.run(
            user_id="user-a",
            session_id="window-1",
            user_input="查上海天气并记一条待办",
        )

        self.assertEqual(result.steps, 3)
        session = sessions.load("user-a", "window-1")
        self.assertEqual(session.tool_state["todos"][0]["text"], "出门带伞")
        self.assertEqual(
            [message.name for message in session.messages if message.role == "tool"],
            ["weather", "todo"],
        )

    def test_follow_up_receives_prior_tool_result_and_state(self) -> None:
        runtime, llm, _, _ = make_runtime(
            [
                tool_call("weather", {"city": "上海"}),
                final("上海有小雨。"),
                final("刚才查到上海有小雨。"),
            ]
        )
        runtime.run(user_id="u", session_id="s", user_input="查上海天气")
        follow_up = runtime.run(
            user_id="u", session_id="s", user_input="刚才天气怎么样？"
        )

        self.assertEqual(follow_up.answer, "刚才查到上海有小雨。")
        final_request = llm.requests[-1]["messages"]
        combined = "\n".join(message["content"] for message in final_request)
        self.assertIn("刚才天气怎么样", combined)
        self.assertIn('"condition":"小雨"', combined)

    def test_follow_up_can_call_tool_using_prior_context(self) -> None:
        runtime, llm, sessions, _ = make_runtime(
            [
                tool_call("weather", {"city": "上海"}),
                final("上海有小雨。"),
                tool_call("todo", {"action": "add", "text": "出门带伞"}),
                final("已根据刚才的天气添加带伞待办。"),
            ]
        )
        runtime.run(user_id="u", session_id="s", user_input="查上海天气")
        follow_up = runtime.run(
            user_id="u",
            session_id="s",
            user_input="根据刚才的天气帮我记一条待办",
        )

        self.assertEqual(follow_up.steps, 2)
        self.assertEqual(
            sessions.load("u", "s").tool_state["todos"][0]["text"],
            "出门带伞",
        )
        second_turn_first_request = llm.requests[2]["messages"]
        combined = "\n".join(
            message["content"] for message in second_turn_first_request
        )
        self.assertIn('"condition":"小雨"', combined)
        self.assertIn("根据刚才的天气", combined)

    def test_same_user_two_sessions_are_isolated_and_resumable(self) -> None:
        runtime, _, sessions, _ = make_runtime(
            [
                tool_call("todo", {"action": "add", "text": "窗口一待办"}),
                final("窗口一已记录"),
                tool_call("todo", {"action": "add", "text": "窗口二待办"}),
                final("窗口二已记录"),
                final("窗口一仍然只有自己的待办"),
            ]
        )
        runtime.run(user_id="user-a", session_id="window-1", user_input="记待办一")
        runtime.run(user_id="user-a", session_id="window-2", user_input="记待办二")
        resumed = runtime.run(
            user_id="user-a", session_id="window-1", user_input="继续窗口一"
        )

        first = sessions.load("user-a", "window-1")
        second = sessions.load("user-a", "window-2")
        self.assertEqual(resumed.answer, "窗口一仍然只有自己的待办")
        self.assertEqual(first.tool_state["todos"][0]["text"], "窗口一待办")
        self.assertEqual(second.tool_state["todos"][0]["text"], "窗口二待办")
        self.assertNotIn(
            "窗口二待办",
            "\n".join(message.content for message in first.messages),
        )

    def test_parse_failure_is_repaired_once(self) -> None:
        runtime, llm, _, tracer = make_runtime(
            ["I refuse to emit JSON", final("修复成功")],
            parse_retries=1,
        )
        result = runtime.run(user_id="u", session_id="s", user_input="hello")

        self.assertEqual(result.stop_reason, "completed")
        self.assertEqual(result.answer, "修复成功")
        self.assertEqual(len(llm.requests), 2)
        self.assertTrue(
            any(event["event"] == "decision_parse_failed" for event in tracer.events)
        )

    def test_parse_failure_stops_safely(self) -> None:
        runtime, _, _, _ = make_runtime(
            ["not json"],
            parse_retries=0,
        )
        result = runtime.run(user_id="u", session_id="s", user_input="hello")
        self.assertEqual(result.stop_reason, "parse_error")
        self.assertIn("无法解析", result.answer)

    def test_unknown_tool_error_is_returned_to_model(self) -> None:
        runtime, llm, sessions, _ = make_runtime(
            [
                tool_call("nonexistent", {}),
                final("该工具不存在，无法执行。"),
            ]
        )
        result = runtime.run(user_id="u", session_id="s", user_input="do it")

        self.assertEqual(result.stop_reason, "completed")
        tool_message = next(
            message
            for message in sessions.load("u", "s").messages
            if message.role == "tool"
        )
        self.assertIn("unknown tool", tool_message.content)
        self.assertIn("unknown tool", str(llm.requests[-1]["messages"]))

    def test_invalid_arguments_do_not_crash_runtime(self) -> None:
        runtime, _, sessions, _ = make_runtime(
            [
                tool_call("calculator", {"expression": 123}),
                final("计算参数不合法。"),
            ]
        )
        result = runtime.run(user_id="u", session_id="s", user_input="calculate")
        self.assertEqual(result.stop_reason, "completed")
        tool_message = next(
            message
            for message in sessions.load("u", "s").messages
            if message.role == "tool"
        )
        self.assertIn("invalid arguments", tool_message.content)

    def test_max_steps_stops_infinite_tool_loop(self) -> None:
        runtime, _, _, _ = make_runtime(
            [
                tool_call("search", {"query": "Agent"}),
                tool_call("search", {"query": "Agent"}),
            ],
            max_steps=2,
        )
        result = runtime.run(user_id="u", session_id="s", user_input="keep searching")
        self.assertEqual(result.stop_reason, "max_steps")
        self.assertEqual(result.steps, 2)
        self.assertIn("最大步骤", result.answer)

    def test_model_failure_is_retried(self) -> None:
        class FlakyLLM:
            def __init__(self):
                self.calls = 0

            def generate(self, messages, tools):
                del messages, tools
                self.calls += 1
                if self.calls == 1:
                    raise RuntimeError("temporary")
                return final("recovered")

        from mini_agent.builtin_tools import build_default_registry
        from mini_agent.runtime import AgentRuntime, RuntimeConfig
        from mini_agent.storage import InMemorySessionStore

        llm = FlakyLLM()
        runtime = AgentRuntime(
            llm=llm,
            tools=build_default_registry(),
            sessions=InMemorySessionStore(),
            config=RuntimeConfig(model_retries=1),
        )
        result = runtime.run(user_id="u", session_id="s", user_input="hello")
        self.assertEqual(result.answer, "recovered")
        self.assertEqual(llm.calls, 2)


if __name__ == "__main__":
    unittest.main()
