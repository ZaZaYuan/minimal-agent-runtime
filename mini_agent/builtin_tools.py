"""Four small tools covering pure, external-like and stateful behavior."""

from __future__ import annotations

import ast
import math
import operator
from datetime import date
from typing import Any
from uuid import uuid4

from .models import ToolContext
from .tools import ToolRegistry, ToolSpec


def build_default_registry() -> ToolRegistry:
    registry = ToolRegistry()
    registry.register(
        ToolSpec(
            name="calculator",
            description=(
                "Safely evaluate a numeric arithmetic expression. Supports +, -, *, /, "
                "//, %, ** and parentheses. Use this instead of mental arithmetic."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "expression": {
                        "type": "string",
                        "minLength": 1,
                        "maxLength": 200,
                    }
                },
                "required": ["expression"],
                "additionalProperties": False,
            },
        ),
        calculator,
    )
    registry.register(
        ToolSpec(
            name="search",
            description=(
                "Search a small deterministic mock knowledge base. Useful for "
                "demonstrating retrieval without depending on the public internet."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "minLength": 1,
                        "maxLength": 200,
                    },
                    "limit": {
                        "type": "integer",
                        "minimum": 1,
                        "maximum": 5,
                    },
                },
                "required": ["query"],
                "additionalProperties": False,
            },
        ),
        search,
    )
    registry.register(
        ToolSpec(
            name="weather",
            description=(
                "Get mock weather for a supported Chinese city. The result is "
                "deterministic and intended for Agent loop demonstrations."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "city": {
                        "type": "string",
                        "minLength": 1,
                        "maxLength": 50,
                    },
                    "date": {
                        "type": "string",
                        "maxLength": 20,
                    },
                },
                "required": ["city"],
                "additionalProperties": False,
            },
        ),
        weather,
    )
    registry.register(
        ToolSpec(
            name="todo",
            description=(
                "Manage the current session's todo list. Actions: add requires text; "
                "list needs no extra field; complete requires todo_id."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "action": {
                        "type": "string",
                        "enum": ["add", "list", "complete"],
                    },
                    "text": {
                        "type": "string",
                        "minLength": 1,
                        "maxLength": 500,
                    },
                    "todo_id": {
                        "type": "string",
                        "minLength": 1,
                        "maxLength": 50,
                    },
                },
                "required": ["action"],
                "additionalProperties": False,
            },
        ),
        todo,
    )
    return registry


_BINARY_OPERATORS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}
_UNARY_OPERATORS = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}


def calculator(arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
    del context
    expression = arguments["expression"]
    try:
        tree = ast.parse(expression, mode="eval")
    except SyntaxError as exc:
        raise ValueError("invalid arithmetic expression") from exc
    value = _evaluate_node(tree.body)
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        raise ValueError("expression did not produce a number")
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError("result is not finite")
    if abs(value) > 1e100:
        raise ValueError("result magnitude is too large")
    return {"expression": expression, "result": value}


def _evaluate_node(node: ast.AST) -> int | float:
    if isinstance(node, ast.Constant):
        if isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
            return node.value
        raise ValueError("only numeric constants are allowed")

    if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY_OPERATORS:
        return _UNARY_OPERATORS[type(node.op)](_evaluate_node(node.operand))

    if isinstance(node, ast.BinOp) and type(node.op) in _BINARY_OPERATORS:
        left = _evaluate_node(node.left)
        right = _evaluate_node(node.right)
        if isinstance(node.op, ast.Pow) and abs(right) > 100:
            raise ValueError("exponent is too large")
        return _BINARY_OPERATORS[type(node.op)](left, right)

    raise ValueError(f"unsupported expression element: {type(node).__name__}")


_SEARCH_DOCUMENTS = [
    {
        "title": "Agent Runtime",
        "content": "Agent Runtime 负责模型决策、工具执行、状态更新与循环终止。",
        "url": "mock://agent-runtime",
    },
    {
        "title": "Session 隔离",
        "content": "Session 应由 user_id 与 session_id 联合标识，窗口之间不能共享对话历史。",
        "url": "mock://session-isolation",
    },
    {
        "title": "Context 压缩",
        "content": "常见策略是保留滚动摘要、最近消息和权威结构化状态。",
        "url": "mock://context-compression",
    },
    {
        "title": "工具安全",
        "content": "执行工具前应校验名称、参数 Schema、权限、超时和副作用。",
        "url": "mock://tool-safety",
    },
    {
        "title": "Agent 测试",
        "content": "使用可脚本化 Fake LLM 可以确定性测试多步工具调用与异常路径。",
        "url": "mock://agent-testing",
    },
]


def search(arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
    del context
    query = arguments["query"].strip().lower()
    limit = arguments.get("limit", 3)
    query_tokens = [token for token in query.replace("，", " ").split() if token]

    scored: list[tuple[int, dict[str, str]]] = []
    for document in _SEARCH_DOCUMENTS:
        haystack = f"{document['title']} {document['content']}".lower()
        score = sum(1 for token in query_tokens if token in haystack)
        if query in haystack:
            score += 2
        if score:
            scored.append((score, document))

    scored.sort(key=lambda item: (-item[0], item[1]["title"]))
    results = [document for _, document in scored[:limit]]
    return {"query": arguments["query"], "results": results, "count": len(results)}


_WEATHER = {
    "上海": {"condition": "小雨", "temperature_c": 24, "advice": "建议带伞"},
    "北京": {"condition": "晴", "temperature_c": 29, "advice": "注意防晒"},
    "深圳": {"condition": "雷阵雨", "temperature_c": 30, "advice": "减少户外活动"},
    "广州": {"condition": "多云", "temperature_c": 31, "advice": "注意补水"},
    "杭州": {"condition": "阴", "temperature_c": 26, "advice": "适合出行"},
}


def weather(arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
    del context
    city = arguments["city"].strip()
    target_date = arguments.get("date") or date.today().isoformat()
    forecast = _WEATHER.get(city)
    if forecast is None:
        return {
            "city": city,
            "date": target_date,
            "available": False,
            "message": f"Mock 数据暂不包含{city}",
        }
    return {
        "city": city,
        "date": target_date,
        "available": True,
        **forecast,
        "source": "mock-weather",
    }


def todo(arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
    action = arguments["action"]
    todos = context.session.tool_state.setdefault("todos", [])

    if action == "add":
        text = arguments.get("text", "").strip()
        if not text:
            raise ValueError("text is required when action='add'")
        item = {
            "id": f"todo_{uuid4().hex[:8]}",
            "text": text,
            "completed": False,
        }
        todos.append(item)
        return {"action": "added", "todo": item, "total": len(todos)}

    if action == "list":
        return {"action": "listed", "todos": todos, "total": len(todos)}

    if action == "complete":
        todo_id = arguments.get("todo_id", "").strip()
        if not todo_id:
            raise ValueError("todo_id is required when action='complete'")
        for item in todos:
            if item["id"] == todo_id:
                item["completed"] = True
                return {"action": "completed", "todo": item}
        raise ValueError(f"todo {todo_id!r} was not found")

    raise ValueError(f"unsupported todo action: {action}")

