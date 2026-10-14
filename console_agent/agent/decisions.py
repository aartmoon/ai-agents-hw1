"""Решения пользователя о плане, действиях и восстановлении после сбоя"""

from console_agent.agent import results
from console_agent.tools.kinds import REPEATABLE


def decide(runtime, approve, reason=""):
    status = runtime.state["status"]
    if status == "waiting_plan":
        decide_plan(runtime, approve, reason)
    elif status == "waiting_action":
        decide_action(runtime, approve, reason)
    else:
        raise ValueError("запуск не ждёт решения о плане/действии")


def decide_plan(runtime, approve, reason):
    state = runtime.state
    state["decisions"].append({"kind": "plan", "approved": approve, "reason": reason})
    state["status"] = "running"
    if approve:
        state["phase"] = "execution"
        # Остаток пачки был предложен для planning; он не получает права execution.
        for raw in state["queue"][state["cursor"] :]:
            results.deliver(
                runtime,
                raw["id"],
                {
                    "ok": False,
                    "error": "фаза сменилась; предложи новый вызов",
                },
            )
        message = "План утверждён. Приступай к задачам."
    else:
        state["plan"] = None
        state["tasks"] = []
        message = "План отклонён: " + reason
    state["messages"].append({"role": "user", "content": message})
    runtime.save()


def decide_action(runtime, approve, reason):
    state = runtime.state
    call = state["calls"][state["pending_id"]]
    state["decisions"].append(
        {
            "kind": "action",
            "id": call["id"],
            "approved": approve,
            "reason": reason,
        }
    )
    state["status"] = "running"
    if approve:
        call["approved"] = True
        runtime.save()
    else:
        results.finish(
            runtime,
            call,
            {
                "ok": False,
                "error": "пользователь отклонил действие: " + reason,
            },
        )


def uncertainty(runtime):
    for call in runtime.state["calls"].values():
        if call["status"] == "started":
            return call
    raise ValueError("нет неопределённого вызова")


def recover(runtime, choice):
    state = runtime.state
    if state["status"] != "uncertain":
        raise ValueError("запуск не требует восстановления")
    call = uncertainty(runtime)
    if choice == "retry" and call["name"] not in REPEATABLE:
        raise ValueError("этот инструмент нельзя безопасно повторять; выберите fail или abort")
    if choice not in ("retry", "fail", "abort"):
        raise ValueError("неизвестное решение восстановления")

    state["decisions"].append({"kind": "recovery", "id": call["id"], "choice": choice})
    attempt = call["attempts"][-1]
    attempt["status"] = "uncertain_resolved"
    state["status"] = "running"
    if choice == "retry":
        call["status"] = "pending"
        runtime.save()
    elif choice == "fail":
        # После сбоя резерв остаётся потраченным; повторно результат не оплачивается.
        results.finish(
            runtime,
            call,
            {
                "ok": False,
                "error": "неопределённый вызов признан неуспешным пользователем",
            },
            reserved=attempt["reserved_bytes"],
            keep_reserved=True,
        )
    else:
        call["status"] = "aborted"
        state["status"] = "aborted"
        runtime.save()
