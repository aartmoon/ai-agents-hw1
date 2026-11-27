import json
import socket
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from types import SimpleNamespace
from unittest import TestCase

from console_agent.studio.sessions import Sessions
from console_agent.web_ui.api import API
from console_agent.web_ui.server import Handler
from tests.studio.test_session import CONFIG, MCP_FIXTURE, TRACKER_TOOL, mock_filesystem


@mock_filesystem()
class HttpTest(TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.studio = Sessions(Path(temporary.name) / "data", CONFIG)
        self.server = SimpleNamespace(server_port=8765, api=API(self.studio))

    def exchange(self, method, path, payload=None, origin="http://127.0.0.1:8765"):
        raw = json.dumps(payload).encode() if payload is not None else b""
        request = (f"{method} {path} HTTP/1.0\r\nHost: 127.0.0.1:8765\r\n"
                   f"Origin: {origin}\r\nContent-Type: application/json\r\n"
                   f"Content-Length: {len(raw)}\r\n\r\n").encode() + raw
        left, right = socket.socketpair()
        with left, right:
            left.settimeout(2)
            left.sendall(request)
            def handle():
                try:
                    Handler(right, ("127.0.0.1", 0), self.server)
                finally:
                    right.shutdown(socket.SHUT_WR)

            worker = Thread(target=handle, daemon=True)
            worker.start()
            with left.makefile("rb") as stream:
                response = stream.read()
            worker.join(timeout=2)
            return response

    def test_assets_new_session_and_origin_rejection(self):
        self.assertIn(b'200 OK', self.exchange("GET", "/"))
        self.assertIn(b'id="history"', self.exchange("GET", "/"))
        self.assertIn(b'200 OK', self.exchange("GET", "/app.js"))
        self.assertIn(b'403 Forbidden', self.exchange("POST", "/api/new", {}, "http://example.test"))
        result = self.exchange("POST", "/api/new", {})
        session = json.loads(result.split(b"\r\n\r\n")[1])["session"]
        data = json.loads(self.exchange("GET", f"/api/session?session={session}").split(b"\r\n\r\n")[1])
        self.assertEqual([], data["history"])

    def test_mcp_settings_persist_explicit_permissions_and_revoke_loaded_tools(self):
        from console_agent.mcp.tools import MCPTools
        from console_agent.security.policy import Policy

        settings = self.studio.settings.get()
        original = Path(settings["policy"]).read_text()
        policy_path = self.studio.root.parent / "policy.json"
        policy_path.write_text(original)
        self.studio.settings.save({"policy": str(policy_path)})
        server = {"alias": "course", "argv": MCP_FIXTURE, "enabled": True, "timeout": 3,
                  "allow": ["read_text_file"], "deny": ["write_file"], "read_only": ["read_text_file"]}

        def request(method, route, payload=None, status=b"200 OK"):
            raw = self.exchange(method, "/api/" + route, payload)
            self.assertIn(status, raw)
            return json.loads(raw.split(b"\r\n\r\n")[1])

        self.assertIn(b"403 Forbidden", self.exchange("POST", "/api/mcp-settings", server, "http://example.test"))
        request("POST", "mcp-settings", server | {"argv": ["relative"]}, b"400 Bad Request")
        request("POST", "mcp-settings", server | {"read_only": ["write_file"]}, b"400 Bad Request")
        self.assertEqual(original, policy_path.read_text())
        request("POST", "mcp-settings", server)

        reopened = Sessions(self.studio.root, CONFIG)
        effective = reopened.settings.get()
        self.assertEqual(server["argv"], effective["servers"]["course"]["argv"])
        self.assertEqual(server["argv"], Sessions(self.studio.root.parent / "other", CONFIG)
                         .settings.get(policy_path=policy_path)["servers"]["course"]["argv"])
        self.assertEqual(server["allow"], request("GET", "mcp-settings")["course"]["allow"])
        inventory = request("GET", "inventory")["mcp_tools"]
        name = "mcp_course_read_text_file"
        self.assertIn(name, inventory)
        self.assertNotIn("mcp_course_write_file", inventory)
        self.assertEqual(json.loads(original)["commands"], json.loads(policy_path.read_text())["commands"])

        policy = Policy(policy_path, effective["workspace"])
        tools = MCPTools(policy)
        self.assertEqual([], tools.discover(effective["servers"]))
        request("POST", "mcp-settings", server | {"enabled": False})
        self.assertNotIn(name, request("GET", "inventory")["mcp_tools"])
        with self.assertRaisesRegex(ValueError, "сервер отключён"):
            tools.execute(name, {})

    def test_dialog_events_and_decisions_share_the_runtime(self):
        from time import monotonic, sleep

        from tests.studio.test_session import Script, answer, call

        script = Script(answer("NONE"), call("mcp", TRACKER_TOOL, path="tasks.json"),
                        call("write", "write_file", path="open.json", content='["T11"]'),
                        answer("Saved."))
        self.studio.model_factory = lambda _name: script
        workspace = self.studio.root.parent / "workspace"
        workspace.mkdir()
        self.studio.settings.save({"workspace": str(workspace)})

        def api(method, endpoint, payload=None):
            raw = self.exchange(method, "/api/" + endpoint, payload)
            self.assertIn(b"200 OK", raw)
            return json.loads(raw.split(b"\r\n\r\n")[1])

        def finish(job):
            deadline = monotonic() + 2
            while monotonic() < deadline:
                result = api("GET", "job?id=" + job)
                if result["status"] != "running":
                    self.assertEqual("done", result["status"], result)
                    return
                sleep(0.01)
            self.fail("background job did not finish")

        session = api("POST", "new", {})["session"]
        finish(api("POST", "message", {"session": session, "message": "Export an ID"})["job"])
        waiting = api("GET", "session?session=" + session)
        self.assertEqual("write_file", waiting["pending"]["name"])
        self.assertEqual({"tracker/read_text_file": 1}, waiting["statistics"]["mcp"])
        self.assertFalse((workspace / "open.json").exists())
        finish(api("POST", "decide", {"session": session, "approve": True})["job"])
        completed = api("GET", "session?session=" + session)
        self.assertEqual("Saved.", completed["history"][-1]["answer"])
        self.assertEqual(["T11"], json.loads((workspace / "open.json").read_text()))
        doctor = api("GET", "doctor?session=" + session)
        self.assertEqual("complete", doctor["session"]["usage"])
