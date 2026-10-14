import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from console_agent.env import load_dotenv


class EnvTests(unittest.TestCase):
    def test_loads_dotenv_and_keeps_exported_values(self):
        with tempfile.TemporaryDirectory() as temporary:
            dotenv = Path(temporary) / ".env"
            dotenv.write_text(
                "# Local model settings\n"
                "export LM_STUDIO_MODEL=qwen/test-model\n"
                "LM_STUDIO_BASE_URL= http://127.0.0.1:1234/v1 \n",
                encoding="utf-8",
            )
            with patch.dict(os.environ, {"LM_STUDIO_MODEL": "from-shell"}, clear=True):
                load_dotenv(dotenv)
                self.assertEqual(os.environ["LM_STUDIO_MODEL"], "from-shell")
                self.assertEqual(os.environ["LM_STUDIO_BASE_URL"], "http://127.0.0.1:1234/v1")

    def test_missing_dotenv_is_allowed(self):
        with tempfile.TemporaryDirectory() as temporary:
            load_dotenv(Path(temporary) / ".env")
