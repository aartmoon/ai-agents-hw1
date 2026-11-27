import argparse
import json
from pathlib import Path

from console_agent.agent.config import DEFAULT_LIMITS

FLAGS = {
    "model_requests": "число запросов к модели",
    "tool_calls": "число вызовов инструментов",
    "side_effects": "число операций с побочными эффектами",
    "result_bytes": "общий объём ответов инструментов в байтах",
}


def nonnegative(value):
    try:
        number = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError("ожидается неотрицательное целое число") from None
    if number < 0:
        raise argparse.ArgumentTypeError("ожидается неотрицательное целое число")
    return number


def add_flags(parser):
    group = parser.add_argument_group("Лимиты запуска")
    group.add_argument("--limits", help="JSON-файл с лимитами")
    for name, description in FLAGS.items():
        group.add_argument("--" + name.replace("_", "-"), type=nonnegative, help=description)


def limits_from_args(args):
    limits = json.loads(Path(args.limits).read_text()) if args.limits else {}
    if not isinstance(limits, dict):
        raise ValueError("файл лимитов должен содержать JSON-объект")
    return limits | {key: getattr(args, key) for key in DEFAULT_LIMITS if getattr(args, key) is not None}
