"""M.6 — GET /pipelines/catalog: each block type's kind, reversibility and timing (PRD-017 R2, R6),
and the JSON Schemas a definition is written against."""

import jsonschema
import pytest
import pytest_asyncio

from app.pipelines.catalog import (
    BUCKET_UNDO_TIMING,
    CATALOG,
    POSTGRES_UNDO_TIMING,
    ScrapeConfigV1,
)
from app.pipelines.validator import PipelineDefinition, validate
from app.settings import settings


@pytest_asyncio.fixture
async def headers(db_api_key):
    raw_key, _ = db_api_key
    return {"X-API-Key": raw_key}


async def test_the_catalog_needs_a_user(client):
    assert (await client.get("/pipelines/catalog")).status_code == 401


async def test_every_block_type_is_listed_with_its_kind_and_sink(client, headers):
    resp = await client.get("/pipelines/catalog", headers=headers)

    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["run_limit_seconds"] == settings.pipeline_max_run_seconds
    blocks = {b["type"]: b for b in body["blocks"]}
    assert set(blocks) == set(CATALOG)
    assert {t: (b["kind"], b["sink"] and b["sink"]["reversible"]) for t, b in blocks.items()} == {
        "scrape": ("content", None),
        "clean": ("content", None),
        "llm_extract": ("content", None),
        "validate": ("effect", None),
        "webhook": ("effect", False),
        "bucket": ("effect", True),
        "postgres": ("effect", True),
        "email": ("effect", False),
        "approval": ("effect", None),
    }
    assert blocks["bucket"]["destination_kind"] == "bucket"
    assert blocks["webhook"]["destination_kind"] == "webhook"
    assert blocks["bucket"]["destination_kinds"] == ["bucket"]
    assert blocks["scrape"]["destination_kinds"] == []
    assert blocks["scrape"]["consumes"] == []
    assert "extraction" in blocks["bucket"]["consumes"]
    assert blocks["postgres"]["destination_kind"] == "postgres"
    # One JSON value in one parameter (ADR-015 §7).
    assert sorted(blocks["postgres"]["consumes"]) == ["extraction", "page:json"]
    assert blocks["email"]["destination_kind"] == "smtp"
    assert sorted(blocks["email"]["consumes"]) == [
        "extraction",
        "page:html",
        "page:json",
        "page:markdown",
    ]


async def test_a_sinks_timing_and_its_undo_add_up(client, headers):
    blocks = {
        b["type"]: b
        for b in (await client.get("/pipelines/catalog", headers=headers)).json()["blocks"]
    }
    bucket = blocks["bucket"]
    assert list(bucket["timings"]) == ["default"]
    assert bucket["timings"]["default"] == {
        "attempt_seconds": 60,
        "queue_wait_seconds": 60,
        "attempts": 5,
        "first_wait_seconds": 30,
        "backoff": 10.0,
        "max_wait_seconds": 7200,
        "budget_seconds": 5 * 120 + 10530,
        "need_seconds": 5 * 120 + 10530 + 13 * 20 + 60,
    }
    assert bucket["sink"]["undo"]["need_seconds"] == BUCKET_UNDO_TIMING.need
    assert blocks["webhook"]["sink"]["undo"] is None
    # ADR-015 §6: 30 s tries on the same ladder, the per-try DB writes counted, the undo reserved.
    postgres = blocks["postgres"]
    assert postgres["timings"]["default"]["attempt_seconds"] == 30
    assert postgres["timings"]["default"]["need_seconds"] == 5 * 90 + 10530 + 13 * 20 + 60
    assert postgres["sink"]["undo"]["need_seconds"] == POSTGRES_UNDO_TIMING.need
    # An alert-only Webhook calls nothing on a run's way through.
    alert = blocks["webhook"]["timings"]["alert only"]
    assert (alert["budget_seconds"], alert["need_seconds"]) == (0, 60)
    # ADR-015 §6: 60 s tries on the ladder, the per-try DB writes counted; nothing to undo.
    email = blocks["email"]
    assert email["timings"]["default"]["need_seconds"] == 5 * 120 + 10530 + 13 * 20 + 60
    assert email["sink"]["undo"] is None
    alert = email["timings"]["alert only"]
    assert (alert["budget_seconds"], alert["need_seconds"]) == (0, 60)


async def test_the_scrape_timing_is_shown_for_each_engine(client, headers):
    blocks = {
        b["type"]: b
        for b in (await client.get("/pipelines/catalog", headers=headers)).json()["blocks"]
    }
    timings = blocks["scrape"]["timings"]
    playwright = CATALOG["scrape"].timing(
        ScrapeConfigV1(url="https://example.com", engine="playwright")
    )
    assert set(timings) == {"http", "playwright"}
    assert timings["playwright"]["need_seconds"] == playwright.need
    assert timings["http"]["need_seconds"] < timings["playwright"]["need_seconds"]


async def test_the_catalog_carries_the_schemas_a_definition_is_written_against(client, headers):
    body = (await client.get("/pipelines/catalog", headers=headers)).json()
    blocks = {b["type"]: b for b in body["blocks"]}

    assert body["definition_schema"] == PipelineDefinition.model_json_schema()
    for name, block_type in CATALOG.items():
        model = block_type.config_versions[block_type.current_version]
        assert blocks[name]["config_schema"] == model.model_json_schema()
    assert blocks["scrape"]["bindable_fields"] == ["url"]
    assert blocks["scrape"]["secret_fields"] == ["cookies", "proxy_url"]
    assert blocks["webhook"]["secret_fields"] == ["secret"]

    # A definition written from the schemas alone is one the save accepts.
    scrape = blocks["scrape"]["config_schema"]
    config = {"url": {"$input": "page"}, "output_format": "html"}
    jsonschema.validate(config, scrape)
    definition = {
        "inputs": {"page": {"type": "url"}},
        "blocks": [
            {"id": "fetch", "type": "scrape", "config": config},
            {"id": "tidy", "type": "clean", "input": "fetch"},
        ],
    }
    jsonschema.validate(definition, body["definition_schema"])
    assert [b.id for b in validate(definition).blocks] == ["fetch", "tidy"]
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate({**config, "colour": "red"}, scrape)
