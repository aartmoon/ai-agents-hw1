import json

from console_agent.llm.demo import call, reply
from tests.support import RuntimeCase, ScriptModel


class ScopedWorkspaceTests(RuntimeCase):
    def test_run_with_only_subdirectory_allowed_survives_resume(self):
        (self.workspace / "src").mkdir()
        (self.workspace / "src/input.txt").write_text("input")
        (self.workspace / "src/private").mkdir()
        (self.workspace / "src/private/secret.txt").write_text("secret")
        data = json.loads(self.policy_file.read_text())
        data["directories"] = {"allow": ["src"], "deny": ["src/private"]}
        self.policy_file.write_text(json.dumps(data))
        model = ScriptModel(
            reply(
                call("list", "list_files", path="src"),
                call("read", "read_file", path="src/input.txt"),
                call("write", "write_file", path="src/output.txt", content="output"),
            ),
            reply(
                call("root", "list_files", path="."),
                call("denied", "read_file", path="src/private/secret.txt"),
                call("bash", "Bash", command="pwd", cwd="src"),
            ),
            reply(),
        )
        runtime = self.runtime(model, mode="safe")
        runtime.run()
        self.assertEqual(runtime.state["status"], "waiting_action")
        context = json.loads(model.requests[0][0][-1]["content"])
        self.assertEqual(context["allowed_directories"], ["src"])
        self.assertEqual(context["denied_directories"], ["src/private"])
        runtime = self.reload(runtime, model)
        runtime.decide(True)
        runtime.run()
        self.assertEqual(runtime.state["pending_id"], "bash")
        runtime.decide(True)
        runtime.run()
        self.assertEqual(runtime.state["status"], "completed")
        for identifier in ("list", "read", "write", "bash"):
            self.assertTrue(runtime.state["calls"][identifier]["result"]["ok"])
        for identifier in ("root", "denied"):
            self.assertFalse(runtime.state["calls"][identifier]["result"]["ok"])
        self.assertEqual((self.workspace / "src/output.txt").read_text(), "output")

    def test_invalid_mode_is_rejected_before_saving_run(self):
        with self.assertRaisesRegex(ValueError, "неизвестный режим"):
            self.runtime(mode="invalid")
        self.assertEqual(list(self.store.root.glob("*.json")), [])
