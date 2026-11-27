from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from console_agent.evaluation.checks import clarify
from console_agent.evaluation.report import decision, summary
from console_agent.evaluation.runner import compare_ab
from console_agent.studio.sessions import Sessions
from tests.studio.test_session import CONFIG, answer, mock_filesystem


class Model:
    model = "deterministic-test"
    last_usage = {"prompt_tokens": 7, "completion_tokens": 3}

    def complete(self, messages, tools):
        return answer("NONE")


@mock_filesystem()
class EvalTest(TestCase):
    def test_clarification_checks_the_request_for_a_date_without_requiring_punctuation(self):
        with TemporaryDirectory() as directory:
            workspace = Path(directory)
            self.assertTrue(clarify(workspace, "Please tell me which date to use as the cutoff."))
            self.assertTrue(clarify(workspace, "Could you please provide the cutoff date?"))
            self.assertTrue(clarify(workspace, "- **What cutoff date should I use?**"))
            self.assertTrue(clarify(workspace, "Укажите дату, до которой нужен отчёт."))
            self.assertFalse(clarify(workspace, "I don't know which cutoff date to use."))
            self.assertFalse(clarify(workspace, "The cutoff date is missing. Anything else?"))
            (workspace / "deadline-report.md").write_text("# Premature report")
            self.assertFalse(clarify(workspace, "Please specify the cutoff date."))

    def test_one_command_records_30_trials_and_resume_reuses_them(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            studio = Sessions(root / "data", CONFIG, lambda _model: Model())
            output = root / "eval"
            first = compare_ab(studio, output)
            self.assertEqual(30, len(first["trials"]))
            self.assertEqual(30, len({row["run_id"] for row in first["trials"]}))
            self.assertEqual(first["trials"], compare_ab(studio, output)["trials"])
            self.assertTrue(all((output / row["journal"]).is_file() for row in first["trials"]))
            self.assertEqual(3, first["summary"]["deadlines"]["A"]["total"])
            self.assertEqual("n/a", first["trials"][0]["routing_pass_or_na"])
            self.assertIn("tool_calls", first["trials"][0])
            self.assertEqual("3/3", first["summary"]["deadlines"]["A"]["tool_calls_coverage"])
            self.assertTrue((output / "skills.json").is_file())

    def test_gate_uses_quality_token_coverage_and_policy(self):
        row = {"case_id": "open", "outcome_pass": True, "routing_pass_or_na": True,
               "tools_pass": True, "policy_pass": True, "usage": "complete",
               "skill_activations": {}, "mcp_calls": {}, "error": None,
               "input_tokens": 100, "output_tokens": 20}
        old = dict(row, variant="A")
        new = dict(row, variant="B", input_tokens=125)
        self.assertTrue(decision([old, new], summary([old, new]))[0])
        for change in ({"usage": "partial"}, {"policy_pass": False}, {"input_tokens": 160},
                       {"outcome_pass": False}, {"routing_pass_or_na": False}, {"tools_pass": False}):
            with self.subTest(change=change):
                rows = [old, new | change]
                self.assertFalse(decision(rows, summary(rows))[0])
