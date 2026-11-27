"""Small stdio fixture for tests that do not install Node packages."""

import json
import sys


def respond(method, params):
    if method == "initialize":
        return {"protocolVersion": params["protocolVersion"], "capabilities": {"tools": {}},
                "serverInfo": {"name": "test-filesystem", "version": "1.0.0"}}
    if method == "tools/list":
        return {"tools": [{"name": name, "inputSchema": {
            "type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"],
        }} for name in ("read_text_file", "write_file")]}
    path = params["arguments"]["path"]
    if path == "archive.json":
        return {"isError": True, "content": [{"type": "text", "text": "ENOENT: archive.json"}]}
    return {"structuredContent": {"content": '[{"id":"T11"},{"id":"T13"}]'}}


if __name__ == "__main__":
    for line in sys.stdin:
        request = json.loads(line)
        if "id" in request:
            print(json.dumps({"jsonrpc": "2.0", "id": request["id"],
                              "result": respond(request["method"], request.get("params", {}))}), flush=True)
