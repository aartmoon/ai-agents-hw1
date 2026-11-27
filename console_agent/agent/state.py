"""Структура JSON-состояния запуска. Типы не меняют формат сохранённых файлов"""

from typing import Any, Literal, NotRequired, TypedDict


class Attempt(TypedDict):
    number: int
    status: Literal["started", "completed", "uncertain_resolved"]
    reserved_bytes: int


class ToolCall(TypedDict):
    id: str
    name: str | None
    args: Any  # Невалидные аргументы тоже сохраняются, чтобы вернуть ошибку модели.
    fingerprint: str
    status: Literal["pending", "started", "completed", "aborted"]
    attempts: list[Attempt]
    task_id: str | None
    approved: NotRequired[bool]
    result: NotRequired[dict[str, Any]]
    result_revision: NotRequired[int]


class Task(TypedDict):
    id: str
    description: str
    dependencies: list[str]
    tools: list[str]
    result: str
    status: Literal["pending", "done"]
    evidence: list[str]
    actual_result: list[dict[str, Any]] | None
    revision: NotRequired[int]


class RunState(TypedDict):
    run_id: str
    workspace: str
    policy: str
    mode: Literal["safe", "auto"]
    phase: Literal["planning", "execution"]
    status: Literal[
        "running",
        "waiting_plan",
        "waiting_action",
        "uncertain",
        "model_error",
        "budget_exceeded",
        "completed",
        "aborted",
    ]
    messages: list[dict[str, Any]]
    calls: dict[str, ToolCall]
    queue: list[dict[str, Any]]
    cursor: int
    plan: dict[str, Any] | None
    tasks: list[Task]
    decisions: list[dict[str, Any]]
    limits: dict[str, int]
    spent: dict[str, int]
    final: str | None
    error: NotRequired[str]
    pending_id: NotRequired[str]
    demo: NotRequired[bool]
    failure_guard_offset: NotRequired[int]
    queue_task_id: NotRequired[str | None]
    queue_task_ready: NotRequired[bool]
    profile: NotRequired[str]
    session_id: NotRequired[str]
    query: NotRequired[str]
    skills: NotRequired[dict[str, Any]]
    mcp_tools: NotRequired[dict[str, Any]]
    mcp_settings: NotRequired[dict[str, Any]]
    model: NotRequired[str]
    market_sources: NotRequired[dict[str, Any]]
