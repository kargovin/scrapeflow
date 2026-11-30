"""
scrape_url tool — submit a single-URL scrape job and optionally wait for the result.

wait_for_result=True (default): polls until terminal status, then returns content.
wait_for_result=False: returns immediately with the job_id for later lookup.
"""

import asyncio

import structlog

from client import expect, make_client
from config import settings
from tools.get_result import result_payload

log = structlog.get_logger()

TERMINAL_STATUSES = {"completed", "failed", "cancelled"}


async def scrape_url(
    url: str,
    output_format: str = "html",
    engine: str = "http",
    wait_for_result: bool = True,
) -> dict:
    async with make_client() as http:
        resp = await http.post(
            "/jobs",
            json={"url": url, "output_format": output_format, "engine": engine},
        )
        job = expect(resp, 201, "creating the job")
        job_id = job["id"]
        log.info("job_submitted", job_id=job_id, url=url)

        if not wait_for_result:
            return {"job_id": job_id, "status": job.get("status")}

        elapsed = 0.0
        while elapsed < settings.mcp_max_wait_seconds:
            await asyncio.sleep(settings.mcp_poll_interval_seconds)
            elapsed += settings.mcp_poll_interval_seconds

            data = expect(await http.get(f"/jobs/{job_id}"), 200, f"reading job {job_id}")
            status = data.get("status")
            log.debug("job_polled", job_id=job_id, status=status, elapsed=elapsed)

            if status not in TERMINAL_STATUSES:
                continue

            if status == "completed":
                resp = await http.get(f"/jobs/{job_id}/result")
                result = expect(resp, 200, f"reading job {job_id}'s result")
                return {"job_id": job_id, "status": "completed", **result_payload(result)}

            return {"job_id": job_id, "status": status, "error": data.get("error")}

        return {
            "job_id": job_id,
            "status": "timeout",
            "notice": (
                f"Job did not complete within {settings.mcp_max_wait_seconds}s. "
                f"Use get_job_status(job_id='{job_id}') to check later."
            ),
        }
