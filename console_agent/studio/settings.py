import fcntl
import re
from pathlib import Path

from console_agent.agent.config import DEFAULT_LIMITS
from console_agent.mcp.tools import MCP_ALIAS, validate_connection
from console_agent.security.policy import Policy
from console_agent.studio.files import read_json, write_json


class Settings:
    def __init__(self, root, config):
        self.override = Path(root) / "settings.json"
        self.config = Path(config).resolve(strict=True)

    def get(self, *, managed=True, policy_path=None):
        data = read_json(self.config) | read_json(self.override, {})
        if policy_path is not None:
            data["policy"] = str(Path(policy_path).resolve())
        for field in ("workspace", "policy"):
            data[field] = self.resolve(data[field])
        data["skill_roots"] = [self.resolve(path) for path in data["skill_roots"]]
        for source in data["markets"].values():
            source["index"] = self.resolve(source["index"])
        if managed:
            policy = read_json(data["policy"], {})
            for alias, rule in policy.get("mcp", {}).items():
                if "connection" in rule:
                    data["servers"][alias] = rule["connection"] | {"argv": rule["argv"]}
        return data

    def resolve(self, path):
        return str((self.config.parent / path).resolve())

    def save(self, data):
        fields = set(read_json(self.config))
        if not isinstance(data, dict) or set(data) - fields:
            raise ValueError("неизвестное поле настроек")
        values = self.get(managed=False) | data
        for key in ("workspace", "policy", "model"):
            if not isinstance(values[key], str):
                raise ValueError(f"{key} должен быть строкой")
        if values["mode"] not in ("safe", "auto") or type(values["plan"]) is not bool:
            raise ValueError("некорректный режим")
        limits = values["limits"]
        if (not isinstance(limits, dict) or set(limits) - DEFAULT_LIMITS.keys()
                or any(type(value) is not int or value < 0 for value in limits.values())):
            raise ValueError("некорректные лимиты")
        for key in ("skill_roots", "disabled_skills"):
            if not isinstance(values[key], list) or any(not isinstance(s, str) for s in values[key]):
                raise ValueError(f"{key} должен быть списком строк")
        for section, allowed in (
            ("servers", {"argv", "enabled", "timeout"}),
            ("markets", {"index", "watch", "auto_update"}),
        ):
            rows = values[section]
            if not isinstance(rows, dict):
                raise ValueError(f"{section} должен быть объектом")
            for row in rows.values():
                if not isinstance(row, dict) or set(row) - allowed:
                    raise ValueError(f"некорректные поля в {section}")
                if section == "servers":
                    validate_connection(row)
                elif not isinstance(row.get("index"), str):
                    raise ValueError("маркет требует путь к каталогу")
                for key in allowed & {"watch", "auto_update"}:
                    if key in row and type(row[key]) is not bool:
                        raise ValueError(f"поле {key} должно быть булевым")
        write_json(self.override, values)
        return self.get()

    def mcp_connections(self):
        settings = self.get()
        policy = Policy(settings["policy"], settings["workspace"])
        rules = policy.data.get("mcp", {})
        return {alias: spec | {key: rules.get(alias, {}).get(key, [])
                               for key in ("allow", "deny", "read_only")}
                for alias, spec in settings["servers"].items()}

    def save_mcp_connection(self, data):
        fields = {"alias", "argv", "enabled", "timeout", "allow", "deny", "read_only"}
        if not isinstance(data, dict) or set(data) != fields:
            raise ValueError("укажите параметры MCP и правила доступа")
        alias = data["alias"]
        if not isinstance(alias, str) or not MCP_ALIAS.fullmatch(alias):
            raise ValueError("MCP alias: от 1 до 20 строчных латинских букв, цифр или _, первая — буква")
        validate_connection(data, absolute=True)
        for key in ("allow", "deny", "read_only"):
            tools = data[key]
            if (not isinstance(tools, list) or any(not isinstance(name, str) or
                    not re.fullmatch(r"[a-zA-Z0-9_-]+", name) or len(f"mcp_{alias}_{name}") > 64
                    for name in tools) or len(set(tools)) != len(tools)):
                raise ValueError(f"{key}: укажите уникальные имена инструментов MCP")
        if set(data["read_only"]) - (set(data["allow"]) - set(data["deny"])):
            raise ValueError("инструменты только для чтения должны быть разрешены policy")

        settings = self.get(managed=False)
        policy = Policy(settings["policy"], settings["workspace"])
        lock = policy.filename.with_name(f".{policy.filename.name}.mcp.lock")
        with lock.open("a") as stream:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
            policy.reload()
            rule = {key: data[key] for key in ("argv", "allow", "deny", "read_only")}
            rule["connection"] = {key: data[key] for key in ("enabled", "timeout")}
            policy.data.setdefault("mcp", {})[alias] = rule
            write_json(policy.filename, policy.data)
        return {"alias": alias}
