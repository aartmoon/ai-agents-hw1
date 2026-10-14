import json

from console_agent.llm.demo import FIX, call, reply
from tests.support import RuntimeCase, ScriptModel


class BudgetsTests(RuntimeCase):
    def test_each_budget_exhausted(self):
        cases = [
            ("model_requests", 0, reply()),
            ("tool_calls", 0, reply(call("r", "read_file", path="order.py"))),
            ("side_effects", 0, reply(call("w", "write_file", path="order.py", content=FIX))),
            ("result_bytes", 0, reply(call("r", "read_file", path="order.py"))),
        ]
        for key, value, response in cases:
            with self.subTest(key=key):
                runtime = self.runtime(ScriptModel(response), limits={key: value})
                runtime.run()
                self.assertEqual(runtime.state["status"], "budget_exceeded")
                self.assertEqual(runtime.state["spent"][key], 0)
                restored = self.reload(runtime)
                self.assertEqual(restored.state["spent"], runtime.state["spent"])

    def test_whole_batch_rejected_for_call_and_side_budget(self):
        for limits in ({"tool_calls": 1}, {"side_effects": 1}, {"result_bytes": 200}):
            with self.subTest(limits=limits):
                runtime = self.runtime(
                    ScriptModel(
                        reply(
                            call("w1", "write_file", path="one", content="1"),
                            call("w2", "write_file", path="two", content="2"),
                        )
                    ),
                    limits=limits,
                )
                runtime.run()
                self.assertEqual(runtime.state["status"], "budget_exceeded")
                self.assertFalse((self.workspace / "one").exists())
                self.assertFalse((self.workspace / "two").exists())
                self.assertEqual(runtime.state["spent"]["side_effects"], 0)

    def test_unknown_result_size_truncated_and_charged(self):
        (self.workspace / "large").write_text("я" * 5000)
        runtime = self.runtime(
            ScriptModel(reply(call("r", "read_file", path="large")), reply()),
            limits={"result_bytes": 256},
        )
        runtime.run()
        result = runtime.state["calls"]["r"]["result"]
        self.assertTrue(result["truncated"])
        self.assertLessEqual(runtime.state["spent"]["result_bytes"], 256)
        self.assertLessEqual(len(json.dumps(result, ensure_ascii=False).encode()), 256)
