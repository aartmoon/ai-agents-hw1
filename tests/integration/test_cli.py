import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from console_agent.cli.main import main
from prepare_demo import prepare_demo

PROJECT = Path(__file__).resolve().parents[2]


class CliTests(unittest.TestCase):
    def test_demo_all_commands_without_api(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            workspace = prepare_demo(root / "copies")
            second = prepare_demo(root / "copies")
            self.assertNotEqual(workspace, second)
            self.assertEqual(
                (second / "order.py").read_bytes(), (PROJECT / "workspace/order.py").read_bytes()
            )
            before = (workspace / "order.py").read_bytes()
            prefix = ["--store", str(root / "runs")]
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(
                    main(
                        prefix
                        + [
                            "start",
                            "Исправь стоимость",
                            "--workspace",
                            str(workspace),
                            "--policy",
                            str(PROJECT / "policy.json"),
                            "--mode",
                            "auto",
                            "--plan",
                            "--demo",
                        ]
                    ),
                    0,
                )
            state_file = next((root / "runs").glob("*.json"))
            state = json.loads(state_file.read_text())
            run_id = state["run_id"]
            self.assertEqual(state["status"], "waiting_plan")
            self.assertEqual(before, (workspace / "order.py").read_bytes())
            for command in (
                ["status", run_id],
                ["decide", run_id, "--approve"],
                ["tasks", run_id],
                ["resume", run_id],
            ):
                with contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(main(prefix + command), 0)
            state = json.loads(state_file.read_text())
            self.assertEqual(state["status"], "completed")
            self.assertNotIn("API_KEY", state_file.read_text())
            self.assertNotEqual(before, (workspace / "order.py").read_bytes())
            self.assertEqual(
                (workspace / "test_order.py").read_bytes(),
                (PROJECT / "workspace/test_order.py").read_bytes(),
            )
