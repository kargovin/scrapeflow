"""Batches: many URLs in one submission, each item scraped on its own."""

from client import Api
from tools.common import content_payload, poll, timeout_notice
from tools.jobs import ENGINE, OUTPUT_FORMAT
from tools.registry import paging, tool, uuid_property

TERMINAL = {"completed", "partial_failure", "cancelled"}
BATCH_ID = uuid_property("UUID of the batch.")


def _batch(b: dict) -> dict:
    keys = ("status", "output_format", "engine", "total", "completed", "failed")
    return {
        "batch_id": b["id"],
        **{k: b[k] for k in keys},
        "created_at": b["created_at"],
        "completed_at": b.get("completed_at"),
    }


def _item(i: dict) -> dict:
    return {"item_id": i["id"], "url": i["url"], "status": i["status"], "error": i["error"]}


async def _items(api: Api, batch_id: str, limit: int, offset: int) -> list[dict]:
    items = await api.get(
        f"/batch/{batch_id}/items",
        f"listing batch {batch_id}'s items",
        {"limit": limit, "offset": offset},
    )
    return [_item(i) for i in items]


@tool(
    "scrape_urls",
    "Scrape many URLs (1–500) as one batch. When wait_for_result is true (default), waits "
    "until every item has finished and returns each item's status; read an item's content "
    "with get_batch_item_result. When false, returns the batch at once.",
    {
        "urls": {
            "type": "array",
            "items": {"type": "string"},
            "minItems": 1,
            "maxItems": 500,
            "description": "The URLs to scrape.",
        },
        "output_format": {**OUTPUT_FORMAT, "default": "html"},
        "engine": {**ENGINE, "default": "http"},
        "wait_for_result": {"type": "boolean", "default": True},
    },
    required=("urls",),
)
async def scrape_urls(
    api: Api,
    urls: list[str],
    output_format: str = "html",
    engine: str = "http",
    wait_for_result: bool = True,
) -> dict:
    batch = await api.post(
        "/batch",
        "creating the batch",
        {"urls": urls, "output_format": output_format, "engine": engine},
    )
    batch_id = batch["id"]
    if not wait_for_result:
        return _batch(batch)
    done = await poll(
        api, f"/batch/{batch_id}", f"reading batch {batch_id}", lambda b: b["status"] in TERMINAL
    )
    if done is None:
        return {
            "batch_id": batch_id,
            "status": "running",
            "notice": timeout_notice("The batch", f"get_batch(batch_id='{batch_id}')"),
        }
    return {**_batch(done), "items": await _items(api, batch_id, 200, 0)}


@tool(
    "get_batch",
    "Read a batch's progress and a page of its items (each item's id, URL, status, error).",
    {"batch_id": BATCH_ID, **paging(50)},
    required=("batch_id",),
)
async def get_batch(api: Api, batch_id: str, limit: int = 50, offset: int = 0) -> dict:
    batch = await api.get(f"/batch/{batch_id}", f"reading batch {batch_id}")
    return {**_batch(batch), "items": await _items(api, batch_id, limit, offset), "offset": offset}


@tool(
    "get_batch_item_result",
    "Read one completed batch item's scraped content.",
    {"batch_id": BATCH_ID, "item_id": uuid_property("UUID of the batch item.")},
    required=("batch_id", "item_id"),
)
async def get_batch_item_result(api: Api, batch_id: str, item_id: str) -> dict:
    result = await api.get(
        f"/batch/{batch_id}/items/{item_id}/result", f"reading batch item {item_id}'s result"
    )
    return content_payload(result, batch_id=batch_id, item_id=item_id)


@tool("list_batches", "List the user's batches, newest first.", paging())
async def list_batches(api: Api, limit: int = 20, offset: int = 0) -> dict:
    batches = await api.get("/batch", "listing batches", {"limit": limit, "offset": offset})
    return {"batches": [_batch(b) for b in batches], "count": len(batches), "offset": offset}
