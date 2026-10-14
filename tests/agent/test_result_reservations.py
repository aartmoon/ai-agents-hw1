import json

from console_agent.llm.demo import call, reply
from tests.support import RuntimeCase, ScriptModel


class ResultReservationTests(RuntimeCase):
    def test_schema_error_preserves_remaining_batch_budget(self):
        runtime = self.runtime(
            ScriptModel(
                reply(
                    call("first", "write_file", path="first.txt", content="1"),
                    call("bad", "read_file", **{"path": "order.py", "x" * 2000: True}),
                    call("last", "write_file", path="last.txt", content="2"),
                ),
                reply(),
            ),
            limits={"result_bytes": 512},
        )
        runtime.run()
        self.assertEqual(runtime.state["status"], "completed")
        self.assertEqual((self.workspace / "first.txt").read_text(), "1")
        self.assertEqual((self.workspace / "last.txt").read_text(), "2")
        self.assertFalse(runtime.state["calls"]["bad"]["result"]["ok"])
        self.assertTrue(runtime.state["calls"]["bad"]["result"]["truncated"])
        self.assertLessEqual(runtime.state["spent"]["result_bytes"], 512)

    def test_rejection_after_resume_preserves_remaining_batch_budget(self):
        runtime = self.runtime(
            ScriptModel(
                reply(
                    call("delete", "delete_file", path="order.py"),
                    call("write", "write_file", path="last.txt", content="2"),
                )
            ),
            limits={"result_bytes": 256},
        )
        runtime.run()
        self.assertEqual(runtime.state["status"], "waiting_action")
        runtime = self.reload(runtime, ScriptModel(reply()))
        runtime.decide(False, "отказ " * 1000)
        runtime.run()
        self.assertEqual(runtime.state["status"], "completed")
        self.assertTrue((self.workspace / "order.py").exists())
        self.assertEqual((self.workspace / "last.txt").read_text(), "2")
        self.assertTrue(runtime.state["calls"]["delete"]["result"]["truncated"])
        restored = self.reload(runtime)
        self.assertEqual(restored.state["spent"], runtime.state["spent"])
        self.assertLessEqual(restored.state["spent"]["result_bytes"], 256)

    def test_cached_result_preserves_remaining_batch_budget(self):
        (self.workspace / "large.txt").write_text("x" * 350)
        read = call("read", "read_file", path="large.txt")
        runtime = self.runtime(
            ScriptModel(
                reply(read),
                reply(read, call("write", "write_file", path="last.txt", content="2")),
                reply(),
            ),
            limits={"result_bytes": 800},
        )
        runtime.run()
        self.assertEqual(runtime.state["status"], "completed")
        self.assertEqual((self.workspace / "last.txt").read_text(), "2")
        self.assertEqual(len(runtime.state["calls"]["read"]["attempts"]), 1)
        messages = [
            m
            for m in runtime.state["messages"]
            if m["role"] == "tool" and m["tool_call_id"] == "read"
        ]
        self.assertFalse(json.loads(messages[0]["content"])["truncated"])
        self.assertTrue(json.loads(messages[1]["content"])["truncated"])
        self.assertLessEqual(runtime.state["spent"]["result_bytes"], 800)
