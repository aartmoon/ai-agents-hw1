import json

from console_agent.agent import budgets
from console_agent.agent.errors import BudgetExceeded


def finish(runtime, call, result, reserved=0, keep_reserved=False):
    """Завершить вызов, учесть размер результата и сохранить ответ модели"""
    state = runtime.state
    available = reserved or budgets.result_capacity(runtime)
    if available < budgets.MIN_RESULT_BYTES:
        raise BudgetExceeded("исчерпан result_bytes")
    result, size = budgets.bounded(result, available)
    if reserved:
        if not keep_reserved:
            state["spent"]["result_bytes"] -= reserved - size
        call["attempts"][-1]["status"] = "completed"
    else:
        budgets.charge(runtime, result_bytes=size)
    call["status"] = "completed"
    call["result"] = result
    runtime.emit("tool_result", call_id=call["id"], name=call["name"], result=result)
    deliver(runtime, call["id"], result, charged=True)


def deliver(runtime, call_id, result, charged=False):
    """Добавить ответ, перейти к следующему вызову и сохранить запуск"""
    if not charged:
        result, size = budgets.bounded(result, budgets.result_capacity(runtime))
        budgets.charge(runtime, result_bytes=size)
    runtime.state["messages"].append(
        {"role": "tool", "tool_call_id": call_id, "content": json.dumps(result, ensure_ascii=False)}
    )
    runtime.state["cursor"] += 1
    runtime.save()
