"""Synchronous bridge to the official MCP stdio client."""

import asyncio
import json
import os

MAX_MESSAGE = 512 * 1024


def request(argv, timeout, cwd, tool=None, arguments=None):
    if len(json.dumps(arguments).encode()) > MAX_MESSAGE:
        raise ValueError("запрос MCP слишком велик")
    return asyncio.run(_request(argv, timeout, cwd, tool, arguments))


async def _request(argv, timeout, cwd, tool, arguments):
    try:
        from mcp import ClientSession, StdioServerParameters, types
        from mcp.client.stdio import stdio_client
        from mcp.shared.exceptions import McpError
    except ModuleNotFoundError as error:
        raise RuntimeError("Установите зависимости командой python -m pip install -e .") from error

    server = StdioServerParameters(command=argv[0], args=argv[1:], cwd=cwd,
                                   env={"PATH": os.defpath, "LANG": "C.UTF-8"})
    try:
        with open(os.devnull, "w") as stderr:
            async with asyncio.timeout(timeout), stdio_client(server, errlog=stderr) as streams:
                async with ClientSession(*streams) as session:
                    if (await session.initialize()).capabilities.tools is None:
                        raise ValueError("сервер MCP не объявил tools")
                    if tool is not None:
                        return bounded(await session.call_tool(tool, arguments))
                    definitions, cursor = [], None
                    for _ in range(16):
                        params = types.PaginatedRequestParams(cursor=cursor) if cursor else None
                        page = bounded(await session.list_tools(params=params))
                        definitions.extend(page["tools"])
                        cursor = page.get("nextCursor")
                        if not cursor:
                            return definitions
                    raise ValueError("слишком много страниц tools/list")
    except TimeoutError:
        raise TimeoutError("таймаут MCP") from None
    except (ExceptionGroup, McpError) as error:
        while isinstance(error, ExceptionGroup):
            error = error.exceptions[0]
        raise RuntimeError(f"Ошибка MCP: {error}") from None


def bounded(result):
    if len(result.model_dump_json().encode()) > MAX_MESSAGE:
        raise ValueError("ответ MCP слишком велик")
    return result.model_dump(mode="json", exclude_none=True)
