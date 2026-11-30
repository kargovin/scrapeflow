"""The real server over stdio: an MCP client's handshake, tool listing and tool calls."""

import json
import os
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

import tools  # noqa: F401
from tools.registry import TOOLS

SERVER = Path(__file__).resolve().parent.parent / "server.py"

INIT = [
    {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {
            "protocolVersion": "2025-06-18",
            "capabilities": {},
            "clientInfo": {"name": "test", "version": "1"},
        },
    },
    {"jsonrpc": "2.0", "method": "notifications/initialized"},
]


def _rpc(*messages: dict, api_url: str = "http://127.0.0.1:1") -> dict[int, dict]:
    """Send messages, keeping stdin open until every request has its reply."""
    wanted = {m["id"] for m in messages if "id" in m}
    proc = subprocess.Popen(
        [sys.executable, str(SERVER)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env={**os.environ, "SCRAPEFLOW_API_KEY": "test-key", "SCRAPEFLOW_API_URL": api_url},
    )
    replies: dict[int, dict] = {}
    try:
        for m in messages:
            proc.stdin.write(json.dumps(m) + "\n")
        proc.stdin.flush()
        while wanted - replies.keys():
            line = proc.stdout.readline()
            if not line:
                proc.wait(timeout=5)
                raise AssertionError(f"server exited: {proc.stderr.read()}")
            reply = json.loads(line)
            if "id" in reply:
                replies[reply["id"]] = reply
    finally:
        proc.stdin.close()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
    return replies


def _call(name: str, arguments: dict, api_url: str = "http://127.0.0.1:1") -> dict:
    request = {
        "jsonrpc": "2.0",
        "id": 2,
        "method": "tools/call",
        "params": {"name": name, "arguments": arguments},
    }
    return _rpc(*INIT, request, api_url=api_url)[2]


@pytest.fixture
def api():
    """A stub ScrapeFlow API answering GET /jobs/j1 (404 for any other job); records each
    request's X-API-Key."""
    seen: list[tuple[str, str | None]] = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append((self.path, self.headers.get("X-API-Key")))
            if self.path == "/jobs/j1":
                code, body = 200, {"id": "j1", "status": "completed", "url": "https://example.com"}
            else:
                code, body = 404, {"detail": "Job not found"}
            body = json.dumps(body)
            self.send_response(code)
            self.send_header("content-type", "application/json")
            self.end_headers()
            self.wfile.write(body.encode())

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}", seen
    server.shutdown()


def test_handshake_and_tool_list():
    by_id = _rpc(*INIT, {"jsonrpc": "2.0", "id": 2, "method": "tools/list"})

    assert by_id[1]["result"]["serverInfo"]["name"] == "scrapeflow"
    assert "tools" in by_id[1]["result"]["capabilities"]
    listed = {t["name"]: t for t in by_id[2]["result"]["tools"]}
    assert set(listed) == set(TOOLS)
    assert all(t["inputSchema"]["additionalProperties"] is False for t in listed.values())
    assert listed["scrape_url"]["inputSchema"]["required"] == ["url"]


def test_call_returns_the_tool_result_as_json_text(api):
    url, seen = api
    reply = _call("get_job_status", {"job_id": "j1"}, api_url=url)

    result = reply["result"]
    assert not result.get("isError")
    assert json.loads(result["content"][0]["text"])["status"] == "completed"
    assert seen == [("/jobs/j1", "test-key")]


def test_unknown_tool_is_reported():
    result = _call("nope", {})["result"]

    assert result["isError"] is True
    assert result["content"][0]["text"] == "unknown tool: nope"


def test_missing_required_argument_is_an_error_result():
    result = _call("get_job_status", {})["result"]

    assert result["isError"] is True
    assert "'job_id' is a required property" in result["content"][0]["text"]


def test_unreachable_api_is_an_error_result():
    result = _call("get_job_status", {"job_id": "j1"})["result"]

    assert result["isError"] is True


def test_api_refusal_is_an_error_result_with_the_api_detail(api):
    url, _ = api
    result = _call("get_job_status", {"job_id": "j2"}, api_url=url)["result"]

    assert result["isError"] is True
    assert result["content"][0]["text"] == "reading job j2 failed: HTTP 404 — Job not found"


def test_an_undeclared_argument_is_an_error_result():
    result = _call("get_job_status", {"job_id": "j1", "verbose": True})["result"]

    assert result["isError"] is True
    assert (
        "Additional properties are not allowed ('verbose' was unexpected)"
        in (result["content"][0]["text"])
    )


def test_no_tool_answers_an_approval():
    """Only a person answers an approval, in the SPA (owner, 2026-11-30)."""
    assert [name for name in TOOLS if "approv" in name] == ["list_approvals"]
