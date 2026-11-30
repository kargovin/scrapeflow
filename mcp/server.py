"""
ScrapeFlow MCP server (stdio transport).

Exposes the tools registered in ``tools/`` to LLM agents; each module's docstring says what
its tools cover. A tool call is validated against its input schema, then run with an API
client holding the caller's key.
"""

import json
import sys
from typing import Any

import jsonschema
import mcp.server.stdio
import mcp.types as types
import structlog
from mcp.server import Server
from mcp.server.context import ServerRequestContext

import tools  # noqa: F401  (registers every tool)
from client import Api, ApiError, make_client
from config import settings
from tools.registry import TOOLS, call

# stdout is the protocol channel on the stdio transport.
structlog.configure(logger_factory=structlog.PrintLoggerFactory(file=sys.stderr))
log = structlog.get_logger()

MCP_TOOLS = [
    types.Tool(name=t.name, description=t.description, input_schema=t.input_schema)
    for t in TOOLS.values()
]


async def handle_list_tools(
    ctx: ServerRequestContext, params: types.PaginatedRequestParams | None
) -> types.ListToolsResult:
    return types.ListToolsResult(tools=MCP_TOOLS)


def _error(message: str) -> types.CallToolResult:
    return types.CallToolResult(content=[types.TextContent(text=message)], is_error=True)


async def run_tool(name: str, arguments: dict[str, Any], api_key: str) -> types.CallToolResult:
    """Validate, call with a client for api_key, and turn a failure into an error result."""
    log.info("tool_called", tool=name, arguments=arguments)
    if name not in TOOLS:
        return _error(f"unknown tool: {name}")
    # mcp 2.x validates no arguments and answers a raised error with a bare internal error.
    try:
        jsonschema.validate(arguments, TOOLS[name].input_schema)
    except jsonschema.ValidationError as exc:
        return _error(f"Input validation error: {exc.message}")
    try:
        async with make_client(api_key) as http:
            result = await call(Api(http), name, arguments)
    except ApiError as exc:
        return _error(str(exc))
    except Exception as exc:
        log.exception("tool_failed", tool=name)
        return _error(str(exc))
    return types.CallToolResult(content=[types.TextContent(text=json.dumps(result, indent=2))])


async def handle_call_tool(
    ctx: ServerRequestContext, params: types.CallToolRequestParams
) -> types.CallToolResult:
    return await run_tool(params.name, params.arguments or {}, settings.scrapeflow_api_key)


app = Server(
    "scrapeflow",
    version="0.1.0",
    on_list_tools=handle_list_tools,
    on_call_tool=handle_call_tool,
)


async def _run() -> None:
    async with mcp.server.stdio.stdio_server() as (read_stream, write_stream):
        await app.run(read_stream, write_stream, app.create_initialization_options())


def main() -> None:
    import asyncio

    asyncio.run(_run())


if __name__ == "__main__":
    main()
