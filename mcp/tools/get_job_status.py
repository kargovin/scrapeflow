"""
get_job_status tool — fetch current status for a single job.
"""

from client import expect, make_client


async def get_job_status(job_id: str) -> dict:
    async with make_client() as http:
        data = expect(await http.get(f"/jobs/{job_id}"), 200, f"reading job {job_id}")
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
