"""Pipelines: read the block catalog, write and read pipelines, run one and read its runs."""

from typing import Any

from client import Api
from tools.common import content_payload, poll, timeout_notice
from tools.registry import paging, tool, uuid_property

PIPELINE_ID = uuid_property("UUID of the pipeline.")
RUN_ID = uuid_property("UUID of the pipeline run.")
DEFINITION = {
    "type": "object",
    "description": (
        "The pipeline definition: {inputs, blocks, time_budget_seconds}. Its JSON Schema is "
        "get_pipeline_catalog's definition_schema, and each block's config is that block "
        "type's config_schema. Call get_pipeline_catalog before writing one."
    ),
}


def _block_summary(block: dict) -> dict:
    keys = (
        "block_id",
        "type",
        "status",
        "status_reason",
        "reason_block_id",
        "error",
        "output_state",
        "verdict",
        "delivery",
        "undo_status",
        "undo_error",
        "approval_deadline",
        "approval_answer",
    )
    return {k: block[k] for k in keys if block.get(k) is not None}


def _run_summary(run: dict) -> dict:
    keys = (
        "id",
        "pipeline_id",
        "version",
        "status",
        "inputs",
        "error",
        "created_at",
        "finished_at",
        "cancel_requested_at",
        "stopped_at_block_id",
        "stop_reason",
        "failed_block_id",
        "rollback_deadline",
        "monitor_id",
        "change_status",
        "change_summary",
    )
    summary = {k: run[k] for k in keys if run.get(k) is not None}
    summary["run_id"] = summary.pop("id")
    if "blocks" in run:
        summary["blocks"] = [_block_summary(b) for b in run["blocks"]]
    undelivered = [a for a in run.get("alerts", []) if a["status"] != "delivered"]
    if undelivered:
        summary["undelivered_alerts"] = undelivered
    return summary


def _awaiting_approval(run: dict) -> bool:
    return any(b.get("status_reason") == "awaiting_approval" for b in run.get("blocks", []))


def _pipeline_summary(p: dict) -> dict:
    definition = p["definition"]
    return {
        "pipeline_id": p["id"],
        "name": p["name"],
        "version": p["version"],
        "inputs": definition.get("inputs", {}),
        "blocks": [{"id": b["id"], "type": b["type"]} for b in definition["blocks"]],
        "updated_at": p["updated_at"],
    }


@tool(
    "get_pipeline_catalog",
    "The block types a pipeline can use, and how to write one: each type's kind, what it "
    "consumes, its config_schema (JSON Schema), which config fields may take a run input "
    '({"$input": "<name>"}), which are secret, whether it is a reversible sink, its timing; '
    "plus definition_schema for the whole definition. Call before create_pipeline or "
    "update_pipeline. Saving checks more than the schemas can say (block chaining, binding "
    "types, budgets) and names every problem.",
    {},
)
async def get_pipeline_catalog(api: Api) -> dict:
    return await api.get("/pipelines/catalog", "reading the block catalog")


@tool(
    "list_pipelines",
    "List the user's pipelines: each one's id, name, latest version, declared run inputs "
    "and blocks.",
    paging(),
)
async def list_pipelines(api: Api, limit: int = 20, offset: int = 0) -> dict:
    pipelines = await api.get("/pipelines", "listing pipelines", {"limit": limit, "offset": offset})
    return {
        "pipelines": [_pipeline_summary(p) for p in pipelines],
        "count": len(pipelines),
        "offset": offset,
    }


@tool(
    "get_pipeline",
    "Read a pipeline's latest definition, and the monitors using it. Secret config fields "
    "are left out; each block's `secrets` names the ones that are set.",
    {"pipeline_id": PIPELINE_ID},
    required=("pipeline_id",),
)
async def get_pipeline(api: Api, pipeline_id: str) -> dict:
    return await api.get(f"/pipelines/{pipeline_id}", f"reading pipeline {pipeline_id}")


@tool(
    "create_pipeline",
    "Save a new pipeline. Read get_pipeline_catalog first. A refusal lists every problem "
    "with the definition, block by block; fix them and call again.",
    {
        "name": {"type": "string", "minLength": 1, "maxLength": 200},
        "definition": DEFINITION,
    },
    required=("name", "definition"),
)
async def create_pipeline(api: Api, name: str, definition: dict[str, Any]) -> dict:
    p = await api.post(
        "/pipelines", "saving the pipeline", {"name": name, "definition": definition}
    )
    return {**_pipeline_summary(p), "definition": p["definition"]}


@tool(
    "update_pipeline",
    "Rename a pipeline, or save a new definition as its next version (runs and monitors "
    "pinned to an older version keep it). Send the whole definition: a block id that is sent "
    "is the same step; a secret field left out of a kept block's config keeps its value.",
    {
        "pipeline_id": PIPELINE_ID,
        "name": {"type": "string", "minLength": 1, "maxLength": 200},
        "definition": DEFINITION,
    },
    required=("pipeline_id",),
)
async def update_pipeline(
    api: Api, pipeline_id: str, name: str | None = None, definition: dict | None = None
) -> dict:
    body = {k: v for k, v in (("name", name), ("definition", definition)) if v is not None}
    p = await api.patch(f"/pipelines/{pipeline_id}", f"updating pipeline {pipeline_id}", body)
    return {**_pipeline_summary(p), "definition": p["definition"]}


