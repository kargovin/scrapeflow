"""The hosted server: python server.py --http, driven by a real MCP client over streamable HTTP."""

import json
import os
import socket
import subprocess
import sys
import time
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
import httpx2
import pytest
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

SERVER = Path(__file__).resolve().parent.parent / "server.py"


@pytest.fixture
def hosted(api):
    """The HTTP server on a free port, talking to the stub API; yields its base URL."""
    api_url, seen = api
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    env = {
        **os.environ,
        "SCRAPEFLOW_API_URL": api_url,
        "SCRAPEFLOW_API_KEY": "",
        "MCP_HTTP_HOST": "127.0.0.1",
        "MCP_HTTP_PORT": str(port),
    }
    proc = subprocess.Popen(
        [sys.executable, str(SERVER), "--http"],
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    base = f"http://127.0.0.1:{port}"
    try:
        for _ in range(100):
            try:
                if httpx.get(f"{base}/healthz").status_code == 200:
                    break
            except httpx.TransportError:
                time.sleep(0.1)
        else:
            raise AssertionError(f"server did not start: {proc.stdout.read1().decode()}")
        yield base, seen
    finally:
        proc.terminate()
        proc.wait(timeout=10)


@asynccontextmanager
async def session(base: str, headers: dict[str, str]):
    async with httpx2.AsyncClient(headers=headers) as http:
        async with streamable_http_client(f"{base}/mcp", http_client=http) as (read, write):
            async with ClientSession(read, write) as s:
                await s.initialize()
                yield s


def test_health_needs_no_key(hosted):
    base, _ = hosted
    resp = httpx.get(f"{base}/healthz")

    assert (resp.status_code, resp.text) == (200, "ok")


def test_a_request_without_a_key_is_refused(hosted):
    base, _ = hosted
    resp = httpx.post(f"{base}/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})

    assert resp.status_code == 401
    assert resp.headers["www-authenticate"] == 'Bearer realm="scrapeflow"'
    assert "X-API-Key" in resp.json()["error"]


@pytest.mark.parametrize(
    "headers",
    [{"X-API-Key": "sf_alice"}, {"Authorization": "Bearer sf_alice"}],
    ids=["x-api-key", "bearer"],
)
async def test_the_callers_key_is_sent_to_the_api(hosted, headers):
    base, seen = hosted
    async with session(base, headers) as s:
        listed = await s.list_tools()
        result = await s.call_tool("get_job_status", {"job_id": "j1"})

    assert "run_pipeline" in {t.name for t in listed.tools}
    assert not result.is_error, result.content[0].text
    assert json.loads(result.content[0].text)["status"] == "completed"
    assert seen == [("/jobs/j1", "sf_alice")]


async def test_each_caller_uses_their_own_key(hosted):
    base, seen = hosted
    async with session(base, {"X-API-Key": "sf_alice"}) as alice:
        async with session(base, {"X-API-Key": "sf_bob"}) as bob:
            await alice.call_tool("get_job_status", {"job_id": "j1"})
            await bob.call_tool("get_job_status", {"job_id": "j1"})
            await alice.call_tool("get_job_status", {"job_id": "j1"})

    assert [key for _, key in seen] == ["sf_alice", "sf_bob", "sf_alice"]
