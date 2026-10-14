import json

from console_agent.llm.demo import call, reply
from console_agent.security.policy import Policy
from tests.support import TESTS, RuntimeCase, ScriptModel


class PolicyTests(RuntimeCase):
    def test_policy_allowed_denied_commands_and_directories(self):
        model = ScriptModel(
            reply(
                call("a", "Bash", command="pwd", cwd="."),
                call("b", "Bash", command="python3 -m http.server", cwd="."),
                call("c", "Bash", command="pwd", cwd="private"),
            ),
            reply(),
        )
        runtime = self.runtime(model)
        runtime.run()
        self.assertTrue(runtime.state["calls"]["a"]["result"]["ok"])
        self.assertFalse(runtime.state["calls"]["b"]["result"]["ok"])
        self.assertFalse(runtime.state["calls"]["c"]["result"]["ok"])
        self.assertEqual(runtime.state["spent"]["side_effects"], 1)

    def test_paths_and_shell_injection(self):
        policy = Policy(self.policy_file, self.workspace)
        outside = self.root / "outside.txt"
        outside.write_text("outside")
        (self.workspace / "link").symlink_to(outside)
        (self.workspace / "inside-link").symlink_to(self.workspace / "order.py")
        for path in ("../outside.txt", str(outside), "link", "inside-link", "private/secret.txt"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                policy.check("read_file", {"path": path}, "execution", "auto")
        for command in (
            "pwd; rm -rf .",
            "pwd | cat",
            "pwd > file",
            "echo $(pwd)",
            "bash -c pwd",
            "python3 ../outside.py",
            "pwd\npwd",
        ):
            with self.subTest(command=command), self.assertRaises(ValueError):
                policy.check("Bash", {"command": command, "cwd": "."}, "execution", "auto")
        with self.assertRaises(ValueError):
            Policy(self.workspace / "order.py", self.workspace)

    def test_deny_has_priority(self):
        data = json.loads(self.policy_file.read_text())
        data["commands"]["deny"].append("pwd")
        self.policy_file.write_text(json.dumps(data))
        with self.assertRaises(ValueError):
            Policy(self.policy_file, self.workspace).check(
                "Bash", {"command": "pwd", "cwd": "."}, "execution", "auto"
            )

    def test_policy_rechecked_after_approval(self):
        runtime = self.runtime(
            ScriptModel(reply(call("b", "Bash", command="pwd", cwd=".")), reply()), mode="safe"
        )
        runtime.run()
        data = json.loads(self.policy_file.read_text())
        data["commands"]["deny"].append("pwd")
        self.policy_file.write_text(json.dumps(data))
        runtime.decide(True)
        runtime.run()
        self.assertFalse(runtime.state["calls"]["b"]["result"]["ok"])
        self.assertEqual(runtime.state["spent"]["side_effects"], 0)

    def test_protected_test_write(self):
        runtime = self.runtime(
            ScriptModel(reply(call("w", "write_file", path="test_order.py", content="")), reply())
        )
        runtime.run()
        self.assertFalse(runtime.state["calls"]["w"]["result"]["ok"])
        self.assertEqual((self.workspace / "test_order.py").read_text(), TESTS)
