from console_agent.llm.demo import FIX, call, reply
from console_agent.tools.executor import bash
from tests.support import RuntimeCase, ScriptModel


class ToolsTests(RuntimeCase):
    def test_repeated_failed_call_stops_before_budget_is_exhausted(self):
        model = ScriptModel(
            *(reply(call(str(i), "read_file", path=".")) for i in range(3))
        )
        runtime = self.runtime(model)
        runtime.run()
        self.assertEqual(runtime.state["status"], "model_error")
        self.assertIn("трижды", runtime.state["error"])
        self.assertEqual(runtime.state["spent"]["model_requests"], 3)

    def test_reading_directory_suggests_file_names(self):
        runtime = self.runtime(
            ScriptModel(
                reply(call("directory", "read_file", path=".")),
                reply(call("file", "read_file", path="order.py")),
                reply(),
            )
        )
        runtime.run()
        error = runtime.state["calls"]["directory"]["result"]["error"]
        self.assertIn("order.py", error)
        self.assertIn("test_order.py", error)
        self.assertTrue(runtime.state["calls"]["file"]["result"]["ok"])

    def test_schema_unknown_tool_errors_do_not_crash(self):
        runtime = self.runtime(
            ScriptModel(
                reply(
                    call("a", "read_file", path=7),
                    call("b", "unknown", path="."),
                    call("c", "read_file", path="missing"),
                    call("d", "read_file", path="order.py", extra=True),
                ),
                reply(call("e", "read_file", path="order.py")),
                reply(),
            )
        )
        runtime.run()
        self.assertEqual(runtime.state["status"], "completed")
        for key in "abcd":
            self.assertFalse(runtime.state["calls"][key]["result"]["ok"])
        self.assertTrue(runtime.state["calls"]["e"]["result"]["ok"])
        tool_messages = [m for m in runtime.state["messages"] if m["role"] == "tool"]
        self.assertEqual([m["tool_call_id"] for m in tool_messages], list("abcde"))

    def test_duplicate_id_is_cached_and_changed_args_protocol_error(self):
        write = call("w", "write_file", path="order.py", content=FIX)
        runtime = self.runtime(
            ScriptModel(
                reply(write, write),
                reply(call("w", "write_file", path="order.py", content="different")),
                reply(),
            )
        )
        runtime.run()
        self.assertEqual(runtime.state["spent"]["side_effects"], 1)
        self.assertEqual(len(runtime.state["calls"]["w"]["attempts"]), 1)
        self.assertEqual((self.workspace / "order.py").read_text(), FIX)
        errors = [m["content"] for m in runtime.state["messages"] if m["role"] == "tool"]
        self.assertIn("protocol error", errors[-1])

    def test_malformed_function_is_tool_error(self):
        runtime = self.runtime(
            ScriptModel(reply({"id": "bad", "type": "function", "function": None}), reply())
        )
        runtime.run()
        self.assertEqual(runtime.state["status"], "completed")
        self.assertFalse(runtime.state["calls"]["bad"]["result"]["ok"])

    def test_bash_timeout_and_output_bound(self):

        result = bash("sleep 2", self.workspace, 1024, 0.1)
        self.assertTrue(result["timed_out"])
        result = bash("yes hello", self.workspace, 100, 2)
        self.assertTrue(result["truncated"])
        self.assertLessEqual(len(result["stdout"].encode()) + len(result["stderr"].encode()), 100)
