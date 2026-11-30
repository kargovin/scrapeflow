"""Helpers the tools share: bounded content and polling a resource until it settles."""

import asyncio
from collections.abc import Callable
from typing import Any

import structlog

from client import Api
from config import settings

log = structlog.get_logger()


def content_payload(result: dict, **extra: Any) -> dict:
    """A stored result's content, truncated to mcp_max_content_bytes, with its warnings."""
    content: str = result.get("content", "")
    payload: dict = {**extra}
    if "output_format" in result:
        payload["output_format"] = result["output_format"]
    if len(content.encode()) > settings.mcp_max_content_bytes:
        content = content.encode()[: settings.mcp_max_content_bytes].decode(
            "utf-8", errors="ignore"
        )
        payload["notice"] = f"Content truncated to {settings.mcp_max_content_bytes} bytes."
    payload["content"] = content
    if result.get("warnings"):
        payload["warnings"] = result["warnings"]
    return payload


async def poll(api: Api, path: str, action: str, settled: Callable[[dict], bool]) -> dict | None:
    """GET path every mcp_poll_interval_seconds until settled(body); None after mcp_max_wait_seconds."""
    elapsed = 0.0
    while elapsed < settings.mcp_max_wait_seconds:
        await asyncio.sleep(settings.mcp_poll_interval_seconds)
        elapsed += settings.mcp_poll_interval_seconds
        body = await api.get(path, action)
        log.debug("polled", path=path, status=body.get("status"), elapsed=elapsed)
        if settled(body):
            return body
    return None


def timeout_notice(what: str, how: str) -> str:
    return f"{what} did not finish within {settings.mcp_max_wait_seconds:g}s. Use {how} to check later."
