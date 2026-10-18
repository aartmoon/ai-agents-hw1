import copy
import json

from console_agent.llm.demo import FIX, PLAN, call, reply
from console_agent.security.schema import DEFINITIONS
from tests.support import RuntimeCase, ScriptModel


class TaskProgressTests(RuntimeCase):
    def test_schema_error_can_be_corrected_with_planning_context(self):
        wrong = copy.deepcopy(PLAN)
        wrong.pop("done_when")
        model = ScriptModel(
            reply(call("wrong-plan", "submit_plan", **wrong)),
            reply(call("correct-plan", "submit_plan", **PLAN)),
        )
        runtime = self.runtime(model, plan=True)
        self.assertEqual(runtime.run(), "waiting_plan")
        self.assertFalse(runtime.state["calls"]["wrong-plan"]["result"]["ok"])
        context = json.loads(model.requests[1][0][-1]["content"])
        self.assertIn("done_when", context["plan_required_fields"])
        self.assertNotIn("done_when", context["step_required_fields"])
        self.assertEqual(runtime.state["spent"]["side_effects"], 0)

    def test_resume_uses_new_model_without_resetting_budget_or_guard(self):
        def failures(prefix):
            return ScriptModel(
                *(reply(call(f"{prefix}{i}", "read_file", path=".")) for i in range(3))
            )
        runtime = self.runtime(failures("first"))
        self.assertEqual(runtime.run(), "model_error")
        spent = runtime.state["spent"].copy()
        replacement = failures("second")
        runtime = self.reload(runtime, replacement)
        self.assertEqual(runtime.run(), "model_error")
        self.assertEqual(len(replacement.requests), 3)
        self.assertEqual(runtime.state["spent"]["model_requests"], spent["model_requests"] + 3)
        corrected = ScriptModel(reply(call("valid", "read_file", path="order.py")), reply())
        runtime = self.reload(runtime, corrected)
        self.assertEqual(runtime.run(), "completed")
        self.assertEqual(len(corrected.requests), 2)
        self.assertEqual(len(runtime.state["calls"]), 7)

    def planned_runtime(self):
        runtime = self.runtime(ScriptModel(reply(call("plan", "submit_plan", **PLAN))), plan=True)
        runtime.run()
        runtime.decide(True)
        return runtime

    def test_failed_test_can_be_repaired_and_requires_fresh_bash(self):
        plan = copy.deepcopy(PLAN)
        plan["steps"] = [plan["steps"][0]]
        plan["steps"][0]["tools"] = ["Bash"]
        runtime = self.runtime(ScriptModel(reply(call("plan", "submit_plan", **plan))), plan=True)
        runtime.run()
        runtime.decide(True)
        model = ScriptModel(
            reply(call("failed", "Bash", command="python3 -m unittest -v", cwd=".")),
            reply(call("tests", "read_file", path="test_order.py")),
            reply(call("repair", "write_file", path="order.py", content=FIX)),
            reply(call("repeat", "write_file", path="order.py", content="wrong")),
            reply(call("old", "complete_task", evidence=["failed"])),
            reply(call("fresh", "Bash", command="python3 -m unittest -v", cwd=".")),
            reply(call("done", "complete_task", evidence=["fresh"])),
            reply(),
        )
        runtime.model = model
        self.assertEqual(runtime.run(), "completed")
        self.assertTrue(runtime.state["calls"]["repair"]["result"]["ok"])
        self.assertFalse(runtime.state["calls"]["repeat"]["result"]["ok"])
        self.assertFalse(runtime.state["calls"]["old"]["result"]["ok"])
        self.assertEqual(runtime.state["spent"]["side_effects"], 3)
        self.assertEqual(runtime.state["tasks"][0]["evidence"], ["fresh"])
        self.assertEqual([t["function"]["name"] for t in model.requests[3][1]], ["Bash"])

    def test_successful_bash_is_stale_after_a_later_write(self):
        from tests.support import ORIGINAL

        (self.workspace / "order.py").write_text(FIX)
        plan = copy.deepcopy(PLAN)
        plan["steps"] = [plan["steps"][0]]
        plan["steps"][0]["tools"] = ["Bash", "write_file"]
        runtime = self.runtime(ScriptModel(reply(call("plan", "submit_plan", **plan))), plan=True)
        runtime.run()
        runtime.decide(True)
        runtime.model = ScriptModel(
            reply(call("passed", "Bash", command="python3 -m unittest -v", cwd=".")),
            reply(call("write", "write_file", path="order.py", content=ORIGINAL)),
            reply(call("stale", "complete_task", evidence=["passed", "write"])),
        )
        runtime.state["limits"]["model_requests"] = 4
        runtime.run()
        self.assertFalse(runtime.state["calls"]["stale"]["result"]["ok"])
        self.assertEqual(runtime.state["tasks"][0]["status"], "pending")

    def test_denied_bash_does_not_grant_repair_permissions(self):
        plan = copy.deepcopy(PLAN)
        plan["steps"] = [plan["steps"][0]]
        plan["steps"][0]["tools"] = ["Bash"]
        runtime = self.runtime(ScriptModel(reply(call("plan", "submit_plan", **plan))), plan=True)
        runtime.run()
        runtime.decide(True)
        runtime.model = ScriptModel(
            reply(call("denied", "Bash", command="python3 -m http.server", cwd=".")),
            reply(call("write", "write_file", path="order.py", content=FIX)),
        )
        runtime.state["limits"]["model_requests"] = 3
        runtime.run()
        self.assertFalse(runtime.state["calls"]["write"]["result"]["ok"])
        self.assertEqual(runtime.state["spent"]["side_effects"], 0)

    def test_safe_repair_keeps_separate_approvals_after_restart(self):
        plan = copy.deepcopy(PLAN)
        plan["steps"] = [plan["steps"][0]]
        plan["steps"][0]["tools"] = ["Bash"]
        model = ScriptModel(
            reply(call("plan", "submit_plan", **plan)),
            reply(call("failed", "Bash", command="python3 -m unittest -v", cwd=".")),
            reply(call("repair", "write_file", path="order.py", content=FIX)),
            reply(call("fresh", "Bash", command="python3 -m unittest -v", cwd=".")),
            reply(call("done", "complete_task", evidence=["fresh"])), reply(),
        )
        runtime = self.runtime(model, mode="safe", plan=True)
        runtime.run()
        runtime.decide(True)
        self.assertEqual(runtime.run(), "waiting_action")
        runtime.decide(True)
        self.assertEqual(runtime.run(), "waiting_action")
        self.assertEqual(runtime.state["pending_id"], "repair")
        self.assertEqual(runtime.state["spent"]["side_effects"], 1)
        runtime = self.reload(runtime, model)
        runtime.decide(True)
        self.assertEqual(runtime.run(), "waiting_action")
        self.assertEqual(runtime.state["pending_id"], "fresh")
        runtime.decide(True)
        self.assertEqual(runtime.run(), "completed")
        self.assertEqual(runtime.state["spent"]["side_effects"], 3)

    def test_task_scope_and_completion_prevent_repeated_side_effects(self):
        runtime = self.planned_runtime()
        model = ScriptModel(
            reply(call("early", "write_file", path="order.py", content="wrong")),
            reply(call("code", "read_file", path="order.py"),
                  call("tests", "read_file", path="test_order.py")),
            reply(call("inspect-done", "complete_task", evidence=["code", "tests"])),
            reply(call("write", "write_file", path="order.py", content=FIX)),
            reply(call("repeat", "write_file", path="order.py", content="wrong")),
            reply(call("fix-done", "complete_task", evidence=["write"])),
            reply(call("bash", "Bash", command="python3 -m unittest -v", cwd=".")),
            reply(call("verify-done", "complete_task", evidence=["bash"])),
            reply(text="Все задачи проверены"),
        )
        runtime.model = model
        self.assertEqual(runtime.run(), "completed")
        for identifier in ("early", "repeat"):
            self.assertFalse(runtime.state["calls"][identifier]["result"]["ok"])
            self.assertEqual(runtime.state["calls"][identifier]["attempts"], [])
        self.assertEqual((self.workspace / "order.py").read_text(), FIX)
        self.assertEqual(runtime.state["spent"]["side_effects"], 2)
        self.assertTrue(all(task["status"] == "done" for task in runtime.state["tasks"]))
        ready_messages, ready_tools = model.requests[2]
        context = json.loads(ready_messages[-1]["content"])
        self.assertEqual(context["complete_task_arguments"], {"evidence": ["code", "tests"]})
        self.assertEqual([tool["function"]["name"] for tool in ready_tools], ["complete_task"])
        schema = ready_tools[0]["function"]["parameters"]
        self.assertEqual(schema["properties"]["evidence"]["items"]["enum"], ["code", "tests"])
        self.assertNotIn("enum", DEFINITIONS["complete_task"]["parameters"]["properties"]["evidence"]["items"])
        self.assertEqual(model.requests[-1][1], [])
        saved = runtime.state["spent"].copy()
        restored = self.reload(runtime)
        self.assertEqual(restored.run(), "completed")
        self.assertEqual(restored.state["spent"], saved)

    def test_wrong_task_evidence_does_not_advance_dependencies(self):
        runtime = self.planned_runtime()
        runtime.model = ScriptModel(
            reply(call("read", "read_file", path="order.py"),
                  call("done", "complete_task", evidence=["read"])),
            reply(call("foreign", "complete_task", evidence=["read"])),
        )
        runtime.state["limits"]["model_requests"] = 3
        runtime.run()
        self.assertFalse(runtime.state["calls"]["foreign"]["result"]["ok"])
        self.assertEqual([t["status"] for t in runtime.state["tasks"]], ["done", "pending", "pending"])

    def test_batch_cannot_start_next_task_without_new_model_request(self):
        runtime = self.planned_runtime()
        runtime.model = ScriptModel(reply(
            call("read", "read_file", path="order.py"),
            call("done", "complete_task", evidence=["read"]),
            call("later", "write_file", path="order.py", content=FIX),
        ))
        runtime.state["limits"]["model_requests"] = 2
        runtime.run()
        self.assertFalse(runtime.state["calls"]["later"]["result"]["ok"])
        self.assertEqual(runtime.state["spent"]["side_effects"], 0)

    def test_without_plan_model_is_not_offered_complete_task(self):
        model = ScriptModel(reply())
        runtime = self.runtime(model)
        self.assertEqual(runtime.run(), "completed")
        self.assertNotIn("complete_task", [t["function"]["name"] for t in model.requests[0][1]])
