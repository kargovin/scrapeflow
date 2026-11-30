"""The real server, driven by a real MCP client over stdio, against a running ScrapeFlow API.

Skipped unless MCP_LIVE_API_URL and MCP_LIVE_API_KEY are set; scripts/mcp-live.sh sets them
against compose. The mocks in test_tools.py cannot catch a contract the API does not have (BUG-037).
"""

import json
import os
import sys
from contextlib import asynccontextmanager
from pathlib import Path

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

API_URL = os.environ.get("MCP_LIVE_API_URL")
API_KEY = os.environ.get("MCP_LIVE_API_KEY")
SERVER = Path(__file__).resolve().parent.parent / "server.py"
# A page every engine can fetch through the compose egress proxy.
PAGE = os.environ.get("MCP_LIVE_PAGE", "https://example.com/")

pytestmark = pytest.mark.skipif(
    not (API_URL and API_KEY), reason="MCP_LIVE_API_URL / MCP_LIVE_API_KEY not set"
)


@asynccontextmanager
async def session():
    params = StdioServerParameters(
        command=sys.executable,
        args=[str(SERVER)],
        env={"SCRAPEFLOW_API_URL": API_URL, "SCRAPEFLOW_API_KEY": API_KEY},
    )
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as s:
            await s.initialize()
            yield s


async def call(s: ClientSession, name: str, arguments: dict) -> tuple[bool, str]:
    result = await s.call_tool(name, arguments)
    return bool(result.is_error), result.content[0].text


@pytest.mark.parametrize("engine", ["http", "playwright"])
async def test_scrape_url_waits_and_returns_the_content(engine):
    async with session() as s:
        is_error, text = await call(
            s, "scrape_url", {"url": PAGE, "engine": engine, "output_format": "markdown"}
        )

    assert not is_error, text
    body = json.loads(text)
    assert body["status"] == "completed"
    assert body["output_format"] == "markdown"
    assert "Example Domain" in body["content"]


async def test_no_wait_then_status_result_and_list():
    async with session() as s:
        is_error, text = await call(s, "scrape_url", {"url": PAGE, "wait_for_result": False})
        assert not is_error, text
        job_id = json.loads(text)["job_id"]

        for _ in range(60):
            is_error, text = await call(s, "get_job_status", {"job_id": job_id})
            assert not is_error, text
            if json.loads(text)["status"] in {"completed", "failed", "cancelled"}:
                break
        assert json.loads(text)["status"] == "completed", text

        is_error, text = await call(s, "get_result", {"job_id": job_id})
        assert not is_error, text
        assert "Example Domain" in json.loads(text)["content"]

        is_error, text = await call(s, "list_jobs", {"limit": 50})
        assert not is_error, text
        assert job_id in {j["job_id"] for j in json.loads(text)["jobs"]}


async def test_api_refusals_are_tool_errors():
    async with session() as s:
        ssrf = await call(s, "scrape_url", {"url": "http://10.0.0.1/"})
        missing = await call(
            s, "get_result", {"job_id": "00000000-0000-0000-0000-000000000000"}
        )

    assert ssrf == (
        True,
        "creating the job failed: HTTP 400 — URL resolves to a private address: 10.0.0.1",
    )
    assert missing[0] is True
    assert missing[1].endswith("HTTP 404 — Job not found")


async def test_a_wrong_key_is_a_tool_error():
    params = StdioServerParameters(
        command=sys.executable,
        args=[str(SERVER)],
        env={"SCRAPEFLOW_API_URL": API_URL, "SCRAPEFLOW_API_KEY": "sf_not_a_key"},
    )
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as s:
            await s.initialize()
            is_error, text = await call(s, "list_jobs", {})

    assert is_error is True
    assert text.startswith("listing jobs failed: HTTP 401")
