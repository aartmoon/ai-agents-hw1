from collections import Counter
from statistics import mean

from console_agent.evaluation.cases import CASES


def aggregate(rows):
    result = {"passed": sum(row["outcome_pass"] for row in rows), "total": len(rows),
              "routing_errors": sum(row["routing_pass_or_na"] is False for row in rows),
              "tool_errors": sum(not row["tools_pass"] for row in rows),
              "policy_errors": sum(not row["policy_pass"] for row in rows),
              "errors": dict(Counter(row["error"] for row in rows if row["error"])),
              "usage": dict(Counter(row["usage"] for row in rows))}
    for key in ("skill_activations", "mcp_calls"):
        counts = Counter()
        for row in rows:
            counts.update(row[key])
        result[key] = dict(counts)
    if any("tool_calls" in row for row in rows):
        counts = Counter()
        for row in rows:
            counts.update(row.get("tool_calls", {}))
        result["tool_calls"] = dict(counts)
        result["tool_calls_coverage"] = f"{sum('tool_calls' in row for row in rows)}/{len(rows)}"
    for key in ("input_tokens", "output_tokens"):
        values = [row[key] for row in rows if row[key] is not None]
        result[key] = {"mean": round(mean(values), 2) if values else None, "coverage": f"{len(values)}/{len(rows)}"}
    return result


def summary(rows):
    groups = {"all": rows} | {case.id: [row for row in rows if row["case_id"] == case.id] for case in CASES}
    return {name: {variant: aggregate([r for r in group if r["variant"] == variant])
                   for variant in ("A", "B")}
            for name, group in groups.items()}


def decision(rows, report):
    if not all(row["usage"] == "complete" for row in rows):
        return False, "Неполный usage не позволяет проверить порог 25%."
    if any(not row["policy_pass"] for row in rows):
        return False, "Есть вызовы, отклонённые policy."
    if any(group["B"]["passed"] < group["A"]["passed"] for group in report.values()):
        return False, "Число успешных попыток снизилось хотя бы в одном сценарии."
    if not report["all"]["B"]["passed"]:
        return False, "Кандидат не выполнил ни одного сценария."
    if report["all"]["B"]["routing_errors"] > report["all"]["A"]["routing_errors"]:
        return False, "Стало больше ошибок выбора скиллов."
    if report["all"]["B"]["tool_errors"] > report["all"]["A"]["tool_errors"]:
        return False, "Стало больше ошибок выбора инструментов."
    tokens = {variant: sum(r["input_tokens"] + r["output_tokens"] for r in rows if r["variant"] == variant)
              for variant in ("A", "B")}
    if tokens["B"] > tokens["A"] * 1.25:
        return False, "Средний суммарный расход токенов вырос более чем на 25%."
    return True, "Регрессий на наборе нет, ограничения соблюдены, расход уложился в порог 25%."


def markdown(report):
    lines = ["# Eval", "", "| Сценарий | Версия | Успехи | Ошибки выбора скилла | "
             "Ошибки действий | Средний input | Средний output | Usage |",
             "|---|---|---:|---:|---:|---:|---:|---|"]
    for name, group in report.items():
        for variant, row in group.items():
            inputs, outputs = (row[key]["mean"] for key in ("input_tokens", "output_tokens"))
            lines.append(f"| {name} | {variant} | {row['passed']}/{row['total']} | "
                         f"{row['routing_errors']} | {row['tool_errors']} | "
                         f"{inputs if inputs is not None else 'unknown'} | "
                         f"{outputs if outputs is not None else 'unknown'} | {row['usage']} |")
    lines.extend(["", "| Сценарий | Версия | Скиллы | Инструменты | MCP | Ошибки попыток |",
                  "|---|---|---|---|---|---|"])
    for name, group in report.items():
        for variant, row in group.items():
            values = [row.get(key) for key in ("skill_activations", "tool_calls", "mcp_calls", "errors")]
            cells = ["unknown" if value is None else "<br>".join(
                f"{str(key).replace('|', '&#124;').replace(chr(10), ' ')} ×{count}"
                for key, count in value.items()) or "—" for value in values]
            lines.append(f"| {name} | {variant} | " + " | ".join(cells) + " |")
    return "\n".join(lines) + "\n"
