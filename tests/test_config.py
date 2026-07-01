from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from mini_agent.config import load_env_file


class ConfigTests(unittest.TestCase):
    def test_loads_simple_env_file_without_overwriting_existing_values(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / ".env"
            path.write_text(
                "# comment\nNEW_VALUE=\"hello world\"\nEXISTING=new\n",
                encoding="utf-8",
            )
            with patch.dict(os.environ, {"EXISTING": "old"}, clear=True):
                load_env_file(path)
                self.assertEqual(os.environ["NEW_VALUE"], "hello world")
                self.assertEqual(os.environ["EXISTING"], "old")


if __name__ == "__main__":
    unittest.main()

