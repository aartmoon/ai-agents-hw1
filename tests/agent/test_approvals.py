from console_agent.llm.demo import FIX, PLAN, call, reply
from tests.support import ORIGINAL, RuntimeCase, ScriptModel


class ApprovalsTests(RuntimeCase):
    def test_safe_approval_and_rejection_survive_restart(self):
        model = ScriptModel(reply(call("w", "write_file", path="order.py", content=FIX)), reply())
        runtime = self.runtime(model, mode="safe")
        runtime.run()
        self.assertEqual(runtime.state["status"], "waiting_action")
        self.assertEqual((self.workspace / "order.py").read_text(), ORIGINAL)
        runtime = self.reload(runtime, model)
        runtime.decide(False, "не разрешаю")
        runtime.run()
        self.assertIn("не разрешаю", runtime.state["calls"]["w"]["result"]["error"])
        model = ScriptModel(
            reply(call("w", "write_file", path="order.py", content=FIX)),
            reply(call("b", "Bash", command="pwd", cwd=".")),
            reply(),
        )
        runtime = self.runtime(model, mode="safe")
        runtime.run()
        runtime = self.reload(runtime, model)
        runtime.decide(True)
        runtime.run()
        self.assertEqual(runtime.state["status"], "waiting_action")
        self.assertEqual(runtime.state["pending_id"], "b")
        runtime.decide(True)
        runtime.run()
        self.assertEqual(runtime.state["status"], "completed")

    def test_auto_delete_requires_confirmation(self):
        runtime = self.runtime(
            ScriptModel(reply(call("d", "delete_file", path="order.py")), reply())
        )
        runtime.run()
        self.assertEqual(runtime.state["status"], "waiting_action")
        runtime.decide(True)
        runtime.run()
        self.assertFalse((self.workspace / "order.py").exists())
        restored = self.reload(runtime)
        self.assertEqual(restored.state["status"], "completed")
        self.assertFalse((self.workspace / "order.py").exists())

    def test_reject_plan_and_resubmit(self):
        model = ScriptModel(
            reply(call("p", "submit_plan", **PLAN)), reply(call("p2", "submit_plan", **PLAN))
        )
        runtime = self.runtime(model, plan=True)
        runtime.run()
        runtime = self.reload(runtime, model)
        spent = runtime.state["spent"].copy()
        runtime.decide(False, "уточни риски")
        runtime.run()
        self.assertEqual(runtime.state["status"], "waiting_plan")
        self.assertEqual(runtime.state["phase"], "planning")
        self.assertGreater(runtime.state["spent"]["model_requests"], spent["model_requests"])
