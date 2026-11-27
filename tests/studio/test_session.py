import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from console_agent.evaluation.cases import TRACKER_TOOL
from console_agent.studio.sessions import Sessions
from console_agent.studio.skills import read_skill

ROOT = Path(__file__).resolve().parents[2]
CONFIG = ROOT / "tracker/settings.json"
MCP_FIXTURE = [sys.executable, str(Path(__file__).with_name("mcp_fixture.py").resolve())]


def mock_filesystem():
    return patch("console_agent.mcp.tools.filesystem_command", new=lambda: MCP_FIXTURE)


def answer(content):
    return {"role": "assistant", "content": content}


def call(identifier, name, **args):
    return {"role": "assistant", "content": None, "tool_calls": [
        {"id": identifier, "type": "function",
         "function": {"name": name, "arguments": json.dumps(args)}},
    ]}


class Script:
    model = "script-for-tests"

    def __init__(self, *responses):
        self.responses = iter(responses)
        self.requests = []
        self.last_usage = {"prompt_tokens": 10, "completion_tokens": 2}

    def complete(self, messages, tools):
        self.requests.append((list(messages), tools))
        return next(self.responses)


@mock_filesystem()
class SessionTest(TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.workspace = self.root / "workspace"
        self.workspace.mkdir()

    def studio(self, script):
        sessions = Sessions(self.root / "data", CONFIG, lambda _model: script)
        sessions.settings.save({"workspace": str(self.workspace)})
        return sessions

    def test_discovery_mcp_approval_and_followup(self):
        model = Script(
            answer("open-tasks"), call("mcp", TRACKER_TOOL, path="tasks.json"),
            call("write", "write_file", path="open.json", content='["T11","T13"]'),
            answer("Saved the open tasks."), answer("NONE"), answer("Two tasks."),
        )
        studio = self.studio(model)
        session = studio.create()
        first = studio.start(session, "Export the open tasks")
        self.assertIsNotNone(studio.describe(session)["pending"])
        self.assertFalse((self.workspace / "open.json").exists())
        instructions = read_skill(CONFIG.parent / "skills/open-tasks/SKILL.md")["body"]
        self.assertNotIn(instructions, model.requests[0][0][0]["content"])
        self.assertEqual([], model.requests[0][1])
        skill_message = next(message for message in model.requests[1][0] if message["role"] == "tool")
        self.assertEqual(instructions, json.loads(skill_message["content"])["instruction"])
        studio.continue_run(session, "decide", approve=True)
        self.assertEqual(["T11", "T13"], json.loads((self.workspace / "open.json").read_text()))
        second = studio.start(session, "How many did you export?")
        data = studio.describe(session)
        self.assertNotEqual(first, second)
        self.assertEqual("Two tasks.", data["history"][-1]["answer"])
        self.assertIn("Saved the open tasks.", str(model.requests[-1][0]))
        stats = data["statistics"]
        self.assertEqual({"open-tasks": 1}, stats["skills"])
        self.assertEqual({"tracker/read_text_file": 1}, stats["mcp"])
        self.assertEqual(60, stats["input_tokens"])
        self.assertEqual("complete", stats["usage"])
        self.assertTrue(all(e["session_id"] == session for e in data["events"]))
        self.assertEqual(stats["skills"], studio.doctor(session)["session"]["skills"])

    def test_reject_preserves_workspace_and_mcp_error_is_observable(self):
        model = Script(
            answer("NONE"), call("archive", TRACKER_TOOL, path="archive.json"),
            call("write", "write_file", path="open.json", content="[]"), answer("Archive unavailable."),
        )
        studio = self.studio(model)
        session = studio.create()
        studio.start(session, "Read archive")
        studio.continue_run(session, "decide", approve=False, reason="No report")
        data = studio.describe(session)
        self.assertFalse((self.workspace / "open.json").exists())
        results = [e["data"]["result"] for e in data["events"] if e["type"] == "tool_result"]
        self.assertIn("ENOENT", str(results[0]))
        self.assertIn("No report", results[1]["error"])
        self.assertEqual({"tracker/read_text_file": 1}, data["statistics"]["mcp"])

    def test_policy_denies_unknown_mcp_and_invalid_skill_does_not_block_valid(self):
        root = self.root / "skills"
        bad = root / "invalid"
        bad.mkdir(parents=True)
        (bad / "SKILL.md").write_text("---\nname: invalid\ndescription: [unterminated\n---\nSteps.\n")
        good = root / "valid"
        good.mkdir()
        (good / "SKILL.md").write_text("---\nname: valid\ndescription: >-\n  Two\n  lines\n---\nSteps.\n")
        model = Script(answer("NONE"), call("denied", "mcp_tracker_delete_task"), answer("Denied"))
        studio = self.studio(model)
        studio.settings.save({"skill_roots": [str(root)]})
        session = studio.create()
        studio.start(session, "Check the tracker")
        events = studio.events(session)
        discovery = next(e["data"] for e in events if e["type"] == "skills_discovered")
        self.assertEqual("Two lines", discovery["skills"][0]["description"])
        self.assertEqual(1, len(discovery["errors"]))
        self.assertIn("некорректный YAML", discovery["errors"][0]["error"])
        self.assertTrue(any(e["type"] == "tool_denied" for e in events))
        self.assertFalse(any(e["type"] == "mcp_call" for e in events))
