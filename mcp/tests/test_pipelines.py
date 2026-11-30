"""Pipeline tools against a mocked API: when waiting stops, when a result is read, what is sent."""

import json
import uuid

import httpx
import pytest

from client import Api, ApiError
from tests.conftest import mock_client
from tools.pipelines import (
    cancel_pipeline_run,
    create_pipeline,
    get_pipeline_result,
    run_pipeline,
    update_pipeline,
)

PID, RID = str(uuid.uuid4()), str(uuid.uuid4())
RUNS = f"/pipelines/{PID}/runs"


def _run(status: str, blocks: list[dict], result_path: str | None = None) -> dict:
    return {
        "id": RID,
        "pipeline_id": PID,
        "version": 1,
        "status": status,
        "inputs": {"page": "https://example.com/"},
        "result_path": result_path,
        "error": None,
        "created_at": "2026-11-30T00:00:00Z",
        "finished_at": None,
        "blocks": blocks,
        "alerts": [],
    }


def _block(block_id: str, status: str, **extra) -> dict:
    return {
        "block_id": block_id,
        "type": "scrape",
        "status": status,
        "output_state": "none",
        **extra,
    }


async def test_run_waits_until_the_run_ends_and_reads_its_result():
    seen = []

    async def handler(req: httpx.Request) -> httpx.Response:
        seen.append((req.method, req.url.path, req.url.params.get("block")))
        if req.method == "POST":
            assert json.loads(req.content) == {"inputs": {"page": "https://example.com/"}}
            return httpx.Response(202, json=_run("running", [_block("fetch", "pending")]))
        if req.url.path == f"{RUNS}/{RID}":
            done = sum(1 for s in seen if s[1] == f"{RUNS}/{RID}") > 1
            if done:
                return httpx.Response(
                    200, json=_run("completed", [_block("fetch", "completed")], "p")
                )
            return httpx.Response(200, json=_run("running", [_block("fetch", "running")]))
        return httpx.Response(
            200, json={"content": "# Hi", "result_path": "p", "block_id": "fetch"}
        )

    out = await run_pipeline(
        Api(mock_client(handler)), PID, inputs={"page": "https://example.com/"}
    )

    assert out["status"] == "completed"
    assert out["run_id"] == RID
    assert out["blocks"] == [
        {"block_id": "fetch", "type": "scrape", "status": "completed", "output_state": "none"}
    ]
    assert out["result"] == {"block_id": "fetch", "content": "# Hi"}
    assert seen[-1] == ("GET", f"{RUNS}/{RID}/result", None)


async def test_run_stops_waiting_at_an_approval():
    waiting = _block("ok", "waiting", status_reason="awaiting_approval")

    async def handler(req: httpx.Request) -> httpx.Response:
        if req.method == "POST":
            return httpx.Response(202, json=_run("running", []))
        if req.url.path == f"{RUNS}/{RID}":
            return httpx.Response(200, json=_run("running", [waiting]))
        raise AssertionError("a running run has no result to read")

    out = await run_pipeline(Api(mock_client(handler)), PID, version=2)

    assert out["status"] == "running"
    assert out["blocks"][0]["status_reason"] == "awaiting_approval"
    assert "Approval" in out["notice"]


async def test_a_failed_run_reads_no_result():
    async def handler(req: httpx.Request) -> httpx.Response:
        if req.method == "POST":
            return httpx.Response(202, json=_run("running", []))
        if req.url.path == f"{RUNS}/{RID}":
            failed = _run("failed", [_block("fetch", "failed", error="HTTP 503")])
            return httpx.Response(200, json={**failed, "failed_block_id": "fetch"})
        raise AssertionError("a failed run has no result to read")

    out = await run_pipeline(Api(mock_client(handler)), PID)

    assert out["status"] == "failed"
    assert out["failed_block_id"] == "fetch"
    assert out["blocks"][0]["error"] == "HTTP 503"
    assert "result" not in out


async def test_no_wait_returns_the_run_as_started():
    async def handler(req: httpx.Request) -> httpx.Response:
        assert req.method == "POST"
        return httpx.Response(202, json=_run("running", [_block("fetch", "pending")]))

    out = await run_pipeline(Api(mock_client(handler)), PID, wait_for_result=False)

    assert (out["run_id"], out["status"]) == (RID, "running")


async def test_a_refused_definition_names_every_problem():
    problems = ["block 'tidy': clean consumes page:html; 'fetch' produces page:markdown"]

    async def handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(422, json={"detail": problems})

    with pytest.raises(ApiError) as exc:
        await create_pipeline(Api(mock_client(handler)), "p", {"blocks": []})

    assert str(exc.value) == f"saving the pipeline failed: HTTP 422 — {json.dumps(problems)}"


async def test_update_sends_only_what_is_given():
    sent = {}

    async def handler(req: httpx.Request) -> httpx.Response:
        sent.update(json.loads(req.content))
        definition = {"inputs": {}, "blocks": [{"id": "fetch", "type": "scrape"}]}
        return httpx.Response(
            200,
            json={
                "id": PID,
                "name": "new",
                "version": 1,
                "definition": definition,
                "updated_at": "t",
            },
        )

    out = await update_pipeline(Api(mock_client(handler)), PID, name="new")

    assert sent == {"name": "new"}
    assert out["blocks"] == [{"id": "fetch", "type": "scrape"}]


async def test_a_block_result_is_asked_for_by_id():
    async def handler(req: httpx.Request) -> httpx.Response:
        assert req.url.params.get("block") == "fetch"
        return httpx.Response(200, json={"content": "x", "result_path": "p", "block_id": "fetch"})

    out = await get_pipeline_result(Api(mock_client(handler)), PID, RID, block_id="fetch")

    assert out == {"run_id": RID, "block_id": "fetch", "content": "x"}


async def test_cancel_reports_what_may_still_run():
    async def handler(req: httpx.Request) -> httpx.Response:
        assert (req.method, req.url.path) == ("POST", f"{RUNS}/{RID}/cancel")
        return httpx.Response(
            202,
            json={
                "run": {**_run("running", []), "cancel_requested_at": "t"},
                "still_running": ["extract"],
                "upper_bound_seconds": 240,
                "llm_billed": True,
                "workflow_notified": True,
            },
        )

    out = await cancel_pipeline_run(Api(mock_client(handler)), PID, RID)

    assert out["cancel_requested_at"] == "t"
    assert (out["still_running"], out["upper_bound_seconds"], out["llm_billed"]) == (
        ["extract"],
        240,
        True,
    )
