"""LLM adapters.

The production adapter speaks the widely supported OpenAI-compatible Chat
Completions wire format using only urllib. ScriptedLLM is deterministic and is
used by tests and the offline demo.
"""

from __future__ import annotations

import json
import os
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from .errors import ConfigurationError


class BaseLLM(ABC):
    @abstractmethod
    def generate(
        self,
        messages: list[dict[str, str]],
        tools: list[dict[str, Any]],
    ) -> str:
        """Return the model's raw text response."""


class OpenAICompatibleLLM(BaseLLM):
    def __init__(
        self,
        *,
        base_url: str,
        model: str,
        api_key: str = "",
        timeout_seconds: float = 60.0,
    ) -> None:
        if not base_url.strip():
            raise ConfigurationError("LLM_BASE_URL cannot be empty")
        if not model.strip():
            raise ConfigurationError("LLM_MODEL cannot be empty")
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.api_key = api_key
        self.timeout_seconds = timeout_seconds

    @classmethod
    def from_env(cls) -> "OpenAICompatibleLLM":
        base_url = os.getenv("LLM_BASE_URL", "https://api.openai.com/v1")
        model = os.getenv("LLM_MODEL", "")
        api_key = os.getenv("LLM_API_KEY", "")
        timeout = float(os.getenv("LLM_TIMEOUT_SECONDS", "60"))
        if not model:
            raise ConfigurationError(
                "Please set LLM_MODEL. See .env.example for configuration."
            )
        return cls(
            base_url=base_url,
            model=model,
            api_key=api_key,
            timeout_seconds=timeout,
        )

    def generate(
        self,
        messages: list[dict[str, str]],
        tools: list[dict[str, Any]],
    ) -> str:
        del tools  # Tool schemas are already embedded in the system context.
        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": 0,
        }
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"

        request = Request(
            f"{self.base_url}/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        try:
            with urlopen(request, timeout=self.timeout_seconds) as response:
                body = json.loads(response.read().decode("utf-8"))
        except HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:1000]
            raise RuntimeError(f"LLM HTTP {exc.code}: {detail}") from exc
        except URLError as exc:
            raise RuntimeError(f"LLM connection failed: {exc.reason}") from exc
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise RuntimeError("LLM returned a non-JSON HTTP response") from exc

        try:
            content = body["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise RuntimeError("LLM response has no choices[0].message.content") from exc

        if isinstance(content, str):
            return content
        if isinstance(content, list):
            text_parts = [
                item.get("text", "")
                for item in content
                if isinstance(item, dict) and item.get("type") == "text"
            ]
            if text_parts:
                return "".join(text_parts)
        raise RuntimeError("LLM response content is not text")


@dataclass
class ScriptedLLM(BaseLLM):
    """Deterministic LLM double for unit tests and demonstrations."""

    responses: list[str]
    requests: list[dict[str, Any]] = field(default_factory=list)

    def generate(
        self,
        messages: list[dict[str, str]],
        tools: list[dict[str, Any]],
    ) -> str:
        self.requests.append({"messages": messages, "tools": tools})
        if not self.responses:
            raise RuntimeError("ScriptedLLM has no response left")
        return self.responses.pop(0)

