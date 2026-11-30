"""The real server, driven by a real MCP client, against a running ScrapeFlow API.

Skipped unless MCP_LIVE_API_URL and MCP_LIVE_API_KEY are set; scripts/mcp-live.sh sets them
against compose. Over stdio by default; with MCP_LIVE_HTTP_URL, through a hosted server there
(python server.py --http). The mocks in test_tools.py cannot catch a contract the API does not
have (BUG-037).
"""

import json
import os
import sys
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
import httpx2
import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.client.streamable_http import streamable_http_client

API_URL = os.environ.get("MCP_LIVE_API_URL")
API_KEY = os.environ.get("MCP_LIVE_API_KEY")
HTTP_URL = os.environ.get("MCP_LIVE_HTTP_URL")
SERVER = Path(__file__).resolve().parent.parent / "server.py"
# A page every engine can fetch through the compose egress proxy.
PAGE = os.environ.get("MCP_LIVE_PAGE", "https://example.com/")

pytestmark = pytest.mark.skipif(
    not (API_URL and API_KEY), reason="MCP_LIVE_API_URL / MCP_LIVE_API_KEY not set"
)


@asynccontextmanager
async def session(api_key: str | None = None):
    api_key = api_key or API_KEY
    if HTTP_URL:
        async with httpx2.AsyncClient(headers={"X-API-Key": api_key}, timeout=300) as http:
            async with streamable_http_client(f"{HTTP_URL}/mcp", http_client=http) as (r, w):
                async with ClientSession(r, w) as s:
                    await s.initialize()
                    yield s
        return
    params = StdioServerParameters(
        command=sys.executable,
        args=[str(SERVER)],
        env={"SCRAPEFLOW_API_URL": API_URL, "SCRAPEFLOW_API_KEY": api_key},
    )
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as s:
            await s.initialize()
            yield s


async def call(s: ClientSession, name: str, arguments: dict) -> tuple[bool, str]:
    result = await s.call_tool(name, arguments)
    return bool(result.is_error), result.content[0].text


@pytest.mark.parametrize("engine", ["http", "playwright"])
async def test_scrape_url_waits_and_returns_the_content(engine):
    async with session() as s:
        is_error, text = await call(
            s, "scrape_url", {"url": PAGE, "engine": engine, "output_format": "markdown"}
        )

    assert not is_error, text
    body = json.loads(text)
    assert body["status"] == "completed"
    assert body["output_format"] == "markdown"
    assert "Example Domain" in body["content"]


async def test_no_wait_then_status_result_and_list():
    async with session() as s:
        is_error, text = await call(s, "scrape_url", {"url": PAGE, "wait_for_result": False})
        assert not is_error, text
        job_id = json.loads(text)["job_id"]

        for _ in range(60):
            is_error, text = await call(s, "get_job_status", {"job_id": job_id})
            assert not is_error, text
            if json.loads(text)["status"] in {"completed", "failed", "cancelled"}:
                break
        assert json.loads(text)["status"] == "completed", text

        is_error, text = await call(s, "get_result", {"job_id": job_id})
        assert not is_error, text
        assert "Example Domain" in json.loads(text)["content"]

        is_error, text = await call(s, "list_jobs", {"limit": 50})
        assert not is_error, text
        assert job_id in {j["job_id"] for j in json.loads(text)["jobs"]}


async def test_api_refusals_are_tool_errors():
    async with session() as s:
        ssrf = await call(s, "scrape_url", {"url": "http://10.0.0.1/"})
        missing = await call(s, "get_result", {"job_id": "00000000-0000-0000-0000-000000000000"})

    assert ssrf == (
        True,
        "creating the job failed: HTTP 400 — URL resolves to a private address: 10.0.0.1",
    )
    assert missing[0] is True
    assert missing[1].endswith("HTTP 404 — Job not found")


async def test_a_wrong_key_is_a_tool_error():
    async with session("sf_not_a_key") as s:
        is_error, text = await call(s, "list_jobs", {})

    assert is_error is True
    assert text.startswith("listing jobs failed: HTTP 401")


