"""
ScrapeFlow MCP server.

Exposes the tools registered in ``tools/`` to LLM agents; each module's docstring says what
its tools cover. A tool call is validated against its input schema, then run with an API
client holding the caller's key.

  python server.py           stdio; the key is SCRAPEFLOW_API_KEY
  python server.py --http    streamable HTTP at /mcp; each request carries its own key, as
                             X-API-Key or Authorization: Bearer
"""

import json
import sys
from collections.abc import Mapping
from typing import Any

import jsonschema
import mcp.server.stdio
import mcp.types as types
import structlog
import uvicorn
from mcp.server import Server
from mcp.server.context import ServerRequestContext
from starlette.datastructures import Headers
from starlette.requests import Request
from starlette.responses import JSONResponse, PlainTextResponse
from starlette.routing import Route
from starlette.types import ASGIApp, Receive, Scope, Send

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


def request_key(headers: Mapping[str, str]) -> str | None:
    """The caller's API key: X-API-Key, else an Authorization: Bearer token."""
    if key := headers.get("x-api-key", "").strip():
        return key
    scheme, _, token = headers.get("authorization", "").partition(" ")
    if scheme.lower() == "bearer" and token.strip():
        return token.strip()
    return None


async def handle_call_tool(
    ctx: ServerRequestContext, params: types.CallToolRequestParams
) -> types.CallToolResult:
    if ctx.request is None:  # stdio
        api_key = settings.scrapeflow_api_key
    else:
        api_key = request_key(ctx.request.headers)
        if api_key is None:  # RequireKey refuses these before they reach a handler
            return _error("No API key: send X-API-Key or Authorization: Bearer.")
    return await run_tool(params.name, params.arguments or {}, api_key)


app = Server(
    "scrapeflow",
    version="0.1.0",
    on_list_tools=handle_list_tools,
    on_call_tool=handle_call_tool,
)


class RequireKey:
    """ASGI: answer 401 to any /mcp request that carries no API key. Whether the key is
    valid is the API's to say, on each tool call."""

    def __init__(self, inner: ASGIApp):
        self.inner = inner

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope["path"].startswith("/mcp"):
            if request_key(Headers(scope=scope)) is None:
                response = JSONResponse(
                    {
                        "error": "Send your ScrapeFlow API key as X-API-Key or Authorization: Bearer."
                    },
                    status_code=401,
                    headers={"WWW-Authenticate": 'Bearer realm="scrapeflow"'},
                )
                await response(scope, receive, send)
                return
        await self.inner(scope, receive, send)


async def _healthz(request: Request) -> PlainTextResponse:
    return PlainTextResponse("ok")


def http_app() -> ASGIApp:
    # Stateless + JSON: any replica answers any request, and no tool streams to the client.
    return RequireKey(
        app.streamable_http_app(
            streamable_http_path="/mcp",
            stateless_http=True,
            json_response=True,
            host=settings.mcp_http_host,
            custom_starlette_routes=[Route("/healthz", _healthz)],
        )
    )


async def _run_stdio() -> None:
    async with mcp.server.stdio.stdio_server() as (read_stream, write_stream):
        await app.run(read_stream, write_stream, app.create_initialization_options())


def main() -> None:
    if "--http" in sys.argv[1:]:
        uvicorn.run(
            http_app(), host=settings.mcp_http_host, port=settings.mcp_http_port, log_config=None
        )
    else:
        import asyncio

        asyncio.run(_run_stdio())


if __name__ == "__main__":
    main()