async def _with_result(api: Api, run: dict) -> dict:
    summary = _run_summary(run)
    if run["status"] == "completed" and run.get("result_path"):
        result = await api.get(
            f"/pipelines/{run['pipeline_id']}/runs/{run['id']}/result",
            f"reading run {run['id']}'s result",
        )
        summary["result"] = content_payload(result, block_id=result["block_id"])
    return summary


@tool(
    "run_pipeline",
    "Run a pipeline with a value for each input it declares. When wait_for_result is true "
    "(default), waits until the run ends or an Approval block waits for a person, and "
    "returns each block's outcome and the run's result. When false, returns the run at once.",
    {
        "pipeline_id": PIPELINE_ID,
        "inputs": {
            "type": "object",
            "description": "One value per declared input (url, number or text).",
            "default": {},
        },
        "version": {
            "type": "integer",
            "minimum": 1,
            "description": "The version to run; the latest when omitted.",
        },
        "wait_for_result": {"type": "boolean", "default": True},
    },
    required=("pipeline_id",),
)
async def run_pipeline(
    api: Api,
    pipeline_id: str,
    inputs: dict | None = None,
    version: int | None = None,
    wait_for_result: bool = True,
) -> dict:
    body: dict[str, Any] = {"inputs": inputs or {}}
    if version is not None:
        body["version"] = version
    run = await api.post(f"/pipelines/{pipeline_id}/runs", "starting the run", body, status=202)
    if not wait_for_result:
        return _run_summary(run)

    run_id = run["id"]
    settled = await poll(
        api,
        f"/pipelines/{pipeline_id}/runs/{run_id}",
        f"reading run {run_id}",
        lambda r: r["status"] != "running" or _awaiting_approval(r),
    )
    if settled is None:
        return {
            "run_id": run_id,
            "status": "running",
            "notice": timeout_notice(
                "The run", f"get_pipeline_run(pipeline_id='{pipeline_id}', run_id='{run_id}')"
            ),
        }
    summary = await _with_result(api, settled)
    if _awaiting_approval(settled):
        summary["notice"] = "The run is waiting for a person to answer its Approval block."
    return summary


@tool(
    "get_pipeline_run",
    "Read a pipeline run: its status, each block's outcome (and why a skipped block did not "
    "run), how it ended, and its result when it completed.",
    {"pipeline_id": PIPELINE_ID, "run_id": RUN_ID},
    required=("pipeline_id", "run_id"),
)
async def get_pipeline_run(api: Api, pipeline_id: str, run_id: str) -> dict:
    run = await api.get(f"/pipelines/{pipeline_id}/runs/{run_id}", f"reading run {run_id}")
    return await _with_result(api, run)


@tool(
    "list_pipeline_runs",
    "List a pipeline's runs, newest first.",
    {
        "pipeline_id": PIPELINE_ID,
        "status": {"type": "string", "enum": ["running", "completed", "failed", "cancelled"]},
        **paging(),
    },
    required=("pipeline_id",),
)
async def list_pipeline_runs(
    api: Api, pipeline_id: str, status: str | None = None, limit: int = 20, offset: int = 0
) -> dict:
    runs = await api.get(
        f"/pipelines/{pipeline_id}/runs",
        f"listing pipeline {pipeline_id}'s runs",
        {"status": status, "limit": limit, "offset": offset},
    )
    return {"runs": [_run_summary(r) for r in runs], "count": len(runs), "offset": offset}


@tool(
    "get_pipeline_result",
    "Read a pipeline run's stored output: the run's result, or one block's output by id.",
    {
        "pipeline_id": PIPELINE_ID,
        "run_id": RUN_ID,
        "block_id": {"type": "string", "description": "A block id; the run's result if omitted."},
    },
    required=("pipeline_id", "run_id"),
)
async def get_pipeline_result(
    api: Api, pipeline_id: str, run_id: str, block_id: str | None = None
) -> dict:
    result = await api.get(
        f"/pipelines/{pipeline_id}/runs/{run_id}/result",
        f"reading run {run_id}'s result",
        {"block": block_id},
    )
    return content_payload(result, run_id=run_id, block_id=result["block_id"])


@tool(
    "cancel_pipeline_run",
    "Ask a running pipeline run to stop. It stops at its next block boundary: no block is "
    "aborted mid-execution, and an LLM block already called may have been billed.",
    {"pipeline_id": PIPELINE_ID, "run_id": RUN_ID},
    required=("pipeline_id", "run_id"),
)
async def cancel_pipeline_run(api: Api, pipeline_id: str, run_id: str) -> dict:
    resp = await api.post(
        f"/pipelines/{pipeline_id}/runs/{run_id}/cancel",
        f"cancelling run {run_id}",
        status=202,
    )
    return {
        **_run_summary(resp["run"]),
        "still_running": resp["still_running"],
        "upper_bound_seconds": resp["upper_bound_seconds"],
        "llm_billed": resp["llm_billed"],
    }
