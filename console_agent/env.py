import os
from pathlib import Path


def load_dotenv(filename=".env"):

    path = Path(filename)
    if not path.is_file():
        return

    for number, raw_line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].lstrip()
        if "=" not in line:
            raise ValueError(f"{path}:{number}: ожидалось ИМЯ=ЗНАЧЕНИЕ")

        name, value = line.split("=", 1)
        name = name.strip()
        value = value.strip()
        if not name.isidentifier():
            raise ValueError(f"{path}:{number}: неверное имя переменной")
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        os.environ.setdefault(name, value)
