from __future__ import annotations

import unittest

from mini_agent.errors import DecisionParseError, SchemaValidationError
from mini_agent.parser import DecisionParser
from mini_agent.schema import validate_json_schema


class DecisionParserTests(unittest.TestCase):
    def setUp(self) -> None:
        self.parser = DecisionParser()

    def test_parses_final_answer(self) -> None:
        decision = self.parser.parse('{"type":"final","answer":"完成"}')
        self.assertEqual(decision.kind, "final")
        self.assertEqual(decision.answer, "完成")

    def test_extracts_tool_call_from_markdown_fence(self) -> None:
        raw = """```json
{"type":"tool_call","reason":"计算","tool":{"name":"calculator","arguments":{"expression":"2+3"}}}
```"""
        decision = self.parser.parse(raw)
        self.assertEqual(decision.kind, "tool_call")
        self.assertEqual(decision.tool_call.name, "calculator")
        self.assertEqual(decision.tool_call.arguments, {"expression": "2+3"})

    def test_extracts_json_after_short_prose(self) -> None:
        decision = self.parser.parse(
            'Here is the decision: {"type":"final","answer":"ok"}'
        )
        self.assertEqual(decision.answer, "ok")

    def test_rejects_missing_answer(self) -> None:
        with self.assertRaises(DecisionParseError):
            self.parser.parse('{"type":"final","answer":""}')

    def test_rejects_non_object_arguments(self) -> None:
        with self.assertRaises(DecisionParseError):
            self.parser.parse(
                '{"type":"tool_call","tool":{"name":"search","arguments":"x"}}'
            )

    def test_rejects_non_json(self) -> None:
        with self.assertRaises(DecisionParseError):
            self.parser.parse("I think a tool is needed.")


class SchemaValidatorTests(unittest.TestCase):
    def setUp(self) -> None:
        self.schema = {
            "type": "object",
            "properties": {
                "query": {"type": "string", "minLength": 1},
                "limit": {"type": "integer", "minimum": 1, "maximum": 5},
            },
            "required": ["query"],
            "additionalProperties": False,
        }

    def test_accepts_valid_object(self) -> None:
        validate_json_schema({"query": "agent", "limit": 3}, self.schema)

    def test_rejects_missing_required_property(self) -> None:
        with self.assertRaisesRegex(SchemaValidationError, "query is required"):
            validate_json_schema({"limit": 1}, self.schema)

    def test_rejects_wrong_type(self) -> None:
        with self.assertRaisesRegex(SchemaValidationError, "must be integer"):
            validate_json_schema({"query": "agent", "limit": "3"}, self.schema)

    def test_rejects_extra_property(self) -> None:
        with self.assertRaisesRegex(SchemaValidationError, "unknown fields"):
            validate_json_schema({"query": "agent", "extra": True}, self.schema)


if __name__ == "__main__":
    unittest.main()

