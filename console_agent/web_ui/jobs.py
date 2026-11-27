import threading
import uuid


class Jobs:
    def __init__(self):
        self.lock = threading.Lock()
        self.jobs = {}

    def start(self, operation):
        with self.lock:
            if any(job["status"] == "running" for job in self.jobs.values()):
                raise ValueError("дождитесь завершения текущей операции")
            identifier = uuid.uuid4().hex
            self.jobs[identifier] = {"status": "running"}
            if len(self.jobs) > 64:
                self.jobs.pop(next(iter(self.jobs)))
        threading.Thread(target=self.run, args=(identifier, operation), daemon=True).start()
        return {"job": identifier}

    def run(self, identifier, operation):
        try:
            result = {"status": "done", "result": operation()}
        except (RuntimeError, ValueError, OSError, KeyError, TypeError) as error:
            result = {"status": "error", "error": str(error)}
        except Exception:
            result = {"status": "error", "error": "внутренняя ошибка"}
        with self.lock:
            self.jobs[identifier] = result

    def get(self, identifier):
        with self.lock:
            return self.jobs[identifier]
