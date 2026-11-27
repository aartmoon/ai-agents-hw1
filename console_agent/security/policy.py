import json
import shlex
from pathlib import Path

from console_agent.security.schema import DEFINITIONS, validate


class Policy:
    def __init__(self, filename, workspace):
        self.filename = Path(filename).resolve()
        self.root = Path(workspace).resolve(strict=True)
        if self.filename.is_relative_to(self.root):
            raise ValueError("policy должна находиться вне workspace")
        self.reload()

    def reload(self) -> None:
        self.data = json.loads(self.filename.read_text())
        self.allow = self._directories("allow")
        self.deny = self._directories("deny")
        if not self.allow:
            raise ValueError("directories.allow не может быть пустым")
        self.commands = self.data["commands"]
        for command in self.commands["allow"]:
            self.simple_command(command)

    def _directories(self, key):
        result = []
        for raw in self.data["directories"][key]:
            path = (self.root / raw).resolve()
            if not path.is_relative_to(self.root):
                raise ValueError("директория policy вне workspace")
            result.append(path)
        return result

    @staticmethod
    def simple_command(command: str) -> list[str]:
        if any(character in command for character in "|;&<>`$\n\r\\(){}*?~"):
            raise ValueError("сложный Bash-синтаксис запрещён")
        parts = shlex.split(command)
        if not parts or any(item in ("-c", "--command") for item in parts):
            raise ValueError("вложенные команды запрещены")

        if any("/" in item or item in (".", "..") for item in parts):
            raise ValueError("пути в аргументах Bash запрещены")
        return parts

    def path(self, raw: str, write: bool = False) -> Path:
        relative_path = Path(raw)
        if relative_path.is_absolute() or ".." in relative_path.parts:
            raise ValueError("нужен относительный путь без ..")
        unresolved_path = self.root / relative_path

        for part in [unresolved_path, *unresolved_path.parents]:
            if part == self.root.parent:
                break
            if part.is_symlink():
                raise ValueError("симлинки запрещены")
        path = unresolved_path.resolve()
        if not path.is_relative_to(self.root):
            raise ValueError("путь вне workspace")
        if any(path.is_relative_to(item) for item in self.deny):
            raise ValueError("директория запрещена policy")
        if not any(path.is_relative_to(item) for item in self.allow):
            raise ValueError("директория не разрешена policy")
        if path == self.filename:
            raise ValueError("изменение policy запрещено")
        if any(path.match(pattern) for pattern in self.data.get("private_files", [])):
            raise ValueError("этот файл закрыт policy")
        if write and any(path.match(pattern) for pattern in self.data.get("protected_files", [])):
            raise ValueError("этот файл защищён от изменений")
        return path

    @staticmethod
    def check_mode(mode):
        if mode not in ("safe", "auto"):
            raise ValueError("неизвестный режим")

    def check(self, name, args, phase, mode) -> bool:
        """Проверить вызов; вернуть True, если требуется подтверждение"""
        self.reload()
        if name not in DEFINITIONS or name in self.data.get("disabled_tools", []):
            raise ValueError("неизвестный инструмент")
        validate(args, DEFINITIONS[name]["parameters"])
        self.check_mode(mode)
        if phase == "planning" and name not in ("read_file", "list_files", "submit_plan"):
            raise ValueError("до утверждения плана разрешено только чтение")
        if phase == "execution" and name == "submit_plan":
            raise ValueError("план уже утверждён")
        if name == "Bash":
            self.simple_command(args["command"])
            command = args["command"]
            if command in self.commands["deny"] or command not in self.commands["allow"]:
                raise ValueError("команда запрещена или явно не разрешена")
            if not self.path(args["cwd"]).is_dir():
                raise ValueError("cwd не является директорией")
        elif name in ("list_files", "read_file", "write_file", "delete_file"):
            path = self.path(args["path"], write=name in ("write_file", "delete_file"))
            if name in ("write_file", "delete_file") and path == self.root:
                raise ValueError("операция требует путь файла")
        if name == "delete_file":
            return True
        return mode == "safe" and name in ("write_file", "Bash")
