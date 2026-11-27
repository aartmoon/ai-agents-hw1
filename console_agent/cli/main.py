import argparse
import json
import sys

from console_agent.agent.runtime import Runtime
from console_agent.cli import budget, studio
from console_agent.env import load_dotenv
from console_agent.llm.client import LMStudio
from console_agent.llm.demo import DemoModel
from console_agent.persistence.storage import Store
from console_agent.security.policy import Policy


def make_parser():
    parser = argparse.ArgumentParser(description="Консольный агент с локальной моделью LM Studio")
    parser.add_argument("--store", default=".runs", help="хранилище вне workspace")
    subcommands = parser.add_subparsers(dest="command", required=True)
    add_start_parser(subcommands)
    for name in ("resume", "status", "tasks", "decide", "recover"):
        command = subcommands.add_parser(name)
        command.add_argument("run_id")
        if name == "decide":
            group = command.add_mutually_exclusive_group(required=True)
            group.add_argument("--approve", action="store_true")
            group.add_argument("--reject", action="store_true")
            command.add_argument("--reason", default="")
        elif name == "recover":
            command.add_argument("--choice", choices=("retry", "fail", "abort"), required=True)
    studio.add_commands(subcommands)
    return parser


def add_start_parser(subcommands):
    start = subcommands.add_parser("start")
    start.add_argument("task")
    start.add_argument(
        "--workspace", default="workspace", help="папка проекта (по умолчанию workspace)"
    )
    start.add_argument("--policy", default="policy.json")
    start.add_argument("--mode", choices=("safe", "auto"), default="safe")
    start.add_argument("--plan", action="store_true")
    start.add_argument("--demo", action="store_true", help="сценарий без API для защиты")
    budget.add_flags(start)


def print_state(runtime):
    state = runtime.state
    print(f"run_id: {state['run_id']}\nstatus: {state['status']}\nphase: {state['phase']}")
    print(f"workspace: {state['workspace']}")
    print(runtime.checklist())
    print("Бюджет:", json.dumps(state["spent"], ensure_ascii=False))
    print("Лимиты:", json.dumps(state["limits"], ensure_ascii=False))
    if state["status"] == "waiting_plan":
        print(json.dumps(state["plan"], ensure_ascii=False, indent=2))
        print(
            "Решение: python3 -m console_agent decide RUN_ID --approve (или --reject --reason ...)"
        )
    elif state["status"] == "waiting_action":
        call = state["calls"][state["pending_id"]]
        print("Ожидает подтверждения:", call["name"], json.dumps(call["args"], ensure_ascii=False))
    elif state["status"] == "uncertain":
        call = runtime.uncertainty()
        print("Неопределённый вызов:", call["id"], call["name"])
        print("Выберите recover RUN_ID --choice retry|fail|abort")
    if state.get("error"):
        print("Причина:", state["error"])
    if state.get("final"):
        print(state["final"])


def create_run(store, args):
    runtime = Runtime(store, Policy(args.policy, args.workspace))
    run_id = runtime.create(args.task, args.mode, args.plan, budget.limits_from_args(args))
    runtime.state["demo"] = args.demo
    runtime.save()
    return run_id


def load_runtime(store, run_id):
    state = store.load(run_id)
    runtime = Runtime(store, Policy(state["policy"], state["workspace"]))
    runtime.load(run_id)
    return runtime


def execute_command(runtime, args):
    if args.command == "tasks":
        print(runtime.checklist())
        for task in runtime.state["tasks"]:
            print(task["id"], "evidence:", task["evidence"])
        return 0
    if args.command == "decide":
        runtime.decide(args.approve, args.reason)
    elif args.command == "recover":
        runtime.recover(args.choice)
    if args.command != "status" and runtime.state["status"] in ("running", "model_error"):
        runtime.model = DemoModel() if runtime.state.get("demo") else LMStudio()
        runtime.run()
    print_state(runtime)
    failed = runtime.state["status"] in ("budget_exceeded", "model_error", "aborted")
    return int(failed)


def main(argv=None):
    args = make_parser().parse_args(argv)
    try:
        load_dotenv()
        if args.command in studio.COMMANDS:
            return studio.run(args)
        store = Store(args.store)
        run_id = create_run(store, args) if args.command == "start" else args.run_id
        with store.lock(run_id):
            return execute_command(load_runtime(store, run_id), args)
    except (ValueError, OSError, RuntimeError) as error:
        print(f"Ошибка: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
