"""
ScrapeFlow MCP server (stdio transport).

Exposes four tools to LLM agents:
  scrape_url      — submit a single-URL scrape job, poll until done, return content
  get_result      — fetch stored result content for a completed job by job_id
  get_job_status  — fetch current status of a job by job_id
  list_jobs       — paginated list of the authenticated user's jobs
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

from client import ApiError
from tools.get_job_status import get_job_status
from tools.get_result import get_result
from tools.list_jobs import list_jobs
from tools.scrape_url import scrape_url

# stdout is the protocol channel on the stdio transport.
structlog.configure(logger_factory=structlog.PrintLoggerFactory(file=sys.stderr))
log = structlog.get_logger()

TOOLS = [
    types.Tool(
        name="scrape_url",
        description=(
            "Submit a single URL scrape job to ScrapeFlow and return the result. "
            "Single URL only — pass one URL per call. "
            "When wait_for_result is true (default), blocks until the job completes "
            "and returns the content. When false, returns immediately with the job_id."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "url": {"type": "string", "description": "The URL to scrape (single URL only)."},
                "output_format": {
                    "type": "string",
                    "enum": ["html", "markdown", "json"],
                    "default": "html",
                    "description": "Desired output format.",
                },
                "engine": {
                    "type": "string",
                    "enum": ["http", "playwright"],
                    "default": "http",
                    "description": "Scraping engine. Use playwright for JS-rendered pages.",
                },
                "wait_for_result": {
                    "type": "boolean",
                    "default": True,
                    "description": "If true, poll until done and return content.",
                },
            },
            "required": ["url"],
        },
    ),
    types.Tool(
        name="get_result",
        description=(
            "Fetch the stored result content for a completed ScrapeFlow job by job_id. "
            "Use this when you previously called scrape_url with wait_for_result=false."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "job_id": {"type": "string", "description": "UUID of the job."},
            },
            "required": ["job_id"],
        },
    ),
    types.Tool(
        name="get_job_status",
        description="Fetch the current status of a ScrapeFlow job by job_id.",
        input_schema={
            "type": "object",
            "properties": {
                "job_id": {"type": "string", "description": "UUID of the job."},
            },
            "required": ["job_id"],
        },
    ),
    types.Tool(
        name="list_jobs",
        description="List the authenticated user's ScrapeFlow jobs, newest first.",
        input_schema={
            "type": "object",
            "properties": {
                "limit": {
                    "type": "integer",
                    "default": 20,
                    "description": "Max results to return (1–200).",
                },
                "offset": {
                    "type": "integer",
                    "default": 0,
                    "description": "Pagination offset.",
                },
            },
        },
    ),
]

_INPUT_SCHEMAS = {tool.name: tool.input_schema for tool in TOOLS}


async def handle_list_tools(
    ctx: ServerRequestContext, params: types.PaginatedRequestParams | None
) -> types.ListToolsResult:
    return types.ListToolsResult(tools=TOOLS)


def _error(message: str) -> types.CallToolResult:
    return types.CallToolResult(content=[types.TextContent(text=message)], is_error=True)


async def _run_tool(name: str, arguments: dict[str, Any]) -> dict:
    if name == "scrape_url":
        return await scrape_url(
            url=arguments["url"],
            output_format=arguments.get("output_format", "html"),
            engine=arguments.get("engine", "http"),
            wait_for_result=arguments.get("wait_for_result", True),
        )
    if name == "get_result":
        return await get_result(job_id=arguments["job_id"])
    if name == "get_job_status":
        return await get_job_status(job_id=arguments["job_id"])
    if name == "list_jobs":
        return await list_jobs(
            limit=arguments.get("limit", 20),
            offset=arguments.get("offset", 0),
        )
    raise ApiError(f"unknown tool: {name}")


async def handle_call_tool(
    ctx: ServerRequestContext, params: types.CallToolRequestParams
) -> types.CallToolResult:
    name, arguments = params.name, params.arguments or {}
    log.info("tool_called", tool=name, arguments=arguments)

    # mcp 2.x validates no arguments and answers a raised error with a bare internal error.
    if (schema := _INPUT_SCHEMAS.get(name)) is not None:
        try:
            jsonschema.validate(arguments, schema)
        except jsonschema.ValidationError as exc:
            return _error(f"Input validation error: {exc.message}")
    try:
        result = await _run_tool(name, arguments)
    except ApiError as exc:
        return _error(str(exc))
    except Exception as exc:
        log.exception("tool_failed", tool=name)
        return _error(str(exc))

    return types.CallToolResult(content=[types.TextContent(text=json.dumps(result, indent=2))])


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
