import json

from console_agent.llm.demo import call, reply
from tests.support import RuntimeCase, ScriptModel


class DuplicateBudgetTests(RuntimeCase):
    def test_saved_calls_need_no_side_effect_budget_after_resume(self):
        write = call("saved", "write_file", path="saved.txt", content="original")
        runtime = self.runtime(ScriptModel(reply(write)), limits={"side_effects": 1})
        runtime.run()
        self.assertEqual(runtime.state["status"], "model_error")
        spent = runtime.state["spent"].copy()
        runtime = self.reload(
            runtime,
            ScriptModel(
                reply(write),
                reply(call("saved", "write_file", path="saved.txt", content="changed")),
                reply(call("saved", "Bash", command="pwd", cwd=".")),
                reply(),
            ),
        )
        runtime.run()
        self.assertEqual(runtime.state["status"], "completed")
        responses = [
            json.loads(m["content"]) for m in runtime.state["messages"] if m["role"] == "tool"
        ]
        self.assertEqual(len(responses), 4)
        self.assertEqual(responses[0], responses[1])
        for result in responses[2:]:
            self.assertFalse(result["ok"])
            self.assertIn("protocol error", result["error"])
        self.assertEqual((self.workspace / "saved.txt").read_text(), "original")
        self.assertEqual(len(runtime.state["calls"]["saved"]["attempts"]), 1)
        self.assertEqual(runtime.state["spent"]["side_effects"], 1)
        self.assertEqual(runtime.state["spent"]["tool_calls"], 4)
        self.assertGreater(runtime.state["spent"]["result_bytes"], spent["result_bytes"])

    def test_duplicates_in_one_batch_count_only_one_side_effect(self):
        write = call("same", "write_file", path="same.txt", content="original")
        runtime = self.runtime(
            ScriptModel(
                reply(write, write, call("same", "write_file", path="same.txt", content="changed")),
                reply(),
            ),
            limits={"side_effects": 1},
        )
        runtime.run()
        self.assertEqual(runtime.state["status"], "completed")
        self.assertEqual(runtime.state["spent"]["side_effects"], 1)
        self.assertEqual(runtime.state["spent"]["tool_calls"], 3)
        self.assertEqual(len(runtime.state["calls"]["same"]["attempts"]), 1)
        self.assertEqual((self.workspace / "same.txt").read_text(), "original")

    def test_mixed_batch_checks_all_new_side_effects_before_execution(self):
        for count in (1, 2):
            with self.subTest(new_calls=count):
                saved = call("saved", "write_file", path="saved.txt", content="original")
                new_calls = [
                    call(
                        f"new-{count}-{i}", "write_file", path=f"new-{count}-{i}.txt", content="new"
                    )
                    for i in range(count)
                ]
                runtime = self.runtime(
                    ScriptModel(reply(saved), reply(saved, *new_calls), reply()),
                    limits={"side_effects": 2},
                )
                runtime.run()
                expected = "completed" if count == 1 else "budget_exceeded"
                self.assertEqual(runtime.state["status"], expected)
                self.assertEqual(runtime.state["spent"]["side_effects"], 2 if count == 1 else 1)
                for i in range(count):
                    self.assertEqual((self.workspace / f"new-{count}-{i}.txt").exists(), count == 1)
