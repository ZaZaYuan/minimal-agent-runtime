from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from mini_agent.tracing import JsonlTracer, MemoryTracer


class TracingTests(unittest.TestCase):
    def test_memory_tracer_redacts_sensitive_fields(self) -> None:
        tracer = MemoryTracer()
        tracer.emit(
            "test",
            api_key="secret-value",
            nested={"token": "secret-token", "safe": "visible"},
        )
        event = tracer.events[0]
        self.assertEqual(event["api_key"], "[REDACTED]")
        self.assertEqual(event["nested"]["token"], "[REDACTED]")
        self.assertEqual(event["nested"]["safe"], "visible")

    def test_jsonl_tracer_writes_one_json_object_per_line(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "trace.jsonl"
            tracer = JsonlTracer(path)
            tracer.emit("one", run_id="r1")
            tracer.emit("two", run_id="r1")
            records = [
                json.loads(line)
                for line in path.read_text(encoding="utf-8").splitlines()
            ]
            self.assertEqual([record["event"] for record in records], ["one", "two"])


if __name__ == "__main__":
    unittest.main()

