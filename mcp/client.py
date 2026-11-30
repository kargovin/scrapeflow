"""
ScrapeFlow HTTP API client.

All tool modules import this — SCRAPEFLOW_API_KEY is sent as the X-API-Key header on
every request (a Bearer token is read as a Clerk JWT), so individual tools have no auth concerns.
"""

import httpx

from config import settings

_HEADERS = {"X-API-Key": settings.scrapeflow_api_key}


def make_client() -> httpx.AsyncClient:
    return httpx.AsyncClient(
        base_url=settings.scrapeflow_api_url,
        headers=_HEADERS,
        timeout=30.0,
    )
