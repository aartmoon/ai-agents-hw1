import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from console_agent.web_ui.api import API

HOST = "127.0.0.1"
ASSETS = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/dom.js": ("dom.js", "text/javascript; charset=utf-8"),
    "/panels.js": ("panels.js", "text/javascript; charset=utf-8"),
}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def respond(self, status, content, media="application/json; charset=utf-8"):
        self.send_response(status)
        self.send_header("Content-Type", media)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; frame-ancestors 'none'; form-action 'self'")
        self.end_headers()
        self.wfile.write(content)

    def json(self, status, result):
        self.respond(status, json.dumps(result, ensure_ascii=False).encode())

    def local(self):
        return self.headers.get("Host") == f"{HOST}:{self.server.server_port}"

    def do_GET(self):
        if not self.local():
            return self.json(403, {"error": "допускается только локальный адрес"})
        target = urlsplit(self.path)
        if target.path in ASSETS:
            name, media = ASSETS[target.path]
            path = Path(__file__).with_name("static") / name
            return self.respond(200, path.read_bytes(), media)
        if not target.path.startswith("/api/"):
            return self.json(404, {"error": "страница не найдена"})
        self.handle_api(lambda: self.server.api.get(target.path[5:], parse_qs(target.query)))

    def do_POST(self):
        origin = f"http://{HOST}:{self.server.server_port}"
        if (not self.local() or self.headers.get("Origin") != origin
                or self.headers.get_content_type() != "application/json"):
            return self.json(403, {"error": "ожидается JSON-запрос с локальной страницы"})
        if not self.path.startswith("/api/"):
            return self.json(404, {"error": "страница не найдена"})

        def operation():
            length = int(self.headers.get("Content-Length", "-1"))
            if not 0 <= length <= 128 * 1024:
                raise ValueError("размер запроса вне лимита")
            data = json.loads(self.rfile.read(length))
            if not isinstance(data, dict):
                raise ValueError("ожидается JSON-объект")
            return self.server.api.post(self.path[5:], data)

        self.handle_api(operation)

    def handle_api(self, operation):
        try:
            self.json(200, operation())
        except (KeyError, FileNotFoundError):
            self.json(404, {"error": "запись не найдена"})
        except (ValueError, OSError, RuntimeError, TypeError) as error:
            self.json(400, {"error": str(error)})


def serve(studio, port):
    with ThreadingHTTPServer((HOST, port), Handler) as server:
        server.api = API(studio)
        print(f"Учебный трекер: http://{HOST}:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
