"""
ScrapeFlow HTTP API client.

All tool modules import this — SCRAPEFLOW_API_KEY is sent as the X-API-Key header on
every request (a Bearer token is read as a Clerk JWT), so individual tools have no auth concerns.
"""

import json

import httpx

from config import settings

_HEADERS = {"X-API-Key": settings.scrapeflow_api_key}


class ApiError(Exception):
    """An API call that did not succeed; the server reports it as a tool error."""


def make_client() -> httpx.AsyncClient:
    return httpx.AsyncClient(
        base_url=settings.scrapeflow_api_url,
        headers=_HEADERS,
        timeout=30.0,
    )


def expect(resp: httpx.Response, status: int, action: str) -> dict | list:
    """Return the JSON body, or raise ApiError naming the action, the status and the API's detail."""
    if resp.status_code == status:
        return resp.json()
    try:
        detail = resp.json().get("detail")
    except (ValueError, AttributeError):
        detail = None
    message = f"{action} failed: HTTP {resp.status_code}"
    if detail:
        message += " — " + (detail if isinstance(detail, str) else json.dumps(detail))
    raise ApiError(message)
