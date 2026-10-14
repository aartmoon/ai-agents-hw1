from console_agent.tools.bash_process import bash

DEFAULT_BASH_OUTPUT_BYTES = 16_384
DEFAULT_BASH_TIMEOUT_SECONDS = 10


class Executor:
    def __init__(self, policy):
        self.policy = policy

    def execute(self, name, args, limit):
        policy = self.policy
        if name == "Bash":
            return bash(
                args["command"],
                policy.path(args["cwd"]),
                min(limit, policy.data.get("bash_output_bytes", DEFAULT_BASH_OUTPUT_BYTES)),
                policy.data.get("bash_timeout_seconds", DEFAULT_BASH_TIMEOUT_SECONDS),
            )
        path = policy.path(args["path"], write=name in ("write_file", "delete_file"))
        if name == "list_files":
            return self.list_files(path, limit)
        if name == "read_file":
            return self.read_file(path, limit)
        if name == "write_file":
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(args["content"], encoding="utf-8")
            return {"ok": True, "path": args["path"]}
        if name == "delete_file":
            path.unlink()
            return {"ok": True, "path": args["path"]}
        raise ValueError("инструмент не является файловым инструментом")

    def list_files(self, path, limit):
        paths = []
        size = 0
        for item in sorted(path.rglob("*")):
            relative = str(item.relative_to(self.policy.root))
            try:
                self.policy.path(relative)
            except ValueError:
                continue
            if item.is_file() and "__pycache__" not in item.parts:
                size += len(relative.encode()) + 4
                if size > limit:
                    return {"ok": True, "files": paths, "truncated": True}
                paths.append(relative)
        return {"ok": True, "files": paths, "truncated": False}

    def read_file(self, path, limit):
        if path.is_dir():
            files = self.list_files(path, 512)["files"]
            raise IsADirectoryError(
                "read_file требует путь к конкретному файлу, а не каталогу. "
                f"Выберите файл из списка: {', '.join(files)}"
            )
        with path.open("rb") as stream:
            data = stream.read(limit + 1)
        return {
            "ok": True,
            "content": data[:limit].decode("utf-8", errors="replace"),
            "truncated": len(data) > limit,
        }
