import json
import re
from collections import Counter, defaultdict

from console_agent.studio.events import statistics


def findings(events):
    failures = defaultdict(list)
    reads = defaultdict(list)
    calls = {}
    for event in events:
        data = event["data"]
        if event["type"] == "tool_call":
            calls[data["call_id"]] = data
        if event["type"] != "tool_result" or data["call_id"] not in calls:
            continue
        call = calls[data["call_id"]]
        key = (call["name"], json.dumps(call["args"], sort_keys=True))
        result = data["result"]
        if not result["ok"]:
            failures[key + (result.get("error", ""),)].append(event["id"])
        elif call["name"] == "read_file" and not result.get("truncated"):
            reads[key + (result.get("content", ""),)].append(event["id"])

    categories = [
        ("repeated_error", failures, 2, "Одинаковый вызов несколько раз дал одну ошибку.",
         "После первой ошибки проверьте параметры или источник и измените следующий шаг."),
        ("unchanged_read", reads, 3, "Полное содержимое при повторных чтениях совпало.",
         "Используйте предыдущий результат, если изменения файла не ожидались."),
    ]
    for kind, groups, minimum, explanation, suggestion in categories:
        for key, ids in groups.items():
            if len(ids) >= minimum:
                yield {"kind": kind, "run_id": events[0]["run_id"], "event_ids": ids,
                       "count": len(ids), "tool": key[0], "arguments": json.loads(key[1]),
                       "interpretation": explanation, "suggestion": suggestion}


def verification_gap(events):
    if not events or events[-1]["data"].get("status") != "completed":
        return
    query = next((e["data"]["query"] for e in events if e["type"] == "run_started"), "")
    if not re.search(r"double.check|verif|проверь|проверить", query, re.I):
        return
    paths, unverified = {}, {}
    for event in events:
        data = event["data"]
        if event["type"] == "tool_call" and data["name"] == "read_file":
            args = data.get("args")
            if isinstance(args, dict):
                paths[data["call_id"]] = args.get("path")
        if event["type"] != "tool_result" or not data["result"].get("ok"):
            continue
        if data["name"] == "write_file" and data["result"].get("path"):
            unverified[data["result"]["path"]] = event["id"]
        if data["name"] == "read_file" and not data["result"].get("truncated"):
            unverified.pop(paths.get(data["call_id"]), None)
    if unverified:
        yield {
            "kind": "unverified_write", "run_id": events[0]["run_id"],
            "event_ids": [*unverified.values(), events[-1]["id"]], "count": len(unverified),
            "paths": list(unverified),
            "interpretation": "Пользователь просил проверку. В журнале нет перечитывания записанных файлов.",
            "suggestion": "Перечитайте результат и сверьте его с источником. Журнал не подтверждает внутреннюю проверку.",
        }


def diagnose(events):
    runs = defaultdict(list)
    for event in events:
        runs[event["run_id"]].append(event)
    session = statistics(events)
    return {
        "session": session,
        "runs": {run: statistics(rows) for run, rows in runs.items()},
        "findings": [item for rows in runs.values()
                     for rule in (findings, verification_gap) for item in rule(rows)],
        "doctor_usage": {"model_requests": 0},
        "limitations": ["нет событий для диагностики"] if not events else
        (["токены доступны частично или отсутствуют"] if session["usage"] != "complete" else []),
    }
