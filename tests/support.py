import copy
import tempfile
import unittest
from pathlib import Path

from console_agent.agent.runtime import Runtime
from console_agent.persistence.storage import Store
from console_agent.security.policy import Policy

PROJECT = Path(__file__).resolve().parents[1]
ORIGINAL = (PROJECT / "workspace/order.py").read_text()
TESTS = (PROJECT / "workspace/test_order.py").read_text()


class ScriptModel:
    def __init__(self, *responses):
        self.responses = iter(responses)
        self.requests = []

    def complete(self, messages, tools):
        self.requests.append((copy.deepcopy(messages), tools))
        return next(self.responses)


class RuntimeCase(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.workspace = self.root / "workspace"
        self.workspace.mkdir()
        (self.workspace / "private").mkdir()
        (self.workspace / "private/secret.txt").write_text("secret")
        (self.workspace / "order.py").write_text(ORIGINAL)
        (self.workspace / "test_order.py").write_text(TESTS)
        self.policy_file = self.root / "policy.json"
        self.policy_file.write_text((PROJECT / "policy.json").read_text())
        self.store = Store(self.root / "runs")

    def runtime(self, model=None, mode="auto", plan=False, limits=None, fault=None):
        runtime = Runtime(self.store, Policy(self.policy_file, self.workspace), model, fault)
        runtime.create("Исправь стоимость заказа. Тесты не меняй.", mode, plan, limits)
        return runtime

    def reload(self, runtime, model=None, fault=None):
        restored = Runtime(self.store, Policy(self.policy_file, self.workspace), model, fault)
        restored.load(runtime.state["run_id"])
        return restored
