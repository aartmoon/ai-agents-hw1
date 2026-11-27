"""План, выбор готовой задачи и проверка доказательств её выполнения"""

import copy

from console_agent.agent.state import Task, ToolCall
from console_agent.tools.kinds import WORKSPACE_TOOLS


def current_task(runtime) -> Task | None:
    tasks = runtime.state["tasks"]
    completed_ids = {task["id"] for task in tasks if task["status"] == "done"}
    for task in tasks:
        if task["status"] == "done":
            continue
        if set(task["dependencies"]) <= completed_ids:
            return task
    return None


def checklist(runtime) -> str:
    lines = []
    for task in runtime.state["tasks"]:
        marker = "x" if task["status"] == "done" else " "
        lines.append(f"[{marker}] {task['id']}: {task['description']} ({task['status']})")
    return "\n".join(lines) or "Задач пока нет."


def submit_plan(runtime, args):
    steps = copy.deepcopy(args["steps"])
    task_ids = [step["id"] for step in steps]
    if len(task_ids) != len(set(task_ids)):
        raise ValueError("id задач должны быть уникальными")

    preceding_ids = set()
    for step in steps:
        if not set(step["dependencies"]) <= preceding_ids:
            raise ValueError("зависимости должны ссылаться на предыдущие шаги; циклы запрещены")
        extensions = runtime.extensions
        available = WORKSPACE_TOOLS | ({"load_skill"} if extensions and extensions.skills else set())
        if extensions:
            available |= extensions.mcp.tools.keys()
        if not step["tools"] or not set(step["tools"]) <= available:
            raise ValueError("задача требует реальные инструменты")
        preceding_ids.add(step["id"])
        step.update(status="pending", evidence=[], actual_result=None)

    runtime.state["plan"] = args
    runtime.state["tasks"] = steps
    runtime.state["status"] = "waiting_plan"
    return {"ok": True, "plan_saved": True}


def evidence_error(call: ToolCall | None, task: Task) -> str | None:
    """Единые правила для контекста модели и подтверждения завершения задачи."""
    if not call or call["status"] != "completed" or call["task_id"] != task["id"]:
        return "доказательство должно принадлежать текущей задаче"

    result = call["result"]
    if not result.get("ok") or result.get("truncated") or call["name"] not in task["tools"]:
        return "нужно успешное полное доказательство требуемого инструмента"
    if call["name"] == "Bash" and result.get("exit_code") != 0:
        return "Bash должен завершиться с кодом 0"
    if call["name"] == "Bash" and call.get("result_revision", 0) != task.get("revision", 0):
        return "после последнего действия с побочным эффектом нужна новая проверка Bash"
    return None


def available_evidence(runtime, task: Task | None) -> list[dict[str, str]]:
    if task is None:
        return []
    return [
        {"tool_call_id": call["id"], "tool": call["name"]}
        for call in runtime.state["calls"].values()
        if call["name"] is not None and evidence_error(call, task) is None
    ]


def completion_evidence(runtime, task: Task | None) -> list[str]:
    if task is None:
        return []
    evidence = available_evidence(runtime, task)
    if not set(task["tools"]) <= {item["tool"] for item in evidence}:
        return []
    return [item["tool_call_id"] for item in evidence]


def repair_tools(runtime, task: Task) -> list[str]:
    if "Bash" not in task["tools"]:
        return []
    attempts = [call for call in runtime.state["calls"].values()
                if call["task_id"] == task["id"] and call["name"] == "Bash"
                and call["status"] == "completed" and call["attempts"]]
    if not attempts or attempts[-1]["result"].get("ok"):
        return []
    failed = attempts[-1]
    repaired = any(
        call["task_id"] == task["id"] and call["name"] == "write_file"
        and call["status"] == "completed" and call["result"].get("ok")
        and call.get("result_revision", 0) > failed.get("result_revision", 0)
        for call in runtime.state["calls"].values()
    )
    return ["Bash"] if repaired else ["read_file", "list_files", "write_file", "Bash"]


def model_tools(runtime) -> list[str]:
    state = runtime.state
    if state["phase"] == "planning":
        return ["list_files", "read_file", "submit_plan"]
    if not state["tasks"]:
        return sorted(WORKSPACE_TOOLS if state.get("profile") != "tracker" else {"list_files", "read_file", "write_file"})
    task = current_task(runtime)
    if task is None:
        return []
    if completion_evidence(runtime, task):
        return ["complete_task"]
    repair = repair_tools(runtime, task)
    if repair:
        return repair
    return list(dict.fromkeys(task["tools"]))


def check_task_call(runtime, name):
    state = runtime.state
    if state["phase"] != "execution" or not state["tasks"]:
        return
    task = current_task(runtime)
    if task is None:
        raise ValueError("все задачи завершены; верни финальный ответ")
    if state.get("queue_task_id", task["id"]) != task["id"]:
        raise ValueError("задача сменилась; предложи новый вызов для текущей задачи")
    if name == "complete_task":
        return  # Подтверждения проверяются по фактическим результатам в complete_task.
    allowed = repair_tools(runtime, task) or task["tools"]
    if name not in allowed:
        raise ValueError(f"текущая задача {task['id']} разрешает только {allowed}")
    if state.get("queue_task_ready", False):
        raise ValueError("доказательства уже собраны; вызови complete_task вместо повтора")


def complete_task(runtime, args):
    task = current_task(runtime)
    if task is None:
        raise ValueError("нет текущей задачи")

    evidence = []
    for call_id in args["evidence"]:
        call = runtime.state["calls"].get(call_id)
        error = evidence_error(call, task)
        if error:
            raise ValueError(error)
        evidence.append(call)

    used_tools = {call["name"] for call in evidence}
    if not set(task["tools"]) <= used_tools:
        raise ValueError("нет доказательств для всех tools задачи")

    task["status"] = "done"
    task["evidence"] = args["evidence"]
    task["actual_result"] = [
        {"tool_call_id": call["id"], "result": call["result"]} for call in evidence
    ]
    return {"ok": True, "completed_task": task["id"]}
