import re
import shutil
from pathlib import Path

from console_agent.mcp.stdio import request
from console_agent.security.schema import validate

MCP_DATA = Path(__file__).with_name("data")
MCP_PACKAGE = "@modelcontextprotocol/server-filesystem"
MCP_ALIAS = re.compile(r"[a-z][a-z0-9_]{0,19}")


def validate_connection(spec, *, absolute=False):
    argv = spec.get("argv")
    if (not isinstance(argv, list) or not argv or not isinstance(argv[0], str) or not argv[0]
            or any(not isinstance(item, str) or "\0" in item for item in argv)):
        raise ValueError("MCP argv должен быть непустым массивом строк")
    if absolute and argv != ["@filesystem"] and not Path(argv[0]).is_absolute():
        raise ValueError("для MCP нужен абсолютный путь к исполняемому файлу")
    timeout = spec.get("timeout", 5)
    if type(timeout) not in (int, float) or not 0.1 <= timeout <= 30:
        raise ValueError("таймаут MCP должен быть от 0.1 до 30 секунд")
    if type(spec.get("enabled", True)) is not bool:
        raise ValueError("поле enabled должно быть булевым")


def filesystem_command():
    node = shutil.which("node")
    executable = Path(__file__).resolve().parents[2] / "node_modules/.bin/mcp-server-filesystem"
    if not node or not executable.is_file():
        raise ValueError(f"Установите Node.js и выполните npm install для {MCP_PACKAGE}")
    return [node, str(executable), "--read-only", "--confine-roots", str(MCP_DATA)]


class MCPTools:
    def __init__(self, policy):
        self.policy = policy
        self.settings = {}
        self.tools = {}

    def launch(self, alias, spec, tool=None, arguments=None):
        self.policy.reload()
        rules = self.policy.data.get("mcp", {}).get(alias, {})
        if not rules.get("argv") or spec.get("argv") != rules["argv"]:
            raise ValueError(f"MCP {alias}: команда не разрешена policy")
        if not rules.get("connection", {}).get("enabled", True):
            raise ValueError(f"MCP {alias}: сервер отключён")
        argv = spec["argv"]
        cwd = self.policy.filename.parent
        if argv == ["@filesystem"]:
            argv, cwd = filesystem_command(), MCP_DATA
        elif not Path(argv[0]).is_absolute():
            raise ValueError("для MCP нужен абсолютный путь к исполняемому файлу")
        return request(argv, spec.get("timeout", 5), cwd, tool, arguments)

    def discover(self, servers):
        errors = []
        for alias, spec in servers.items():
            if not spec.get("enabled", True):
                continue
            try:
                if not MCP_ALIAS.fullmatch(alias):
                    raise ValueError("недопустимый MCP alias")
                definitions = self.launch(alias, spec)
                rules = self.policy.data["mcp"][alias]
                permitted = set(rules.get("allow", [])) - set(rules.get("deny", []))
                snapshot = {}
                for tool in definitions:
                    name = tool["name"]
                    if name not in permitted:
                        continue
                    qualified = f"mcp_{alias}_{name}"
                    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", qualified):
                        raise ValueError("имя MCP-инструмента несовместимо с API модели")
                    if qualified in snapshot or qualified in self.tools:
                        raise ValueError("конфликт имён MCP-инструментов")
                    schema = tool["inputSchema"]
                    if not isinstance(schema, dict) or schema.get("type") != "object":
                        raise ValueError("ожидается объектная inputSchema")
                    snapshot[qualified] = {"server": alias, "tool": name,
                                           "description": tool.get("description") or name,
                                           "parameters": schema}
                self.tools.update(snapshot)
                self.settings[alias] = spec
            except (KeyError, TypeError, ValueError, OSError, RuntimeError) as error:
                errors.append({"server": alias, "error": str(error)})
        return errors

    def check(self, name, args, phase, mode):
        entry = self.tools[name]
        server = entry["server"]
        rule = self.policy.data.get("mcp", {}).get(server, {})
        if (self.settings[server]["argv"] != rule.get("argv")
                or not rule.get("connection", {}).get("enabled", True)
                or entry["tool"] not in rule.get("allow", [])
                or entry["tool"] in rule.get("deny", [])):
            raise ValueError("MCP-инструмент запрещён policy")
        if phase == "planning":
            raise ValueError("MCP-вызовы разрешены после утверждения плана")
        validate(args, entry["parameters"])
        return not self.read_only(name) and mode == "safe"

    def read_only(self, name):
        entry = self.tools[name]
        rules = self.policy.data.get("mcp", {}).get(entry["server"], {})
        return entry["tool"] in rules.get("read_only", [])

    def execute(self, name, args):
        entry = self.tools[name]
        server, tool = entry["server"], entry["tool"]
        result = self.launch(server, self.settings[server], tool, args)
        if result.get("isError"):
            return {"ok": False, "error": "Ошибка MCP", "details": result.get("content")}
        return {"ok": True, "data": result.get("structuredContent", result.get("content"))}