async def test_author_run_and_read_a_pipeline():
    name = f"mcp-live-{uuid.uuid4().hex[:8]}"
    fetch = {"id": "fetch", "type": "scrape", "config": {"url": {"$input": "page"}}}
    good = {
        "inputs": {"page": {"type": "url"}},
        "blocks": [fetch, {"id": "tidy", "type": "clean", "input": "fetch"}],
    }
    async with session() as s:
        is_error, text = await call(s, "get_pipeline_catalog", {})
        assert not is_error, text
        catalog = json.loads(text)
        assert {"definition_schema", "blocks"} <= catalog.keys()
        scrape = next(b for b in catalog["blocks"] if b["type"] == "scrape")
        assert (
            scrape["bindable_fields"] == ["url"] and "url" in scrape["config_schema"]["properties"]
        )

        markdown = {**fetch, "config": {**fetch["config"], "output_format": "markdown"}}
        bad = {**good, "blocks": [markdown, good["blocks"][1]]}
        is_error, text = await call(s, "create_pipeline", {"name": name, "definition": bad})
        assert is_error is True
        assert "saving the pipeline failed: HTTP 422" in text and "clean consumes page:html" in text

        is_error, text = await call(s, "create_pipeline", {"name": name, "definition": good})
        assert not is_error, text
        created = json.loads(text)
        pid = created["pipeline_id"]
        assert (created["version"], created["inputs"]) == (1, {"page": {"type": "url"}})

        is_error, text = await call(
            s, "run_pipeline", {"pipeline_id": pid, "inputs": {"page": PAGE}}
        )
        assert not is_error, text
        run = json.loads(text)
        assert run["status"] == "completed", run
        assert [(b["block_id"], b["status"]) for b in run["blocks"]] == [
            ("fetch", "completed"),
            ("tidy", "completed"),
        ]
        assert run["result"]["block_id"] == "tidy"
        assert "documentation examples" in run["result"]["content"]
        rid = run["run_id"]

        is_error, text = await call(s, "get_pipeline_run", {"pipeline_id": pid, "run_id": rid})
        assert not is_error, text
        assert json.loads(text)["status"] == "completed"

        args = {"pipeline_id": pid, "run_id": rid, "block_id": "fetch"}
        is_error, text = await call(s, "get_pipeline_result", args)
        assert not is_error, text
        assert json.loads(text)["block_id"] == "fetch"
        assert "<title>Example Domain</title>" in json.loads(text)["content"]

        is_error, text = await call(s, "list_pipeline_runs", {"pipeline_id": pid})
        assert not is_error, text
        assert [r["run_id"] for r in json.loads(text)["runs"]] == [rid]

        is_error, text = await call(
            s, "update_pipeline", {"pipeline_id": pid, "definition": {**good, "blocks": [fetch]}}
        )
        assert not is_error, text
        assert json.loads(text)["version"] == 2

        is_error, text = await call(s, "get_pipeline", {"pipeline_id": pid})
        assert not is_error, text
        assert [b["id"] for b in json.loads(text)["definition"]["blocks"]] == ["fetch"]

        is_error, text = await call(s, "list_pipelines", {"limit": 200})
        assert not is_error, text
        assert name in {p["name"] for p in json.loads(text)["pipelines"]}


async def test_a_batch_and_its_items():
    urls = [PAGE, PAGE + "?second"]
    async with session() as s:
        is_error, text = await call(s, "scrape_urls", {"urls": urls, "output_format": "markdown"})
        assert not is_error, text
        batch = json.loads(text)
        assert (batch["status"], batch["total"], batch["completed"]) == ("completed", 2, 2), batch
        assert sorted(i["url"] for i in batch["items"]) == sorted(urls)

        item = batch["items"][0]
        args = {"batch_id": batch["batch_id"], "item_id": item["item_id"]}
        is_error, text = await call(s, "get_batch_item_result", args)
        assert not is_error, text
        assert "Example Domain" in json.loads(text)["content"]

        is_error, text = await call(s, "get_batch", {"batch_id": batch["batch_id"], "limit": 1})
        assert not is_error, text
        assert len(json.loads(text)["items"]) == 1

        is_error, text = await call(s, "list_batches", {})
        assert not is_error, text
        assert batch["batch_id"] in {b["batch_id"] for b in json.loads(text)["batches"]}


