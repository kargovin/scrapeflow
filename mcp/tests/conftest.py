"""
Shared fixtures for MCP tool tests.

The env var must be set before `config` is imported, because Settings()
is instantiated at module level and pydantic-settings reads the env at that point.
"""

import os

os.environ.setdefault("SCRAPEFLOW_API_KEY", "test-key")

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import httpx
import pytest


class _AsyncTransport(httpx.AsyncBaseTransport):
    """Thin async transport that delegates to an async handler function."""

    def __init__(self, handler):
        self._handler = handler

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        return await self._handler(request)


def mock_client(handler) -> httpx.AsyncClient:
    """Return an AsyncClient backed by the given async handler."""
    return httpx.AsyncClient(
        transport=_AsyncTransport(handler),
        base_url="http://test",
    )


@pytest.fixture(autouse=True)
def fast_polling(monkeypatch):
    """Speed up poll loop so tests don't sleep for real intervals."""
    import config as cfg_module

    monkeypatch.setattr(cfg_module.settings, "mcp_poll_interval_seconds", 0.01)
    monkeypatch.setattr(cfg_module.settings, "mcp_max_wait_seconds", 5.0)
    monkeypatch.setattr(cfg_module.settings, "mcp_max_content_bytes", 100)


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
