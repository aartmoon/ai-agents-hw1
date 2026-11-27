from unittest import TestCase

from console_agent.studio.doctor import diagnose
from console_agent.studio.events import statistics


def pair(number, result):
    args = {"path": "tasks.json"}
    data = {"name": "read_file", "call_id": str(number)}
    return [
        {"id": f"call{number}", "run_id": "abc", "type": "tool_call", "data": dict(data, args=args)},
        {"id": f"result{number}", "run_id": "abc", "type": "tool_result", "data": dict(data, result=result)},
    ]


class AuditTest(TestCase):
    def test_repeat_rules_have_normal_controls(self):
        error = {"ok": False, "error": "missing"}
        same = {"ok": True, "content": "same"}
        repeated = pair(1, error) + pair(2, error) + pair(3, same) + pair(4, same) + pair(5, same)
        problems = diagnose(repeated)["findings"]
        self.assertEqual(["repeated_error", "unchanged_read"], [p["kind"] for p in problems])
        self.assertEqual([2, 3], [p["count"] for p in problems])
        self.assertEqual(["result1", "result2"], problems[0]["event_ids"])
        normal = pair(1, error) + pair(2, same) + pair(3, same) + pair(4, {"ok": True, "content": "changed"})
        self.assertEqual([], diagnose(normal)["findings"])

    def test_missing_usage_is_not_zero(self):
        stats = statistics([{"type": "model_request", "data": {"request": "first"}},
                            {"type": "model_request", "data": {"request": "second"}},
                            {"type": "model_usage", "data": {"request": "first", "input_tokens": 25}}])
        self.assertEqual(25, stats["input_tokens"])
        self.assertEqual("1/2", stats["input_tokens_coverage"])
        self.assertIsNone(stats["output_tokens"])
        self.assertEqual("partial", stats["usage"])
        self.assertEqual("unknown", statistics([])["usage"])

    def test_finished_write_without_requested_verification(self):
        events = [
            {"id": "start", "run_id": "abc", "type": "run_started",
             "data": {"query": "Export the report and double-check it."}},
            {"id": "write", "run_id": "abc", "type": "tool_result",
             "data": {"call_id": "w", "name": "write_file", "result": {"ok": True, "path": "report.md"}}},
            {"id": "end", "run_id": "abc", "type": "run_status", "data": {"status": "completed"}},
        ]
        self.assertEqual("unverified_write", diagnose(events)["findings"][0]["kind"])
        checked = {"id": "check", "run_id": "abc", "type": "tool_result",
                   "data": {"call_id": "r", "name": "read_file", "result": {"ok": True}}}
        call = {"id": "read", "run_id": "abc", "type": "tool_call",
                "data": {"call_id": "r", "name": "read_file", "args": {"path": "report.md"}}}
        self.assertEqual([], diagnose(events[:2] + [call, checked, events[-1]])["findings"])
