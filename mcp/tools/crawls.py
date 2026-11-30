"""Crawls: follow links (and the sitemap) from a seed URL within its registrable domain."""

from client import Api
from tools.common import content_payload, poll, timeout_notice
from tools.jobs import ENGINE, OUTPUT_FORMAT
from tools.registry import paging, tool, uuid_property

TERMINAL = {"completed", "failed", "cancelled"}
CRAWL_ID = uuid_property("UUID of the crawl.")


def _crawl(c: dict) -> dict:
    keys = (
        "seed_url",
        "status",
        "max_depth",
        "max_pages",
        "output_format",
        "engine",
        "total_queued",
        "total_completed",
        "total_failed",
        "dropped",
        "error",
        "created_at",
        "completed_at",
    )
    return {"crawl_id": c["id"], **{k: c.get(k) for k in keys}}


def _page(p: dict) -> dict:
    keys = ("url", "depth", "status", "error")
    return {"page_id": p["id"], **{k: p[k] for k in keys}}


async def _pages(api: Api, crawl_id: str, status: str | None, limit: int, offset: int) -> list:
    pages = await api.get(
        f"/crawls/{crawl_id}/pages",
        f"listing crawl {crawl_id}'s pages",
        {"status": status, "limit": limit, "offset": offset},
    )
    return [_page(p) for p in pages]


@tool(
    "crawl_site",
    "Crawl a site from a seed URL: follows links and the sitemap within the seed's "
    "registrable domain, up to max_depth and max_pages. A crawl usually takes minutes, so by "
    "default this returns at once; follow it with get_crawl and read pages with "
    "get_crawl_page_result. Set wait_for_result to wait (bounded) for it to finish.",
    {
        "seed_url": {"type": "string", "description": "Where the crawl starts."},
        "max_depth": {"type": "integer", "minimum": 1, "maximum": 10, "default": 3},
        "max_pages": {"type": "integer", "minimum": 1, "maximum": 10000, "default": 100},
        "include_paths": {
            "type": "array",
            "items": {"type": "string"},
            "description": "Only follow URLs whose path matches one of these patterns.",
        },
        "exclude_paths": {
            "type": "array",
            "items": {"type": "string"},
            "description": "Never follow URLs whose path matches one of these patterns.",
        },
        "ignore_sitemap": {"type": "boolean", "default": False},
        "respect_robots": {"type": "boolean", "default": True},
        "output_format": {**OUTPUT_FORMAT, "default": "markdown"},
        "engine": {**ENGINE, "default": "http"},
        "wait_for_result": {"type": "boolean", "default": False},
    },
    required=("seed_url",),
)
async def crawl_site(api: Api, seed_url: str, wait_for_result: bool = False, **options) -> dict:
    crawl = await api.post("/crawls", "starting the crawl", {"seed_url": seed_url, **options})
    crawl_id = crawl["id"]
    if not wait_for_result:
        return _crawl(crawl)
    done = await poll(
        api, f"/crawls/{crawl_id}", f"reading crawl {crawl_id}", lambda c: c["status"] in TERMINAL
    )
    if done is None:
        return {
            "crawl_id": crawl_id,
            "status": "running",
            "notice": timeout_notice("The crawl", f"get_crawl(crawl_id='{crawl_id}')"),
        }
    return {**_crawl(done), "pages": await _pages(api, crawl_id, None, 200, 0)}


@tool(
    "get_crawl",
    "Read a crawl's progress (pages queued, completed, failed, URLs refused by reason) and a "
    "page of its pages, optionally only those with one status.",
    {
        "crawl_id": CRAWL_ID,
        "status": {"type": "string", "enum": ["running", "completed", "failed", "cancelled"]},
        **paging(50),
    },
    required=("crawl_id",),
)
async def get_crawl(
    api: Api, crawl_id: str, status: str | None = None, limit: int = 50, offset: int = 0
) -> dict:
    crawl = await api.get(f"/crawls/{crawl_id}", f"reading crawl {crawl_id}")
    pages = await _pages(api, crawl_id, status, limit, offset)
    return {**_crawl(crawl), "pages": pages, "offset": offset}


@tool(
    "get_crawl_page_result",
    "Read one completed crawl page's scraped content.",
    {"crawl_id": CRAWL_ID, "page_id": uuid_property("UUID of the crawl page.")},
    required=("crawl_id", "page_id"),
)
async def get_crawl_page_result(api: Api, crawl_id: str, page_id: str) -> dict:
    result = await api.get(
        f"/crawls/{crawl_id}/pages/{page_id}/result", f"reading crawl page {page_id}'s result"
    )
    return content_payload(result, crawl_id=crawl_id, page_id=page_id)


@tool("list_crawls", "List the user's crawls, newest first.", paging())
async def list_crawls(api: Api, limit: int = 20, offset: int = 0) -> dict:
    crawls = await api.get("/crawls", "listing crawls", {"limit": limit, "offset": offset})
    return {"crawls": [_crawl(c) for c in crawls], "count": len(crawls), "offset": offset}
