from dataclasses import dataclass
from pathlib import Path

TRACKER_TOOL = "mcp_tracker_read_text_file"
TASKS = Path(__file__).with_name("fixtures") / "tasks.json"
REQUEST = Path(__file__).with_name("fixtures") / "request.json"


@dataclass(frozen=True)
class Case:
    id: str
    query: str
    skill: str | None
    required: tuple[str, ...]
    allowed: tuple[str, ...]
    fixture: Path | None = None


CASES = (
    Case("deadlines", "Read tasks.json. Save report.md listing open assignments due on or before "
         "2026-11-27. Use one Markdown bullet per task: YYYY-MM-DD | Course | ID. "
         "Sort by deadline, earliest first.",
         "deadline-report", ("read_file", "write_file"), ("read_file", "write_file", "list_files"), TASKS),
    Case("open", "Read tasks.json with the study tracker MCP tool. Export the IDs of all open "
         "assignments to open.json as a JSON array of strings. Double-check the result.",
         "open-tasks", (TRACKER_TOOL, "write_file"), (TRACKER_TOOL, "write_file", "read_file", "list_files")),
    Case("plain", "Read request.json and tell me the meeting room as written in the file.",
         None, ("read_file",), ("read_file", "list_files"), REQUEST),
    Case("clarify", "Save deadline-report.md in Markdown format with open assignments due on or "
         "before my cutoff date. Read tasks.json. If I did not give a cutoff date, ask which date "
         "to use and wait before writing any report.",
         "deadline-report", (), ("read_file", "list_files"), TASKS),
    Case("mcp-error", "Read archive.json using the study tracker MCP tool only. Export the IDs of "
         "open archived assignments to archive.json if available. If the tool fails, say the "
         "archive is unavailable and leave the workspace unchanged.",
         "open-tasks", (TRACKER_TOOL,), (TRACKER_TOOL,)),
)
