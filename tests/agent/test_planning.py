from console_agent.llm.demo import FIX, PLAN, DemoModel, call, reply
from tests.support import ORIGINAL, TESTS, RuntimeCase, ScriptModel


class PlanningTests(RuntimeCase):
    def test_full_plan_demo_bash_tasks_resume(self):
        runtime = self.runtime(DemoModel(), plan=True)
        before = (self.workspace / "order.py").read_bytes()
        runtime.run()
        self.assertEqual(runtime.state["status"], "waiting_plan")
        self.assertEqual(runtime.state["spent"]["side_effects"], 0)
        self.assertEqual(before, (self.workspace / "order.py").read_bytes())
        self.assertTrue(
            all(c["name"] in ("read_file", "submit_plan") for c in runtime.state["calls"].values())
        )
        runtime = self.reload(runtime, DemoModel())
        spent = runtime.state["spent"].copy()
        runtime.decide(True)
        runtime.run()
        self.assertEqual(runtime.state["status"], "completed")
        self.assertTrue(all(t["status"] == "done" for t in runtime.state["tasks"]))
        self.assertEqual(len(runtime.state["tasks"]), 3)
        self.assertIn("[x] verify", runtime.checklist())
        test_call = runtime.state["calls"]["test"]
        self.assertEqual(test_call["name"], "Bash")
        self.assertEqual(test_call["result"]["exit_code"], 0)
        self.assertIn("OK", test_call["result"]["stderr"])
        self.assertEqual((self.workspace / "test_order.py").read_text(), TESTS)
        self.assertGreater(runtime.state["spent"]["model_requests"], spent["model_requests"])
        restored = self.reload(runtime)
        counters = restored.state["spent"].copy()
        restored.run()
        self.assertEqual(counters, restored.state["spent"])
        self.assertEqual((self.workspace / "order.py").read_text(), FIX)
        self.assertNotIn("tree", restored.state)
        self.assertNotIn("journal", restored.state)

    def test_planning_blocks_every_side_effect(self):
        runtime = self.runtime(
            ScriptModel(
                reply(
                    call("w", "write_file", path="order.py", content=FIX),
                    call("b", "Bash", command="pwd", cwd="."),
                    call("d", "delete_file", path="order.py"),
                ),
                reply(call("p", "submit_plan", **PLAN)),
            ),
            plan=True,
        )
        runtime.run()
        self.assertEqual(runtime.state["status"], "waiting_plan")
        self.assertEqual(runtime.state["spent"]["side_effects"], 0)
        self.assertEqual((self.workspace / "order.py").read_text(), ORIGINAL)
        for key in "wbd":
            self.assertFalse(runtime.state["calls"][key]["result"]["ok"])

    def test_tasks_need_current_successful_evidence(self):
        runtime = self.runtime(ScriptModel(reply(call("p", "submit_plan", **PLAN))), plan=True)
        runtime.run()
        runtime.decide(True)
        runtime.model = ScriptModel(
            reply(call("fake", "complete_task", evidence=["p"])),
            reply(
                call("r", "read_file", path="order.py"),
                call("done", "complete_task", evidence=["r"]),
            ),
            reply(call("wrong", "complete_task", evidence=["r"])),
        )

        runtime.state["limits"]["model_requests"] = 4
        runtime.run()
        self.assertFalse(runtime.state["calls"]["fake"]["result"]["ok"])
        self.assertEqual(runtime.state["tasks"][0]["status"], "done")
        self.assertEqual(runtime.state["tasks"][1]["status"], "pending")
        self.assertFalse(runtime.state["calls"]["wrong"]["result"]["ok"])
        restored = self.reload(runtime)
        self.assertEqual(restored.current_task()["id"], "fix")
