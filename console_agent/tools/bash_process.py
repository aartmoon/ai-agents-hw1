import os
import selectors
import signal
import subprocess
import time
from typing import NamedTuple


class OutputStatus(NamedTuple):
    truncated: bool = False
    timed_out: bool = False


def bash(command, cwd, output_limit, timeout):
    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "LANG": "C.UTF-8",
        "PYTHONDONTWRITEBYTECODE": "1",
        "HOME": str(cwd),
    }
    process = subprocess.Popen(
        ["bash", "--noprofile", "--norc", "-c", command],
        cwd=cwd,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        start_new_session=True,
    )
    streams = selectors.DefaultSelector()
    streams.register(process.stdout, selectors.EVENT_READ, "stdout")
    streams.register(process.stderr, selectors.EVENT_READ, "stderr")
    chunks = {"stdout": bytearray(), "stderr": bytearray()}
    deadline = time.monotonic() + timeout
    try:
        truncated, timed_out = collect_output(streams, chunks, output_limit, deadline)
        if not truncated and not timed_out:
            timed_out = wait_for_exit(process, deadline)
    finally:
        stop_process(process, streams)
    return {
        "ok": process.returncode == 0 and not timed_out and not truncated,
        "stdout": chunks["stdout"].decode("utf-8", errors="replace"),
        "stderr": chunks["stderr"].decode("utf-8", errors="replace"),
        "exit_code": process.returncode,
        "timed_out": timed_out,
        "truncated": truncated,
    }


def collect_output(streams, chunks, limit, deadline) -> OutputStatus:
    used = 0
    while streams.get_map():
        remaining_time = deadline - time.monotonic()
        if remaining_time <= 0:
            return OutputStatus(timed_out=True)
        for key, _ in streams.select(min(0.1, remaining_time)):
            data = os.read(key.fileobj.fileno(), 8192)
            if not data:
                streams.unregister(key.fileobj)
                continue
            available = max(0, limit - used)
            chunks[key.data].extend(data[:available])
            used += min(len(data), available)
            if len(data) > available:
                return OutputStatus(truncated=True)
    return OutputStatus()


def wait_for_exit(process, deadline) -> bool:
    """Дождаться процесса; вернуть True при превышении срока"""
    try:
        process.wait(timeout=max(0.01, deadline - time.monotonic()))
        return False
    except subprocess.TimeoutExpired:
        return True


def stop_process(process, streams):
    # Завершаем всю группу: дочерние процессы могут пережить сам Bash.
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    process.wait()
    streams.close()
    process.stdout.close()
    process.stderr.close()
