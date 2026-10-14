import json

FIX = """def calculate_total(prices: list[float], discount_percent: float) -> float:
    if not 0 <= discount_percent <= 100:
        raise ValueError("discount_percent must be between 0 and 100")
    return sum(prices) * (1 - discount_percent / 100)
"""
PLAN = {
    "goal": "Исправить стоимость заказа, не меняя тесты",
    "steps": [
        {
            "id": "inspect",
            "description": "Прочитать код и тесты",
            "dependencies": [],
            "tools": ["read_file"],
            "result": "Код и ожидания тестов прочитаны",
        },
        {
            "id": "fix",
            "description": "Исправить скидку и валидацию",
            "dependencies": ["inspect"],
            "tools": ["write_file"],
            "result": "order.py сохранён",
        },
        {
            "id": "verify",
            "description": "Запустить тесты через Bash",
            "dependencies": ["fix"],
            "tools": ["Bash"],
            "result": "unittest завершился с exit_code=0",
        },
    ],
    "risks": ["Bash работает с правами текущего пользователя"],
    "assumptions": ["Скидка находится в диапазоне 0..100"],
    "done_when": "Все тесты прошли, тесты не изменены",
}


def call(identifier, name, **args):
    return {
        "id": identifier,
        "type": "function",
        "function": {"name": name, "arguments": json.dumps(args, ensure_ascii=False)},
    }


def reply(*calls, text=None):
    if calls:
        return {"role": "assistant", "content": text, "tool_calls": list(calls)}
    return {"role": "assistant", "content": text or "Исправление проверено: тесты прошли."}


class DemoModel:
    def complete(self, messages, tools):
        context = json.loads(messages[-1]["content"])
        delivered = {message["tool_call_id"] for message in messages if message["role"] == "tool"}
        if context["phase"] == "planning":
            if "plan-read" not in delivered:
                return reply(call("plan-read", "read_file", path="order.py"))
            return reply(call("plan", "submit_plan", **PLAN))
        task = context["current_task"]
        if task:
            return self.task_reply(task["id"], delivered)
        if not context["tasks"] and "test" not in delivered:
            if "write" not in delivered:
                return reply(
                    call("read-code", "read_file", path="order.py"),
                    call("write", "write_file", path="order.py", content=FIX),
                )
            return reply(call("test", "Bash", command="python3 -m unittest -v", cwd="."))
        return reply()

    @staticmethod
    def task_reply(task_id, delivered):
        if task_id == "inspect":
            if "read-code" not in delivered:
                return reply(
                    call("read-code", "read_file", path="order.py"),
                    call("read-tests", "read_file", path="test_order.py"),
                )
            return reply(
                call("done-inspect", "complete_task", evidence=["read-code", "read-tests"])
            )
        if task_id == "fix":
            if "write" not in delivered:
                return reply(call("write", "write_file", path="order.py", content=FIX))
            return reply(call("done-fix", "complete_task", evidence=["write"]))
        if "test" not in delivered:
            return reply(call("test", "Bash", command="python3 -m unittest -v", cwd="."))
        return reply(call("done-verify", "complete_task", evidence=["test"]))
