from console_agent.agent.errors import InjectedCrash
from console_agent.llm.demo import FIX, call, reply
from tests.support import ORIGINAL, RuntimeCase, ScriptModel


class RecoveryTests(RuntimeCase):
    def test_crash_after_execution_requires_explicit_retry(self):
        def fault(point, saved):
            if point == "after_execute" and saved["name"] == "write_file":
                raise InjectedCrash()

        runtime = self.runtime(
            ScriptModel(reply(call("w", "write_file", path="order.py", content=FIX))), fault=fault
        )
        with self.assertRaises(InjectedCrash):
            runtime.run()
        self.assertEqual((self.workspace / "order.py").read_text(), FIX)
        runtime = self.reload(runtime, ScriptModel(reply()))
        self.assertEqual(runtime.state["status"], "uncertain")
        charged = runtime.state["spent"].copy()
        self.assertEqual(charged["side_effects"], 1)
        self.assertEqual(charged["result_bytes"], 16384)
        runtime.run()
        self.assertEqual(charged, runtime.state["spent"])
        self.assertEqual(runtime.uncertainty()["id"], "w")
        runtime.recover("retry")
        runtime.run()
        self.assertEqual(runtime.state["spent"]["side_effects"], 2)
        self.assertGreaterEqual(runtime.state["spent"]["result_bytes"], charged["result_bytes"])
        self.assertEqual(len(runtime.state["calls"]["w"]["attempts"]), 2)
        restored = self.reload(runtime)
        self.assertEqual(restored.state["status"], "completed")
        self.assertEqual((self.workspace / "order.py").read_text(), FIX)

    def test_crash_after_budget_before_execution_and_fail(self):
        def fault(point, saved):
            if point == "after_start":
                raise InjectedCrash()

        runtime = self.runtime(
            ScriptModel(reply(call("w", "write_file", path="order.py", content=FIX))), fault=fault
        )
        with self.assertRaises(InjectedCrash):
            runtime.run()
        runtime = self.reload(runtime, ScriptModel(reply()))
        self.assertEqual((self.workspace / "order.py").read_text(), ORIGINAL)
        self.assertEqual(runtime.state["spent"]["side_effects"], 1)
        runtime.recover("fail")
        runtime.run()
        self.assertFalse(runtime.state["calls"]["w"]["result"]["ok"])
        self.assertEqual(runtime.state["spent"]["side_effects"], 1)

    def test_uncertain_bash_cannot_retry_and_can_abort(self):
        def fault(point, saved):
            if point == "after_execute":
                raise InjectedCrash()

        runtime = self.runtime(
            ScriptModel(reply(call("b", "Bash", command="pwd", cwd="."))), fault=fault
        )
        with self.assertRaises(InjectedCrash):
            runtime.run()
        runtime = self.reload(runtime)
        with self.assertRaises(ValueError):
            runtime.recover("retry")
        runtime.recover("abort")
        self.assertEqual(runtime.state["status"], "aborted")

    def test_crash_uses_last_output_reserve_and_can_be_resolved(self):
        def fault(point, saved):
            if point == "after_start":
                raise InjectedCrash()

        runtime = self.runtime(
            ScriptModel(reply(call("w", "write_file", path="order.py", content=FIX))),
            limits={"result_bytes": 256},
            fault=fault,
        )
        with self.assertRaises(InjectedCrash):
            runtime.run()
        runtime = self.reload(runtime, ScriptModel(reply()))
        self.assertEqual(runtime.state["spent"]["result_bytes"], 256)
        runtime.recover("fail")
        self.assertEqual(runtime.state["spent"]["result_bytes"], 256)
        runtime.run()
        self.assertEqual(runtime.state["status"], "completed")
        self.assertEqual((self.workspace / "order.py").read_text(), ORIGINAL)
