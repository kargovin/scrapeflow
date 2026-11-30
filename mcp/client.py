"""
ScrapeFlow HTTP API client.

The API key is sent as the X-API-Key header (a Bearer token is read as a Clerk JWT). Every
tool call gets its own client, so the hosted server can serve each caller with their own key.
"""

import json
from typing import Any

import httpx

from config import settings


class ApiError(Exception):
    """An API call that did not succeed; the server reports it as a tool error."""


def expect(resp: httpx.Response, status: int, action: str) -> Any:
    """Return the JSON body (None for an empty one), or raise ApiError naming the action, the
    status and the API's detail."""
    if resp.status_code == status:
        return resp.json() if resp.content else None
    try:
        detail = resp.json().get("detail")
    except (ValueError, AttributeError):
        detail = None
    message = f"{action} failed: HTTP {resp.status_code}"
    if detail:
        message += " — " + (detail if isinstance(detail, str) else json.dumps(detail))
    raise ApiError(message)


class Api:
    """The calls a tool makes: each names its action and the status it expects."""

    def __init__(self, http: httpx.AsyncClient):
        self.http = http

    async def get(self, path: str, action: str, params: dict | None = None) -> Any:
        params = {k: v for k, v in (params or {}).items() if v is not None}
        return expect(await self.http.get(path, params=params), 200, action)

    async def post(
        self, path: str, action: str, body: dict | None = None, status: int = 201
    ) -> Any:
        return expect(await self.http.post(path, json=body), status, action)

    async def patch(self, path: str, action: str, body: dict) -> Any:
        return expect(await self.http.patch(path, json=body), 200, action)


def make_client(api_key: str) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        base_url=settings.scrapeflow_api_url,
        headers={"X-API-Key": api_key},
        timeout=30.0,
    )
