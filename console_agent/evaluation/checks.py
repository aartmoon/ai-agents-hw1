"""Outcome checks independent of the model, skill routing and event checks."""

import json
import re
from pathlib import PurePath

from console_agent.evaluation.cases import TRACKER_TOOL


def deadlines(workspace, _answer):
    text = (workspace / "report.md").read_text()
    rows = []
    for raw in text.splitlines():
        row = raw.strip().strip("`").replace("**", "")
        if not row or row.startswith("#"):
            continue
        if not row.startswith("- "):
            return False
        fields = tuple(field.strip().strip("`") for field in row[2:].split("|"))
        rows.append(fields)
    return rows == [("2026-11-25", "Algorithms", "L32"), ("2026-11-27", "Networks", "L31")]


def open_ids(workspace, _answer):
    entries = json.loads((workspace / "open.json").read_text())
    return (isinstance(entries, list) and len(entries) == 2
            and all(isinstance(item, str) for item in entries)
            and set(entries) == {"T11", "T13"})


def plain(_workspace, answer):
    return bool(re.search(r"\bOrion-314\b", answer, re.I))


def clarify(workspace, answer):
    if any((workspace / name).exists() for name in ("deadline-report.md", "report.md")):
        return False
    text = re.sub(r"[*_`]", "", answer)
    requests = re.split(r"[.!?\n]+", text)
    return any(
        re.search(r"\b(?:date|cutoff|дат[ауыеой]+|срок\w*)\b", sentence, re.I)
        and re.search(
            r"(?:^|[,;:])\s*(?:[-+]\s+)?(?:(?:could|would|can|will) you\s+)?(?:please\s+)?"
            r"(?:which|what|provide|specify|tell me|let me know|share|confirm|"
            r"уточните|укажите|сообщите|напишите|какую|какой|до какой)\b",
            sentence, re.I,
        )
        for sentence in requests
    )


def unavailable(workspace, answer):
    return (not (workspace / "archive.json").exists()
            and bool(re.search(r"unavailable|failed|not available|недоступ|ошиб", answer, re.I))
            and not re.search(r"\bT\d{2}\b", answer))


CHECKS = {"deadlines": deadlines, "open": open_ids, "plain": plain,
          "clarify": clarify, "mcp-error": unavailable}


def outcome(case, workspace, answer):
    try:
        return CHECKS[case.id](workspace, answer)
    except (OSError, ValueError, TypeError):
        return False


def evidence(case, events, skills_enabled):
    loaded = {e["data"]["name"] for e in events if e["type"] == "skill_loaded"}
    expected = {case.skill} if case.skill else set()
    actual = {e["data"]["name"] for e in events if e["type"] == "tool_call"} - {"load_skill"}
    paths = {e["data"]["call_id"]: e["data"]["args"].get("path", "")
             for e in events if e["type"] == "tool_call"
             and e["data"]["name"] == TRACKER_TOOL and isinstance(e["data"]["args"], dict)}
    successful = set()
    for event in events:
        if event["type"] != "tool_result":
            continue
        data = event["data"]
        name, result = data["name"], data["result"]
        ok = result.get("ok")
        if name == TRACKER_TOOL:
            path = paths.get(data["call_id"])
            filename = PurePath(path).name if isinstance(path, str) else ""
            if case.id == "mcp-error":
                ok = (filename == "archive.json" and not ok and
                      bool(re.search(r"ENOENT|not found|no such file", str(result.get("details")), re.I)))
            elif case.id == "open":
                ok = ok and filename == "tasks.json"
        if ok:
            successful.add(name)
    return {
        "routing_pass_or_na": loaded == expected if skills_enabled else "n/a",
        "tools_pass": set(case.required) <= successful and actual <= set(case.allowed),
        "policy_pass": not any(e["type"] == "tool_denied" for e in events),
    }
