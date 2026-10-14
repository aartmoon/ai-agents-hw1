import json

from console_agent.agent.errors import BudgetExceeded

# Минимальный резерв позволяет вернуть ошибку для каждого вызова в пачке
MIN_RESULT_BYTES = 128
MAX_RESULT_BYTES = 16_384
PREVIEW_OVERHEAD_BYTES = 80


def charge(runtime, **amounts):
    state = runtime.state
    for key, amount in amounts.items():
        if state["spent"][key] + amount > state["limits"][key]:
            raise BudgetExceeded(f"исчерпан {key}")
    for key, amount in amounts.items():
        state["spent"][key] += amount


def budget_stop(runtime, error):
    runtime.state["status"] = "budget_exceeded"
    runtime.state["error"] = str(error)
    runtime.save()


def result_capacity(runtime):
    state = runtime.state
    remaining = state["limits"]["result_bytes"] - state["spent"]["result_bytes"]
    remaining_calls = max(0, len(state["queue"]) - state["cursor"] - 1)
    # Оставляем место для каждого ответа в пачке, включая ошибки и кэш.
    capacity = min(remaining - MIN_RESULT_BYTES * remaining_calls, MAX_RESULT_BYTES)
    if capacity < MIN_RESULT_BYTES:
        raise BudgetExceeded("исчерпан result_bytes")
    return capacity


def bounded(result, limit):
    encoded = json.dumps(result, ensure_ascii=False).encode()
    if len(encoded) <= limit:
        return result, len(encoded)

    clipped = {"ok": result.get("ok", False), "truncated": True, "preview": ""}
    prefix = encoded[: max(0, limit - PREVIEW_OVERHEAD_BYTES)].decode("utf-8", errors="ignore")
    clipped["preview"] = prefix
    while len(json.dumps(clipped, ensure_ascii=False).encode()) > limit and clipped["preview"]:
        clipped["preview"] = clipped["preview"][:-1]
    return clipped, len(json.dumps(clipped, ensure_ascii=False).encode())
