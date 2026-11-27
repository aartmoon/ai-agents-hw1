import json
import uuid
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path


class Journal:
    def __init__(self, path, session_id, run_id, on_event=None):
        self.path = Path(path)
        self.session_id = session_id
        self.run_id = run_id
        self.on_event = on_event

    def emit(self, kind, **data):
        event = {
            "id": uuid.uuid4().hex,
            "time": datetime.now(timezone.utc).isoformat(),
            "session_id": self.session_id,
            "run_id": self.run_id,
            "type": kind,
            "data": data,
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        line = json.dumps(event, ensure_ascii=False) + "\n"
        with self.path.open("a", encoding="utf-8") as stream:
            stream.write(line)
        if self.on_event:
            self.on_event(event)

    def read(self):
        if not self.path.exists():
            return []
        with self.path.open(encoding="utf-8") as stream:
            return [json.loads(line) for line in stream if line.endswith("\n")]


def statistics(events):
    usage = {e["data"]["request"]: e["data"] for e in events if e["type"] == "model_usage"}
    requests = sum(e["type"] == "model_request" for e in events)
    result = {"model_requests": requests}
    for field in ("input_tokens", "output_tokens"):
        values = [item[field] for item in usage.values() if item.get(field) is not None]
        result[field] = sum(values) if values else None
        result[field + "_coverage"] = f"{len(values)}/{requests}"
    result["usage"] = (
        "complete" if requests and len(usage) == requests
        and all(d.get("input_tokens") is not None and d.get("output_tokens") is not None
                for d in usage.values())
        else "partial" if any(result[k] is not None for k in ("input_tokens", "output_tokens"))
        else "unknown"
    )
    for label, kind, key in (
        ("skills", "skill_loaded", "name"),
        ("tools", "tool_call", "name"),
        ("mcp", "mcp_call", "qualified"),
    ):
        result[label] = dict(Counter(str(e["data"].get(key)) for e in events if e["type"] == kind))
        result["unique_" + label] = len(result[label])
    return result
