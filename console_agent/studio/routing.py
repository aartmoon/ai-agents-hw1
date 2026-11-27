import json
import uuid


def selection_messages(skills, query):
    catalog = [{"name": s["name"], "description": s["description"]} for s in skills.values()]
    instructions = (
        "You select an instruction file by matching the user intent to one description. "
        "Match the requested action and output format. Do not perform the task. "
        "Return exactly one skill name, or NONE if no description matches. Catalog:\n"
        + json.dumps(catalog, ensure_ascii=False)
    )
    return [{"role": "system", "content": instructions}, {"role": "user", "content": query}]


def selected_call(runtime, response):
    name = (response.get("content") or "").strip().strip("`").strip()
    if not name or name.casefold() == "none":
        runtime.emit("skill_skipped")
        return None
    if name not in runtime.extensions.skills:
        runtime.emit("skill_routing_error", error="модель вернула имя вне каталога")
        return None
    call = {"id": uuid.uuid4().hex, "type": "function",
            "function": {"name": "load_skill", "arguments": json.dumps({"name": name})}}
    return {"role": "assistant", "content": None, "tool_calls": [call]}
