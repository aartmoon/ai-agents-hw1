import uuid

from console_agent.agent import budgets, decisions, loop, tasks
from console_agent.agent.config import DEFAULT_LIMITS, SYSTEM
from console_agent.agent.state import RunState
from console_agent.tools.executor import Executor


class Runtime:
    """Связывает модель, инструменты и хранилище для одного запуска"""

    def __init__(self, store, policy, model=None, fault=None):
        self.store = store
        self.policy = policy
        self.model = model
        self.executor = Executor(policy)
        self.fault = fault
        self.journal = None
        self.extensions = None
        self._state: RunState | None = None

    @property
    def state(self) -> RunState:
        if self._state is None:
            raise RuntimeError("сначала создайте или загрузите запуск")
        return self._state

    @state.setter
    def state(self, value: RunState) -> None:
        self._state = value

    def emit(self, kind, **data):
        if self.journal:
            self.journal.emit(kind, **data)

    def save(self):
        self.store.save(self.state)

    def create(self, task, mode="safe", plan=False, limits=None, run_id=None):
        self.policy.reload()
        self.policy.check_mode(mode)
        limits = DEFAULT_LIMITS | (limits or {})
        invalid_values = any(type(value) is not int or value < 0 for value in limits.values())
        if invalid_values or set(limits) != set(DEFAULT_LIMITS):
            raise ValueError("лимиты должны быть неотрицательными целыми числами")
        run_id = run_id or uuid.uuid4().hex
        if self.store.path(run_id).exists():
            raise ValueError("run_id уже существует")
        if self.store.root.is_relative_to(self.policy.root):
            raise ValueError("хранилище должно находиться вне workspace")
        self.state = {
            "run_id": run_id,
            "workspace": str(self.policy.root),
            "policy": str(self.policy.filename),
            "mode": mode,
            "phase": "planning" if plan else "execution",
            "status": "running",
            "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": task}],
            "calls": {},
            "queue": [],
            "cursor": 0,
            "plan": None,
            "tasks": [],
            "decisions": [],
            "limits": limits,
            "spent": dict.fromkeys(limits, 0),
            "final": None,
        }
        self.save()
        return run_id

    def load(self, run_id):
        self.state = self.store.load(run_id)
        workspace_changed = self.state["workspace"] != str(self.policy.root)
        policy_changed = self.state["policy"] != str(self.policy.filename)
        if workspace_changed or policy_changed:
            raise ValueError("workspace/policy отличаются от сохранённых")
        self.policy.reload()
        for call in self.state["calls"].values():
            if call["status"] == "started":
                self.state["status"] = "uncertain"
                self.save()
                break
        return self.state

    def charge(self, **amounts):
        budgets.charge(self, **amounts)

    def current_task(self):
        return tasks.current_task(self)

    def checklist(self):
        return tasks.checklist(self)

    def run(self):
        status = loop.run(self)
        self.emit("run_status", status=status, error=self.state.get("error"),
                  answer=self.state.get("final"), spent=self.state["spent"])
        return status

    def decide(self, approve, reason=""):
        decisions.decide(self, approve, reason)
        self.emit("decision", approved=approve, reason=reason)

    def uncertainty(self):
        return decisions.uncertainty(self)

    def recover(self, choice):
        decisions.recover(self, choice)
        self.emit("recovery", choice=choice)
