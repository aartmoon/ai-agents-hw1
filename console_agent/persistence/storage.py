import contextlib
import fcntl
import json
import os
import re
import tempfile
from pathlib import Path


class Store:
    def __init__(self, directory):
        self.root = Path(directory).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def path(self, run_id):
        if not re.fullmatch(r"[a-zA-Z0-9_-]{1,80}", run_id):
            raise ValueError("недопустимый run_id")
        return self.root / f"{run_id}.json"

    @contextlib.contextmanager
    def lock(self, run_id):
        with self.path(run_id).with_suffix(".lock").open("a") as stream:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
            yield

    def load(self, run_id):
        return json.loads(self.path(run_id).read_text())

    def save(self, state):
        """Атомарно заменить снимок, сбросив на диск файл и запись каталога"""
        target = self.path(state["run_id"])
        file_descriptor, temporary = tempfile.mkstemp(dir=self.root, prefix=".state-")
        try:
            with os.fdopen(file_descriptor, "w") as stream:
                json.dump(state, stream, ensure_ascii=False, indent=2)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, target)
            directory_descriptor = os.open(self.root, os.O_RDONLY)
            try:
                os.fsync(directory_descriptor)
            finally:
                os.close(directory_descriptor)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)
