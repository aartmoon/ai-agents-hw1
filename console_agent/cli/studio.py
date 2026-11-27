import argparse
import json
from pathlib import Path

from console_agent.cli import budget
from console_agent.evaluation.report import markdown
from console_agent.evaluation.runner import compare_ab
from console_agent.studio.sessions import Sessions

COMMANDS = {"chat", "doctor", "eval", "market", "ui"}


def add_commands(subcommands):
    for name in sorted(COMMANDS):
        command = subcommands.add_parser(name)
        command.add_argument("--config", default="tracker/settings.json")
        command.add_argument("--data", default=".studio")
        if name == "chat":
            command.add_argument("--session")
            command.add_argument("--mode", choices=("safe", "auto"))
            command.add_argument("--workspace")
            command.add_argument("--policy")
            command.add_argument("--plan", action=argparse.BooleanOptionalAction, default=None)
            budget.add_flags(command)
        if name == "doctor":
            command.add_argument("session")
        if name == "eval":
            command.add_argument("--output", default=".studio/eval/skills")
        if name == "ui":
            command.add_argument("--port", default=8765, type=int)
        if name == "market":
            action = command.add_subparsers(dest="market_action", required=True)
            action.add_parser("status")
            action.add_parser("refresh")
            search = action.add_parser("search")
            search.add_argument("query", default="", nargs="?")
            install = action.add_parser("install")
            install.add_argument("source")
            install.add_argument("name")
            rollback = action.add_parser("rollback")
            rollback.add_argument("name")


def print_json(value):
    print(json.dumps(value, ensure_ascii=False, indent=2))


def run(args):
    studio = Sessions(args.data, args.config)
    if args.command == "chat":
        settings = studio.settings.get(policy_path=args.policy)
        for field in ("mode", "workspace", "plan"):
            value = getattr(args, field)
            if value is not None:
                settings[field] = value
        settings["limits"] |= budget.limits_from_args(args)
        chat(studio, args.session, settings)
    elif args.command == "doctor":
        print_json(studio.doctor(args.session))
    elif args.command == "eval":
        result = compare_ab(studio, args.output)
        print(markdown(result["summary"]))
        print(Path(result["path"]) / "trials.json")
    elif args.command == "market":
        market = studio.market()
        actions = {
            "status": market.state,
            "refresh": lambda: market.refresh(force=True),
            "search": lambda: market.search(args.query),
            "install": lambda: market.install(args.source, args.name),
            "rollback": lambda: market.rollback(args.name),
        }
        print_json(actions[args.market_action]())
    elif args.command == "ui":
        from console_agent.web_ui.server import serve
        serve(studio, args.port)
    return 0


def chat(studio, session_id, settings=None):
    studio.on_event = show_event
    session_id = session_id or studio.create()
    print(f"Сессия {session_id}. /help — команды")
    show_history(studio, session_id)
    help_text = ("/approve · /reject ПРИЧИНА · /resume · /recover retry|fail|abort · "
                 "/stats · /doctor · /sessions · /open ID · /exit")
    settings = settings or studio.settings.get()
    while True:
        try:
            query = input("Вы > ").strip()
            if query in ("/exit", "/quit"):
                break
            if not query:
                continue
            command, _, parameter = query.partition(" ")
            if command == "/help":
                print(help_text)
            elif command == "/sessions":
                print_json(studio.list())
            elif command == "/open":
                show_history(studio, parameter)
                session_id = parameter
                print(f"Открыта сессия {session_id}")
            elif command == "/stats":
                print_json(studio.describe(session_id)["statistics"])
            elif command == "/doctor":
                print_json(studio.doctor(session_id))
            elif command in ("/approve", "/reject", "/resume", "/recover") or not command.startswith("/"):
                process_turn(studio, session_id, query, command, parameter, settings)
            else:
                print(help_text)
        except (KeyboardInterrupt, EOFError):
            print()
            break
        except (ValueError, OSError, RuntimeError) as error:
            print(f"Ошибка: {error}")


def process_turn(studio, session_id, query, command, parameter, settings):
    if command in ("/approve", "/reject"):
        studio.continue_run(session_id, "decide", approve=command == "/approve", reason=parameter)
    elif command == "/resume":
        studio.continue_run(session_id, "resume")
    elif command == "/recover":
        studio.continue_run(session_id, "recover", choice=parameter)
    else:
        studio.start(session_id, query, settings=settings)
    session = studio.describe(session_id)
    last = session["history"][-1]
    if session["pending"]:
        print_json(session["pending"])
        print("Ожидается /approve или /reject ПРИЧИНА")
    elif last["answer"]:
        print(f"Агент: {last['answer']}")
    elif last["error"]:
        print(f"Ошибка: {last['error']}")
    else:
        print(last["status"])


def show_history(studio, session_id):
    for turn in studio.describe(session_id)["history"]:
        print(f"Вы: {turn['query']}")
        if turn["answer"]:
            print(f"Агент: {turn['answer']}")


def show_event(event):
    kind, data = event["type"], event["data"]
    if kind in ("skill_loaded", "tool_call", "tool_result", "tool_denied", "mcp_call", "market_notice"):
        label = data.get("name") or data.get("qualified")
        result = data.get("result", {})
        detail = data.get("error") or result.get("error") or ("ok" if result else "")
        print(f"[{kind}] {label or json.dumps(data, ensure_ascii=False)} {detail}", flush=True)
    elif kind == "model_usage":
        print(f"[usage] input {data.get('input_tokens')} · output {data.get('output_tokens')}", flush=True)
    elif kind in ("skills_discovered", "mcp_discovered"):
        print(f"[{kind}] {len(data.get('skills', data.get('tools', [])))}", flush=True)
        for error in data["errors"]:
            print(f"[error] {error['error']}", flush=True)
