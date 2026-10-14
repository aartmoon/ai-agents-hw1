import copy
import json

from console_agent.llm.demo import PLAN, call, reply
from tests.support import RuntimeCase, ScriptModel


class EvidenceContextTests(RuntimeCase):
    def test_unusable_results_are_hidden_and_cannot_complete_task(self):
        (self.workspace / "large.txt").write_text("x" * 20_000)
        cases = [
            ("failed", "read_file", call("result", "read_file", path="missing.txt")),
            ("truncated", "read_file", call("result", "read_file", path="large.txt")),
            ("wrong_tool", "read_file", call("result", "list_files", path=".")),
            (
                "failed_tests",
                "Bash",
                call("result", "Bash", command="python3 -m unittest -v", cwd="."),
            ),
        ]
        for scenario, required_tool, tool_call in cases:
            with self.subTest(scenario=scenario):
                plan = copy.deepcopy(PLAN)
                plan["steps"] = [plan["steps"][0]]
                plan["steps"][0]["tools"] = [required_tool]
                runtime = self.runtime(
                    ScriptModel(reply(call("plan", "submit_plan", **plan))),
                    plan=True,
                    limits={"model_requests": 3},
                )
                runtime.run()
                runtime.decide(True)
                model = ScriptModel(
                    reply(tool_call),
                    reply(call("done", "complete_task", evidence=["result"])),
                )
                runtime.model = model
                runtime.run()

                context = json.loads(model.requests[1][0][-1]["content"])
                self.assertEqual(context["available_evidence"], [])
                self.assertFalse(runtime.state["calls"]["done"]["result"]["ok"])
                self.assertEqual(runtime.state["tasks"][0]["status"], "pending")

    def test_model_sees_real_ids_for_only_current_task(self):
        runtime = self.runtime(ScriptModel(reply(call("plan", "submit_plan", **PLAN))), plan=True)
        runtime.run()
        runtime.decide(True)
        model = ScriptModel(
            reply(call("read-id", "read_file", path="order.py")),
            reply(call("done", "complete_task", evidence=["read-id"])),
            reply(call("wrong-task", "complete_task", evidence=["read-id"])),
        )
        runtime.model = model
        runtime.state["limits"]["model_requests"] = 4
        runtime.run()
        contexts = [json.loads(messages[-1]["content"]) for messages, _ in model.requests]
        self.assertEqual([message["role"] for message in model.requests[0][0]][:2], ["system", "user"])
        self.assertEqual(model.requests[0][0][-1]["role"], "user")
        self.assertEqual(contexts[0]["available_evidence"], [])
        self.assertEqual(
            contexts[1]["available_evidence"], [{"tool_call_id": "read-id", "tool": "read_file"}]
        )
        self.assertEqual(contexts[2]["current_task"]["id"], "fix")
        self.assertEqual(contexts[2]["available_evidence"], [])
        self.assertEqual(runtime.state["tasks"][0]["status"], "done")
        self.assertEqual(runtime.state["tasks"][1]["status"], "pending")
        self.assertFalse(runtime.state["calls"]["wrong-task"]["result"]["ok"])
