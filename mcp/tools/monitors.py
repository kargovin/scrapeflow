"""Monitors (read + Check now): a pinned pipeline version run on a schedule, reporting changes.

Creating, changing and deleting monitors stays in the SPA.
"""

from client import Api
from tools.common import poll, timeout_notice
from tools.pipelines import awaiting_approval, run_summary, with_result
from tools.registry import paging, tool, uuid_property

MONITOR_ID = uuid_property("UUID of the monitor.")


def _monitor(m: dict) -> dict:
    keys = (
        "name",
        "pipeline_id",
        "version",
        "newer_version",
        "inputs",
        "carried",
        "schedule_cron",
        "state",
        "consecutive_failures",
        "next_check_at",
        "last_check",
    )
    return {"monitor_id": m["id"], **{k: m.get(k) for k in keys}}


def _history_item(item: dict) -> dict:
    if item["type"] == "check":
        return {"type": "check", "at": item["at"], "check": run_summary(item["check"])}
    event = item["event"]
    keys = ("kind", "first_at", "last_at", "count", "ended_at", "detail")
    return {"type": "event", "at": item["at"], "event": {k: event.get(k) for k in keys}}


@tool(
    "list_monitors",
    "List the user's monitors: each one's pipeline and version, schedule, state (active, "
    "paused, paused_itself) and last check.",
    paging(),
)
async def list_monitors(api: Api, limit: int = 20, offset: int = 0) -> dict:
    monitors = await api.get("/monitors", "listing monitors", {"limit": limit, "offset": offset})
    return {"monitors": [_monitor(m) for m in monitors], "count": len(monitors), "offset": offset}


@tool(
    "get_monitor",
    "Read a monitor and its recent history, newest first: its checks (each a pipeline run, "
    "with change_status first_check, no_baseline, changed or unchanged) and its events "
    "(skipped firings, waits, pausing itself, an approval that expired).",
    {
        "monitor_id": MONITOR_ID,
        "history_limit": {"type": "integer", "minimum": 1, "maximum": 200, "default": 20},
    },
    required=("monitor_id",),
)
async def get_monitor(api: Api, monitor_id: str, history_limit: int = 20) -> dict:
    monitor = await api.get(f"/monitors/{monitor_id}", f"reading monitor {monitor_id}")
    history = await api.get(
        f"/monitors/{monitor_id}/history",
        f"reading monitor {monitor_id}'s history",
        {"limit": history_limit},
    )
    return {**_monitor(monitor), "history": [_history_item(i) for i in history]}


@tool(
    "check_monitor_now",
    "Run one of a monitor's checks now, outside its schedule. When wait_for_result is true "
    "(default), waits until the check ends or waits for an approval, and returns whether "
    "the page changed and each block's outcome.",
    {"monitor_id": MONITOR_ID, "wait_for_result": {"type": "boolean", "default": True}},
    required=("monitor_id",),
)
async def check_monitor_now(api: Api, monitor_id: str, wait_for_result: bool = True) -> dict:
    run = await api.post(
        f"/monitors/{monitor_id}/check", f"checking monitor {monitor_id}", status=202
    )
    if not wait_for_result:
        return run_summary(run)
    pipeline_id, run_id = run["pipeline_id"], run["id"]
    settled = await poll(
        api,
        f"/pipelines/{pipeline_id}/runs/{run_id}",
        f"reading check {run_id}",
        lambda r: r["status"] != "running" or awaiting_approval(r),
    )
    if settled is None:
        how = f"get_pipeline_run(pipeline_id='{pipeline_id}', run_id='{run_id}')"
        return {"run_id": run_id, "status": "running", "notice": timeout_notice("The check", how)}
    summary = await with_result(api, settled)
    if awaiting_approval(settled):
        summary["notice"] = "The check is waiting for a person to answer its Approval block."
    return summary
