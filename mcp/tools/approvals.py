"""Approvals, read only: what is waiting for a person. Only a person answers one, in the SPA."""

from client import Api
from tools.registry import tool


@tool(
    "list_approvals",
    "List the pipeline runs waiting for the user's approval, soonest deadline first: what "
    "changed, what the run has already delivered, and the deadline. Answering is not "
    "possible here: the user answers in the ScrapeFlow app.",
    {},
)
async def list_approvals(api: Api) -> dict:
    approvals = await api.get("/approvals", "listing approvals")
    keys = (
        "pipeline_id",
        "pipeline_name",
        "run_id",
        "block_id",
        "monitor_id",
        "state",
        "requested_at",
        "deadline",
        "change_status",
        "change_summary",
        "deliveries",
    )
    return {"approvals": [{k: a.get(k) for k in keys} for a in approvals], "count": len(approvals)}
