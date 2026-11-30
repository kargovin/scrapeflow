"""Single-URL jobs: submit a scrape, read its status and result, list jobs."""

from client import Api
from tools.common import content_payload, poll, timeout_notice
from tools.registry import paging, tool, uuid_property

TERMINAL_STATUSES = {"completed", "failed", "cancelled"}

OUTPUT_FORMAT = {
    "type": "string",
    "enum": ["html", "markdown", "json"],
    "description": "Desired output format.",
}
ENGINE = {
    "type": "string",
    "enum": ["http", "playwright"],
    "description": "Scraping engine. Use playwright for JS-rendered pages.",
}


@tool(
    "scrape_url",
    "Submit a single URL scrape job to ScrapeFlow and return the result. "
    "Single URL only — pass one URL per call (use scrape_urls for many). "
    "When wait_for_result is true (default), blocks until the job completes "
    "and returns the content. When false, returns immediately with the job_id.",
    {
        "url": {"type": "string", "description": "The URL to scrape (single URL only)."},
        "output_format": {**OUTPUT_FORMAT, "default": "html"},
        "engine": {**ENGINE, "default": "http"},
        "wait_for_result": {
            "type": "boolean",
            "default": True,
            "description": "If true, poll until done and return content.",
        },
    },
    required=("url",),
)
async def scrape_url(
    api: Api,
    url: str,
    output_format: str = "html",
    engine: str = "http",
    wait_for_result: bool = True,
) -> dict:
    job = await api.post(
        "/jobs", "creating the job", {"url": url, "output_format": output_format, "engine": engine}
    )
    job_id = job["id"]
    if not wait_for_result:
        return {"job_id": job_id, "status": job.get("status")}

    data = await poll(
        api, f"/jobs/{job_id}", f"reading job {job_id}", lambda j: j["status"] in TERMINAL_STATUSES
    )
    if data is None:
        return {
            "job_id": job_id,
            "status": "timeout",
            "notice": timeout_notice("The job", f"get_job_status(job_id='{job_id}')"),
        }
    if data["status"] != "completed":
        return {"job_id": job_id, "status": data["status"], "error": data.get("error")}
    result = await api.get(f"/jobs/{job_id}/result", f"reading job {job_id}'s result")
    return content_payload(result, job_id=job_id, status="completed")


@tool(
    "get_result",
    "Fetch the stored result content for a completed ScrapeFlow job by job_id. "
    "Use this when you previously called scrape_url with wait_for_result=false.",
    {"job_id": uuid_property("UUID of the job.")},
    required=("job_id",),
)
async def get_result(api: Api, job_id: str) -> dict:
    result = await api.get(f"/jobs/{job_id}/result", f"reading job {job_id}'s result")
    return content_payload(result, job_id=job_id)


@tool(
    "get_job_status",
    "Fetch the current status of a ScrapeFlow job by job_id.",
    {"job_id": uuid_property("UUID of the job.")},
    required=("job_id",),
)
async def get_job_status(api: Api, job_id: str) -> dict:
    data = await api.get(f"/jobs/{job_id}", f"reading job {job_id}")
    return {
        "job_id": job_id,
        "status": data.get("status"),
        "url": data.get("url"),
        "output_format": data.get("output_format"),
        "engine": data.get("engine"),
        "created_at": data.get("created_at"),
        "completed_at": data.get("completed_at"),
        "error": data.get("error"),
    }


@tool(
    "list_jobs",
    "List the authenticated user's ScrapeFlow jobs, newest first.",
    paging(),
)
async def list_jobs(api: Api, limit: int = 20, offset: int = 0) -> dict:
    jobs = await api.get("/jobs", "listing jobs", {"limit": limit, "offset": offset})
    return {
        "jobs": [
            {
                "job_id": j["id"],
                "url": j["url"],
                "status": j["status"],
                "output_format": j["output_format"],
                "engine": j.get("engine"),
                "created_at": j["created_at"],
                "completed_at": j.get("completed_at"),
            }
            for j in jobs
        ],
        "count": len(jobs),
        "offset": offset,
    }
