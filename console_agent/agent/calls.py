"""Проверка, повторное использование и исполнение вызовов инструментов"""

import json

from console_agent.agent import budgets, results, tasks
from console_agent.security.schema import DEFINITIONS
from console_agent.tools.kinds import SIDE_EFFECTS


def dispatch(runtime, raw):
    name, args = parse(raw)
    fingerprint = call_fingerprint(name, args)
    call = runtime.state["calls"].get(raw["id"])
    if call and handle_existing_call(runtime, call, fingerprint):
        return
    if call is None:
        call = remember_call(runtime, raw["id"], name, args, fingerprint)
    if not authorize(runtime, raw, call):
        return
    capacity = start_attempt(runtime, call)
    result = invoke(runtime, call, capacity)
    results.finish(runtime, call, result, capacity)


def parse(raw):
    """Разобрать вызов, сохранив неверные аргументы для последующей проверки."""
    function = raw.get("function", {})
    if not isinstance(function, dict):
        return None, function
    name = function.get("name")
    if not isinstance(name, str):
        name = None
    raw_args = function.get("arguments")
    try:
        args = json.loads(raw_args) if isinstance(raw_args, str) else raw_args
    except (ValueError, TypeError):
        args = raw_args
    return name, args


def call_fingerprint(name, args):
    return json.dumps([name, args], sort_keys=True, ensure_ascii=False)


def effect(runtime, name):
    return name in SIDE_EFFECTS or bool(runtime.extensions and runtime.extensions.effect(name))


def count_side_effects(saved_calls, raw_calls, has_effect=SIDE_EFFECTS.__contains__):
    seen = {key: (call["fingerprint"], call["status"]) for key, call in saved_calls.items()}
    count = 0
    for raw in raw_calls:
        name, args = parse(raw)
        fingerprint = call_fingerprint(name, args)
        previous = seen.get(raw["id"])
        if previous:
            saved_fingerprint, status = previous
            if saved_fingerprint != fingerprint or status in ("completed", "started"):
                continue
        count += int(has_effect(name))
        # Повторы в этой пачке вернут кэш или ошибку протокола без нового исполнения.
        seen[raw["id"]] = (fingerprint, "completed")
    return count


def handle_existing_call(runtime, call, fingerprint):
    if call["fingerprint"] != fingerprint:
        results.deliver(
            runtime,
            call["id"],
            {"ok": False, "error": "protocol error: tool_call_id с другими аргументами"},
        )
    elif call["status"] == "completed":
        results.deliver(runtime, call["id"], call["result"])
    elif call["status"] == "started":
        runtime.state["status"] = "uncertain"
        runtime.save()
    else:
        return False
    return True


def remember_call(runtime, identifier, name, args, fingerprint):
    task = tasks.current_task(runtime) if runtime.state["phase"] == "execution" else None
    call = {
        "id": identifier,
        "name": name,
        "args": args,
        "fingerprint": fingerprint,
        "status": "pending",
        "attempts": [],
        "task_id": task["id"] if task else None,
    }
    runtime.emit("tool_call", call_id=identifier, name=name, args=args)
    runtime.state["calls"][identifier] = call
    runtime.save()
    return call


def authorize(runtime, raw, call):
    state = runtime.state
    try:
        if raw.get("type") != "function":
            raise ValueError("неподдерживаемый тип tool call")
        if runtime.extensions and call["name"] not in DEFINITIONS:
            needs_confirmation = runtime.extensions.check(call["name"], call["args"])
        else:
            needs_confirmation = runtime.policy.check(
                call["name"], call["args"], state["phase"], state["mode"]
            )
        tasks.check_task_call(runtime, call["name"])
    except Exception as error:
        runtime.emit("tool_denied", call_id=call["id"], name=call["name"], error=str(error))
        results.finish(runtime, call, {"ok": False, "error": str(error)})
        return False
    if needs_confirmation and not call.get("approved"):
        state["status"] = "waiting_action"
        state["pending_id"] = call["id"]
        runtime.save()
        return False
    return True


def start_attempt(runtime, call):
    """Сохранить списание и started до исполнения: сбой не должен обнулить расход."""
    capacity = budgets.result_capacity(runtime)
    budgets.charge(runtime, side_effects=int(effect(runtime, call["name"])), result_bytes=capacity)
    call["attempts"].append(
        {"number": len(call["attempts"]) + 1, "status": "started", "reserved_bytes": capacity}
    )
    call["status"] = "started"
    task = tasks.current_task(runtime) if runtime.state["phase"] == "execution" else None
    if task:
        if effect(runtime, call["name"]):
            task["revision"] = task.get("revision", 0) + 1
        call["result_revision"] = task.get("revision", 0)
    runtime.save()
    return capacity


def invoke(runtime, call, capacity):
    if runtime.fault:
        runtime.fault("after_start", call)
    try:
        if call["name"] == "submit_plan":
            result = tasks.submit_plan(runtime, call["args"])
        elif call["name"] == "complete_task":
            result = tasks.complete_task(runtime, call["args"])
        elif runtime.extensions and (call["name"] in runtime.extensions.mcp.tools
                                     or call["name"] in runtime.extensions.definitions()):
            result = runtime.extensions.execute(call["name"], call["args"])
        else:
            result = runtime.executor.execute(
                call["name"], call["args"], capacity - budgets.MIN_RESULT_BYTES
            )
    except Exception as error:
        result = {"ok": False, "error": f"{type(error).__name__}: {error}"}
    if runtime.fault:
        runtime.fault("after_execute", call)
    return result