async def test_a_crawl_and_its_pages():
    args = {"seed_url": PAGE, "max_depth": 1, "max_pages": 1, "wait_for_result": True}
    async with session() as s:
        is_error, text = await call(s, "crawl_site", args)
        assert not is_error, text
        crawl = json.loads(text)
        assert crawl["status"] == "completed", crawl
        assert [p["status"] for p in crawl["pages"]] == ["completed"]

        page = {"crawl_id": crawl["crawl_id"], "page_id": crawl["pages"][0]["page_id"]}
        is_error, text = await call(s, "get_crawl_page_result", page)
        assert not is_error, text
        assert "Example Domain" in json.loads(text)["content"]

        is_error, text = await call(
            s, "get_crawl", {"crawl_id": crawl["crawl_id"], "status": "completed"}
        )
        assert not is_error, text
        assert json.loads(text)["total_completed"] == 1

        is_error, text = await call(s, "list_crawls", {})
        assert not is_error, text
        assert crawl["crawl_id"] in {c["crawl_id"] for c in json.loads(text)["crawls"]}


async def test_a_monitor_checked_now_twice_and_the_approvals_list():
    gated = {
        "inputs": {"page": {"type": "url"}},
        "blocks": [
            {"id": "fetch", "type": "scrape", "config": {"url": {"$input": "page"}}},
            {
                "id": "gate",
                "type": "validate",
                "input": "fetch",
                "config": {"rules": [{"kind": "changed"}], "when_unmet": "stop"},
            },
            {"id": "tidy", "type": "clean", "input": "gate"},
        ],
    }
    async with session() as s:
        args = {"name": f"mcp-live-{uuid.uuid4().hex[:8]}", "definition": gated}
        is_error, text = await call(s, "create_pipeline", args)
        assert not is_error, text
        pid = json.loads(text)["pipeline_id"]

        # Creating a monitor is the SPA's; the test makes one through the API.
        async with httpx.AsyncClient(base_url=API_URL, headers={"X-API-Key": API_KEY}) as api:
            resp = await api.post(
                "/monitors",
                json={
                    "name": args["name"],
                    "pipeline_id": pid,
                    "inputs": {"page": PAGE},
                    "schedule_cron": "0 3 1 1 *",
                },
            )
        assert resp.status_code == 201, resp.text
        mid = resp.json()["id"]

        is_error, text = await call(s, "check_monitor_now", {"monitor_id": mid})
        assert not is_error, text
        first = json.loads(text)
        assert (first["status"], first["change_status"]) == ("completed", "first_check"), first

        is_error, text = await call(s, "check_monitor_now", {"monitor_id": mid})
        assert not is_error, text
        second = json.loads(text)
        assert (second["change_status"], second["stopped_at_block_id"]) == ("unchanged", "gate")

        is_error, text = await call(s, "get_monitor", {"monitor_id": mid})
        assert not is_error, text
        monitor = json.loads(text)
        checks = [i["check"]["run_id"] for i in monitor["history"] if i["type"] == "check"]
        assert checks == [second["run_id"], first["run_id"]]
        assert monitor["last_check"]["run_id"] == second["run_id"]

        is_error, text = await call(s, "list_monitors", {})
        assert not is_error, text
        assert mid in {m["monitor_id"] for m in json.loads(text)["monitors"]}

        is_error, text = await call(s, "list_approvals", {})
        assert not is_error, text
        assert json.loads(text)["count"] == len(json.loads(text)["approvals"])
