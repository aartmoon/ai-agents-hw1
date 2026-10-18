"""Цикл агента: запрос модели, приём ответа и обработка очереди вызовов"""

import json

from console_agent.agent import budgets, calls, tasks
from console_agent.agent.errors import BudgetExceeded
from console_agent.security.schema import PLAN, STEP, tool_definitions


def run(runtime):
    state = runtime.state
    if state["status"] == "model_error":
        state["status"] = "running"
        state.pop("error", None)
        state["failure_guard_offset"] = len(state["calls"])
        runtime.save()

    while state["status"] == "running":
        try:
            if state["cursor"] < len(state["queue"]):
                next_call = state["queue"][state["cursor"]]
                calls.dispatch(runtime, next_call)
            else:
                request_model(runtime)
        except BudgetExceeded as error:
            budgets.budget_stop(runtime, error)
    return state["status"]


def request_model(runtime):
    if runtime.model is None:
        raise ValueError("для следующего шага нужна модель")
    offset = runtime.state.get("failure_guard_offset", 0)
    failed = list(runtime.state["calls"].values())[offset:][-3:]
    if (
        len(failed) == 3
        and len({call["fingerprint"] for call in failed}) == 1
        and all(call.get("result", {}).get("ok") is False for call in failed)
    ):
        runtime.state["status"] = "model_error"
        runtime.state["error"] = (
            f"Модель трижды повторила неуспешный вызов {failed[-1]['name']} "
            "с теми же аргументами; проверьте запрос или используйте другую модель"
        )
        runtime.save()
        return
    budgets.charge(runtime, model_requests=1)
    runtime.save()

    try:
        messages = runtime.state["messages"] + [model_context(runtime)]
        task = tasks.current_task(runtime)
        tools = tool_definitions(
            runtime.state["phase"], tasks.model_tools(runtime),
            tasks.completion_evidence(runtime, task),
        )
        message = runtime.model.complete(messages, tools)
        tool_calls = validated_calls(message)
    except Exception as error:
        runtime.state["status"] = "model_error"
        runtime.state["error"] = str(error)
        runtime.save()
        return
    accept_message(runtime, message, tool_calls)


def model_context(runtime):
    state = runtime.state
    task = tasks.current_task(runtime)
    policy = runtime.policy
    evidence = tasks.completion_evidence(runtime, task)
    if state["phase"] == "planning":
        next_action = (
            "Прочитай исходный код И тесты, затем вызови submit_plan. В корне обязательно укажи done_when; "
            "в шагах done_when запрещён, используй result. Для исправления с проверкой создай "
            "три шага: read_file, write_file, Bash с последовательными зависимостями."
        )
    elif evidence:
        next_action = "Вызови complete_task с complete_task_arguments. Не повторяй выполненные инструменты."
    elif task and tasks.repair_tools(runtime, task):
        next_action = (
            "Проверка Bash не прошла. Прочитай код и тесты, исправь код через write_file, "
            "тесты не меняй. После записи обязательно снова запусти разрешённый Bash. "
            "Если доступен только Bash, исправление уже записано: проверь его сейчас."
        )
    elif state["tasks"] and task is None:
        next_action = "Все задачи завершены. Верни финальный текстовый ответ без инструментов."
    else:
        next_action = "Выполни текущую задачу доступными инструментами."
    data = {
        "phase": state["phase"],
        "current_task": task,
        "available_evidence": tasks.available_evidence(runtime, task),
        "tasks": state["tasks"],
        "available_tools": tasks.model_tools(runtime),
        "complete_task_arguments": {"evidence": evidence} if evidence else None,
        "next_action": next_action,
        "allowed_commands": policy.commands["allow"],
        "allowed_directories": [str(path.relative_to(policy.root)) for path in policy.allow],
        "denied_directories": [str(path.relative_to(policy.root)) for path in policy.deny],
        "remaining": {
            name: state["limits"][name] - spent for name, spent in state["spent"].items()
        },
    }
    if state["phase"] == "planning":
        data["plan_required_fields"] = PLAN["required"]
        data["step_required_fields"] = STEP["required"]
    # Некоторые шаблоны локальных моделей допускают system только первым сообщением.
    return {"role": "user", "content": json.dumps(data, ensure_ascii=False)}


def validated_calls(message):
    if not isinstance(message, dict) or message.get("role") != "assistant":
        raise ValueError("API вернул не assistant")
    tool_calls = message.get("tool_calls") or []
    if not isinstance(tool_calls, list):
        raise ValueError("tool_calls должен быть списком")
    for call in tool_calls:
        if not isinstance(call, dict):
            raise ValueError("tool call без id")
        identifier = call.get("id")
        if not isinstance(identifier, str) or not identifier:
            raise ValueError("tool call без id")
    return tool_calls


def accept_message(runtime, message, tool_calls):
    state = runtime.state
    side_effect_count = calls.count_side_effects(state["calls"], tool_calls)
    if state["spent"]["side_effects"] + side_effect_count > state["limits"]["side_effects"]:
        raise BudgetExceeded("пачка не помещается в side_effects")
    remaining_bytes = state["limits"]["result_bytes"] - state["spent"]["result_bytes"]
    if len(tool_calls) * budgets.MIN_RESULT_BYTES > remaining_bytes:
        raise BudgetExceeded("пачка не помещается в result_bytes")

    budgets.charge(runtime, tool_calls=len(tool_calls))
    state["messages"].append(message)
    state["queue"] = tool_calls
    state["cursor"] = 0
    task = tasks.current_task(runtime) if state["phase"] == "execution" else None
    state["queue_task_id"] = task["id"] if task else None
    state["queue_task_ready"] = bool(tasks.completion_evidence(runtime, task))
    if not tool_calls:
        accept_final_answer(runtime, message)
    runtime.save()


def accept_final_answer(runtime, message):
    state = runtime.state
    unfinished_tasks = any(task["status"] != "done" for task in state["tasks"])
    if state["phase"] == "planning" or unfinished_tasks:
        state["messages"].append(
            {
                "role": "user",
                "content": "Нужен submit_plan в planning либо доказанное завершение всех задач в execution.",
            }
        )
        return
    state["status"] = "completed"
    state["final"] = message.get("content") or "Готово."
