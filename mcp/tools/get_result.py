"""
get_result tool — fetch the stored result content for a completed job.
"""

from client import expect, make_client
from config import settings


def result_payload(result: dict) -> dict:
    """The result's content (truncated to mcp_max_content_bytes) and warnings."""
    content: str = result.get("content", "")
    payload: dict = {"output_format": result.get("output_format")}
    if len(content.encode()) > settings.mcp_max_content_bytes:
        content = content.encode()[: settings.mcp_max_content_bytes].decode(
            "utf-8", errors="ignore"
        )
        payload["notice"] = f"Content truncated to {settings.mcp_max_content_bytes} bytes."
    payload["content"] = content
    if result.get("warnings"):
        payload["warnings"] = result["warnings"]
    return payload


async def get_result(job_id: str) -> dict:
    async with make_client() as http:
        resp = await http.get(f"/jobs/{job_id}/result")
        result = expect(resp, 200, f"reading job {job_id}'s result")
        return {"job_id": job_id, **result_payload(result)}
