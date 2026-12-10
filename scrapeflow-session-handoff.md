# ScrapeFlow Session Handoff

You are a **coding mentor** helping the user build ScrapeFlow, a self-hosted multi-tenant web
scraping platform. Read @CLAUDE.md for the full architecture.

## Your role in this session

⚙️ **Mode since 2026-11-18: delegated build.** The owner is out of time and has handed over the build: work the
implementation backlog in order (the status table's next ⬜ task) **without explaining first**, **one reviewable step per commit** (each
commit does one thing, with its tests, suites green; a task is usually several commits, never two tasks in one).
Each task's *Built* note in the backlog and this file list its commits **in order**, so the owner can later replay
the work step by step. Open calls: make them, mark them "my call", keep them reversible; ask only for product
decisions, anything irreversible, or production. **`main` pushes, releases and prod actions stay the owner's**
(write the runbook, hand it over). The mentoring rules below apply again when the owner returns to go through it.

**Mentoring mode (when the owner is learning):** do not write code unless the user explicitly says "build it",
"implement it", or similar.

Instead:
- Explain what needs to be built and why
- Walk through design decisions, trade-offs, and patterns
- Point out relevant existing code the user should look at before writing
- Review code the user writes and give feedback
- Answer questions about the spec, architecture, or implementation approach

When the user is ready to build something, they will say so. Until then, guide and explain.

---

## Project reference

| What | Where |
|------|-------|
| Architecture + key decisions | `CLAUDE.md` |
| Docs index (ADRs, reference, archive) | `docs/README.md` |
| ADR index + per-record status | `docs/adr/README.md` |
| **Phase 4 scope — single source of truth** | `docs/project/phase4-backlog.md` |
| **Phase 4 engine decision + coexistence contract** | `docs/adr/ADR-009-workflow-engine-temporal.md` |
| Crawl admission + scheduled-quota decisions (**Accepted 2026-10-13**) | `docs/adr/ADR-010-crawl-admission-and-scheduled-quota.md` |
| Schedule policy — `SKIP` + per-user scheduled-jobs cap (**Accepted 2026-10-27**; cap 20, paused not counted, catch-up 365 d) | `docs/adr/ADR-013-schedule-policy.md` |
| **Artifact identity — the live path convention (Accepted)** | `docs/adr/ADR-011-artifact-identity-and-paths.md` |
| Open bugs (BUG-004 → BUG-035) | `docs/project/open-bugs.md` |
| Open questions (Q1–Q8) | `docs/project/open-questions.md` |
| Usage findings (UF-00x) + test counts | `docs/project/usage-findings.md` |
| PRDs | `docs/project/phase4-prd/` — PRD-016 (layer A, built); **PRD-019** and **PRD-017** (Draft, owner reviews complete 2026-10-30; Architect pass complete — **ADR-014** + **ADR-015** Accepted 2026-11-18); **PRD-018** (Draft, owner review complete 2026-11-05; Architect pass **ADR-016**, Accepted 2026-11-18 after a 12-round owner review) |
| Feature scoping + engine comparison (redrawn 2026-09-08) | `docs/project/workflows-scoping.md` |
| Change inventory + migration sequence (redrawn 2026-09-08) | `docs/project/temporal-full-migration.md` |
| **Phase 4 implementation backlog — the ordered task list (Tech Lead, 2026-09-20)** | `docs/project/phase4-implementation-backlog.md` — groups A–I are ADR-009 §16's named steps; one task per session; 🚀 marks the release points; its status table is the tracker. **Eight open items at the bottom need Architect/owner answers before the tasks that cite them** |
| **Temporal persistence (A.1 — ✅ 2026-09-21, both halves)** | Local: `docker/docker-compose.yml` → `temporal-postgres` (host port **5434**) + `docker/temporal-postgres/init.sql`. Prod: infra repo `clusters/k3s-server/scrapeflow/infrastructure/temporal-postgres.yaml` (ConfigMap + StatefulSet `scrapeflow-temporal-postgresql` + Service; infra `de903a2`), Secret `scrapeflow-temporal-db-credentials` (owner-created, README §1), PVC `data-scrapeflow-temporal-postgresql-0` (10Gi, `local-path`). `POSTGRES_DB` creates `temporal`; the script creates `temporal_visibility`. Both verified in prod, 0 tables each. A.2's schema step fills them |
| **Temporal server (A.2 — ✅ 2026-09-22, both halves)** | Local: `docker/docker-compose.yml` → `temporal-schema` (admin-tools one-shot, runs `docker/temporal/setup-schema.sh` — **no `create`**, `SQL_PASSWORD`) then `temporal` (`temporalio/server`, `service_completed_successfully`, port 7233, `nc` healthcheck); `docker/temporal/dynamicconfig/development.yaml` (comment-only; C.13 writes the first key). Both images pinned through `${TEMPORAL_VERSION:-1.31.0}` — **bump the two together**. ⚠️ **`temporalio/auto-setup` is deprecated** (found by the owner 2026-09-22); the TL call was revised before build — backlog A.2 has the original struck through. Cluster health from the CLI: `docker compose run --rm --no-deps --entrypoint temporal temporal-schema operator cluster health --address temporal:7233`. Prod: infra `clusters/k3s-server/scrapeflow/infrastructure/temporal.yaml` (infra `e8f32e1`) — ConfigMaps `scrapeflow-temporal-schema` (copy of the app-repo script, which is canonical) + `scrapeflow-temporal-dynamicconfig` (`production.yaml`, per-environment, not a copy), Deployment `scrapeflow-temporal` (`Recreate`; `schema` init container on admin-tools + `server`, same tag), ClusterIP **`scrapeflow-temporal:7233`** — the address A.5's worker will use. **`NUM_HISTORY_SHARDS=4` explicit on both halves; immutable after first start.** Prod CLI: `kubectl -n scrapeflow run <name> --restart=Never --image=temporalio/admin-tools:1.31.0 --command -- temporal operator cluster health --address scrapeflow-temporal:7233`, then `kubectl logs <name>` |
| **The wire contract the API publishes through (P6)** | `api/app/messages.py` — and `coordinator/coordinator/messages.py`, a **deliberate duplicate** for the crawl lane (ADR-011 §6 rejected a shared package) |
| **The dispatch-message builders (P9)** | `api/app/core/dispatch.py` — one builder per lane; every scrape dispatch site (`create_job`, `create_batch`, both scheduler paths) calls one. The only place a `ScrapeMessage` is constructed on the API side |
| **Cross-service contract test + Go fixtures** | `contracts/` — the only test that feeds an API-produced message into each worker's real parser. Command in *Commands* below |
| **The storage ledger (P8)** | `api/app/core/ledger.py` — the only writer (`record_object`) and releaser (`release_*`) of `storage_objects` rows; every delete path calls it. Model: `api/app/models/storage_object.py`. Regression tests: `api/tests/test_storage_ledger.py` |
| **The run-counting views (P7)** | `api/app/models/quota_views.py` — `Table` objects on a private `MetaData` for the two views migration `86c780f55969` creates; `core/quota.py` reads them and nothing else does. `quota_run_units` = one row per attempted fetch (`monthly_runs`); `quota_active_submissions` = one row per submission holding a slot (`concurrent_jobs`). A new lane is one migration widening both |
| **Crawl-quota audit (owner-run, read-only; ✅ run in prod 2026-09-19)** | `api/scripts/audit_crawl_quota.py` — what 90 days of crawls would have cost per user under P7's meters, and who holds slots now. Reads the views. Prod: *"No crawl pages since 2026-06-01. Nobody's numbers change."* ⚠️ On v1 every crawl is `running` forever (BUG-008) and holds a slot until cancelled — the script says so |
| `latest/` production sweep (✅ **applied in prod 2026-09-19**) | `api/scripts/sweep_latest_objects.py` — dry-run by default. Prod: 36 objects / 21,938,965 bytes deleted, 0 failed, re-run finds 0. One-time; nothing writes `latest/` any more |
| **Storage ledger reconcile (✅ applied in prod 2026-09-19; the standing auditor, idempotent)** | `api/scripts/reconcile_storage_ledger.py` — dry-run by default. Walks the bucket, records pre-ledger objects, deletes orphans, **recomputes** every counter. Prod: 35 recorded, 11 orphans deleted, counter already exact; second run a no-op. ⚠️ Its dry-run counter preview was wrong on a first run (`after=0`) — fixed `8608c0c`, see the release block. **How to run in prod:** `kubectl -n scrapeflow exec deploy/scrapeflow-api -c api -- /app/.venv/bin/python -m scripts.<name> [--apply]` (⚠️ the `scripts/<name>.py` form fails to import `app` in a fresh container of the image — BUG-019) — the image bakes `scripts/` and the pod has the DB/MinIO credentials |
| Multi-persona process starter prompts | `docs/process/` |
| Anti-bot hardening record (ADR-008 companion) | `docs/guides/anti-bot-hardening.md` |
| **crw engine comparison — DEFERRED until the Temporal pipeline is done** | `docs/guides/competitor-research.md` §crw (2026-09-19). §A = seven v1 bugs, none filed; §C = mechanisms owed at the batch-and-crawl cutover (per-host limiter, interactive/batch lanes) |
| Phase 1–3 history (specs, backlogs, reviews, audits) | `docs/archive/` |

---

## Commands

**API tests** (must run inside Docker — `uv` manages the venv inside the container):
```bash
# from ./docker
docker compose exec api uv run pytest tests/ -v
docker compose exec api uv run pytest tests/test_jobs.py -v
```
⚠️ `api/scripts/` is mounted into the api container **since 2026-09-15** (`docker-compose.yml`).
Before that the container held a *baked* copy, so `python scripts/x.py` and any test that loaded a
script ran the image's version, not the working tree's — a green "import ok" proved nothing. If the
container predates the mount, `docker compose up -d api` once.

**Worker tests** — not wired into compose; mount the source over each worker's `test` image
(⚠️ since BUG-013's close, 2026-11-26, pytest is a dev group: the compose/production images have none):
```bash
# from repo root — rebuild a test image after its uv.lock changes
docker build --target test -t llm-worker-test llm-worker/
docker build --target test -t playwright-worker-test playwright-worker/
docker build --target test -t delivery-worker-test delivery-worker/

docker run --rm -v "$PWD/llm-worker:/app" -w /app --entrypoint python \
  llm-worker-test -m pytest -q -p no:cacheprovider

docker run --rm -v "$PWD/playwright-worker/worker:/app/worker:ro" \
  -v "$PWD/playwright-worker/tests:/app/tests:ro" -w /app \
  --entrypoint python playwright-worker-test -m pytest tests/ -q -p no:cacheprovider
# ⚠️ since H.1 there are no NATS-mode images; docker-llm-worker / docker-playwright-worker on
#    disk are stale v1 builds.

cd http-worker && go test ./...          # non-integration
go vet -tags integration ./...           # compile the integration-tagged tests
```

**Cross-service contract test** — `contracts/test_activity_contract.py` (B.1): API activity
inputs through each worker's real parser, and each worker's outputs back through the API's models,
via the Temporal Pydantic converter. Needs the repo root mounted (the modules live in separate build
contexts). The NATS message arm (ADR-011 §6) was deleted at H.1 with the worker parsers it fed.
```bash
# from repo root
docker run --rm -v "$PWD:/repo" -w /repo docker-api \
  /app/.venv/bin/python -m pytest contracts -q

# after an intentional contract change, to refresh the Python-written fixtures
docker run --rm -v "$PWD:/repo" -w /repo -e UPDATE_CONTRACT_FIXTURES=1 docker-api \
  /app/.venv/bin/python -m pytest contracts -q
```
The Go-written fixture regenerates from the Go side, and **needs `-count=1`** (a cached pass skips
the write):
```bash
cd http-worker && UPDATE_CONTRACT_FIXTURES=1 go test -count=1 ./internal/activity/
```

**Delivery worker tests** (the `delivery-worker-test` image above; from repo root):
```bash
docker run --rm -v "$PWD/delivery-worker:/app" -w /app --entrypoint python delivery-worker-test -m pytest -q -p no:cacheprovider
```
**Egress proxy (BUG-010 part 2)** — the address table through the live compose proxy, and the end-to-end gate
(needs `docker compose --profile gate up -d pipeline-fixture crawl-fixture`):
```bash
docker run --rm --network docker_default -e EGRESS_PROXY_URL=http://egress:4750 -v "$PWD:/repo" -w /repo docker-api \
  /app/.venv/bin/python -m pytest contracts/test_egress_proxy.py -q
docker compose exec -T api uv run python -m scripts.egress_gate --engine http      # from ./docker; and playwright
```
⚠️ The three scrape-side workers need `EGRESS_PROXY_URL` (compose sets it); their unit tests set a dummy one.

**Delivery gate (M.12):** `scripts/delivery-gate.sh` (compose profile `gate`, ~6 min; since O.1 it brings up `delivery-postgres` too).

**Delivery worker against the gate's TLS Postgres (O.1)** — from the repo root, with `docker compose --profile gate up -d --wait delivery-postgres delivery-fixture` (in `./docker`):
```bash
docker run --rm --network docker_crawl-fixture -v "$PWD/delivery-worker:/app" -w /app \
    -e PG_TEST_HOST=pg.deliveryfixture.com -e PG_TEST_SUPERUSER_PASSWORD=delivery-gate \
    --entrypoint python delivery-worker-test -m pytest -q -p no:cacheprovider tests/test_postgres_db.py
```

**MCP tests** (standalone image, not in compose):
```bash
docker build --target test -t scrapeflow-mcp-test mcp/
docker run --rm scrapeflow-mcp-test
```
**MCP against the compose API (BUG-037)** — the real server over stdio, a real MCP client, a throwaway user:
`scripts/mcp-live.sh` (from anywhere, compose up; ~30 s). The mocked suite above cannot catch an API-contract mismatch.

**Migrations** (Alembic auto-runs on API startup, from `api/app/main.py`):
```bash
# from ./docker
docker compose exec api uv run alembic upgrade head
docker compose exec api uv run alembic current
docker compose exec api uv run alembic revision --autogenerate -m "migration_3_N_description"
```
⚠️ **Autogenerate under the running API is the hot-reload trap** (the reloader applies the new file
before you have edited it — it has dropped `idx_webhook_deliveries_dedup` once and mis-recorded a
partial index once). **Standing procedure since 2026-09-19 — sidestep it, don't race it:**
```bash
# from ./docker — the api container is paused, so nothing reloads; the one-off container
# shares the image, volumes and network, so alembic still reaches Postgres
docker compose pause api
docker compose run --rm --no-deps -T api uv run alembic revision --autogenerate -m "migration_4_N_description"
#   → edit the file: delete the drop_index("idx_webhook_deliveries_dedup") op it always emits
#     (and its create_index in downgrade); name any create_foreign_key(None, …) explicitly,
#     or the downgrade's drop_constraint(None, …) cannot run
docker compose run --rm --no-deps -T api uv run alembic upgrade head
docker compose unpause api
docker compose exec api uv run alembic check      # only the dedup false positive should remain
```

---

## Current state — 2026-12-10: LLM reliability §5d + §5e (worker half) built, unreleased *(clock)*

Owner's calls: build 5d and 5e's worker half; **5f not to be built**; 5b/5c (Clean, Validate on the pipeline) are
the owner's, another day. Commits on `develop`, in order:
1. `87f7056` — the extraction prompt shows the output schema (indented JSON, key order kept) between the instruction
   and the page; both providers, both lanes.
2. `09c5bfa` — `LLMInput.temperature` (optional, both twins + contract fixture); the worker sends it to
   OpenAI-compatible endpoints only, omits it when `None`, never sends it to Anthropic (current Claude models 400).
3. `022f8bd` — unrelated test fix: the monthly-skip test expected this year's reset date, which fails in December.
4. `322ccee` — `llm_extract` config `temperature` (0–2, **default 0 — owner's call**, `null` = not sent); the
   workflow passes it. Saved pipelines and pinned monitor versions run at 0. Jobs' `llm_config` gets none (my call).

Suites: llm-worker 293, contracts 261 (+33 skipped), API 1627 — all green; replay test included.
- **Release (owner's):** api + llm-worker images, no migration, no infra. Order does not matter: an old worker
  ignores the extra field, a new worker defaults it to `None`. ⚠️ A pipeline on a hosted OpenAI reasoning model
  starts failing with a 400 until its block sets `temperature: null`.
- **After release:** re-run v9 (`dep-bump-check`) to measure 5d (`docs/guides/llm-extraction-reliability.md` §8).
- **BUG-038 filed (open, not reproduced):** `_call_anthropic` forces `tool_choice`, which Claude Opus 5.5, Sonnet 5.5
  and Fable 5.1/5.2 refuse with a 400 — every extraction on those models fails. Proposed fix: structured outputs.

## Previous state — session closed 2026-12-10: k3s certificates renewed, Flux alert noise filtered *(clock)*

Ops only, no app code. Infra `dee053c`, `1bef4fb` (pushed on the owner's word; applied and verified live).
- **k3s leaf certificates expired 2026-12-10 08:36 UTC** (one year after install; k3s renews them only when it
  starts within 90 days of expiry, and the node had not restarted). `scrapeflow-flux` flapped and `kubectl` asked
  for credentials. The owner ran `sudo systemctl restart k3s` on the node; new expiry **2027-12-10 09:52 UTC**
  (CAs run to 2035). Runbook: infra README → *k3s certificates (yearly)* (`dee053c`). **Restart k3s between
  September and early December 2027**, then refresh `~/.kube/config`.
- **Emails after the restart were a different cause:** Docker Hub's token endpoint answered image scans with `500`
  a few times (09:xx, 11:00, 11:48 UTC); each blip pinged `/fail`, and the next Kustomization success ~10 min later
  pinged up — two emails per blip. `1bef4fb` adds an `exclusionList` to the `flux-errors` Alert
  (`^scan failed: .*unexpected status code 5[0-9][0-9]`); other scan failures (401/404/429/DNS) still alert. Trade-off:
  a long Docker Hub outage no longer alerts (a release would fail to roll out instead).
- The `%!A(MISSING)` in those events is Flux formatting the encoded URL (`%3A`, `%2F`) as a Printf format string —
  cosmetic; the request itself was correct.
- Still open: everything in the 2026-12-04 state below.

## Previous state — session closed 2026-12-04: LLM extraction reliability experiments *(clock)*

**Mentoring mode** (the owner is learning this area — explain, don't build unless told). Not part of group Q.
The owner read `docs/guides/llm-extraction-reliability.md` themselves (no walkthrough wanted) and ran the
experiments: pipeline `dep-bump-check` (`68b6610c-0d93-477e-b0c9-3057c0226daf`), v6 → v9, 10–12 runs each on
karthik.co, scored by me through the MCP tools (`list_pipeline_runs`, `get_pipeline_result` block `extract`) against
the live page. **Results, findings and deferred items: the note's §9** (`6f9fd4f`).
- **Modal app** (`../scrapeflow-modal`, the owner's commit, pushed): `--override-generation-config '{"temperature":
  0}'` — the server had been sampling at Qwen's 0.7. Every LLM call through that endpoint is now greedy.
- Headlines: agreement ≠ correctness; the model reads key names, not descriptions (evidence for §5d); `maxLength`
  cuts rather than shortens; an unsatisfiable schema passed ScrapeFlow's save check and vLLM silently; temperature 0
  left only batch-dependent variation in free text.
- **Next (the owner's call):** whether to build §5d (schema in the prompt) and §5c/§5f (validate the answer); a
  harder eval set before any model comparison. Deferred, in §9 → *Later*: batch-dependent output (confirm with 5
  sequential runs first), cold start (CUDA-graph sizes), L4 → A10G fallback, `presence_penalty`, Qwen3.5 comparison
  as a second Modal app.
- Learned: Modal held the L4 function "waiting to be scheduled" ~10 min on 2026-12-04 — the LLM worker's 180 s
  warm-up gives up first (one v6 run failed `WarmupTimeout`). The hosted MCP server timed out connecting once at
  session start and reconnected on the next tool search.
- Still open from 2026-12-01: Q.9 (MCP screenshots), Q.8's SPA click-through (owner), the post-Phase 4 list.

## Previous state — session closed 2026-12-01: Group Q (MCP server) released and used *(clock)*

**Session close (2026-12-01).** `main` = **`87cb318`** (Release Q); `develop` is ahead with docs only (`06f7d12`,
`f13df5f`, `ec15e07` — nothing to release). Infra `776831b`. The owner's Claude Code has the hosted server
(`claude mcp add … scrapeflow`, local scope in this project; key in `~/.config/scrapeflow-mcp.key`, mode 600 — read it
by path, never print it). After a restart the tools were used directly: scrapes, a pipeline authored and updated with a
**proxy the owner typed into the SPA** (write-only secret, carried across an update I made) — Myntra's real homepage
through it, where the datacenter IP gets `blocked:unknown`. Left in the owner's account: pipeline
`proxied-playwright-scrape` (holds the proxy) and the check jobs.
- **Next session:** Q.9 (MCP tools return stored screenshots — backlog section), or the post-Phase 4 list (engine
  gaps, MinIO backups, cluster metrics, the C.4–P review). Q.8's last check, the SPA pipeline-editor click-through,
  is the owner's.
- Learned: a server added with `claude mcp add` mid-session is not loaded until restart (`/mcp` only reconnects
  servers the session started with). `run_pipeline` with `wait_for_result` on an `html` page returns up to 50 KB of
  `<head>` — run with `wait_for_result: false` and read the block result/screenshot instead.

## Build record — MCP rework, 2026-11-30 *(clock)*

🚀 **RELEASED 2026-12-01 — backlog group Q** (`main` `5e3e461..87cb318`; api + mcp images; infra `776831b`; no migration). **Deployed code is `87cb318`.** Checked: no key → 401; a bogus-key MCP session over `https://scrapeflow.govindappa.com/mcp` lists 26 tools and a call returns the API's 401. With the owner's key (3.2–3.3 ✅): `claude mcp add` connected; a scrape, an authored pipeline run end to end (then deleted), catalog schemas, monitors/approvals lists. Open: the SPA pipeline editor click-through (3.4). The owner's Claude Code now has the `scrapeflow` MCP server (local config). Record: backlog Q.8.

**Build record.** The owner opened the MCP server: it had never been used or tested, and
it knew nothing of Phase 4. Owner's decisions (memory `project_mcp_scope`): pipelines **run + read + author**;
batches, crawls, monitors (read + Check now); approvals **list only** (an agent never answers one); **hosted over
streamable HTTP with the API key per request**, OAuth for claude.ai/ChatGPT connectors a later pass.
- **BUG-037 (filed and fixed):** the server had never completed a call. It sent the key as `Authorization: Bearer`
  (the API reads `X-API-Key`; Bearer is a Clerk JWT), so every call 401'd; `scrape_url` read `POST /jobs`'s 201 as
  a failure **after the job was created** (an agent would retry into duplicates); failures came back with `isError`
  false. The mocks were written from the MCP's own assumptions. Root fix: `mcp/tests/test_live_api.py` +
  `scripts/mcp-live.sh` — the real server, a real MCP client, the compose API, a throwaway user; all its first 5
  tests failed on the old code.
- **Commits in replay order:** `7736079` header + 201 · `14f0387` failures are tool errors with the API's `detail`
  · `a21fa4b` the live test · `389d59d` tool registry, a per-call API client (what makes per-caller keys possible),
  schemas refuse undeclared arguments · `c083d95` **api**: `GET /pipelines/catalog` adds each block's
  `config_schema` (from its pydantic config model), `bindable_fields`, `secret_fields` and the `definition_schema`
  — additive; an agent authors from the real format, the save-time validator stays the authority · `5eccf01`
  pipeline tools (10) · `4a19df6` batch + crawl tools (8; the batch router's prefix is `/batch`, caught live) ·
  `f66a003` monitors (3) + `list_approvals` (a test pins that no other approval tool exists) · `be8bc92`
  `server.py --http`: stateless streamable HTTP + JSON at `/mcp`, `RequireKey` 401s a request with no key, key
  from `X-API-Key` or `Authorization: Bearer`, `/healthz`; starlette + uvicorn declared (floors = lock) ·
  `e144010` CI job `build-mcp` (runs the test target, then pushes `k4rth/scrapeflow-mcp:main-<ts>-<sha>`) ·
  docs commit (`docs/guides/mcp-guide.md`, CLAUDE.md, this file).
- **26 tools.** Checks: MCP unit suite 35 (+9 live, skipped without a key); `scripts/mcp-live.sh` 9/9 over stdio
  **and** 9/9 through the runtime image's `--http` mode on compose; a mutation (server ignores the caller's key)
  fails the HTTP test; the guide's uv and Docker stdio recipes answer `initialize`; catalog tests 5; full API suite
  1622 passed.
- **Infra (uncommitted in the infra repo — the image tag doesn't exist until CI builds it):** `app/mcp.yaml`
  (Deployment `scrapeflow-mcp`, `python server.py --http`, `SCRAPEFLOW_API_URL=http://scrapeflow-api`, Service
  80→8080), `app/mcp-networkpolicy.yaml` (in: Traefik on 8080; out: DNS + api pods on 8000), the `/mcp` path on
  `scrapeflow-api-ingress` (`app/api.yaml`), ImageRepository + ImagePolicy, kustomization. Kustomize build and a
  server dry run are clean. Image line holds `REPLACE_WITH_MAIN_TAG`. Not Cloudflare-proxied (the name resolves to
  the node), so a tool's 120 s wait isn't cut at 100 s; Traefik has no response timeout.
- 📋 **Release (the owner's):**
  1. `develop` → `main`. CI: replay → **api** image (the catalog), **mcp** image (new job). No migration.
  2. When `build-mcp` has pushed: put its tag (`main-<ts>-<sha>`, from the CI log or Docker Hub) in the infra
     repo's `app/mcp.yaml`, commit, push infra (Flux then creates the image policy and the Deployment).
  3. Checks: `curl -si -X POST https://scrapeflow.govindappa.com/mcp` → `401` with `WWW-Authenticate`;
     `kubectl -n scrapeflow get deploy scrapeflow-mcp` 1/1; then `claude mcp add --transport http scrapeflow
     https://scrapeflow.govindappa.com/mcp --header "X-API-Key: sf_…"`, `/mcp` lists 26 tools, ask it to scrape
     example.com, list your pipelines and run one. The SPA's pipeline editor is unchanged (the catalog only gained
     fields).
  4. Rollback: revert the infra commit (the MCP Deployment and `/mcp` path go); re-tag the api.
- **Not in this pass:** OAuth (claude.ai / ChatGPT connectors); deleting anything, creating monitors, destinations,
  LLM keys — all stay in the SPA. `mcp/` is still outside the pre-commit ruff scope (its files were linted by hand).

## Previous state — session closed 2026-11-30: every Dependabot PR released, floors aligned *(clock)*

**Session close (2026-11-30).** `main` = `develop` = **`5e3e461`**. Three releases today: the majors (`80ad2c8`),
the remaining minors + the Clerk prop (`3ae4a1e`), then the floor alignment (`5e3e461`, pushed by the owner at session
close; CI was building and Flux had not yet rolled the images — contents identical to `3ae4a1e`'s, so nothing to
check beyond the rollout). **Zero open Dependabot PRs** (five stale ones closed with a comment). BUG-036 found and
fixed (MCP server). Infra `841be82` (`scrapeflow-tofu` timeout 15m) pushed. Rules learned: a dependency bump raises
the `pyproject.toml` floor with the lock (memory `feedback_dep_bump_floors`).
- **Next session:** post-Phase 4, owner picks — the five engine gaps (A3+A4 → A7 → A6 → A2,
  `docs/guides/competitor-research.md` §crw), MinIO backups (the Postgres backups' known limit), cluster metrics, the
  deferred C.4–P code review. Optional housekeeping: the stale `tmp/` dir in the repo root (untracked).
- ✅ **`5e3e461` rollout confirmed 2026-11-30 17:42 UTC:** api (2/2), workflow-worker, llm, playwright, delivery run
  `…-5e3e461…`, http-worker stays `3ae4a1e`; every pod Running with 0 restarts, each Temporal worker logged its start
  on its queues, no errors. **Deployed code is `5e3e461`.**

🚀 **RELEASED 2026-11-30** — `main` `c134d79..80ad2c8`; api + llm-worker images (the workflow worker rolls with the api
image), no migration, no infra change. **Deployed code is `80ad2c8`.** Owner checks ✅: the prod `probe_llm` with a
fake Anthropic key → 401; the signed-in SPA click-through works. Infra `841be82` (the `scrapeflow-tofu` timeout) pushed too.
- **Released in `3ae4a1e`:** `24f1dc0` — `ClerkProvider`'s deprecated `afterSignInUrl` → `signInFallbackRedirectUrl`
  (same meaning: used when there's no `redirect_url`). The owner saw Clerk's deprecation warning in the console; it
  predates the React 19 bump. Build clean; the warning never appeared in the signed-out headless runs, owner verified it gone
  after the `3ae4a1e` release, sign-in still lands on `/app/admin/users`.
- ✅ **Minor PRs (owner: "fix those minor"), released in `3ae4a1e`:** `8af4eeb` llm-worker openai 3.57.0 →
  3.60.0 (#30); `9268e40` playwright-worker temporalio 1.36.1 → 1.37.0 (#34); `496fb92` http-worker Temporal Go SDK
  1.51.0 → 1.52.0 + nexus-rpc 0.8.0 (#4). Floors raised to the tested version in `pyproject.toml`, as Dependabot's PRs
  do (owner caught that I had moved only the lock). Release notes: nothing we use changed (temporalio 1.37's one breaking item is an
  experimental Nexus hook). **Checks:** Go build/vet (incl. `-tags integration`)/tests; llm-worker 286; playwright 236;
  compose with the three rebuilt workers: `scripts.egress_gate` PASS on both engines, `scripts.pipeline_gate` GATE
  PASSED. #7/#10/#11/#12/#14/#16 are stale: `main` already has their versions. (Those five were closed by hand
  at session close.)
- 🚀 **RELEASED 2026-11-30 — `main` `80ad2c8..3ae4a1e`, owner verified everything below. Deployed code is `3ae4a1e`.** Dependabot closed #4, #30, #34; the stale #7/#10/#11/#12/#16 were still open afterwards (#14 had closed). Runbook as run:
  `develop` → `main`: **api** (`24f1dc0`, the Clerk prop), **llm-worker**,
  **playwright-worker**, **http-worker** images; no migration, no infra change. Checks: one http and one playwright job
  complete; `probe_llm` with a fake key on `--provider openai_compatible --base-url https://api.openai.com/v1 --model
  gpt-4o-mini` → 401 (the openai SDK path); after a hard refresh, no Clerk `afterSignInUrl` warning in the console,
  and sign-in lands on `/app/admin/users`. Rollback: re-tag. Dependabot then closes #4, #30, #34.
- 🚀 **Dependency floors aligned (owner: "do it"), pushed to `main` at session close (`5e3e461`):** every `>=` floor in the five Python
  manifests raised to its locked version (74 floors, dev groups included; `<N` caps kept) — `1df6b6c` api, `54cd911`
  llm-worker, `7723c10` playwright-worker, `d54ed67` delivery-worker, `cae0545` mcp. **No locked version moved** (each
  lock's name → version map compared before/after; `uv lock --check` clean). Checks: API 1621, llm 286, playwright
  236, delivery 255 (+23 TLS skips), MCP 19, on rebuilt images. Rule from here: a bump raises the floor with the lock.
  CI rebuilds the api, llm, playwright and delivery images with identical contents (MCP is not built).
- **Next:** post-Phase 4 (owner): the five engine gaps,
  MinIO backups, cluster metrics, the C.4–P code review.

One commit + one check per PR, in the owner's order (#25 → #27 → #35 → #15 + #3).
- ✅ **#25 anthropic 1.9.0 → 2.14.0** — `33461b7` (cap `<3`; brings `opentelemetry-api`). No code change. What 2.0
  changes for us: requests send `anthropic-version: 2026-10-21` and the key as **`Authorization: Bearer`** (no
  `X-Api-Key`). That API version refuses `temperature`/`top_p`/`top_k`, document blocks in assistant turns and
  citations in user turns with a 400; we send none of them. `MessageParam` is now a union, and we never construct it.
  The SDK traces through OpenTelemetry only if a global tracer provider is registered; nothing registers one, and
  no `traceparent` is sent. **Checks:** llm-worker 286; the real 2.14 client (via `worker.llm`) against a local
  stub: our `Timeout` + `max_retries=0` accepted; forced tool use returns the dict; 400/401/403/404 → the same
  classes, terminal; 429/500/529/connection refused → transient; one attempt each. Compose: `scripts.probe_llm`
  with a fake key → Anthropic's 401 `authentication_error`, `LLMFailed: AuthenticationError`, scrape object deleted.
- ✅ **#27 mcp 1.30.0 → 2.3.0**, in two commits. **`84f7ce5` BUG-036** (found by the port's new tests, fixed on 1.x
  first): structlog printed to stdout, which is the stdio protocol channel, so every `tools/call` put a log line into
  the JSON-RPC stream. Logs now go to stderr. `tests/test_server.py` now drives `tools/call` over stdio: a stub API,
  an unknown tool, a missing argument, an unreachable API. **`0656211` the port:** 2.x removed the decorators; the
  low-level `Server` takes `on_list_tools`/`on_call_tool` (`(ctx, params)` → `ListToolsResult`/`CallToolResult`),
  and `Tool.inputSchema` is `input_schema`. Two things 1.x's `call_tool` did are now in `server.py`: validating
  arguments against the tool's schema (`jsonschema`, now declared) and turning a raised error into an `isError` result
  (2.x answers a bare JSON-RPC internal error). Cap `<3`. **Checks:** MCP 19 tests on 1.x and on 2.x; the raw stdio
  output of 1.x and 2.x is the same for initialize, `tools/list` and three calls, except 1.x's empty `experimental: {}`
  capability; the runtime image answers `initialize`. ⚠️ `mcp/` is outside the pre-commit ruff scope (`api`,
  `playwright-worker`, `llm-worker`) and has older lint and format issues. Nothing to release: MCP isn't deployed.
- ✅ **#35 monaco-editor 0.55.1 → 0.58.0** — `394c1be`. 0.58 ships an `exports` map (`./*` → `./esm/vs/*.js`), so
  `src/lib/monaco.ts`'s three worker imports drop `esm/vs/` (`monaco-editor/editor/editor.worker?worker`,
  `…/language/{html,json}/{html,json}.worker?worker`); the old paths fail the build. The lock also adds `@vscode/diff`
  and moves monaco's own `dompurify` pin 3.2.7 → 3.4.17. In 0.58, `monaco.languages` has no `json`/`html` namespaces;
  we only pass `language=` to `<Editor>`, so this doesn't reach us. **Checks:** `tsc -b && vite build` (local Node 25 and the
  Dockerfile's `node:20-slim` stage); the same worker chunks as on 0.55, each about 60 kB larger; a scratch page that loads `monaco.ts`
  in headless Chrome: the editor renders, the JSON worker marks `{"a": 1,, }` within 200 ms, no page errors.
  `@monaco-editor/react` 4.7.0 peers `>= 0.25 < 1`. **Owner check:** open a pipeline's JSON editor and a result's
  HTML view in the SPA (`npm run dev`, or after release) — syntax colours, an error marker on bad JSON.
- ✅ **#15 React 18.3.1 → 19.3.1 + #3 TypeScript 5.9.3 → 7.0.2**, one commit `9b361ea` (react, react-dom,
  @types/react 19.3.3, @types/react-dom 19.3.0, typescript). No source or tsconfig change was needed. Every React-side
  library already accepted React 19 (Clerk's peer range `~19.3.0-0`, React Query `^18||^19`, react-markdown and
  react-router `>=18`, `@monaco-editor/react` `^19`); `npm ci` gives no peer warnings. **Checks:** `tsc -b && vite build`
  clean on local Node 25 and in the Dockerfile's `node:20-slim` stage. TS 7 really type-checks: two planted errors fail
  it, a plain type mismatch and `useRef<number>()` with no argument (which only React 19's types reject). The built
  SPA in headless Chrome (`vite preview`, the dev Clerk key) behaves the same as the React 18 build: Clerk loads,
  `/app/dashboard/pipelines` redirects to `/sign-in`, which renders, with the same one CSP console note on both.
  **Not tested: any signed-in page** (needs a login). **Owner check:** sign in and click through the dashboard (jobs, a job's result, pipelines + the JSON
  editor, monitors, destinations, approvals) and the admin pages.
- 📋 **Release of the majors (the owner's):** `develop` → `main`: **llm-worker image** (#25) + **api image** (the SPA,
  #35 + #15/#3); no migration, no infra change. MCP (#27, BUG-036) isn't deployed. Checks: the anthropic probe with
  a fake key → 401; the SPA click-through, including the JSON editor's error marker. Rollback: re-tag. Dependabot should then close
  #3, #15, #25, #27, #35.
- **Flux alert 2026-11-30 12:45 UTC (down, then up a minute later):** `scrapeflow-tofu`'s 5-minute health check timed out
  while `scrapeflow-backups`' hourly drift run sat in `tofu init` for **5 min 7 s** (provider download; every other
  run in 30 h took 5–7 s, both objects); the plan found no changes and the object turned Ready 4 s after the timeout.
  Nothing changed in R2. Infra **`841be82`** (local, unpushed, server dry-run clean): `timeout: 15m`. Trade-off: a
  Terraform object stuck "InProgress" now alerts after 15 minutes, not 5.
- New minor PRs since the bump: #30 openai 3.60 (llm-worker), #34 temporalio 1.37 (playwright-worker). #11/#12/#14/#16
  shipped in `c134d79` but were still open on 2026-11-30.
- 📋 **Release (the owner's), when the majors are done or per PR:** `develop` → `main`. For #25 that's the
  **llm-worker image** only, with no migration and no infra change. Check: `kubectl -n scrapeflow exec -it
  deploy/scrapeflow-api -c api -- /app/.venv/bin/python -m scripts.probe_llm https://example.com --provider
  anthropic --model claude-haiku-5-5` with a fake key → 401. Rollback: re-tag.

## Previous state — Dependabot minor bumps RELEASED, 2026-11-30 *(clock)*

🚀 **RELEASED 2026-11-30** — `main` `3dc7c78..c134d79`; CI built api (replay passed), http, playwright, llm and delivery images; all six Deployments rolled out, every new pod started its Temporal worker with no error in its log. Dependabot began closing the 21 PRs at once. **Deployed code is `c134d79`.** Owner checks ✅ 2026-11-30: an http job and a playwright job completed; the LLM pipeline's run reached prod (scrape block done) but the owner's Modal endpoint had no L4 GPU to schedule on — owner marked the LLM check complete on that and on the compose pipeline gate (openai 3.57 against the stub LLM). Remaining check pipeline `dep-bump-check` is the owner's to delete.
- **Next session (owner, 2026-11-30): the five major Dependabot PRs**, one commit + one check each, in this order: **#25 anthropic 1→2** (`llm-worker/worker/llm.py` against the 2.0 changelog — BUG-020 was this SDK breaking our `Timeout`; tests, then a prod probe with a fake key expecting 401); **#27 mcp 1→2** (port `mcp/server.py`; we pinned `<2`; MCP is not deployed); **#35 monaco-editor 0.58** (three import paths in `frontend/src/lib/monaco.ts` → `monaco-editor/editor/editor.worker`, `monaco-editor/language/{json,html}/…`; owner checks the JSON editor in a browser); then **#15 React 19 + #3 TypeScript 7** together as one frontend pass (react, react-dom and both @types together; Clerk / React Query / @monaco-editor/react compatibility; `tsc -b` + tsconfig under TS 7; owner clicks through the SPA). Post-Phase 4 (owner): the five engine gaps, MinIO backups, cluster metrics, the C.4–P code review.

**Build record:** (owner: "lets do the dependabot minor bumps"). 21 of the 26 open PRs, applied on `develop`
per manifest instead of merging the PRs (they target `main` and conflict on lockfiles; Dependabot closes them once
`main` has the versions). Commits in replay order: `7fdb6ea` api (asyncpg 0.32.0, alembic 1.20.1,
pydantic-settings 2.16.3, python-multipart 0.0.34, clerk-backend-api 7.1.1); `e82c60a` llm-worker (temporalio
1.36.1, pydantic 2.14.4, openai 3.57.0 — miniopy-async already 1.23.6); `0ed51c9` playwright-worker (temporalio
1.36.1, pydantic 2.14.4, pydantic-settings 2.16.3, pytest 9.2.0, pytest-asyncio 1.5.0); `96ab9c0` delivery-worker
(asyncpg 0.32.0, cap raised to `<0.33`); `bdadc38` http-worker (minio-go 7.4.1, x/net 0.63.0, temporal sdk 1.51.0);
`14f402d` frontend (react-router-dom 7.18.7, autoprefixer 10.7.1).
- **Checks:** API 1621 (replay incl.), `alembic check` = the standing dedup false positive only, contracts 261;
  llm-worker 286; playwright 236; delivery 255 + the TLS Postgres tests (16) + a probe: on asyncpg 0.32 the pinned-IP
  connect still verifies the name (right name connects, `evil.example.com` refused) — what the cap guards; Go
  build/vet/tests + the minio-go integration tests against compose MinIO + golangci-lint; SPA build; on compose with
  the rebuilt workers `scripts.egress_gate` PASS on both engines and `scripts.pipeline_gate` GATE PASSED.
- **Pre-existing, not from the bump:** a SQLAlchemy "expected to delete 1 row(s); 0 were matched" warning from
  `test_quota.py::test_admin_hard_delete_decrements_storage_quota` — same on the old lock (asyncpg 0.31).
- **Left open (majors / breaking):** #3 typescript 5→7, #15 react-dom 18→19 (would leave `react` on 18), #25
  anthropic 1→2, #27 mcp 1→2 (pinned `<2`, breaks `server.py`), **#35 monaco-editor 0.55→0.58** — 0.58 adds an
  `exports` map, so `src/lib/monaco.ts`'s `monaco-editor/esm/vs/…?worker` imports no longer resolve (new subpaths
  `monaco-editor/editor/editor.worker`, `monaco-editor/language/json/json.worker`); needs a browser check of the
  editor. The api's own temporalio stays 1.33 (no PR yet — Dependabot's 5-open-PR limit per manifest).
- 📋 **Release (the owner's):** `develop` → `main`: **api, http-worker, playwright-worker, llm-worker,
  delivery-worker images** (CI: replay → api), no migration, no infra change. Check: one http and one playwright job
  complete; a pipeline with an LLM block completes; Dependabot closes the 21 PRs within a day. Rollback: re-tag.

## Previous state — Postgres backups RELEASED, 2026-11-29 *(clock)*

🚀 **RELEASED 2026-11-29** — `main` `38efb59..0a55f01` (backup image only), infra `19e68bb`, `d809643`, `635a90f`, `74e0da1` (+ `bae87a5`, README only, unpushed). First production backup `20261129T074842Z` (14.4 MB); **restore drill passed** — all three dumps restore, Alembic head `7d79370b821e` and every app count equal to prod, Temporal executions 8829 vs prod 8828 (retention after the stamp). Nightly from 02:30 UTC. Deployed code is `0a55f01`.

**Build record:** Owner's calls (asked first): **Cloudflare R2**, a
**nightly `pg_dump`** CronJob, **both Postgres instances in one job**, **age encryption** (the private key stays
off the cluster, with the owner).
- Commits in replay order: `aca3352` the `backup/` image (`postgres:16.14-trixie` + age v1.3.2 + rclone v1.76.0,
  both pinned by SHA-256 like Chrome; `backup.sh` dumps `temporal`, `temporal_visibility`, then the app DB
  (`--format=custom`), each through `age -r`, uploads `<bucket>/<YYYYMMDDTHHMMSSZ>/` with `SHA256SUMS` last;
  `fetch.sh <stamp|latest> <dir>` checks and decrypts) + compose service `backup` (profile `backup`, MinIO bucket
  `scrapeflow-backups` as the R2 stand-in); `44275e0` CI builds `scrapeflow-backup`; infra `00464df` (local,
  unpushed) — CronJob `scrapeflow-postgres-backup` 02:30 UTC (read-only root, uid 999, `/work` emptyDir), its
  NetworkPolicy (DNS, both Postgres pods, public IPv4 :443), image repo + policy, README → *Postgres backups*
  (setup, first manual run, fetch, a restore drill, the production restore).
- **Checks (compose):** backup → fetch → restore into fresh `postgres:16` containers: the app DB's 23 tables
  equal live row for row; Temporal differs only by the `webhook-sweep` tick after the dump; a Temporal server on
  the restored DB lists the same 2761 executions and 1 Schedule, and the Schedule fires. `latest` skips a stamp
  with no `SHA256SUMS`; a stamp without it, or with a changed file, is refused; a failed upload exits 1; a
  wrong age/rclone hash fails the build; runs with a read-only root; the runbook's production restore commands
  (drop/create/restore over a populated DB with open connections) tested against `postgres:16` containers;
  shellcheck clean; `kubectl apply --dry-run=server` + `kustomize` clean. **Not tested: R2 itself** (no bucket
  yet; `cf` not signed in here) and the NetworkPolicy against R2.
- ⚠️ **Temporal before app** — a workflow starts after its row commits, so the pair never holds a workflow
  without its row. Restore both from one stamp, never one alone.
- **Known limits:** MinIO isn't backed up (after a restore run the ledger reconcile; after a node loss, rows for
  lost objects stay); nothing alerts on a failed night; RPO 24 h.
- **Step 2 became GitOps (owner: "it should be done by gitops through terraform or such"; owner's calls:
  tofu-controller in Flux, OpenTofu owns bucket + lifecycle + tokens + the Secret).** Infra `0f62673`:
  `terraform/scrapeflow-backups/` (Cloudflare provider 5.29.0, locked) — bucket (`apac`), 30-day lifecycle, a
  writer token (Bucket Item Write, **only from the node's IP**) and a reader token (Bucket Item Read, anywhere —
  for fetching; useless without the age key); outputs → Secret `scrapeflow-backup-credentials` (same keys the
  CronJob reads, plus `r2-reader-*`). tofu-controller 0.17.0 HelmRelease in `infrastructure/`
  (`allowCrossNamespaceRefs`, runners in `scrapeflow`, namespaced role bindings); the `Terraform` object sits in
  its own Flux Kustomization `scrapeflow-tofu` (`dependsOn: infrastructure`) so an unknown CRD can't fail
  flux-system's apply. **Checks:** `tofu validate`/`fmt`; an offline `tofu test` with a mocked provider (token
  scope string, IP condition, id + SHA-256 keys, 30 days, age-key validation) — scope-to-all-buckets and no-SHA
  mutations each fail it; the `Terraform` object validates against the v1alpha2 CRD schema (a misspelled field
  is caught); kustomize + server dry-run clean. **Not tested: a real apply** (needs the bootstrap token).
  ⚠️ State is a Secret on the node it protects — after a node loss, import the bucket once (README).
- **Progress 2026-11-29:** ✅ (1)–(4) done. `main` `38efb59..0a55f01` (CI built only `scrapeflow-backup`, tag `main-1795937879-0a55f01…`); infra rebased over Flux's commits and pushed — `19e68bb` (CronJob, NetworkPolicy, image policy, runbook), `d809643` (tofu-controller + module + `Terraform` object), `635a90f` (image tag), `74e0da1` (fix: the chart wants `allowedNamespaces`/`namespacedRoleBindings` under `runner.serviceAccount` — values aren't schema-checked, so no dry-run caught it; the runner had no service account). First apply: Ready, *Outputs written* (6 keys), state Secret present; from a non-node machine the reader lists the bucket and gets 403 writing, the writer gets 403. ✅ (5) first backup by hand (owner): three dumps, `0 differences found`, uploaded. ✅ (6) restore drill (owner, a script fetching with the reader token as the key's owner — `--user $(id -u):$(id -g)`, `TMPDIR=/work/out`; the first try failed: the image's uid 999 cannot read a mode-600 key, fixed in the README `bae87a5`).
- 📋 **Release (the owner's), one step at a time:** ✅ (1) age key made (`~/keys/scrapeflow-backup.agekey`;
  public key in the `Terraform` object); (2) the **bootstrap Cloudflare token** (R2 Storage Edit + Account API
  Tokens Edit, node IP only) → Secret `scrapeflow-backup-tofu` (README); (3) push `develop`, then `main` (CI
  builds only `scrapeflow-backup`); (4) set the CronJob's image tag to that build, push infra (`00464df`,
  `0f62673`) → tofu-controller installs, the `Terraform` object applies, the Secret appears; (5) first backup by
  hand; (6) the restore drill. Rollback: delete the CronJob; the Cloudflare side stays (`destroyResourcesOnDeletion: false`).
- **Owner housekeeping:** push infra `bae87a5`; `kubectl -n scrapeflow delete job backup-manual`; check the first
  nightly run (`kubectl -n scrapeflow get jobs | grep postgres-backup`) and the R2 listing after 02:30 UTC.
- **🚀 Alerts released 2026-11-29** — `main` `0a55f01..3dc7c78` (backup image; Flux image automation bumped the CronJob tag itself, `6e86973`), infra `c8f5112` + `277cc1d`. First apply failed: a new Healthchecks project has **no email integration** (only the signup's first project gets one; the API cannot create one) — owner added it; `277cc1d` turns the provider's "Null value found in list" into a postcondition naming the fix. Live: both checks on the project's email channel, three Secrets written, `scrapeflow-tofu` Ready with `wait: true`; `scrapeflow-flux` went **up** from a real Flux success event. Owner ran the runbook's email test: the down and up emails both reached the inbox (not spam). The backup check arms at the first pinged run (tonight 02:30 UTC unless run by hand).
  Build record (owner's calls: Healthchecks.io + Flux alerts, delivered by email):
  `8aa2b55` — `backup.sh` pings `HEALTHCHECK_URL` `/start`, then `/<exit code>` with the log's last 10 KB (curl kept
  in the image; an unreachable URL logs and never fails the backup). Infra `aa6d429` — `terraform/scrapeflow-alerts/`
  (healthchecksio 2.3.0 + kubernetes 3.6.0): check `scrapeflow-postgres-backup` (cron `30 2 * * *` UTC, grace 2 h)
  and `scrapeflow-flux` (365 d timeout), both to the account's email channel; the module writes Secrets
  `scrapeflow-backup-healthcheck`, `flux-alert-fail`, `flux-alert-ok` through the runner's SA; Flux `Provider`s +
  `Alert`s `flux-errors` (→ `/fail`) and `flux-recovered` (success messages → re-arm); `scrapeflow-tofu` gets
  `wait: true` so a failed `Terraform` apply is a Kustomization error event (Flux Alerts can't watch `Terraform`);
  CronJob `HEALTHCHECK_URL` (optional). **Checks:** stub receiver — success pings `/start` + `/0` with the log,
  a wrong DB password pings `/1` with the `pg_dump` error, no URL pings nothing, an unreachable URL still exits 0;
  shellcheck; `tofu validate`/`fmt`/offline `test` with both providers mocked (2 mutations caught); server dry-run of
  the tofu dir against the real CRDs. **Release:** (1) owner signs up + read-write API key → Secret
  `scrapeflow-alerts-tofu`; (2) `develop` + `main` (backup image only); (3) CronJob tag, infra push; (4) verify +
  the runbook's email test. ⚠️ While one thing stays broken, an unrelated success re-arms the Flux check — two emails.
- **Next session:** BUG-018 closed 2026-11-29 (owner). Remaining: Dependabot PRs, MinIO backups, the engine comparison's open gaps; the code review (C.4–P) is deferred by the owner.

## Previous state — email limits fixed (P.2's known limits), 2026-11-28 *(clock)*

🚀 **RELEASED 2026-11-28** — `main` `1290a6a..38efb59`, api + http-worker + delivery-worker images. **Deployed code
is `38efb59`.** Owner verified: (1) an http job on `https://abehiroshi.la.coocan.jp/top.htm` (Shift_JIS by `<meta>`
only) reads cleanly; (2) fetch → bucket → email: the message lists the bucket delivery. The deferred-recipient retry
is covered by the compose gate only (needs a server deferring one recipient). Check job and pipeline deleted.

**Build record:** all three of Release P's known email limits fixed (owner: "lets do limits on
email"; owner's calls: retry deferred recipients only; fix the charset in the http engine, not the email; add the
deliveries list). `develop` is ahead of `origin/develop`; the owner pushes `develop` and `main` next session.
- Commits in replay order: `6adc4b5` the Email block's body lists what the bucket/postgres blocks before it
  delivered (`email_text.deliveries_lines`, the webhook's `deliveries` in words); `2d9f1f7` the http worker
  converts each fetched page to UTF-8 (`golang.org/x/net/html/charset`: BOM → Content-Type → `<meta>` → UTF-8 if
  valid, else windows-1252) — **the job/pipeline result APIs and the LLM had the same garbling**; the gate fixture's
  `/item` takes `&charset=`, `scripts.egress_gate` checks a Shift_JIS page on both engines; `0f1116a` the
  golangci-lint pre-commit hook pointed at `worker/` (renamed long ago) and never ran — now `http-worker/`;
  `14447b5` deferred recipients: `SendEmailOutput.deferred` (4xx) apart from `refused` (5xx),
  `SendEmailInput.recipients` (the subset a later try sends to, same Message-ID and headers); in `PipelineWorkflow`
  and `WebhookDeliveryWorkflow` under **patch `email-deferred`**; once the message reached anyone the block
  completes (never fails → no rollback, D13) and an alert row ends `delivered`, both naming who was never reached
  (`email_text.recipients_note`). 3 harness histories added.
- **Checks:** API 1621 (replay incl.), delivery worker 255, Go all green (+ lint), contracts 261; mutation-checked
  (subset send, complete-not-fail, alert subset; the UTF-8 conversion); `egress_gate` both engines PASS, and FAILS
  on the old http worker. Full `scripts/delivery-gate.sh` (new scenario `email_recipient_deferred`, fixture's
  `defer-rcpt…` recipient answers 451 to RCPT once per address): **DELIVERY GATE PASSED** 2026-11-27 (with the J.10 + L.12 regression gates, the secret search, the rebinding test)
- **Trap:** an alert row's owed recipients live in the workflow only — if the sweep restarts the workflow (its
  attempt activity failing for 1 h) or an admin retries the row, the next send goes to every recipient again.
- **Known, not mine:** `delivery-worker/` is outside the ruff hook and three of its files differ from ruff's
  format at HEAD.
- 📋 **Release (the owner's):** `main` ← `develop`: **api + http-worker + delivery-worker images**, no migration,
  no infra change (CI: replay → api; the delivery worker and the api must both be new before a deferral can be
  retried — an old worker reports a deferred recipient as refused, as today). Checks: (1) an http job on a non-UTF-8
  page — e.g. a Shift_JIS or Latin-1 site — `GET /jobs/{id}/result` shows the text cleanly; (2) a pipeline
  fetch → bucket → email: the email lists the bucket delivery under *Delivered before this message*; (3) optional,
  needs a server that defers one recipient: the block note / a second message to that recipient only.
  Rollback: re-tag the three images; a run mid-retry under the patch replays only on code that knows it.
- **Next session:** Postgres backups, the deferred code reviews (C.4–C.7 first);
  close BUG-018 once BUG-033 has run clean.

## Previous state — Chrome pinned (BUG-034 follow-up), 2026-11-27 *(clock)*

🚀 **RELEASED 2026-11-27** — `main` `497029c..1290a6a`, playwright image only. **Deployed code is `1290a6a`.** The new
pod logs `browser_launched … version=158.0.8127.88`; the owner's playwright job completed.

**Build record (`40cf423`):** `playwright-worker/Dockerfile` installs
`google-chrome-stable_158.0.8127.88-1_amd64.deb` from Google's pool, checks its SHA-256, and fails the build if the
installed version differs; `browser_launched` now logs `version`. Replaces `patchright install chrome` (always the
current stable). Same version the image already ran, so no browser change.
- **Checks:** playwright tests 236; a wrong hash and a different version each fail the build; the compose worker
  logs `version=158.0.8127.88`; `scripts.egress_gate --engine playwright` PASS (http-only fixture, page actions).
- **Bumping:** take `Version` + `SHA256` of `google-chrome-stable` from
  `https://dl.google.com/linux/chrome/deb/dists/stable/main/binary-amd64/Packages`, set both ARGs, rebuild, run the
  egress gate. Nothing watches for a new stable (a scheduled CI check is an option, not built).
- 📋 **Release (the owner's):** `main` ← `develop`, **playwright-worker image only**, no migration, no infra change.
  Check: the new pod's `browser_launched` line shows `version=158.0.8127.88`, and one playwright job completes.
  Rollback: re-tag the image.
- **Next session:** P's email limits, Postgres backups, the deferred code reviews (C.4–C.7 first); close BUG-018 once
  BUG-033 has run clean.

## Previous state — BUG-004 CLOSED (screenshots released), 2026-11-27 *(clock)*

🚀 **BUG-004 RELEASED + CLOSED 2026-11-27 (owner)** — `main` `e47b953..497029c`, api + playwright-worker images.
**Deployed code is `497029c`.** Owner's checks all passed: (1) job PNGs + SPA thumbnails ✅; (2) pipeline Scrape-block
screenshot ✅; (3) storage 25,263,358 → 25,494,079 after the runs → 25,341,056 after the job's permanent delete →
25,263,358 after the pipeline's ✅. Check job and `bug004-shot` pipeline already deleted.

**Build record:** facet 1 built inline. Built inline, one step per commit (owner: "lets do screenshot; ask
me the questions"). Owner's calls: keep the `screenshot` action and surface it; list on the result + a PNG route
through the API; jobs + pipeline Scrape blocks + the SPA (batches and crawls take no page actions); a failed execution
deletes its screenshots.
- Commits in replay order: `cb9824f` Playwright `Scrape` removes its screenshots when it ends without a result;
  `f8f2017` job results list `screenshots`, `GET /jobs/{id}/runs/{run_id}/screenshots/{index}` + `/admin` twin
  (`api/app/core/screenshots.py`, read from ledger rows); `002476a` the same for a pipeline block
  (`…/runs/{rid}/blocks/{block_id}/screenshots/{index}` + `/admin` twin); `8f6d756` SPA thumbnails
  (`components/Screenshots.tsx`) under the job result and a pipeline block's output.
- **Numbers:** API 1607, playwright 236 (mutation-checked: without the discard three tests fail), SPA build green.
  Compose end to end: 2 screenshots listed + served with the ledger's size; a screenshot-then-refused job leaves none
  in MinIO; a permanent delete removes them.
- 📋 **Release (the owner's):** `main` ← `develop`: **api + playwright-worker images**, no migration, no infra change.
  Owner checks: (1) a playwright job on a public page with actions `[{"type":"screenshot"},{"type":"scroll"},
  {"type":"screenshot"}]` completes; `GET /jobs/{id}/result` lists two `screenshots`; `GET
  /jobs/{id}/runs/{run_id}/screenshots/0` returns a PNG; the SPA job page shows both thumbnails; (2) a pipeline with a
  playwright Scrape block carrying a screenshot action — the run page's Scrape-block output shows it; (3) a
  permanent job delete frees the screenshot bytes (`storage_bytes_used` on `GET /admin/users/{user_id}/quota`, before vs after).
  Rollback: re-tag both images; nothing stored changes shape.
- **Next session:** BUG-034's follow-up (Chrome unpinned per build), P's email limits, Postgres backups, the deferred
  code reviews (C.4–C.7 first); close BUG-018 once BUG-033 has run clean.

## Previous state — BUG-010 CLOSED (egress proxy released), 2026-11-27 *(clock)*

🚀 **BUG-010 part 2 RELEASED + CLOSED 2026-11-27 (owner).** Release 1: infra `73b2794`, `main` `c95d8cb..e4b760b`
(api + http, playwright, llm worker images). Release 2: infra `31f0763` (proxy connect timeout 30 s, ConfigMap +
annotation bump rolled both proxy pods), `main` `e4b760b..e47b953` (playwright image; `browser_launched` shows
`disable-features=HttpsFirstBalancedModeAutoEnable,HttpsUpgrades`). **Deployed code is `e47b953`.**
- Owner's checks: README probes ✅; 1 http job ✅; 2 playwright job ✅; 3 playwright + page actions on
  `http://neverssl.com/` ✅ after release 2 (several `ERR_CONNECTION_FAILED` first — neverssl's own: proxy log 30 s
  connect waits, pods IPv4-only, plain `curl` from here fails 1 in 3); 4 private `proxy_url` → 400 ✅; 5 LLM pipeline on
  the Modal `base_url` ✅ (model `Qwen/Qwen3-4B-Instruct-2507` — a short name 404s); 6 **waived** (public redirectors
  refuse internal targets; `scripts.egress_gate` covers it on compose).
- **Cleanup is the owner's:** the check jobs and the `bug010-llm` pipeline.
- **Next session:** BUG-004 facet 1 (product call), BUG-034's follow-up (Chrome unpinned per build), P's email limits,
  Postgres backups, the deferred code reviews (C.4–C.7 first); close BUG-018 once BUG-033 has run clean.

### Build record — BUG-010 part 2, 2026-11-26

🔧 **BUG-010 part 2 fixed — local, unreleased.** Built inline, one step per commit (owner: "lets do bug10"). Owner's
calls: **borrow, don't build** — Stripe **Smokescreen** (v1.0.1, digest-pinned) — run as **one shared service**, and
**include the LLM `base_url`**. Workflow worker (webhooks) and delivery worker keep their own pinning (not HTTP-proxyable
or already fixed); the hosted LLM APIs go direct.
- Commits in replay order: `2344ff5` compose `egress` + `docker/egress/smokescreen.yaml` (deny ranges to match
  `is_public_address`) + `contracts/test_egress_proxy.py` (the shared address table through the live proxy);
  `48982c4` API refuses a non-public `proxy_url` at save (jobs create/edit, pipeline Scrape block) — **it was never
  checked**; `808f732` Go: fetch + robots via the proxy, a job proxy through a CONNECT tunnel, `AddressRefused`;
  `d2ddf13` the error names the host only; `9533010` compose wiring + `scripts.egress_gate` + fixture `/redirect`;
  `c815c95` Playwright: Chrome launched on the proxy, robots/sitemap clients, refusal detection (407 + header on a
  main-frame navigation, or CONNECT refused), a job proxy pinned to its checked IP, address-rule copy in
  `contracts/test_egress.py`; `c26b43a` LLM: base_url client + warm-up probe via the proxy, terminal refusal (the SDK
  runs on `httpx2` — refusals matched by shape); `0412914` **regression I caused and fixed before commit-to-release**:
  with page actions, `route.fetch` served the proxy's 502 for Chrome's https upgrade of an http-only site — the route
  now aborts so Chrome falls back; `37e2092` gate covers page actions and checks stored content.
- **Numbers:** API 1597, contracts 261 + 33 (proxy table, needs compose), Go green + integration vet, playwright 230,
  llm 286. Gates on compose: `egress_gate` both engines (Playwright also with page actions), E.6 crawl gate both
  engines, J.10 pipeline gate. Mutation-checked: every guard has a test that fails without it.
- **Infra (`govindappa-k8s-config` `73b2794`, local, not pushed):** `infrastructure/egress.yaml` (ConfigMap copy,
  Deployment ×2 read-only/non-root, `--deny-address 139.99.121.44`, Service :4750), `app/egress-networkpolicy.yaml`
  (in from the three workers only; out DNS + public minus the usual list), scrape-workers policy allows the proxy,
  `EGRESS_PROXY_URL` on the three workers, README *Egress proxy* section (probe commands tested on compose).
- 📋 **Release (the owner's), in this order:** (1) infra push → Flux applies; `scrapeflow-egress` 2/2 Ready; README
  probes: example.com ok, `scrapeflow-minio:9000` / node `:6443` / `169.254.169.254` → 407. Old images ignore the new
  env. (2) `main` ← `develop`: **api + http-worker + playwright-worker + llm-worker images**, no migration; wait for all
  rollouts; each worker logs its egress at start. (3) Owner checks: one http + one playwright job on a public page
  completes; a playwright job with page actions on `http://neverssl.com/` completes; a job whose URL redirects to an
  internal address fails `address refused: … is not a public address` (needs a public redirector — e.g. a
  `httpbin.org/redirect-to?url=http://scrapeflow-minio:9000/` request, owner's call to use a third party); a pipeline
  with an LLM block on a `base_url` completes; `POST /jobs` with `proxy_url` `http://scrapeflow-minio:9000` → 400.
  Rollback: re-tag the app first, then revert the infra commit.
- 🚀 **Steps 1–2 done 2026-11-26/27 (owner):** infra `73b2794` pushed + README probes passed; `main` pushed. Check 3
  (`http://neverssl.com/` with page actions) **failed in prod**: `Page.content: Route.fetch: socket hang up` on
  `https://neverssl.com/`. Cause, pre-existing (reproduced without the proxy — the route hangs to the job timeout):
  Chrome's automatic https upgrade, whose fallback page actions' `route.fetch` takes away. Fixed (local, unreleased):
  `b60798f` a `route.fetch` error becomes a network error (abort) instead of failing at `page.content`; `857f46b`
  `--disable-features=…,HttpsUpgrades` — the playwright engine fetches an `http://` URL as given, like the http engine
  (my call; one flag — Chrome reads a single list); `ada5c4f` + infra `31f0763` the proxy's connect timeout 10 → 30 s
  (neverssl sometimes takes 20 s to accept a connection; before the proxy nothing cut that short). Compose: egress +
  crawl gates both engines pass; real neverssl jobs: actions ✅, plain ✅, one actions run failed on neverssl's own
  30 s connect (proxy log `conn_establish_time_ms: 30000`; `curl` without the proxy fails the same way).
  **Release: infra push (ConfigMap + annotation bump rolls the proxy) and `main` (playwright image only); then rerun
  check 3 (retry once if neverssl stalls) and checks 4–6.**
- **Not covered (recorded in BUG-010):** WebRTC/UDP from a rendered page; the api's front-door 400 still names the
  resolved address (pre-existing). Chrome's own background traffic (update checks) now goes through the proxy too.

## Earlier state — BUG-013 + BUG-006 + every Dependabot alert, 2026-11-26 *(clock)*

🚀 **Released by the owner's request 2026-11-26 (`main` `2ae9801..ef97bfe`, then docs `bdd59b2`)** — every image rebuilt;
all pods `Running`, 0 restarts, each worker logged its start. Dependabot **104 → 3** (the 3: playwright's `soupsieve`).
Owner's job checks (http, playwright, pipeline + LLM) not yet run.

🔧 **Then (owner: "move playwright to a python 3.12 base image") — local, unreleased:**
- `d46254d` base `mcr.microsoft.com/playwright/python:v1.63.0-noble` (Python 3.12.3, matches patchright 1.63.0),
  `requires-python >=3.12`, lock drops `soupsieve` 2.10 → the last 3 alerts close on release; `pwuser` (uid 1001 on
  noble) removed so `appuser` keeps 1001. Stealth probe identical to jammy (webdriver false, clean Chrome UA,
  5 plugins, `window.chrome`); PID 1 `python -m worker.main` as `appuser`; suite 204.
- 🔴 **BUG-034 found + fixed (`0ccb487`)** — Chrome 158 refuses http-only sites (`ERR_BLOCKED_BY_CLIENT`); jammy
  fails the same, so it is the browser, not the base. **Production's playwright image from `ef97bfe` has Chrome 158 →
  probably live since 07:10 UTC today.** Fix: `--disable-features=HttpsFirstBalancedModeAutoEnable`. E.6's playwright
  crawl gate passes (6 pages, 1,122 B). Release asap: **playwright-worker image only**, no migration, no infra.
  🚀 **RELEASED 2026-11-26 (`main` `bdd59b2..59f439a`, owner's go)** — build green (playwright only), pod rolled out
  09:05 UTC, 0 restarts, `browser_launched` shows the flag; **owner verified** a playwright job on `http://neverssl.com/`
  (completed on a rerun; the first try timed out — the site, not the block) and one on `https://example.com/`.
  Dependabot still 3 right after the push — expect 0 once GitHub re-scans (took > 1 h last time).
- 🔧 **BUG-035 filed + fixed (local, unreleased)** — `POST /jobs` 422'd `Playwright options missing` for
  `engine=playwright` without `playwright_options` (schema says optional; **every MCP `scrape_url` with
  `engine="playwright"` failed**). `create_job` now uses `PlaywrightOptions()`'s defaults. Release: **api image only**,
  no migration; check = a playwright `POST /jobs` with no `playwright_options` → 201 and completes.
  **Owner: push it together with the next fix.**
- 🔧 **BUG-032's webhook half fixed in infra (`govindappa-k8s-config` `ccf4aa5`, rebased on the Flux commits, not
  pushed)** — owner chose a NetworkPolicy over `EGRESS_DENY_CIDRS`. `app/workflow-worker-networkpolicy.yaml`: DNS,
  Temporal 7233, Postgres 5432, Redis 6379, MinIO 9000 by pod; `0.0.0.0/0` except the same list as the other two
  policies (diffed equal). Kustomize + dry-run clean. **Release = the owner's infra push**, no image: run the README
  section's host check and the probe **before** (node `open`), push, Flux applies, probe **after** (node `blocked`,
  Postgres/Redis/Temporal/MinIO/example.com `open`), then one job with a webhook delivered. Rollback: revert + push.
- 🔧 **BUG-019 fixed (unreleased)** — owner chose **scheduled history only**: `cleanup_old_runs.py` prunes finished
  runs of scheduled jobs past 90 days, keeping each job's newest (test fails on the old script); infra `0bed224`:
  `/app/.venv/bin/python -m scripts.cleanup_old_runs` + `LLM_KEY_ENCRYPTION_KEY`/`CREDENTIALS_ENCRYPTION_KEY`.
- ✅ **Step 1 done 2026-11-26** — `main` `59f439a..4573f27` (api image; build + replay green); api pods, workflow worker
  **and the CronJob** on `main-1795706761-4573f27…`; Dependabot **0 open**. Infra rebased on Flux's commit (`ccf4aa5`,
  `0bed224`, ahead 2) — **next: steps 2–6, the owner's.**
- ✅ **Steps 2–5 done 2026-11-26 (owner):** pre-checks as expected, probe before all `open`; infra pushed, Flux applied
  `0bed224` (policy present, CronJob on the venv command with the three keys); probe after: node `6443`/`10250`
  `blocked`, the other five `open`; a job's webhook `delivered` → **BUG-032 closed**. `cleanup-manual` completed on
  `4573f27` (~35 s) → **BUG-019 released** (counts not recorded). ✅ **Step 6:** a playwright job without
  `playwright_options` accepted and ran → **BUG-035 closed. The combined release is done.**
- **Next session:** open items are BUG-010 part 2 (fetch-time SSRF hardening, unscheduled), BUG-004 facet 1 (product
  call: surfacing screenshots), BUG-034's follow-up (Chrome unpinned per build), P's email limits, Postgres backups,
  the owner's deferred code reviews (C.4–C.7 first); close BUG-018 once BUG-033 has run clean for a while.
- 📋 **Combined release, in this order:** (1) `main` ← `develop` (BUG-035 + BUG-019's script; **api image only**, no
  migration) and wait until the api pods **and the CronJob's image** carry the new SHA (Flux commits that to the infra
  repo — `git pull --rebase` there before pushing); (2) BUG-032's pre-checks + "before" probe; (3) infra push
  (`ccf4aa5` policy + `0bed224` CronJob); (4) BUG-032 "after" probe + a webhook delivered; (5) BUG-019: the count
  query, then `kubectl create job --from=cronjob/scrapeflow-cleanup cleanup-manual`, read the log; (6) BUG-035's
  check. ⚠️ An older api image in the CronJob deletes **every** run past 90 days — hence the order.
  Owner checks: the pod `Running`, `browser_launched` args include the new flag, a playwright job on an http-only
  site (e.g. `http://neverssl.com/`) completes, one https playwright job completes; Dependabot → 0.

🔧 **BUG-013 and BUG-006 fixed, all 104 open Dependabot alerts cleared — local, unreleased.** Built inline, one step
per commit (owner: "start with bug13 +06; in this itself solve all the current dependabot issues too").
- **BUG-013** — `ec37175` `mcp/` gets `uv.lock` + `uv sync --frozen`, pytest to a dev group, a `test` Docker target,
  **`mcp<2`** (my call: an unlocked rebuild resolves 2.3.0, which removed `Server.list_tools`/`call_tool`);
  `b676fa1` the MCP server crashed at startup on any current 1.x (`notification_options=None`) — `NotificationOptions()`
  + `tests/test_server.py` (real stdio handshake; fails without the fix); `cb7f388` pytest out of the llm, playwright
  and delivery worker images (dev group + `test` target each; **worker test commands above changed**).
- **BUG-006** — `683ff6e` `dependabot.yml` adds `/mcp`: all seven manifests scanned.
- **Alerts** (one commit per manifest): `41f7cfe` Go `klauspost/compress` 1.18.7; `19ff24e` frontend `dompurify` 3.5.0
  (override), `vite` 8.3.8, `postcss-selector-parser` 6.1.6, `source-map-js` 1.2.4; `5a271b3` llm-worker, `6fa0988`
  playwright-worker — `aiohttp` 3.14.5, `certifi` 2026.11.20, `soupsieve` 4.1.3 (major; ⚠️ **not on playwright** — its Python 3.10 image keeps 2.10, every fix needs ≥ 3.11.5; 3 alerts stay open, unreachable: no `select()`); `460eb3c` api — `aiohttp`,
  `certifi`, `mako`, `multidict`, dev `filelock`/`virtualenv`. ⚠️ **`miniopy-async` < 1.23.6 pins `certifi<2026`** —
  the critical only moves with `--upgrade-package miniopy-async`. delivery-worker had none.
- **Numbers:** API 1592, contracts 228, llm 271, playwright 202, delivery 252 + 23 skipped, MCP 15, Go green + integration
  vet; frontend `tsc -b` + `vite build` clean; production api image builds (`npm ci`); compose workers start on the new
  default images; **delivery gate passed** (with the pipeline + monitor regression gates).
- **Release facts:** `main` `2ae9801..develop` now carries BUG-033/029/021 **and** this: **api, llm-worker,
  playwright-worker, delivery-worker, http-worker images** (every image CI builds); no migration, no infra change. MCP
  isn't built by CI. Extra owner checks beyond the previous block: every worker pod `Running` and its log shows
  `temporal_worker_started`; one http + one playwright job, one pipeline with an LLM block complete (MinIO writes on the
  new `aiohttp`/`miniopy-async`). After the push, GitHub re-scans: expect the open-alert count to reach 0 (MCP may raise new ones,
  first scan).
- **Next:** BUG-019 (infra; first run is a real delete — owner triggers it), BUG-032's webhook half (owner's call on
  `EGRESS_DENY_CIDRS`), P's email limits, BUG-004 (product call), BUG-010 part 2, Postgres backups. Close BUG-018 once
  BUG-033 is out and nothing recurs.
- `develop` is ahead of `origin/develop` — the owner pushes.

## Earlier state — bug fixes, 2026-11-26 *(clock)*

🔧 **BUG-033 filed + fixed, BUG-029 and BUG-021 fixed — local, unreleased; ship together as one api-image release.**
Built inline (no builder subagent). Stale status lines fixed (`863246c`: BUG-008/012 dissolved, BUG-009 released,
BUG-032's scrape half released, BUG-018's "recurrence" = BUG-033).
- **BUG-033** (owner found it: a pipeline page left open through a laptop standby showed "Pipeline not found."; a reload
  showed it). Seven detail pages rendered "X not found." for *any* error, and dropped a loaded page when a background
  refetch failed. `4305bec` — `components/LoadError.tsx`: `LoadFailed` ("not found" on a 404 only, else the error +
  *Try again*), `RefreshFailed` (a note above a loaded page). List pages unchanged (they say "Failed to load", correctly).
- **BUG-029** — `22ace97` `engine` on `JobResponse` (all 7 construction sites, required field), tests user + admin;
  `c3ac2a5` SPA: lists show `engine → format` (my call, Batches' existing form), detail pages *Engine* + *Output format*.
- **BUG-021** — `771d28a` `CMD ["/app/.venv/bin/python", "-m", "app.serve"]`; `app/serve.py` = SIGTERM handler before
  `import uvicorn`; production stage `uv sync --frozen --no-dev` once (keeps `/health`'s version). Measured on the
  production target: old 0.5 s stop → 137 after 15 s; new → exit 0 at 0.2/0.5/2/8 s; `/health` 200 `0.1.0`.
- **Numbers:** API 1592. SPA: `tsc -b` + `vite build` clean; no SPA test suite exists. Not checked in a browser.
- **Release facts:** `main` `2ae9801..develop`; **api image only** (api + workflow worker pods); no migration, no infra
  change. Owner checks: api pods `Running`, `/health` 200 with `version` `0.1.0`, `kubectl exec … cat /proc/1/cmdline`
  shows the venv python; Jobs list shows `playwright → markdown` for a playwright job; JobDetail shows Engine; a detail
  page left open across a network drop keeps its content with the amber note; an unknown id still says "not found".
- **Next session: keep closing out bugs (owner, 2026-11-26).** Way of working this session: built inline, one step per
  commit, no builder subagent; the owner picks the order. Suggested next: BUG-013 + BUG-006 (`mcp/` lockfile +
  Dependabot), then BUG-019 (infra; first run is a real delete — owner triggers it), BUG-032's webhook half (needs the
  owner's call on `EGRESS_DENY_CIDRS`), P's email limits, BUG-004 (product call), BUG-010 part 2, Postgres backups.
  The release of BUG-033/029/021 is the owner's whenever they choose; close BUG-018 once BUG-033 is out and nothing recurs.
- `develop` is ahead of `origin/develop` (13 commits before this one) — the owner pushes.

## Earlier state — 2026-11-26 *(clock)*

🚀 **RELEASE P DONE — GROUP P CLOSED (2026-11-26). Every implementation-backlog group A–P is done.** The owner ran the
P.2 runbook in their own terminal; I checked each step. `main` `cf73ade..2ae9801` (CI `45744291517`; api + delivery-worker
images, no migration, no infra change); api + workflow worker on `main-1795661046-2ae9801…`, delivery worker on
`main-1795661011-2ae9801…`. Steps 2a–2e passed through a Gmail account's SMTP (587, app password) — **the first email
sent from production**; a recipient on a mail-forwarding service received it after the forwarder's delay. SPA items 1–4
passed; Tracebacks 0. Full record: backlog P.2 section. **Deployed code is `2ae9801`.**
- **Step 4 (clean up) is the owner's:** the three `p-*` pipelines, the Gmail app password (the email destination stops
  working once it is revoked). The owner's bucket destination's prefix reads `scrapeflow=m` (probably meant `-`).
- **Next session: bug fixes (owner, 2026-11-26).** Candidates: BUG-029 (list pages' Engine column), BUG-032 (a user
  URL can reach the node's own public IP), BUG-019 (nightly cleanup CronJob never succeeded — infra-only; first good
  run is a real delete), BUG-021 (API PID 1 `uv run` ignores SIGTERM during startup), P's known email limits (P.2
  section); then the deferred reviews and Dependabot. `docs/project/open-bugs.md` has the writeups. Ask the owner
  which bug first, and whether the delegated-build way of working (builder subagent per fix) still applies.
- `develop` is ahead of `origin/develop` by the docs-only release-record commits — the owner pushes them.

---

## Build state before the release — 2026-11-26 *(clock)*

📋 **P.1 BUILT, RELEASE P RUNBOOK READY (2026-11-24 → 26).** Owner: "start and hopefully finish p1 and p2". Same way of
working (one builder subagent for P.1, one independent reviewer over P, I verified; the weekly limit paused the review
2026-11-24 → 26). Brief's group lines → P (`9aa6d6d`).
- **P.1 — the Email block**, in replay order: `0e40f10` catalog `email` + its failure alerts as `kind = email` rows +
  `SendEmailInput.source_path`; `bfb4c44` `SendEmail` reads the block's content from ScrapeFlow's copy, inline ≤ 256 KiB;
  `de5a087` `PipelineWorkflow` (no new patch — my builder's call: no run can hold an email block; tries ride `sinks`,
  the alert-only skip `webhook-events`), 7 harness histories; `de0122a` SPA; `e4be689` 5 gate scenarios + 4 compose
  histories; `4e16fe7` docs (user guide *Email*).
- **Review:** no important findings; fix `6546008` (the content read shares the attempt's 55 s budget — a slow read
  could outlast the activity and send a second copy; an over-cap body carries no content). Known limits left in the
  P.2 section (deferred recipients reported as refused, UTF-8 decode, no deliveries list in the body).
- **Gate:** full delivery gate 106 checks (18 email) + J.10 + L.12 unchanged (builder's run, 2026-11-24).
- **Numbers:** API 1591 (replay 136), contracts 228, delivery worker 252 + 23 skipped.
- **Release facts:** `main` `cf73ade..develop`; **api + delivery-worker images**; **no migration**, no infra change;
  `21f65af` rides it. Step 2 needs an SMTP account the owner controls (STARTTLS 587 or TLS 465) — the first real-SMTP
  proof. Rollback trap: O's api cannot parse a version with an email block.
- **Next: P.2 is the owner's** (backlog P.2 section). After it, every implementation-backlog group A–P is done; the
  deferred items wait on that (memory: background items after the backlog — deferred reviews, BUG-029/032/019/021,
  Dependabot).

---

## Earlier state — 2026-11-24 *(clock)*

🚀 **RELEASE O DONE — GROUP O CLOSED (2026-11-24).** The owner ran the O.2 runbook in their own terminal; I checked
each step. `main` `c341af7..cf73ade` (CI `45379002998`; api + delivery-worker images, migration 4.16 `7d79370b821e`,
no infra change); api + workflow worker on `main-1795517652-cf73ade…`, delivery worker on `main-1795517612-cf73ade…`.
2a (expiry → one `approval_expired` event + a delivered `monitor.notice`) and 2b (the Postgres sink against the owner's
hosted Postgres — session pooler, the provider's CA pasted, schema `scrapeflow`) passed; SPA items 1–4 passed. Full
record: backlog O.2 section. **Deployed code is `cf73ade`.**
- **Kept by the owner:** the hosted Postgres (schema `scrapeflow`, login `scrapeflow_writer`) and the `o-supabase`
  destination — reuse them for P's and later checks.
- **Found during the release:** the pipeline page's runs list kept "waiting for approval" on an ended run (stale
  approvals cache, N.4's) — fixed on `develop` (`21f65af`, owner: keep it; rides P). User guide gained hosted-Postgres
  notes (`9255b2e`).
- **Next: P.1** (the Email block), same way of working.

### Build before the release — 2026-11-24

📋 **RELEASE O RUNBOOK READY (2026-11-24).** Owner: "start with o.1 and also get up to the release notes for ready".
Same way of working as M/N (one builder subagent per task, one independent reviewer over the group, I verify).
- **ADR-017 Accepted** by the owner (`db51be4`). Builder brief's group lines → O (`e36d114`).
- **O.1 — the Postgres sink**, in replay order: `4e69f3d` catalog `postgres` block + `DeliverPostgres`/`UndoPostgres` contracts (both copies); `8993669` gate fixture (TLS front + `delivery-postgres`); `f5f2b81` delivery worker `worker/postgres.py` + `TestPostgres`, asyncpg 0.31 locked; `a7c9437` `PipelineWorkflow._deliver_bucket` → `_deliver_sink`, undo, a lost reply's row (no new patch — my builder's call: no recorded history can hold a postgres block, bucket commands unchanged, replay green); `ee34d80` SPA; `1740fcb` gate scenarios + 5 compose histories; `1dcb839` docs (user guide `docs/guides/pipelines-user-guide.md`, new — X.4 starts here).
- **Review** (fresh reviewer over O.0 + O.1): no important findings; two nits fixed — `5527af7` content `jsonb` cannot hold (NaN/Infinity/NUL/unpaired surrogate/over-deep) refused before connecting, `502ba4e` the destination test names the check that met the error; docs `1df5608`.
- **O.2 compose gate ✅** — one `scripts/approval-gate.sh` run 07:23–08:32 UTC through a ~30 min manual suspend: approval 87/87 (expiry now checks ADR-017's notice: 1), delivery gate with Postgres, J.10 + L.12 gates. Record + runbook: backlog O.2 section.
- **Numbers:** API 1552 (replay 125), contracts 227, delivery worker 243 + 23 skipped (16 pass against the gate's Postgres — command in *Commands*).
- **Release facts:** `main` `c341af7..develop`; **api + delivery-worker images**; migration 4.16 `7d79370b821e` on startup; no infra change. Step 2b needs an internet-reachable TLS Postgres the owner controls — skip it if there is none (the gate covers it).

---

## Earlier state — 2026-11-23 *(clock)*

🚀 **RELEASE N DONE — GROUP N CLOSED (2026-11-23).** The owner ran the N.5 runbook in their own terminal; I checked
each step. `main` `d36a114..c341af7` (CI `45225858689`; api image only, migration 4.15 `f2c328bcbfcc`, no infra
change); api + workflow worker on `main-1795454251-c341af7…`. Steps 2a–2g all passed (2g's 1-hour expiry included),
SPA items 1–9 passed (item 8 with a second user signed in by OAuth), workflow-worker Tracebacks 0. Full record: backlog
N.5 section → *Release record*. **Deployed code is `c341af7`.**
- **Found during the release (not blockers, not filed yet):** the cancel response carries no run messages; the SPA's
  "same content as the check waiting for approval" line reads stale once answered; **Clerk email sign-in codes do not
  arrive in prod** (OAuth works) — the owner checks the Clerk instance's email DNS records.
- **Owner, 2026-11-24 — the two decisions:** (1) an Approval before the first change gate **stays allowed** (firings skipped while it waits — N.3's behaviour, no change); (2) **expiry sends a monitor notice** (PRD-018 R5) → **ADR-017** (`docs/adr/ADR-017-approval-expiry-notice.md`, **Accepted 2026-11-24** by the owner; displaces ADR-016 §8/§9c's expiry clauses only).
- 🔧 **O.0 BUILT 2026-11-24** (local, unreleased; rides Release O): `a3b7b69` migration 4.16 `7d79370b821e` (`monitor_events.kind` + `approval_expired`), `0c3edef` writer (`monitor_events.record_point` — a closed point event, one per run, queues its notice), `d50605d` SPA, `9511b0e` approval gate's expiry step (import-checked only — **O.2 runs the full gate**), `cc3a5cb` docs. API 1528 (replay 116); mutation 8/8.
- The review-fix builder was stopped at the owner's request (its work was committed).
- **Next: O.1** (Postgres sink), same way of working; carry-forward starts fresh. N's notes for O are in the backlog under *Carried from N's build*.

---

## Build state before the release — 2026-11-23 *(clock)*

🔧 **N.1–N.4 BUILT, 🧪 N.5 COMPOSE GATE PASSED, 📋 RELEASE N RUNBOOK READY (2026-11-22 → 23, twenty-fourth session;
delegated build).** Owner: "build everything until n's release runbook". Same way of working as M: I orchestrated,
one builder subagent per task (brief `docs/process/builder-brief.md`, group lines updated `1de17f9`), full API suite
re-run after each, one independent reviewer over all of N before the gate. **Order to replay** (each task's backlog
row lists its calls):
- **N.1** `c627c75` — migration 4.15 `f2c328bcbfcc` (approval columns on `pipeline_run_blocks`, approval stop/block reasons); `0d5be54` — the `approval` block: catalog, save rules, destination (`webhook`/`smtp`) at save + trigger; `APPROVAL_MAX_DEADLINE_HOURS` (168).
- **N.2** `321fbeb` — `request_approval` / `remind_approval` / `resolve_approval`, the waiting mirror; `ed45eb9` — the wait in `PipelineWorkflow` (patch **`approval`**), 5 histories; `1567c18` — `POST …/runs/{rid}/approval`, `GET /approvals`, approval fields on run reads.
- **N.3** `0adb8bb` — `supersede_approval`; `fefb955` — supersede at the first gate, `check_settled`, the tick that closes on it (patch **`approval-settled`**), 5 histories.
- **N.4** `4e99c9c` — `GET /admin/approvals` (read-only); `c034bf9` — SPA: approvals list, answer on the run page, monitor waiting state, the block in the editor. **Not click-tested** (Clerk) — runbook step.
- **Review fixes** `53d82b6` (an answered approval whose wake signal was lost stays in flight; the next firing / Check now re-sends it — before, the next check asked again), `d753937` (the answer route compares the deadline with `clock_timestamp()`, not the transaction start).
- **N.5** `7f81144` — **a real bug the gate found**: every Approval with a destination failed at `request_approval` and `GET /approvals` 500'd once an earlier block had completed (the mirror writes JSON `null` to `delivery`; the filter skipped SQL NULL only — trap added to *Traps that span groups*); `ab3a619` — `scripts/approval-gate.sh` + `api/scripts/approval_gate.py` (≈ 70 min: an expiry and a reminder are waited out in real time; run it under `systemd-inhibit --what=sleep:idle`); `ead1b8a` — gate record + runbook in the backlog's N.5 section.
- **Numbers:** API 1519 (incl. replay 116), gate 87/87 twice + the M.12/J.10/L.12 gates still pass. Contracts/worker suites unchanged since M (no worker diff).
- **Release facts:** `main` `d36a114..<develop head>`, **api image only**, migration 4.15 on startup, **no infra change** (`PUBLIC_BASE_URL` already deployed). ⚠️ Rollback trap: M's api 500s reading a run that ended with an approval stop.
- **Not proven on compose:** the SPA, a request giving up after five tries, a 7-day wait.
- **For the owner (decide before or after the release — the build does not depend on them):**
  1. **Approval placed before the first change gate** (e.g. `scrape → approval → gate`). ADR-016 §9e says a waiting check is "not in flight", but its at-most-one-approval argument assumes the gate comes first. N.3's call (conservative): for that shape a waiting check **counts as in flight**, so firings are skipped for up to the deadline (7 days max) — the "monitor goes blind" outcome PRD-018 D10 rejects. Reviewer's alternative: refuse an Approval before the first gate when a monitor is saved. Either is small; an ADR change is yours.
  2. **Expiry sends no monitor notice** — ADR-016 §8/§9c followed; PRD-018 R5's wording says the opposite.
- **Flake to watch:** one `-x` API run stopped once at test ~1244 (review-fix builder); not reproduced in four clean runs since.
- **Hygiene:** a pytest from the N.3 build hung ~41 h inside the api container (killed 2026-11-23); it is why N.3's wall clock was long.
- **Next:** **N.5 is the owner's** (backlog N.5 section: step 0 → push → migration check → prod approval checks with the M destinations → SPA). Then **O.1** (Postgres sink).

---

## Earlier state — 2026-11-21 *(clock)*

🚀 **RELEASE M DONE — GROUP M CLOSED (2026-11-21).** The owner ran the M.12 runbook in their own terminal, step by step;
I explained and checked each step's output. `main` `97eff8b..d36a114` (api image + the new delivery-worker image,
migrations 4.13 + 4.14); infra `9266ef7` (step 1) → `7bdd92e` (step 3) → `0f6828c` (step 4 = M.13). **The
NetworkPolicy gate passed** — the first proof this cluster enforces one (delivery worker: four targets
`ECONNREFUSED`, the api control `OPEN`). 5a/5b/5d ✅, 5c reported done by the owner, 5e skipped (no SMTP account); SPA
items passed except 8 (R2 cannot make a write-without-delete key — covered by the compose gate); M.13: six node probes
`open` → `blocked`, jobs/crawl fine. MinIO's default `console` admin user was present and **removed by the owner**.
Full record: backlog M.12 section → *Release record*. **Runbook fix:** 5d sets `monthly_runs_limit` to 1 (the admin
API refuses 0).
- **Owner, 2026-11-21:** the test pipelines and destinations are kept; both design questions → **follow the ADR**
  (the lost-reply key stays out of the `rollback` lists; notices per ADR-016 §7b). Still open: rotating the
  8-character MinIO root password (backlog *Bugs and backlog items*, unscheduled); an SMTP account for the email check.
- **Released but not fully proven in prod:** email to a real SMTP server (5e skipped — P's release proves it);
  5c's end state (owner reported, read not seen); SPA item 8 (compose gate only). BUG-032's workflow-worker half
  stays open. `develop` is ahead of `main` by docs commits only — they ride the next release.
- **Next:** **N.1** (approval), same way of working (memory `feedback_orchestrate_subagents.md`): the builder brief is
  now **`docs/process/builder-brief.md`**; start a fresh scratchpad `carry-forward.md`; the notes M's builders left
  for N, O and P are in the backlog under *Carried from M's build* above N.1, O.1 and P.1.

---

## Build state before the release — 2026-11-21 *(clock)*

🔧 **M.1–M.11 + M.13 BUILT, 🧪 M.12 COMPOSE GATE PASSED, 📋 RELEASE M RUNBOOK READY (2026-11-20 → 21, twenty-third
session; delegated build).** Owner: "build everything until m12" + "fold in m13 before m12 playbook", and a new way of
working — **I orchestrate, one builder subagent per task**, each given a shared brief + carry-forward notes; after each I
checked git and re-ran the full API suite; one independent reviewer over all of M before M.12 (memory
`feedback_orchestrate_subagents.md`). **Order to replay** (each task's backlog row lists its calls):
- **M.1** `8f69d11` — migration 4.13 `d0434b2ec373` (`destinations`, `pipeline_version_destinations`, `webhook_deliveries.destination_id`/`kind`); `DESTINATION_ENCRYPTION_KEY`.
- **M.2** `4501e80` — destinations API (CRUD, host-only display, delete-in-use 409, SSRF at save).
- **M.3** `8693033`, `2bc7488` — `delivery-worker/` (no DB, explicit env, read-only MinIO user), egress copy + `contracts/test_egress.py`, `TestWebhook`; `dependabot.yml` (BUG-006).
- **M.4** `b706c7b` — bucket sink (`DeliverBucket`/`UndoBucket`/`TestBucket`, own signed PUT/DELETE on a pinned aiohttp session). **Fix `f97a351`**: aiohttp resent a PUT/DELETE after a dropped connection (hidden retry) — blocked by a middleware.
- **M.14** `0dcecb4`, `54e1010`, `f35c4bf` — SMTP (`SendEmail`, `TestSmtp`, pinned socket), `kind = email` rows under patch **`email-delivery`**; `PUBLIC_BASE_URL` (required). **Fix `fb1918a`** (found at M.5): every SMTP session after the first could fail in a long-lived worker.
- **M.5** `24363b4` — `DestinationTestWorkflow` + its three call sites (422 = a check failed, 503 = we could not run it; postgres refused until O.1).
- **M.6** `1d8baeb`, `16d80ae` — bucket block, sink order, several webhooks, rollback reserve, destination checks at save + trigger; `GET /pipelines/catalog`.
- **M.7** `ab03d1a`, `517bdae` — `load_destination`, delivery record, destination webhooks + alert rows; sinks in `PipelineWorkflow` (patch **`sinks`**).
- **M.8** `a0b8bfe`, `a33a271`, `05791f7` — rollback mirrors + alert lists; rollback (patch **`rollback`**); compose histories.
- **M.9** `3a65fcf` — monitor notices to a destination, migration 4.14 `3af61135d943`, the monitor owner on `webhook_deliveries`.
- **M.10** `cc7532c`, `2bde599` — reads + SPA (destinations pages, sink/undo states, notice delivery). **Not click-tested** (Clerk) — runbook step.
- **M.11** infra `9266ef7` (step 1), `3eeece6` (step 3, image tag placeholder `main-STEP2-TAG`); **M.13** infra `61a0843` (step 4) — all on the infra repo's **local branch `release-m`**, not pushed.
- **Review fixes** `5efdf19` (alert row for a destination deleted outside the API), `67d7bd4` (a bucket write whose reply was lost is undone at rollback; reported in the run/alert `error`, not the `rollback` lists — ADR-014 §5a keeps undo fields on completed blocks only; putting it in the lists is an ADR change, owner's call).
- **M.12** `c579a51` (422s on destination routes echoed the submitted secret — fixed), `77da15b` (gate: `scripts/delivery-gate.sh`, profile `gate`, `delivery-fixture`), runbook `7bc5fa2`. **66/66 twice**; test secret in 0/262 responses, 0/32 histories, 0 log lines.
- **Numbers:** API 1399 (incl. replay 106), contracts 217, delivery worker 161 + 7 skipped (MinIO-backed).
- **Unproven on compose:** a webhook giving up after five tries (~2.9 h — prod check 5c), real third-party S3/SMTP, the NetworkPolicy, the SPA.
- **Owner decisions in the runbook:** ⚠️ **the MinIO chart's default `console`/`console123` admin user is very likely live in prod** (step 8 — remove?); make the new Docker Hub repo public if it comes out private (no pull secret); an SMTP account for the optional email check. ADR question above (lost-reply key in the `rollback` lists). PRD-018 R6 vs ADR-016 §7b: notices follow the ADR (`skipped_pipelines_disabled` sends one) — one-line change if not wanted.
- **Dev DB:** ~3000 MinIO objects with no ledger row + 4 dangling rows, pre-existing (not from M) — not reconciled.
- **Next:** **M.12 is the owner's** (backlog M.12 section: step 0 → infra step 1 → `main` → infra step 3 → NetworkPolicy gate → product checks + SPA → step 4 = M.13 → MinIO decision). Then **N.1**.


🚀 **RELEASE L DONE — GROUP L CLOSED (2026-11-20).** Owner ran L.12: step 0 (`c23f1f27522b`, 0 running runs; rollback
tag api `…c46edb4…`), pushed `main` `c46edb4..97eff8b` (CI `44729376551`: `replay`, `build-api`), rollout on `97eff8b`,
`alembic_version` = `72b61b3efb61`. Prod checks: a 5-minute monitor fired twice (`first_check`, then `unchanged`, one
message); a changing page by Check now (`first_check`, `changed`, `changed`, with diffs); 409 on a second Check now
(needs a slow page — `httpbin.org/delay/8`); pause; deletes with checks; SPA. **Deployed code is `97eff8b`.**
**Next: M.1** (`destinations`, `pipeline_version_destinations`, `webhook_deliveries.destination_id`/`kind`).

🔧 **L.1–L.11 BUILT, 🧪 L.12 COMPOSE GATE PASSED, 📋 L.12 RUNBOOK READY (2026-11-20, twenty-second session; delegated
build).** Owner: "read the handoff" → "build everything until l12; the open in background list will only be done post
our backlog" (saved as a memory). **Order to replay:**
- **L.1** `b7e3e7e` — `core/pipeline_trigger.py` builds a run's rows and input.
- **L.2** `3d6aeb4` — migration 4.12 `72b61b3efb61` (`monitors`, `monitor_events`, check columns, `fingerprint`).
- **L.3** `882b94f` — the `changed` rule and the change gate at save time.
- **L.4** `55a0a28` — monitors API, monitor Schedules, the scheduled cap shared with jobs.
- **L.5** `3960e67` — delete interlocks (pipeline, LLM key, monitor ± checks, admin user delete).
- **L.6** `68f84ca` — counter + self-pause, monitor events, check columns on the mirrors.
- **L.7** `cfdc6b0` — `MonitorCheckWorkflow` + `admit_monitor_check`.
- **L.8** `36b003f` — the check in `PipelineWorkflow` (`patched("monitor-check")`).
- **L.9** `1831909` — Check now. **L.10** `03df39c` — reads + admin. **L.11** `da1bb92` — SPA (not click-tested: Clerk).
- **L.12** `f0331f6` — `scripts/monitor_gate.py`: 24 measured checks (23 Check now + 1 firing) → 3 LLM calls, 3 kept
  copies, 3 messages, 24 units, storage only on the kept checks; plus baseline-deleted, hand-run, delete-with-checks,
  carried value, self-pause. Runbook in the backlog's L.12 section.
- **My calls** are listed per task in the backlog's status table.
- **Numbers:** API suite 1088, replay 64, contracts 68; mutation per task, all killed.
- ⚠️ **Compose's `llm-worker-temporal` image predated K** — rebuilt this session; rebuild after any `llm-worker/` change.
- ⚠️ **The migration hot-reload trap bit twice** (the generated file was root-owned, the edit refused, the unpause applied
  the raw file and dropped `idx_webhook_deliveries_dedup`); recovered by downgrade. `chown` the generated file inside the
  one-off container before editing, and never unpause until the edited file is upgraded.
- **Next:** **L.12 is the owner's** (push, ff `main`, migration 4.12 on startup, the prod monitor checks). Then **M.1**.

🚀 **RELEASE K DONE — GROUP K CLOSED (2026-11-19).** Owner ran K.4: step 0 (`678c7e339d80`, 0 running runs, 0 crawl
schedules; rollback tags api `…a10f698…`, llm-worker `…036870c…`), pushed `main` `a10f698..c46edb4` (CI `44582316601`:
`replay`, `build-api`, `build-llm-worker`), rollout on `c46edb4` tags, `alembic_version` = `c23f1f27522b`, columns gone;
`jb-stop` permanently deleted (4 objects, 1,468 bytes; usage 25,049,108 → 25,047,640, exact); SPA run delete and
permanent delete passed. BUG-031 closed. **Deployed code is `c46edb4`.** **Next: L.1** (one builder for a pipeline
run's rows + input, `core/pipeline_trigger.py`).

🔧 **K.1–K.3 + Y.2 BUILT; 📋 K.4 RUNBOOK READY (2026-11-19, twenty-first session; delegated build).** Owner: "read the
handoff" → "build until k4; make sure to commit after each item is over". **Order to replay:**
- **K.1** `04d98f1` — `DELETE /pipelines/{pid}/runs/{rid}` and `DELETE /pipelines/{pid}?permanent=true` (soft-deleted
  pipelines included): cancel running runs (row, then engine best effort) → ledger release → 503 if any object is left →
  rows. The permanent delete holds `lock_user` throughout (ADR-016 §11); the run trigger re-reads the pipeline under the
  lock. `record_storage` takes `FOR KEY SHARE` on the run; on a deleted run it removes the objects it was given and
  raises `RunCancelled`. Mirrors and `check_cancelled` read a deleted run as `cancelled`. `30efd8f` — SPA: **Delete
  run** on the run page, **Delete permanently** on the pipeline page (not click-tested: Clerk).
- **K.2** `2f436fc` — the `changed` rule (SHA-256 of the bytes before the decode), `known_fingerprints`,
  `fingerprint`/`matched` on the verdict, both contracts; `_stop` records the two only when set.
- **K.3** `7a67bfd` (Validate's JSON helpers public) + `0f86fe4` — `Diff` and `Capture` on the content queue
  (`llm-worker/worker/changes.py`); contract shapes are my calls, listed in the backlog's K.3 row.
- **Y.2** `8ddd7cc` — migration 4.11 `c23f1f27522b` drops `job_runs.content_hash`/`diff_detected`/`diff_summary` and
  `crawls.schedule_cron`; `core/diff.py` and `create_webhook_delivery`'s `diff` parameter deleted.
- **K.4** — runbook in the backlog's K.4 section (`362826e`): step 0 SQL + tags, push, migration check, a permanent
  delete measured against the ledger, SPA deletes.
- **Numbers:** API suite 952, worker 271, contracts 68; mutation K.1 8/8, K.2 6/6, K.3 8/8.
- **Git (at build close; superseded by the release entry above):** `main` was `a10f698`.
- **Next (then):** K.4, the owner's.

🚀 **J-b RELEASED — GROUP J CLOSED (2026-11-19).** Owner ran the runbook: step 0 (`47a8f9f3f4e2`, 0 running runs,
rollback tag `main-1795018861-036870c…`), pushed `main` `036870c..a10f698` (CI `44464377927`: `replay` + `build-api`),
Flux rolled api 2/2 + workflow worker, `alembic_version` = `678c7e339d80`; API checks (`jb-stop`, `jb-alert`, an old
pipeline, `jb-number`) and SPA checks all passed; BUG-018's two-minute check not run — owner reports a recurrence.
BUG-030 closed. **Deployed code is `a10f698`.** Prod test pipelines `jb-stop`/`jb-alert`/`jb-number`: owner deletes.
**Next: K.1** (BUG-031: delete a run, permanent pipeline delete; the mirrors read a missing run as `cancelled`).

🔧 **J.5–J.9 BUILT, 🧪 J.10 GATE PASSED ON COMPOSE (2026-11-19, twentieth session; delegated build).** Owner: "read the
handoff" → "start with j5 and build until j10". One reviewable step per commit; each task's *Built* note in the backlog
status table lists its commits and my calls. **Order to replay:**
- **J.5** `3b427d6` — mirrors write skip reasons (`stopped` / `upstream_failed` / `cancelled`, read from the run row's
  ending, so a late mirror on a cancelled run still says `cancelled`), the verdict, the stop, `failed_block_id`; the
  trigger's could-not-start writes `not_started`; `notify_run` gains four identifier/state fields.
- **J.6** `1f0f736` — `patched("validate-stop")` at every Validate: bound values substituted, `when_unmet` sent, the
  stop path; `release_run_outputs` (no lock — `lock_user` forbids network calls; retryable `OutputsLeft` naming the
  keys still held). Verdict stores the rule **as saved**. Four harness histories.
- **J.7** `f2a1513` — `core/pipeline_alerts.py`: alerts queued in the `failed` write by both writers, started after
  commit; delivery `_secret` arms explicit (pipeline = block secret, credentials key; unknown owner raises); three
  meters exclude pipeline rows; admin reads show run + block. `c298014` — the alert-only skip under
  `patched("webhook-events")`; an alert-only Webhook's need is the block overhead (ADR-014 §8d, beyond the task text).
- **J.8** `bac7a16` — BUG-030: `core/egress.py` (`resolve_public`, `send_signed_post`: pin to the vetted IP, `Host` +
  `sni_hostname`, next IP on refused/timed-out connect, certificate mismatch final); both senders call it. Live-checked
  against example.com. CLAUDE.md's *SSRF re-validation* row rewritten.
- **J.9** `6abc040` API reads (run + block fields, `not_recorded`, the run's alerts, live fields); `4fc099f` BUG-018
  (five pages + `ResultViewer` on `useApi()`); `dd0676a` SPA (verdict in words, skip reasons, alerts, stop label, typed
  run form). **Not click-tested** — the SPA signs in through Clerk; moved to J.10's runbook step 3.
- **J.10** `ac3c1ef` — the gate harness (fixture: shop + stand-in LLM + receiver; `scripts/pipeline_gate.py`; four
  compose histories). 42/42; worker kill and could-not-start by hand. Runbook in the backlog's J.10 section.
- **Numbers:** suite 930, replay 51, mutation checks per task (all killed after two tests were tightened).
- **Git (at build close; superseded by the release entry above):** `main` was `036870c`; `develop` 16 ahead, not pushed.
- **Next:** **J.10 is the owner's** — the runbook (push `develop`, ff `main`, migration 4.10 on startup, SPA checks).
  Then **K.1** (BUG-031: delete a run, permanent pipeline delete; the mirrors read a missing run as `cancelled`).

## Earlier state — 2026-11-18 *(clock)*

🚀 **J-a RELEASED; 🔧 J.3 + J.4 BUILT (2026-11-18, nineteenth session).** Owner: "explain j1 with background" →
"build it" → "commit it" → "what is y1" → "build it" → runbook → owner pushed `main` and verified → "explain j3 …
in simpler words" → "build it" → J.4 the same → "close out".
- **J.1 (`045f598`)** — `llm-worker/worker/rules.py` answers met / not met / cannot be checked; `negate` on every rule
  kind flips met ↔ not met, never "cannot be checked"; `ValidateInput.when_unmet` (`fail` default). Fail mode
  byte-identical (all 166 old worker tests unchanged). Stop mode: first rule not met → `ValidateVerdict{outcome,
  rule_index, rule, found, expected}`; cannot be checked → non-retryable `ValidationUnverifiable`; not-JSON is judged
  per rule in stop mode (rule order decides), up front in fail mode (as today). **My call on `found`/`expected` per
  kind** (ADR-014 shows only `compare`): compare = value / rule value; type = JSON type name (`null` if missing) /
  rule type; min_length = count / minimum; contains = `null` / text; json_schema = error message / `null`; present =
  value or `null` / `null`; values over 200 chars of JSON truncated. Reversible before J.6. Worker 234 tests,
  contracts 49, mutation 5/5.
- **Y.1 (`8774907`)** — `POST /crawls` + `schedule_cron` → 422 (before SSRF/quota); `CrawlResponse.schedule_cron`
  gone; `content_hash` no longer written; four columns unmapped; six `diff_detected=run.diff_detected` reads gone
  (always `null`). Suite 786, mutation 3/3. ⚠️ **`alembic check` now lists the four drops until Y.2** — J.3's
  entry carries the trap (delete them from 4.10's autogenerate).
- **J.2 runbook** (`036870c`) in the backlog; **released**: step 0 count **0**, LLM worker rollback tag
  `main-1793207138-722f54b…`; CI `44346041934` green; Flux rolled api (2 pods, rolling), workflow worker, LLM worker
  to `036870c`. Owner verified: job `diff_detected: null`, crawl `completed`, fail-mode Validate run `failed` with
  the `'Sold out' not found` message, crawl `schedule_cron` → 422, `http://100.64.0.1/` job → 400 (BUG-024 closed in
  prod).
- **J.3 (`0341771`, migration 4.10 `678c7e339d80`, local, unreleased — ships with J-b)** — `pipeline_run_blocks` +
  `status_reason`/`reason_block_id`/`verdict`/`delivery`/`undo_status`/`undo_error`; `pipeline_runs` +
  `stopped_at_block_id`/`stop_reason`/`failed_block_id`/`rollback_deadline`; `webhook_deliveries` + `pipeline_run_id`
  (FK `fk_webhook_deliveries_pipeline_run_id`, CASCADE)/`block_id`, both owner CHECKs widened, partial unique
  `uq_webhook_deliveries_pipeline_run_block_event`. **Two CHECKs beyond ADR-014's list (my call):** a stop names both
  block and reason; `(pipeline_run_id IS NULL) = (block_id IS NULL)` (else a NULL block slips the unique index).
  Autogenerate saw no CHECKs (hand-written) and proposed Y.1's four drops (deleted); the generated file was
  root-owned — `docker compose run --rm --no-deps -T --entrypoint chown api <uid>:<gid> /app/migrations/versions/<f>`.
  Downgrade deletes pipeline alert rows (the narrow CHECKs cannot hold them). `tests/test_run_endings_schema.py` 34
  (each refusal asserts its constraint name); mutation 10/10; round trip ×2; views read.
- **J.4 (`f5d550d`, local, unreleased — ships with J-b)** — `catalog.py`: `_Rule.negate: StrictBool`; `compare.value`
  / `contains.text` bindable (`BindableScalar`/`BindableText`); `ValidateConfigV1.when_unmet`, `on_stop_outputs`
  (**`None` default, refused with fail, a stop is stored as explicit `keep`** — my call: a `"keep"` default would make
  every re-save of a fail block refuse itself); `WebhookConfigV1.events`; `Timing.after` (a delete-stop adds
  `RELEASE_OUTPUTS_TIMING.budget`, 435 → 810 s need); `bindable_fields` is now a mapping `field → (holder → allowed
  input types)`, with `rules[].value`/`rules[].text`. `validator.py`: `RunInputDeclaration.type` url/number/text; the
  binding walk enters top-level lists and pairs each binding with its declared type; stop on the last block refused.
  `definition.py`: `ParsedDefinition.inputs` is name → type; `input_value_problems` (JSON numbers only — `"100"`,
  `true`, `null`, `NaN` refused; bound contains text 1–1000). Rules sent to the worker now carry `negate: false`.
  39 new tests, suite 864, mutation 11/11, replay green. ⚠️ **Until J.6:** a bound rule saves but cannot run, and a
  saved `when_unmet: "stop"` runs as fail (the workflow sends neither yet) — J-b ships them together.
- **Memory:** `feedback_task_explanation_shape.md` — "explain <task>" = background + flow, what changes with
  concrete examples, release reason, traps, then ask walkthrough or build; plain words by default.
- **Git:** `main` = `036870c` (**deployed**). `develop` = `main` + the J-a release record, J.3, J.4 and this closeout
  — **not pushed**. Infra untouched. Compose stopped. `tmp/` untracked, not mine.
- **Next:** **J.5** — the mirror activities record how blocks and runs ended (activity code only, no patch). Then
  J.6 (the workflow: substitute bindings, send `when_unmet`, the stop path), J.7–J.8 (failure alerts, BUG-030), J.9
  (SPA, BUG-018/029), J.10 (release J-b).

🧭 **TECH LEAD PASS — GROUPS J–P WRITTEN (2026-11-18, eighteenth session; docs only).** Owner: "assume the tech
lead persona; read ADRs 14–16 and PRDs 17–19 and the bugs that can be fixed while coding these; build a backlog;
slices or grouping by ADR?" Written into `docs/project/phase4-implementation-backlog.md` (status table + a *Groups
J–P* section before *Docs track* + open items 11–18). Committed and pushed at the owner's request.
- **Answer: by slice, not by ADR.** ADR-014 ships across J and M (its own §10 puts `rollback` in PRD-017 slice 1);
  ADR-016 across Y, K, L, M, N. Each group = one releasable slice; each task cites its ADR sections.
- **Order:** J conditional execution (2 releases: J-a workers first, J-b api) → K pipeline deletes + monitors'
  worker half (BUG-031, `changed`, Diff, Capture) → L monitors → M bucket sink + rollback + notices to
  destinations (3-step release) → N approval → O Postgres → P email. Y (job-lane leftovers) rides J-a and K.
- **Ride-alongs:** BUG-024 (J-a), BUG-030 pulled forward into J.8 (TL call), BUG-031 (K.1/L.5), BUG-018 (+029)
  into J.9 — cheap now, `lib/useApi.ts` exists and only five old pages cache the token; BUG-006 via M.3's
  `dependabot.yml`; BUG-032 optional M.13 after M proves NetworkPolicy enforcement; `host-slot` deprecation optional
  on J.6. Not taken: BUG-019, -021, -004, -013 (`mcp/`), backups, admin pipeline stats.
- **Found reading code:** the pipeline alert's secret is encrypted with `CREDENTIALS_ENCRYPTION_KEY`, not the key
  `_secret` uses today (trap in J.7); `JobRunResponse.diff_detected` reads the column ADR-016 §14 drops (Y.1 keeps
  it, always `null` — open item 16).
- ✅ **Open items 11–18 all agreed by the owner** (structure, J's split release, BUG-030 in J.8, BUG-018 in J.9,
  M.13, Y.1's `diff_detected`, L-before-M, N-after-M).
- **Completeness audit** (a read-only subagent, owner's ask: every doc and memory against groups J–P). Folded
  into the backlog: a `PUBLIC_BASE_URL` setting (N.2; P.1's Message-ID); `DESTINATION_ENCRYPTION_KEY` on the api
  too (M.11 — else the api crash-loops); the SPA run form sending typed numbers (J.9); `GET /pipelines/catalog`
  (M.6); destination kind checks; closing open monitor events; Check now's could-not-start branch; Diff/Capture
  before `completed`; `diff.json` recorded; `DestinationTestWorkflow` on the `workflow` queue (TL call, replay
  gate); migration/test/mutation traps; X.4 user guide (`docs/guides/pipelines-user-guide.md`, a section per
  release); Y.1/Y.2 carry their CLAUDE.md edits. **X.5 done:** open item 10 marked answered (e);
  `phase4-backlog.md` §3 scheduled-crawl row → refused; §2's PRD-018 row current. **Open item 19 answered (a)**
  by the owner: email sending (SMTP client, `test_smtp`, `send_email`, `kind = email` rows) moves into M as
  **M.14**; P keeps only the Email block.
- **Dependabot:** owner, 2026-11-18 — ignore the alerts (104 on `main` at the push) until group P is released;
  saved to memory. M.3's `dependabot.yml` is still built.
- **Git at close:** `develop` pushed to `origin/develop` (`819f5a5` backlog, then this closeout); `main` =
  `eea8344` (deployed, unchanged) — the next `main` ff is **J.2** (J-a: J.1 + BUG-024 + Y.1). Infra untouched.
  `tmp/` untracked, not mine. Compose stopped.
- **Next:** **J.1** — LLM worker: Validate's stop mode, `negate`, three answers (owner to choose walkthrough or
  "build it").

✅ **ADR-016 REVIEWED AND ACCEPTED (2026-11-18, seventeenth session, 12 rounds).** Owner: "accept adr". Plain-words
walkthrough per section with examples, each claim checked against code; every round is a `Review round N` note at the
top of the ADR. G1–G8 answered (G8 added in round 8: an approved run continues without re-asking for a slot — option
a). **What the review changed:**
- §2: the check's ceiling is need + allowance, capped at the maximum (a version may declare the full 86,400 s); a
  cron change the engine refuses is put back (503); `notify_on_overlap` → *not yet*; §2c lists what the SPA and
  admin need (run columns, a diff read, `?monitor_id=`, monitors using a pipeline, a jobs/monitors schedule split,
  admin monitor reads, `monitors_paused_itself`); §2d checks the pinned version's LLM keys.
- §3: admission is a **third writer** of a failed run → calls `queue_failure_alerts` + `monitor_check_ended`.
- §4: `baseline_outputs` keyed by the content block that produced each object.
- §5: an old LLM worker *fails* a `changed` rule (closed rule union), it does not read every page as changed;
  "absent `on_stop_outputs`" is read from the submitted JSON (the stored config is a full dump with defaults).
- §6: `core/diff.py` still has a caller (`DiffResult` in `core/webhooks.py`); raw-HTML diffs read poorly → gate
  after Clean.
- §7: the counter moves only in the call that ends the check (mirror/admission retries); every event write under
  `lock_user`; pausing closes an open situation. §8: `pending()` gains a `monitor_event_id` filter; user lock
  before run lock in `mirror_run_status`.
- §9: Approval's `Timing` = its two DB activities. §11: admin user delete forgets monitor Schedules.
- §14: `CrawlResponse.schedule_cron` removed in the cleanup's release A. §16: release gate = 23 Check nows + 1
  real firing; the LLM worker's half of slice 1 ships with slice 0.
- **Backlog:** new §4 row — admin statistics have no pipeline-lane numbers (feature, not a bug).
- **Next:** the build order: PRD-019 (ADR-014) → BUG-031 (slice 0,
  + the LLM worker's half of slice 1) → monitors slice 1; PRD-017 alongside. Deferred code reviews still owed.

📐 **ADR-016 DRAFTED (2026-11-18, seventeenth session; docs only).** Owner: "start the ADR-016 architect pass".
`docs/adr/ADR-016-monitors.md`, **Draft, not reviewed**. Answers PRD-018 OQ-1–14 and ADR-015's LLM-key carry. Read
against code (pipeline/scheduled-job workflows, schedules, admission, mirrors, quota, ledger, catalog, run trigger,
job permanent delete, LLM-key delete, admin stats, the views' pipeline arms, the LLM worker's Validate).
- **Shape:** a Temporal Schedule per monitor (ADR-013's policy, copied), `admit_monitor_check` per firing
  (checks before `lock_user`, meters, overlap in the DB as well as `SKIP`), the check a child `PipelineWorkflow`.
  Baseline = one indexed query on `baseline_eligible` (written by the workflow with the outcome), newest by
  `created_at`; fingerprints + baseline paths handed in `PipelineRunInput.monitor`, carried values as ordinary inputs
  from the baseline's `captured_values`.
- **Change gate:** rule `{"kind": "changed"}`, alone in a stop-mode Validate; SHA-256 of the input bytes in the
  Validate activity; `on_stop_outputs` written explicitly at save (delete at the first gate).
- **Diff + Capture** activities on the content queue, before their block is mirrored completed; summary ≤ 16 KiB,
  full diff as a charged `diff.json`; never "no change".
- **Self-pause** = `monitors.consecutive_failures` moved by the writer that ends a check; **`monitor_events`** = one
  row per situation (count + first/last), which is also "notice once"; notices = event + `webhook_deliveries` row
  once destinations exist.
- **Approval (slice 2):** answer row-first (conditional), signal as wake-up, `resolve_approval` reads back; the run
  deadline moves back by the wait; the tick closes on `check_settled` so `SKIP` stops dropping firings; supersede
  at the later check's first gate.
- **BUG-031 (slice 0):** run / pipeline / monitor-with-checks deletes, job lane's in-flight rule (cancel, delete now;
  `record_storage` locks the run and drops objects of a gone run; mirrors read a gone run as cancelled).
- **Escalations G1–G7** for the owner (counted skip episodes, LLM-key delete refused, refused firing = failed check,
  no "monitor deleted" label, one Approval block + wait not budgeted, gate = lone `changed` rule, `diff_detected`
  true on a change).

📐 **ADR-015 REVIEWED; ADR-014 + ADR-015 ACCEPTED (2026-11-18, sixteenth session).** The owner reviewed
`ADR-015-delivery-sinks.md` in **9 rounds** (plain-words walkthrough with examples per section; each round is a
`Review round N` note at the top of the ADR). F1–F5 all accepted. Then **both ADRs Accepted** (owner: "accept
all"), and ADR-014 gained its one carried line in §7: an approval request does not set `announced`.
PRD-017 and PRD-019 now read *Architect pass complete*.
- **Owner's stance for Monitors and destinations** (saved to memory): they won't use ScrapeFlow until all of
  Phase 4 is in production and won't read the code until then. I write and test it. **No code is added only to
  be removed later** (so no API refusal of a destination kind whose slice hasn't shipped). **Treat the project as
  used by others**, whatever the owner's own setup.
- **What the review changed** (checked against code):
  - `last_test` moved to *not yet*. Destination checks are *exists and is yours* (404). The trigger checks
    destinations **after** `admit()`'s lock. `ON DELETE CASCADE` on `pipeline_version_destinations`.
  - Three test endpoints: unsaved form, save/edit (refuses on failure), saved.
  - **httpx pin tested**: the `sni_hostname` extension plus `Host`, no custom transport. Every attempt resolves
    afresh, IPs are tried in order, and a certificate mismatch is final. One `send_signed_post` serves both
    webhook senders.
  - Read-only MinIO user (chart values). The NetworkPolicy excludes `100.64/10` and the node's public IP. Email
    alerts and notices go through `webhook_deliveries.kind` and `send_email` on the delivery queue.
  - Postgres undo: 0 rows = undone. Versioned buckets keep older versions.
  - Per-try DB writes are counted in sink budgets. Postgres SQLSTATE `08`/`53`/`57P0x`/`40001`/`40P01` are
    temporary.
  - Release order is infra → `main` → infra, because the new image has no tag yet.
  - LLM-key deletion under a monitor (a trigger failing at 3 a.m.) is **carried to ADR-016**.
- 🔧 **BUG-024 FIXED locally, unreleased** (owner: "make the fixes"). `core/security.is_public_address` admits
  public unicast only (`is_global and not is_multicast`), with NAT64 judged as its IPv4 address; the proposed
  rule alone admitted `64:ff9b::10.0.0.1`. Every lane goes through it. `api/tests/test_security.py` (37 tests).
  Suite **783**; mutation **4/4**; ruff clean. Ships with the next api release.
- 🐛 **BUG-032 filed**: a user URL can reach the node's own public IP (public, so the check admits it, and it
  arrives from inside the machine). Every lane today. The delivery worker is fenced from slice 1; the scrape
  lanes need the same fence later.
- Compose was started to run the suite, then **stopped** (`docker compose stop`; nothing removed).
- **Still carried from PRD-018's review:** the backlog items (open item 10's answer (e); §3's crawl row
  "refused; not planned"; the `content_hash`/`diff_*` cleanup; D16's crawl refusal).
- **Git at close:** `develop` = `a8a9b63` + two commits (the BUG-024 fix, then this review and acceptance), **6
  ahead of `origin/develop` (`b8c3900`), not pushed**; `main` = `eea8344` (deployed, unchanged). Infra untouched.
  `tmp/` untracked, not mine.
- **Next (owner):** the **Architect pass on PRD-018 → ADR-016** (OQ-1–14, plus the LLM-key-deletion carry and
  notices via `webhook_deliveries.kind`). BUG-031 is Monitors' slice 0. Deferred code reviews (C.4–C.12,
  E.3–E.10, F.1–F.7) are still owed.

📝 **PRD-018 REVIEWED (2026-11-03 → 2026-11-05, fifteenth session; docs only, nothing released).** Owner reviewed
`PRD-018-monitors.md` section by section in **16 rounds** (Problem → R11, then the decisions table) — **Draft,
owner review complete; every D1–D18 and Q1–Q12 answered.** Plain-words walkthrough per section with examples;
each round is a `Review round N` note at the top of the PRD. Owner's steer throughout: **keep it simple — move
polish to "not yet"** (cost warning at save, admin pause, live monitor page, OR rules, retention all moved there).
- **What the review changed** (checked against code — deleted `result_consumer` at `65fc93f^`, `diff.py`,
  `cleaner.py`, `pipeline.py`, `routers/jobs.py` permanent delete, `activities/schedules.py`, the kill switch):
  - **Baseline** = newest *completed* check that did not stop at or before the **first change gate**, never
    expired or superseded (only approved/rejected content under an Approval block); a fresh lookup each firing.
    The draft made an *unchanged* check the baseline — it holds no extraction and no copy, so carried values
    and the diff broke on almost every change.
  - **A monitor's version and inputs are fixed for its life** (D15 rewritten); only name, schedule, notice
    destination editable. A different version/input = a new monitor.
  - The gate is renamed **change gate** ("check" = one firing only); its fingerprint is **attached by the
    monitor, not a run input** (a hand-run would otherwise 422). D4: required before any LLM block, **no
    opt-out**. D5's delete only at the first gate. Clean is not an LLM call.
  - Diff: **actual changed lines**, shown in the SPA like a GitHub diff; extraction diff at any depth; a failed
    diff never reads as "no change". **Carried values need a start value** (resolves ADR-014 §4's missing-input
    refusal on a first check).
  - Approval: while one waits, later checks also compare with the **waiting check** (no hourly LLM call or
    re-request); any different content **supersedes** it, even if that check then stops at a Validate. The
    request is **not an announcement** (rollback after approval still undoes). Expiry `completed`, not the
    baseline, re-asked once per deadline.
  - Notices sent **once per situation**; approval messages go to the Approval block's destination; notices
    recorded-then-delivered like failure alerts (new **OQ-14**); webhook-only until PRD-017's email ships.
  - `PIPELINES_ENABLED` is checked in each firing's start step (today it guards only API routes).
  - **Q1 = (e): jobs keep no change detection — no slice 3, OQ-12 removed**; (d) all of `/jobs` over pipelines
    is the long-term direction. **Scheduled crawls not planned** — refuse `schedule_cron` (can ship on its own).
  - Monitors **do not wait for PRD-017** (Q9): notices and approval requests SPA-only until saved destinations.
- **Carried out of the review (not yet done):**
  1. **ADR-015 review:** raise *what sends a failure alert (or a notice) by email?* — ADR-014's alerts are
     `webhook_deliveries` rows only, ADR-015's email is a pipeline block only. Proposal: a `kind` on the delivery
     record, email sent by an activity on the delivery worker's queue. Beside the `send_signed_post` note.
  2. **ADR-014 at acceptance:** one line — an approval request does not set §7's `announced` flag (PRD-018 D9).
  3. **Backlog:** record open item 10's answer (e) and §3's crawl row ("refused; not planned"); a cleanup item —
     stop writing `job_runs.content_hash`, then drop it and `diff_detected`/`diff_summary` (two releases; keep
     the payload fields, always `null`, the Scrape activity's hash and `diff.py`); D16's crawl refusal is a small
     standalone fix.
- **Git at close:** `develop` = `74aa2d9` (PRD-018 review) + this closeout, **4 ahead of `origin/develop`
  (`b8c3900`), not pushed**; `main` = `eea8344` (deployed, unchanged). Infra untouched. `tmp/` untracked, not mine.
- **Next (owner):** review **ADR-015** (F1–F5, the shared-send note, item 1 above); then accept ADR-014 and
  ADR-015; then the **Architect pass on PRD-018 → ADR-016** (OQ-1–14). Deferred code reviews (C.4–C.12,
  E.3–E.10, F.1–F.7) still owed. BUG-031 is Monitors' slice 0 — worth building early.

📝 **ADR-014 REVIEWED (2026-11-03, fourteenth session; docs only, nothing released).** Owner reviewed
`ADR-014-block-outcomes-stop-rollback-alerts.md` section by section in **10 rounds** — **Draft, owner review
complete; acceptance held until PRD-018 is reviewed.** E1–E6 all taken as recommended. Each round is a `Review round
N` note at the top of the ADR. Owner's steer: **no jobs or pipelines run in prod before Phase 4 is complete**, so
rollout-window risks are noted, not engineered around (round 2 declined `extra="forbid"` on that basis).
- **Corrections the code checks found** (all recorded in the ADR, four added to §13's traps):
  - §2: an old worker does **not** fail to parse a new field — the contract models ignore unknown fields, so a
    wrong release order gives silent wrong answers (`when_unmet` dropped; `negate` dropped → rule un-reversed).
  - §3: the evaluator gives **three** answers; a closed list of "cannot be checked" cases, led by *input is not
    JSON* (else `present, negate` on an HTML error page reads as met).
  - §4: inputs are text-only in **three** models (request body, workflow input, run read), not one; number inputs
    **strict** at the trigger (tested: `str | int | float` keeps `"100"` as text and turns `true` into `1`).
  - §5: agreed unchanged — migration shape tested on the dev DB in a rolled-back transaction; both views read.
  - §6: the stop's delete could never retry — `delete_minio_object` swallows every failure; the activity now
    commits, then raises retryable when objects are left.
  - §7: the API's cancel also sends a **Temporal cancel**; rollback survives only through
    `_finish(..., interruptible=False)` — a bare await leaves the run `running`, half undone, no alert.
  - §8: `pipeline.failed` keeps `diff_*` constants (same shape as `pipeline.result`); the secret lookup's
    fall-through to `b""` gets an explicit pipeline arm; `pending()` gains a pipeline filter.
- **ADR-012 reviewed and Accepted** (owner, same session): four text corrections (≈2.9 h window; the test replays
  seven workflows; drain window per workflow — a scheduled tick parks up to 24 h; Scrape's `schedule_to_start`), and
  one new rule — **retiring a patch retires its histories** (`deprecate_patch` moves marker-less histories to
  `histories/retired/<patch-id>/`; ~15 job/pipeline histories predate `host-slot`). Owner asked whether a patch's
  `if/else` can go after 1–2 weeks: yes, as `deprecate_patch` then removal, once each window has drained.
- **Carried to ADR-015's review** (note at its head): the two webhook senders share only the SSRF check — proposal
  is one `send_signed_post` both call, with BUG-030's fix inside it.
- **Git at close:** `develop` = `94c2396` (ADR-014 review) + the ADR-012 acceptance commit after it, 2 ahead of
  `origin/develop` (`b8c3900`), **not pushed**; `main` = `origin/main` = `eea8344` (deployed, unchanged). Infra untouched. `tmp/` untracked, not mine.
- **Next (owner):** review **PRD-018** section by section (Q1–Q12) — check its endings against ADR-014 §5 while
  ADR-014 is still Draft; then **ADR-015** (F1–F5, plus the shared-send note). Then the Architect pass on PRD-018 →
  ADR-016. Accept ADR-014/015 once PRD-018 is reviewed. Deferred code reviews (C.4–C.12, E.3–E.10, F.1–F.7) are
  still owed — listed at this session's start. Optional housekeeping: `host-slot` has drained in prod (E.9,
  2026-10-27) and can be deprecated under ADR-012's new retirement rule.


📐 **ARCHITECT PASS DRAFTED + PRD-018 DRAFTED (2026-10-30, thirteenth session; docs only, nothing released).**
Owner: "assume the arch persona … and a PM subagent for prd18". Answered first: the pass ends in ADRs (PRD-016's
pass produced ADR-009); write them now as Draft and **hold acceptance until PRD-018 is drafted**; PRDs are not
"Accepted" here — their status flips to "Architect pass complete — ADR-0xx Accepted" when the ADR is accepted.
Committed `a5a4d84`.
- **ADR-014 — Block outcomes** (`docs/adr/ADR-014-block-outcomes-stop-rollback-alerts.md`, Draft): PRD-019 OQ-1–8 +
  PRD-017 OQ-1/2. No new status values; reason columns beside them (`status_reason`, `reason_block_id`, `verdict`,
  `delivery`, `undo_status`, `undo_error` on blocks; `stopped_at_block_id`, `stop_reason`, `failed_block_id`,
  `rollback_deadline` on runs) in one migration 4.10 — **quota views untouched**. Validate returns a verdict in stop
  mode (fail mode unchanged); `negate` flag for reverse rules; typed run inputs (`url`/`number`/`text`) substituted
  by the workflow; stop with delete calls `release_pipeline_run_objects` (BUG-031's function, first caller); rollback
  in the failure path, no slot, cancel ignored; **failure alerts = `webhook_deliveries` rows** written with the
  `failed` write (API trigger covers "could not start"); three admin `job_lane_webhook*` meters need
  `pipeline_run_id IS NULL`. Patches `validate-stop`, `webhook-events`, `rollback`. **Escalations E1–E6 (§11) open.**
- **ADR-015 — Delivery sinks** (`docs/adr/ADR-015-delivery-sinks.md`, Draft): PRD-017 OQ-3–8. `destinations` table
  with its own Fernet key; delete-in-use refused (409, names pipelines); test leaves no debris; **resolve once,
  connect to the checked IP** (fixes **BUG-030** in slice 1, both webhook senders); new isolated
  **`delivery-worker/`** (no DB, destinations key only, first NetworkPolicy in the namespace — **none exists today**;
  k3s enforcement untested → release gate); workflow-driven retry loop for sinks; per-sink keys, ~3 h budgets,
  rollback reserve; size caps. **Escalations F1–F5 (§9) open.** Per-client "connect to IP, verify the name" is
  marked *to verify at build*.
- **PRD-018 — Monitors** (`docs/project/phase4-prd/PRD-018-monitors.md`, Draft, not reviewed; PM subagent): a
  monitor = pinned pipeline version + fixed inputs + schedule; baseline = latest earlier `completed` check; cost gate
  = Validate-stop + new rule kind "content same as baseline"; approval block in slice 2; self-pause after 5 failures;
  **BUG-031 is slice 0**; scheduled jobs recommended to run as monitors (slice 3); crawls not absorbed. **Owner
  questions Q1–Q12, Architect OQ-1–OQ-13.** Its endings list (Appendix A) fits ADR-014 §5 unchanged. Two touch
  points for PRD-018's own Architect pass: a carried value absent on the first check vs ADR-014 §4's "missing input
  refused"; a 7-day approval wait vs the 24 h run ceiling.
- **Git at close:** `develop` = `a5a4d84` + this closeout, 4 ahead of `origin/develop` (`a563192`), **not pushed**;
  `main` = `origin/main` = `eea8344` (deployed, unchanged). Infra untouched. `tmp/` untracked, not mine.
- **Next (owner):** review **ADR-014** (first — PRD-018's endings depend on its §5), **PRD-018**, **ADR-015**,
  section by section; answer E1–E6, F1–F5, Q1–Q12. **Then the Architect pass on PRD-018 → a new ADR (ADR-016)**
  answering its OQ-1–13. Accept ADR-014/015 once PRD-018 is reviewed. Consider BUG-031 early — PRD-018 makes it
  slice 0.

📝 **PRD-017 REVIEWED (2026-10-30, twelfth session; docs only, nothing released).** Owner reviewed
`PRD-017-delivery-sinks.md` section by section in **17 rounds** (plain-words walkthrough of each section, then
D1–D11) — **Draft, owner review complete; next the Architect pass.** Committed `afbc1e2` with BUG-031.
- **What the review changed** (each round is a `Review round N` note at the top of the PRD):
  - **D12** — on a failed run ScrapeFlow's own copies are always kept; rollback touches only the user's destinations
    (PRD-019 D10's keep/delete stays on the stop alone).
  - **D13** — the first webhook or email makes every delivery before it final; rollback runs only while nothing has
    been announced. The reader's contract: **only `completed` is final** (rollback guarantees cleanup, not that
    nobody saw the file).
  - Failed pipeline Webhook block fails the run; a failed job webhook does not — stated as deliberate (R4).
  - Webhook payload gains additive **`block_id`** + **`deliveries`** (where earlier sinks wrote); a duplicate is
    **run id + block id**; email Message-ID fixed by both.
  - Postgres sink = the **user's own** database, never ScrapeFlow's; table needs a unique (run id, block id) key,
    checked by the destination test. Deleting in ScrapeFlow never reaches into a destination.
  - Undo: a waiting undo holds no slot; already gone (0 rows) = undone; undo uses the **recorded** location.
    The failure alert **keeps waiting** for rollback (owner chose (b)) — up to ~3 h late, stated as accepted.
  - **Correction:** the pipeline Webhook block's retry window is **~3 h** (`catalog.py`: 5 attempts, waits
    30 s/5 min/50 min/2 h), not the job lane's 2.6 h. Each Webhook block gets its **own** window; ~7 fit the 24 h
    run limit. Bucket/Postgres sinks retry on the same order; the rollback reserve (every undo at full horizon) sits
    inside the run budget and the save-time message names it.
  - Webhook blocks may use a **saved webhook destination** (URL = credential, shown host-only after save); deleting
    a destination in use is refused, naming the pipelines (PM preference). Goal 8 (no private addresses) added; D9
    agreed as drafted — a homelab LAN destination needs a public hostname.
  - Re-delivery from stored outputs → **non-goal**, its cost stated. 13 success checks added; OQ-1/2/3/5/6 updated.
  - Hands forward: PRD-019 gets the alert-delay knock-on (recorded in PRD-017 only — PRD-019's review is closed);
    PRD-018 gets the D12 + BUG-031 storage warning.
- 🐛 **BUG-031 filed** (owner's ask): nothing ever frees a pipeline run's stored outputs — `DELETE /pipelines/{id}`
  with runs is soft only, no run delete, ADR-009 §8c collection unbuilt (`collected_at` never set), nightly cleanup is
  job-only (and BUG-019). `ledger.release_pipeline_run_objects` exists, tested, uncalled. Storage-limit messages tell
  users to delete results they cannot. Admin user delete does free them. Fix sketch: `?permanent=true` mirroring the
  job lane. **Not fixed.**
- **From git, before this session (2026-10-29 → 10-30, not recorded here until now):** PRD-019 drafted and its
  owner review completed in 12 rounds (`c877c5f`); PRD-017 drafted (by a PM subagent); **BUG-030** filed (`a563192`
  — webhook SSRF check and connection resolve the host separately; CLAUDE.md's SSRF row corrected).
- **Git at close:** `develop` = `afbc1e2` + this closeout, **2 ahead of `origin/develop` (`a563192`), not pushed**;
  `main` = `origin/main` = `eea8344` (deployed, unchanged). Infra untouched. `tmp/` untracked, not mine.
- **Next:** the **Architect pass** on PRD-019 and PRD-017 — one joint design for block end states (PRD-017 OQ-1 ↔
  PRD-019 OQ-2, one migration; the quota views read `pipeline_run_blocks.status`). Then write PRD-018 (Monitors).
  Consider fixing **BUG-031** before Monitors ship. Still waiting: Dependabot, BUG-018/019/021/024/029/030.


🚀 **I.2 RELEASED — GROUP I CLOSED (2026-10-29, eleventh session).** Owner pushed infra `5e9087e`, then
`develop` + the `main` ff `cd5c60e..eea8344` (carries I.1: migration lock + 4.9). **Deployed code is `eea8344`**
(api + workflow-worker). The api runs **2 pods, `RollingUpdate`**. **Every implementation-backlog group A–I is
done.** Before/after, from a `curl` probe loop on `/health` (~0.9 s):
- **Before** — `rollout restart` under `Recreate`: **43 failed probes, ~40 s of 503s**.
- Step 1 (the strategy switch itself, infra) still ran as a `Recreate`: old pod to 0 before the new ones were
  created — 49 failed, ~46 s. Cause not confirmed; runbook step 1 says so now.
- **After** — the `main` release under `RollingUpdate`: **0 of 359 failed**; rollout 1 min 43 s, first new pod
  ready in ~64 s (migration 4.9 inside that).
- ✅ Owner read `alembic current` → **`47a8f9f3f4e2 (head)`** (bare `alembic` is not on the pod's `PATH` — use
  `/app/.venv/bin/alembic`; my `exec` was refused). ✅ Owner verified the SPA under two pods.
- The probe loop was a background task of this session (log in the session scratchpad); stopped at close.
- Still waiting: Dependabot's 64 alerts, BUG-024, BUG-018/019/021, BUG-029. BUG-021 now costs rollout time
  (an old pod may sit out its 30 s grace), not uptime.
- **Git at close:** `develop` = `f8df9d7`, 2 docs commits ahead of `origin/develop`, not pushed; `main` = `eea8344`.
  Infra clean at `5e9087e`. Compose left running (api on the I.2 code). `tmp/` untracked, not mine.
- **Next session (owner): the PRDs** — the Product Manager persona (`docs/process/`). Order per
  `phase4-backlog.md` §2: **PRD-019** (conditional execution, layer A; implementation backlog X.1) owes four
  things — the Validate-block precedent, the replay-determinism limit on conditions, the halt-early block, run-level
  failure notification — and must precede **PRD-018** (Monitors, which needs the halt-early block and re-homes
  dedup + diff); **PRD-017** (Delivery sinks: multi-sink fan-out with rollback) is unblocked, parallel to 019.

🔧 **I.2 BUILT (2026-10-29, eleventh session; nothing pushed, nothing released).** Owner: "build it".
Infra **`5e9087e`** (local, not pushed): `scrapeflow-api` `replicas: 2`, `RollingUpdate` (`maxSurge: 1`,
`maxUnavailable: 0`), `preStop` sleep 5 s, README *API* section. App **`d1eedcf`**: no runtime change — the
WebSocket limit's per-process trap note + two tests (two notifiers each hear all four channels; the limit is
per instance). Workflow worker stays at 1. Detail, calls and the **runbook**: implementation backlog I.2 *Built*.
- **Verified:** suite **746**, mutation **2/2**; compose cross-process — a job created on one uvicorn, watched
  live over a WebSocket on a second (:8001): `running` → `completed`. Cleaned up.
- ⚠️ **Untested:** an old pod's stop time under `uv run` as PID 1 (BUG-021) with an open WebSocket — may sit out
  the 30 s grace; slows a rollout, drops nothing.
- **Before/after:** not measured yet — runbook step 0's probe loop records it during the release.
- **Git:** `develop` = `d1eedcf` + docs, ~7 ahead of `origin/develop`, not pushed. Infra 1 ahead.
- **Next (owner):** the I.2 release — infra `5e9087e` first, then ff `main` (api image; migration 4.9 under
  I.1's lock). That closes Group I.

🔧 **I.1 BUILT (2026-10-29, eleventh session; nothing pushed, nothing released).** Owner: "build it".
`migrations/env.py` takes a transaction-scoped advisory lock (`MIGRATION_LOCK_KEY`, `app/core/db.py`) before
`run_migrations()`; migration **4.9 `47a8f9f3f4e2`** drops `job_runs.nats_stream_seq` + its index. Detail:
implementation backlog I.1 *Built*.
- **Verified:** suite **744**, `test_migration_lock.py` 2, mutation **3/3**; compose round trip; two concurrent
  upgrades from 4.8 behind a held lock — both waited, one migrated, the other exited clean at head.
  ⚠️ Lock-before-version-read ordering is not test-covered.
- **Release:** none alone — ships with **I.2** (api image, migration 4.9 on startup). Dev DB is at `47a8f9f3f4e2`.
- **Also this session:** dev `docker_nats_data` volume deleted. GitGuardian emailed about a "Generic Password" — the
  dashboard showed 4 hits, all `docker/docker-compose.yml`'s dev defaults (`scrapeflow`, `temporal`,
  `scrapeflow_secret`); **owner confirmed the prod Secrets use different passwords** → false positives. Repo is public.
- **Git:** `develop` = `26c8fbc` (I.1) + `bd20bb1` (docs) + this close — **4–5 ahead of `origin/develop`, not
  pushed** (includes H.2's two closeout docs commits). `tmp/` untracked, not mine. Compose left running, api on
  the I.1 code.
- **Next:** I.2 — `replicas: 2`, drop `Recreate`, note `ws_max_connections_per_user` is per-process; its release
  carries I.1's lock + migration 4.9. Owner to choose walkthrough or "build it".

🚀 **H.2 RELEASED — GROUP H CLOSED (2026-10-28, tenth session).** Owner ran the runbook in order: `main` ff
`722f54b..cd5c60e` (api image; Flux bumped api + workflow-worker + cleanup CronJob, infra `1c636fb`), then infra
**`432e014`** (the rebased `c69b5f9`). Flux pruned the NATS HelmRelease, StatefulSet, `nats-box` and init Job; the
api restarted without `wait-for-nats`/`NATS_URL`, `1/1`. Owner: an http and a playwright job `completed`; the
JetStream PVC deleted from k9s (PV gone with it). **No NATS anywhere. Deployed code is `cd5c60e`** (api image;
workers on `722f54b`). ⚠️ My `kubectl logs`/`exec` were refused by the classifier — `get`/`wait` only.
**Next: Group I — I.1** (Alembic-on-startup multi-replica safe, plus the `nats_stream_seq` drop). Still waiting:
Dependabot's 64 alerts, BUG-024, BUG-018/019/021, BUG-029; dev `docker_nats_data` volume.

🔧 **H.2 BUILT (2026-10-28, tenth session; nothing pushed, nothing released).** Owner: "build it". NATS is gone
from the API (`core/nats.py`, `messages.py`, `constants.py`, the NATS message builders, the `/health` check,
`nats-py`), compose (`nats`, `nats-init`) and infra **`c69b5f9`** (HelmRelease, init Job, HelmRepository,
`wait-for-nats` + `NATS_URL` on the api). README now draws Temporal. `develop` = **`17c2903`** + docs.
Detail, calls and the **runbook**: implementation backlog H.2.
- **Call (TL, reversible):** `job_runs.nats_stream_seq` is **unmapped, not dropped** — the old workflow-worker
  pod overlaps the new api's startup migration, and its `select(JobRun)` would hit a missing column. **I.1
  carries the drop.** Until then `alembic check` reports it (plus the dedup false positive).
- **Verified:** suite **742**, contracts 41, ruff clean (7 pre-existing), mutation **6/6** at build, then the
  owner's pre-release pass **17/17** (first run 12/17 — two gaps closed: a non-default job format, and
  db/redis down on `/health/ready` + `/deps`, never tested before); compose without NATS — `/health/ready`
  `db`+`redis` only; http + playwright jobs and a 2-URL batch `completed`; cleaned up.
- ⚠️ Dev `docker_nats_data` volume left on disk — `docker volume rm docker_nats_data` when you like. Root `.env`
  still has `NATS_URL` (ignored).
- **Next (owner):** runbook — **app first** (ff `main`; api image only, no migration), verify two jobs, **then infra
  `c69b5f9`** (`git pull --rebase` first), then optionally delete the JetStream PVC. Then I.1.

🚀 **H.1 RELEASED (2026-10-28, ninth session).** Owner pushed infra `c92e7dd` (Flux pruned the three NATS-mode
Deployments), then `develop` and the `main` ff `bc30025..722f54b`; CI built the three worker images; all three
`-temporal` Deployments rolled to `722f54b` and logged their started lines. Owner: an http job, a playwright job
(needs `"playwright_options":{}` — runbook corrected) and a crawl `completed`. **Deployed code is `722f54b`.**
Owner found **BUG-029** (the three lists' "Engine" column shows format / both / engine; `JobResponse` has no
`engine`) — filed, fix later. Step 4 (`WORKER_MODE` dropped from the manifests + README) is infra **`51c2d40`**,
pushed by the owner; the three pods restarted clean without it. **Next: H.2.**

🔧 **H.1 BUILT (2026-10-28, ninth session; nothing pushed, nothing released).** Owner: "build it". The NATS mode
is gone from all three workers — Go `internal/worker/` deleted, `WORKER_MODE`/NATS config out, each Python
`temporal_main.py` became `main.py` (the Docker `CMD` and `entrypoint.sh` unchanged), `nats-py`/`nats.go` dropped;
compose's three `profiles: [v1]` services deleted; the contracts NATS arm pulled forward from H.2 (its parsers are
gone). `develop` = `8a62da8` + docs, **not pushed**. Infra **`c92e7dd`** (the three NATS-mode Deployments
deleted) **local, not pushed**. Detail, calls and the **runbook**: implementation backlog H.1.
- **Verified:** llm-worker 166, playwright-worker 202, Go green (vet incl. integration tag, golangci-lint 0),
  contracts 41; mutation **12/12**; compose — http + playwright jobs `completed`, an LLM job's fake key → the
  provider's 401, a one-page playwright crawl `completed`; cleaned up through the API, test user deleted.
- ⚠️ **Found:** `test_main.py` held the only coverage of BUG-015/016/017 and the render options — ported to
  `tests/test_scrape.py` against `render()` (and it hid a `BlockedPage` the NATS handler swallowed).
- **Next (owner):** runbook — **infra `c92e7dd` first**, then ff `main` (three worker images; no api, no replay, no
  migration), then step 4's `WORKER_MODE` tidy only after the rollout. Then H.2.

🚀 **G.1 RELEASED (2026-10-28, eighth session).** Owner ran the runbook (step 0 themselves) and the `main` ff
`41a348f..bc30025`; CI `replay` 41 + `build-api` green; api + workflow-worker on `bc30025`, `NATS connected`, no
consumer; a job and a two-URL batch `completed` (owner). Step 3: infra **`682cc52`** pushed by me on the owner's
"lets do step 3" — `JOB_LANE`/`BATCH_LANE` dropped (both manifests checked on `bc30025` first); the api pod
restarted for it and the owner confirmed neither variable is in its env. ⚠️ From here a revert to `41a348f` sends new runs to `v1` — fix forward. **Deployed code is
`bc30025`.** **Next: H.1** (the NATS worker Deployments still run, reading a stream nothing consumes the results
of). Still waiting: Dependabot's 64 alerts, BUG-024, BUG-018/019/021, the dev bucket's unrecorded objects.

🔧 **G.1 BUILT (2026-10-28, eighth session; not pushed, not released).** Owner: "do g1", then "do a mutation test
before we release". `result_consumer.py` deleted — the API runs **no background task** — and with it the v1
dispatch arms and `JOB_LANE`/`BATCH_LANE` (every new run is `lane='v2'`; a `v1` run would now never finish).
Dedup goes with the file (owner's D.2 call; D.2's spec keeps the algorithm, `diff.py` stays); NATS connection,
message models and builders stay for H.2. Detail, calls and the **runbook**: implementation backlog G.1.
- **Verified:** suite **739** (770 − 33 deleted + 2 new), contracts 69, mutation **20/20** (two gaps found and
  closed), compose job + batch end to end on the real engine.
- ⚠️ **Found in dev:** the NATS-mode workers chewing an 8.37M-message dev backlog with no consumer — 180 unrecorded
  objects in an hour. They now sit behind `profiles: [v1]`. Dev bucket ~2,130 unrecorded objects and the stream left
  alone (owner's call). Dev also holds ~3,000 non-terminal `v1` runs — test residue since 2026-07-03, not real work.
- `conftest.mock_temporal` is **autouse** now — no test reaches the compose Temporal through `app.state`.
- **Next (owner):** G.1 runbook step 0 (prod read-only: no non-terminal `v1` runs; four durables 0/0), ff `main`,
  steps 1–2; then step 3's infra tidy. Then H.1 — soon, the prod NATS Deployments keep running until it.

🚀 **GROUP F RELEASED + CLOSED (2026-10-28, seventh session).** Owner: "pushed; see both the changes; close out this
session and sec F". **Deployed code is `41a348f`** (api + workflow-worker; CI green). Releases: `261f931..3b9cf9c`
(F.1–F.7 + BUG-023, 2026-10-27 — owner ran the runbook, steps 2–4 in their own terminal) and `41a348f` (the
run-history fix the owner's click-through asked for: each run's own time, "latest completed run · …", view/hide
per run). F.4's call confirmed: `webhook_deliveries` stays as the delivery record. Prod now: every schedule is a
Temporal Schedule, every job/batch/crawl webhook a `WebhookDeliveryWorkflow`, `webhook-sweep` every 5 min; the
API runs one background task (the v1 result consumer). Detail: backlog F.6 *Released*.
- ⚠️ **v1 lanes are no working rollback any more** (no stale-pending recovery, no MaxDeliver advisory) — G.1 deletes
  `result_consumer.py` next (drain gate: no `lane='v1'` non-terminal rows; `api-result-consumer` zero/zero).
- **Next: Group G — G.1.** Still waiting: Dependabot's 64 alerts (4 critical), BUG-024 (SSRF `100.64/10`, owner's call),
  BUG-018/019/021 (owner: later). `tmp/` untracked, not mine.

🔧 **GROUP F BUILT — F.1–F.7 (2026-10-27, seventh session; nothing pushed, nothing released).** Owner: "i'll be
afk; pls plan and build f1-f7; wait for me to come back to do the release" — planned and built under that
delegation, no walkthrough. `develop` = `69fcd7b` (F.1) · `e2cadca` (F.2) · `a46109d` (F.3) · `35ada75` (F.4) ·
`539114e` (F.5) · `981e0fc` (F.6) · `56a06e6` (F.7) + docs; ~11 ahead of `origin/develop`. **No infra change.**
Detail and every call: implementation backlog F.1–F.7 *Built* + the **F.6 runbook**.
- **Calls to know when the questions come** (all reversible): the jobs row is the truth for *armed* and the
  Schedule only the clock; a tick is `ScheduledJobWorkflow` → `admit_scheduled_run` under `lock_user` → child
  `JobWorkflow`; concurrency waits 15 s → 5 min doubling, skipped past **24 h**; a storage breach is a failed
  **run** (costs a monthly unit, as v1's did); v2 `next_run_at` is computed from the cron. **F.4's owner question
  answered by me, to confirm:** `webhook_deliveries` survives as the delivery record — a workflow per row plus a
  `webhook-sweep` Schedule (5 min) that adopts any pending row; the API no longer runs `webhook_loop`.
  `SCHEDULE_LANE` existed F.1–F.5 and went at F.6 with the v1 loop; `migrate_schedule --rollback` likewise.
- **Verified:** suite **766** (F.6 alone 757), replay corpus **40** (+9: 7 scheduled, 2 webhook), SPA build clean.
  **Compose:** outage collapse (5 missed ticks → 1 late run, 4 `skipped_overlap` — ADR-013 §5 tested); pause 3 min
  → no replay; waiting tick then monthly skip, no rows; a v2 job's webhook 503 → retried 30 s → 200, HMAC checked;
  the sweep delivered an orphan row; the full HTTP flow with `JOB_LANE=v2` (temporary override, `.env` untouched;
  api back on default after) — create → Schedule armed, pause/resume, `?scheduled=true`, the cap usage endpoint,
  the 16:20 tick ran (`v2`, `completed`) and its webhook delivered, then `DELETE ?permanent=true` → 204, Schedule gone.
- **Found and fixed:** **BUG-026** (create with a cron never armed a schedule — 176 dev rows left unarmed on purpose),
  **BUG-027** (the admin quota form's GET never existed), **BUG-028** (per-user webhook meters counted jobs only).
- ⚠️ **After the F.6 release the v1 lanes are no working rollback** (no stale-pending recovery, no MaxDeliver
  advisory); G deletes them. ⚠️ **Not done:** the F.7 click-through (no browser); a prod check.
- ✅ **Mutation pass (owner: "do a mutation test before we do a release"): 55/55 caught**, each by its named test.
  First run 51/55: two were harness errors (an emptied `if` body → syntax error; now `pass`), two were real gaps,
  closed by new tests — the scheduled run's `ParentClosePolicy.ABANDON` (asserted on the history) and resuming
  **one below the cap** (the row is already `active` in the session when the count autoflushes, so without
  `exclude_job_id` that user could never resume). Clean after: no orphan users, objects or Schedules. Suite 767.
- ⚠️ The machine's clock jumped ~2 h mid-session (sleep?) — the sweep Schedule shows 22 `missed_catchup` for it.
- **Compose left clean:** test jobs deleted (the e2e one through the API), objects released through the ledger,
  test users and the ad-hoc webhook receiver container removed. The workflow worker runs the final code.
- 🚀 **F.6 RELEASED 2026-10-27 (owner ran `main` `261f931..3b9cf9c`)** — CI replay 41 passed; api + workflow-worker on
  `3b9cf9c`; migration 4.8 applied; `webhook-sweep` present (5 min, SKIP); `migrate_schedule --all` / `--reconcile`
  both 0; owner's 5-minute schedule: both webhook POSTs arrived, pause worked, delete 204. Owner's click-through
  found two F.7 gaps (run times showed the job's; the result did not say which run) — **fixed, not yet released**.
  ⚠️ My prod read (SDK describe) was refused by the classifier; the owner ran steps 2–4.
- **Next (owner):** release the run-history fix (`816356d`, ff `main` — api image only, no migration) and click
  through a recurring job's page again. ✅ F.4 call **confirmed by the owner 2026-10-28** ("keep webhook_del"):
  `webhook_deliveries` stays as the delivery record. Then G.1. Dependabot's 64 alerts and BUG-024 still wait.

📐 **F.0 DONE — ADR-013 ACCEPTED (2026-10-27, sixth session, docs only).** Owner asked for F.0 and the
catch-up window in plain terms, then: "go with all three recommendations; update ADR-013 as accepted".
§5 decided: `default_quota_scheduled_jobs = 20` (per-user override), only `schedule_status = 'active'`
counts (resume is checked), `catchup_window = 365 days` pinned. F.1's compose check gained a second
item: a resumed Schedule must not replay ticks missed while paused. Dependabot's 64 alerts still unexamined.
**Then BUG-023 FIXED** (owner: "okay fix this") — `2983a47`, local, unreleased. `quota.lock_user` (users row,
`FOR NO KEY UPDATE` — plain `FOR UPDATE` would block every FK insert for the user) + `quota.admit`; the four
API sites admit *after* their SSRF lookups (the router dependencies now return a bound admission, so the
conftest overrides still work — they return a no-op); crawls' one-per-origin 409 check moved under the lock;
the scheduler locks before its checks. 8 tests, mutations 7/7 twice, suite 703. ⚠️ First cut of the scheduler
test let its mutation through (an unblocked pass takes ~1 s, past the 0.5 s hold) — now 2 s and asserts no row.
⚠️ The crawl mutation started a real compose crawl and orphaned its test user — object + user removed by hand.
⚠️ Pipeline runs still take their concurrency slot later, in the workflow (15a) — noted in the writeup.
**Next: F.1.**

Phases 1–3 complete and production-verified at `scrapeflow.govindappa.com`. **Phase 4 is in
progress, and Phase 4 *is* the Temporal durable-workflows migration.** The design phase closed on
2026-09-03. **The pre-migration queue — P6 / BUG-005 (2026-09-04), P9 / BUG-011 (2026-09-11,
`ed4d63c`), P8 / BUG-007 (2026-09-15, `f503f8b`) and P7 (2026-09-18) — was RELEASED 2026-09-19 as
one `main` fast-forward (`421cbfe`).** Production is on it, reconciled and swept. **The entry
condition for Phase 4 build work (16e) is met; the next step is ADR-009 §16's *engine up*.**

🚀 **E.7 RELEASED — GROUP E CLOSED (2026-10-27, fifth session).** Owner: "lets do e7; skip audit as crawl
never ran before as it was broken" → infra `bf591bc` pushed (by me — allowed this time); Flux pruned the
coordinator in ~10 s; `develop` pushed; **the owner ran the `main` ff `faa1f83..261f931`**. CI `replay` 32
passed, `build-api` + `build-playwright-worker` green; four Deployments on `261f931`, migration 4.7 applied,
`crawl` queue polled. **Owner verified** a public crawl end to end and clicked through the Crawls and
Batches pages (E.10 done in prod). Owner: "good to close sec E". **Deployed code is `261f931`.**
BUG-008 / BUG-012 closed as dissolved, BUG-010 part 1 fixed, BUG-025 closed. ⚠️ My psql read of the
crawl's rows was refused by the classifier ("Production Reads") — no server-side numbers recorded.
⚠️ GitHub reported **64 Dependabot alerts** on `main` at the push (4 critical) — up from 0 after the
2026-09-19 sweep; not looked at. **Next: Group F — F.0** (ADR-013 §5's three open parameters), then
BUG-023 before F.1. BUG-024 (SSRF admits `100.64/10`) waits on the owner.

🔧 **E.3–E.6 + E.10 BUILT; E.7 READY TO RELEASE (2026-10-27, fourth session).** Owner: "plan and build
from e3-e6; no need to show me the plan; build it and get ready to deploy at e7; if possible also build
e10 before we deploy at e7" — built under that delegation, no walkthrough. **Nothing pushed.** `develop`
= `c36bf95` (E.3–E.5) · `aefc1d4` (E.6) · `56cff93` (E.7 deletion) · `6c1b847` (E.10) · `f66ec0b`
(BUG-025) + docs; infra **`bf591bc`** (coordinator removed) local, 1 ahead. Detail: implementation
backlog E.3–E.7, E.10 *Built* / *Prepared* + the **E.7 runbook**.
- **Decided at build (TL calls, reversible):** `crawl_queue` stays one table (queue + seen-set);
  refused URLs kept as `dropped` rows with `drop_reason` (exact, idempotent counts in `crawls.dropped`);
  the seed goes through admission (API no longer inserts it; a refused seed fails the crawl); path
  filters now apply to sitemap entries too; the **workflow** vets every sitemap file/child/redirect
  (`vet_urls`) so SSRF has one implementation — the Playwright worker's `crawl` queue only fetches;
  pages always scraped as `html` (v1's rule — `output_format` still not applied); `crawl_status`
  notify + `/crawls/{id}/watch` (13c's product call, for E.10); **no lane switch** for crawls.
- **Verified:** API suite **695** (636 → +59), replay corpus **31**, contracts 72, Playwright worker 239,
  SPA build clean. **E.6 gate PASSED on compose, http (1,098 B) and playwright (1,122 B)**; bait never
  requested (nginx log); a live playwright cancel → `CANCELED`, counter = ledger, no host leases left.
  ⚠️ **Not done:** a mutation pass; the E.10 click-through (no browser here); a prod gate (E.6's "pod").
- ⚠️ **Found:** (1) an `SSRF_ALLOWED_HOSTS` escape hatch for the fixture was **refused by the permission
  classifier** — the fixture instead sits on a compose network in a public range (`11.222.33.0/24`).
  (2) **BUG-024** — the SSRF check admits `100.64.0.0/10` (CGNAT/Tailscale) and multicast; filed, not
  fixed (owner's call). (3) **BUG-025** — `/admin/webhooks/deliveries` 500'd on any batch/crawl row
  (live in prod for batch webhooks); fixed. (4) I autogenerated 4.7 **without pausing the api**
  (the documented procedure) and the reloader applied it, dropping `idx_webhook_deliveries_dedup` in
  dev — restored by hand, migration re-run under the pause. Dev DB is right again; prod never saw it.
- **Next (owner):** run **E.7** — step 0 audit, **push infra `bf591bc` first** (a live coordinator would
  dispatch the frontier's `pending` rows over NATS), ff `main`, verify one public crawl, close BUG-008 /
  BUG-012 as dissolved and BUG-010 part 1 as fixed, click through E.10. Then F.0 (ADR-013 §5), BUG-023.

🚀 **E.2 RELEASED + FLIPPED (2026-10-27, third session).** New batches run on Temporal in prod
(`BATCH_LANE=v2`). Owner: "lets do e2"; the owner ran the three pushes (the classifier refused my infra
push as a production deploy), I watched. Infra `0f71515` + `1e38aaa` → rollouts on `0b4ac9e`; `main`
`0b4ac9e..faa1f83` → CI replay 27 passed, both pods on `faa1f83`, worker clean, `v1 3`, budget audit
0/0; drain gate clean (prod has never had a batch); flip infra `538ea8c` → `v2 3`. Verify batch
`ee92b25d…` 3/0 `completed`, all `lane = 'v2'`, `batch-…` + 3 children `COMPLETED`, 3 ledger rows,
`go-worker` delivered 1218 unchanged, Redis clean. Detail: backlog E.2 *Released*. ⚠️ The Temporal
server pod has no CLI — read workflows with the SDK from the api pod (`kubectl exec -i … python -`).
**Deployed code is `faa1f83`.** **Next: E.3** (crawl frontier: table shape + admission activity).
Owner questions at close: batch takes `engine` (http default, playwright allowed — but no
`playwright_options`/actions/cookies/proxy) and one `llm_config` for every item (scrape → LLM per item;
**not yet run live on v2 — owner tabled that check until after the crawl cutover**). **Filed E.10**
(owner): batches + crawls in the SPA, after E.7 — no list endpoints and no pages exist today.
**Filed F.7** (owner): scheduled jobs in the SPA, after F.6 — `JobResponse` returns no schedule
fields at all, so a recurring job looks like a one-off everywhere but the admin stats counter.

🔧 **E.1 BUILT; E.2 READY TO RELEASE (2026-10-27, later session).** `develop` `71e43fa` (code) + docs
closeout. Infra `1e38aaa` (`BATCH_LANE: 'v1'`) on top of `0f71515` (`REDIS_URL`), **both committed
locally, not pushed** (infra 2 ahead, 0 behind at the fetch). **Nothing pushed**; develop ~29 ahead of
`origin/develop`. Detail: backlog E.1 *Built* + **E.2 runbook**.

- **Owner's ask:** "build it and get ready to deploy for e2 by making changes in infra repo too" — no
  walkthrough; I declined the mentor-mode default because "build it" was explicit.
- **Landed:** `app/workflows/batch.py` (`BatchWorkflow`, `batch-{id}`, child `JobWorkflow` per item,
  k = `BATCH_MAX_IN_FLIGHT` 3), `activities/batches.py` (`finish_batch`), `core/batch_progress.py`
  (lock / recount / notify), batch-aware job-run activities (owner + LLM from the batch, item mirror,
  absolute recount, `batch_status`), `dispatch.start_batch` / `fail_unstarted_batch` / `cancel_batch` /
  `cancel_batch_workflow` / `build_batch_scrape_input`, `BATCH_LANE` in `create_batch`, unified cancel route.
- **Calls made (reversible):** children are the job lane's own `JobWorkflow`; counters recounted, never
  incremented; the parent closes the batch. v1 knock-ons: cancel now also cancels a `processing` run, and
  notifies `batch_status`.
- **Verified:** 24 new tests, full suite 636; 26/26 mutations caught; corpus 23 → 26; **live on compose**
  (`BATCH_LANE=v2` override, `.env` untouched): partial failure 4/1 with the webhook row, k-bound visible
  in start times, playwright cancel → all `CANCELED`, nothing charged, Redis clean. Compose back on `v1`.
- ⚠️ **Found:** E.9's "run `scripts.audit_pipeline_budgets` in prod **before** the release" is impossible —
  the script is not in the deployed image. Corrected in the backlog: run it after E.2 step 1, before the flip.
- **Next (owner):** run **E.2** — `git pull --rebase` + push infra first, ff `main` to `develop`, audit,
  drain gate, flip `BATCH_LANE` → `'v2'`, verify one 3-URL batch with `curl`. Then E.3 (crawl frontier).
  ADR-013 §5 and BUG-023 still before F.1.

🔧 **E.9 BUILT (2026-10-27).** `develop` `ba18cf3` (code) + backlog/closeout. **Nothing pushed** (develop ~26
ahead of `origin/develop`; infra still 1 ahead — `0f71515`, `REDIS_URL`). Detail: backlog E.9 *Built*.

- **Owner's ask:** walk through E.9's parts, then "take all four recommendations, build it". The four:
  a cancel ends the host wait; a Scrape block's need counts the wait (660 s); re-asks back off 1 s → 30 s
  (history size — ~600 polls at 1 s would near the 51,200-event limit in a many-scrape pipeline); the LLM
  queue timer stays 60 s.
- **Landed:** `steps.wait_for_host_slot` / `release_host_slot` (E.8's `scrape_with_host_slot` split, so
  each workflow shields its own scrape); `JobWorkflow._scrape` + `PipelineWorkflow._scrape_in_host_slot`
  under `patched("host-slot")`; `SCRAPE_SCHEDULE_TO_START` (5 min) on both sides; `Timing.host_slot` +
  `Timing.need`; `scripts/audit_pipeline_budgets.py`.
- **Answered:** the timer change needs no `patched()` — the 14 old histories replay on the 5-min timer.
- **Verified:** 27 new tests, full suite 609; 20 mutations all caught; **tried live on compose** (three
  pipeline runs on one host: scrapes ≥ 1 s apart, re-asks backed off, Redis clean). Corpus 14 → 23.
  The local workflow-worker was restarted on the new code.
- Full-suite warnings: one run showed 37, the re-run the usual 5 (all pre-existing, v1 tests); the changed
  test files produce none.
- ⚠️ Histories written in the container are root-owned → the pre-commit hook fails; `chown 1000:1000`.
- **Before E.2's release:** push infra `0f71515`; run `scripts.audit_pipeline_budgets` in prod (any SHORT
  line = a saved version whose blocks would be cut).
- After the build the owner asked what "host-slot" means — explained plainly: a *slot* is the limiter's
  permission to hit one site now (≤ 2 in flight, ≤ 1 start/s per eTLD+1, waited for on a durable timer,
  self-expiring); `"host-slot"` is the `patched()` id that lets pre-deploy runs keep the old path.
- **Next (owner, 2026-10-27): E.1 then E.2** — `BatchWorkflow` (child `JobWorkflow`s, k = 3 in flight,
  absolute-total notify, cancel fans out), then the batch cutover release, which carries E.8 + E.9. E.2's
  pre-release steps: push infra `0f71515`; run `scripts.audit_pipeline_budgets` in prod. ADR-013 §5 and
  BUG-023 still before F.1. Push `develop` (and infra) when convenient.

🔧 **E.8 BUILT (2026-10-15).** `develop` `410f015` (code) · `198a5b5` (backlog) + this closeout. Infra
`0f71515` (`REDIS_URL` on the workflow-worker) **committed locally, not pushed**. **Nothing pushed**
(develop ~24 ahead of `origin/develop`; infra 1 ahead of `origin/main`). Detail: backlog E.8 *Built*.

- **Owner's ask:** walk through E.8's four parts, then "build it". The four questions I had posed were
  asked first (AskUserQuestion) and the owner took every recommendation: busy host → poll ~1 s + ≤250 ms
  jitter; lease TTL derived from `steps.scrape()`'s numbers (`host_lease_ttl`); wait cap 10 min then
  scrape anyway; lease id minted by the workflow (`workflow.uuid4()`), a failed acquire activity = GO.
- **Landed:** `api/app/core/domains.py`, `api/app/core/host_limiter.py`,
  `api/app/workflows/activities/host_slots.py` (registered in `worker_main.py`),
  `steps.scrape_with_host_slot` + `_scrape_timeouts` / `SCRAPE_RETRY` lifted out of `scrape()` (same
  arguments — replay green). New dep **tldextract 5.4.0** (`uv.lock` header went `revision = 3` → `5`:
  the image's uv is newer). Settings `host_limit_in_flight`, `host_limit_interval_ms`. Compose
  workflow-worker now `depends_on: redis`.
- ⚠️ **Found:** the prod workflow-worker had **no `REDIS_URL`** — the limiter would have failed open on
  every scrape, silently but for a log line. Infra `0f71515` fixes it; must ship before E.9's release
  (`git pull --rebase` in the infra repo first).
- **Verified:** 38 new tests, full suite 582 (replay included), 21 mutations all caught (two weak tests
  strengthened after the first pass). Cancel during a scrape still releases — tested. **Not tried live**:
  nothing calls the helper until E.9. Local api + workflow-worker were rebuilt on the new image.
- **Next:** **E.9** — wire `scrape_with_host_slot` into `JobWorkflow` (`job.py:121`) and `PipelineWorkflow`
  (`pipeline.py:341`, calls `execute_activity` directly) under `patched()`, new replay histories, scrape
  queue timer 60 s → 5 min (`steps.SCHEDULE_TO_START`, `catalog.SCHEDULE_TO_START_SECONDS`), recheck
  pipeline budgets compose; ships with E.2. Then E.1. ADR-013 §5 and BUG-023 still before F.1. Push
  `develop` (and infra) when convenient.

🧭 **E.0 DECIDED (2026-10-13, later session, docs only).** `develop` `137152a`, `40dbea9` + this closeout.
**Not pushed** (develop is ~22 docs commits ahead of `origin/develop`, all on top of the released `0b4ac9e`). No code changed.

- **Owner's ask:** explain the task-queue shape (open item 4) — what a task queue is, why it is needed, why at E.0.
  Explained with the five queues today (`workflow`, `scrape-http`, `scrape-playwright`, `llm`, `content`), then
  re-explained "lanes", "fan-out", *k* and "queue timer" in plain words on request (memory: plain-language, point 5).
- **Decided (owner), recorded in backlog E.0:**
  - **Bounded fan-out, one queue per engine** — `BatchWorkflow`/`CrawlWorkflow` keep **k = 3** (a setting) scrapes in
    flight; the rest wait in the workflow, where no timer runs.
  - **Reserved interactive/batch lanes: not now** — moving an activity to another queue is replay-safe (ADR-012).
  - **Scrape queue timer (`schedule_to_start`) 60 s → 5 min on every scrape** — *k* is per batch, so concurrent
    batches still stack (3 × 3 = 9 on 3 Playwright slots → last wait ~74 s; a single job behind them ~111 s), and the
    timer is **not retried** (`steps.py:19`). 5 min was my "e.g.", taken as the value. Next step if waits grow: a
    global per-engine cap on the limiter's lease code.
  - **Per-host limiter on every scrape** (job, pipeline, batch, crawl): **1 req/s + 2 in flight per eTLD+1, fail
    open**. Acquire/release are activities on the `workflow` queue around the scrape; a wait is a workflow timer (no
    worker slot held, no queue timer spent); slots are self-expiring Redis leases (same sorted-set Lua pattern as
    `core/rate_limit.py`). Why it matters here: all egress is **one** Singapore IP — one aggressive crawl can get it
    banned for every user.
- **New tasks:** **E.8** (eTLD+1 helper — built once, reused by E.3 — + `host_limiter` + activities; check prod
  workflow-worker has `REDIS_URL`) and **E.9** (limiter on `JobWorkflow` + `PipelineWorkflow` under `patched()`, the
  5-min timer, recheck pipeline catalog budgets compose; ships with E.2). E.1 now depends on E.9; E.3/E.5 on E.8.
  Open item 3 (C.13) struck through — it was decided 2026-10-12 but never marked.
- **Still open:** does robots.txt `Crawl-delay` tighten a host's rate (can wait until E.4). Whether changing a
  released workflow's timeout needs `patched()` — I believe not; E.9's replay test decides.
- **Next:** **E.8** — owner sketches acquire/release, or I walk through the parts first (asked, unanswered). ADR-013 §5
  and BUG-023 still before F.1. Push `develop` when convenient.

📐 **ADR-010 ACCEPTED, ADR-013 DRAFTED, BUG-023 FILED (2026-10-13, docs only).** `develop` `4723627`, `9930660`,
`74da031`, `a27bee6` + this closeout. **Not pushed.** No code changed; nothing to release.

- **Owner's ask:** explain ADR-010 plainly, then reviewed it section by section and promoted it.
- **§1 amended — `monthly_runs` now *skips* the tick, it does not park** (owner, option 1). Parking for weeks
  stacked one workflow per tick per job (10,000 scheduled jobs → 10,000 parked workflows waking on the 1st).
  Concurrency still parks (minutes); storage still fails. ⚠️ The skip record must **not** be a `job_runs` row —
  `quota_run_units` counts every row whatever its status. Accepted cost: after the reset a job runs at its *next
  tick*; a monthly cron loses that month's run.
- **Overlap policy decided: `SKIP`** (owner) + **a per-user cap on active scheduled jobs** (owner) → **ADR-013,
  Draft**. Open in its §5 before promotion: cap default (rec. 20), paused schedules don't count (rec.), catch-up
  window pinned at 365 d (rec. — `SKIP` should collapse missed ticks to one late run; **untested**, F.1 verifies on
  compose). The first draft's dismissal of `SKIP` was wrong (a parked run still executes) and is corrected.
- **§2 agreed (eTLD+1) and amended:** `tldextract` defaults verified to break it (private suffixes off →
  `alice.github.io` = `bob.github.io`; IPs → `""` = `""`; no normalisation) → three requirements. Owner agreed:
  **sitemap files pass both gates** (v1 fetches `Sitemap:` URLs blind, `sitemap.py:45` — 13d's admission check
  never covered them), redirects not followed blindly, indexes expanded with bounds; scope = **submitted** seed;
  drops logged + counted.
- **BUG-023 filed** — every quota admission site counts, then inserts later, with no per-user lock; parallel
  requests overshoot both count meters (60 parallel `POST /jobs` at 0/5 → all admitted; code reading, not
  reproduced). Low today; **must land before F.1** (parked runs re-check concurrently).
- **Next:** E.0 — its ADR-010 gate is met; the task-queue shape decision (open item 4) remains. ADR-013 §5 and
  BUG-023 before F.1. Push `develop` when convenient.

🚀 **GROUP D RELEASED + FLIPPED (2026-10-12, same session).** Owner ran `main` `28c881b..0b4ac9e` and infra `9ef396a`
(v1) then `99ed5c8` (**`JOB_LANE=v2`**). **Deployed code is `0b4ac9e`; new job runs run on Temporal in prod.** Drain gate
clean; http run `e2d6928c…` + playwright run `ee41a07f…` both `v2` `completed`, workflows COMPLETED, NATS counters
unmoved. Detail: backlog D.5 *Released*. After the build, the owner's review added: D.2's reasoning recorded; open
item 10 (jobs as a front end over pipelines → decide with Monitors); `load_job_llm` → `read_llm_settings` (4 unreleased
histories re-recorded, ADR-012 pre-release exception); the job cancel routes became a conditional UPDATE (`0b4ac9e`).
⚠️ The SPA cannot create jobs — test jobs are `curl` + an API key, run in the owner's own terminal. **LLM path also
verified in prod** (http + LLM run `fff0b755…`, playwright + LLM run `f3d28777…`, both `completed`, `llm.json` correct,
NATS LLM counter unmoved). Not tried in prod: a cancel, a webhook job, a scheduled job (compose only).
- **Session close (2026-10-12):** `develop` is **ahead of `origin/develop`** (docs on top of `0b4ac9e`; `main` holds all
  the code) — push when convenient. `tmp/` untracked, pre-existing, not mine. **Local compose runs `JOB_LANE=v1`**
  (the default; `.env` untouched) while **prod runs `v2`** — set it in compose to reproduce prod's job lane.
  Owner to delete the `d5-check` API key.
- **Next: E.0** — ~~needs ADR-010 Accepted (X.2)~~ ✅ 2026-10-13; the task-queue shape decision (open item 4; the
  crw per-host limiter / reserved lanes) remains. Open item 10 (jobs as a front end over pipelines) waits for Monitors.

🔷 **GROUP D — JOB CUTOVER BUILT (2026-10-12, later session).** `develop` `db774d0` (D.1) ·
`5e61413` (D.3) · `de91a44` (D.4) · `9bd761e` (D.3 guard) + docs. **Not pushed.** Infra `9ef396a` (`JOB_LANE=v1` on
the api Deployment) **committed locally in the infra repo, not pushed**. Detail and every call: implementation
backlog *D.1–D.4 — Built* and the D.5 runbook.

- **Owner's brief:** away for the session — *"continue building the entire D … without needing my input; if you
  need any input ask now"*. Four questions asked up front, answers: **D.2 (dedup + diff on v2) → drop for now**
  (recorded as PRD-016 R5's second named exception; `phase4-backlog.md` PRD-018 row) · **full spec**, not MVP ·
  a v2 run whose workflow cannot start → **failed + 503** · **commit to `develop`**, infra committed not pushed.
- **Calls to know when the questions come** (all reversible): the LLM step is read **by an activity after the
  scrape** (`read_llm_settings`, v1's timing and error) rather than resolved at dispatch like pipelines; cancel is row
  first, engine second, steps never aborted; a stopped run's objects are deleted **unless a ledger row holds
  them**; v1's job-lane storage wall (fail + delete) kept; `warnings` stored only without an LLM step (v1 parity —
  looks like a v1 oversight); `content_hash` still written on v2.
- **Verified:** 543 API tests, 59 contract, replay corpus 15 (5 new JobWorkflow histories); 33 mutations all
  caught. **Live on compose with `JOB_LANE=v2`** (temporary override file — `.env` untouched): http, playwright,
  LLM-fails-401, cancel-mid-render and a real scheduler tick all behaved; cleaned up through the delete paths.
- **Local stack:** api recreated back on the default `JOB_LANE=v1`; workflow worker restarted on the final code.
  Three dev-bucket objects left by mutation runs were removed by hand (no ledger rows).
- **Next — owner:** read the D code (expect questions), then **D.5** per the runbook: ff `main` + push infra
  (`git pull --rebase` there first — Flux bumps land meanwhile) → drain gate → flip `JOB_LANE=v2` → one http + one
  playwright job. Then **E.0** (needs ADR-010 Accepted — X.2).

✅ **R6 ACCEPTANCE GATE — PASS (2026-10-12).** Owner-run `r6_gate.py` against prod on `03f72f8`: job
`87bdc314-…`, pipeline `1722555a-…`. Same blocks in order, all `completed`; same schema fields (`title`, `summary`);
artifact retrievable on both lanes; payload shape equal but for the two recorded exceptions; both signatures valid.
Repeat-run cost: 1 LLM call + 2 stored objects (job lane 0 + 0). Recorded in PRD-016 R6 → *Gate result* and backlog
C.14 (now ✅). ⚠️ The run carried **BUG-022's loop**: 3 of 6 LLM attempts hit the 4096 cap (prod logs; the job lane
passed on its 3rd and last attempt). The loop investigation (same day, owner's Modal token, file deleted after) found
a general instruction stops it — **0/20 loops vs 4/10**. ✅ **Built at the owner's word (`9173837`)**: the
instruction opens the *user* turn on both providers (not a system message — some self-hosted templates 400 on one);
**verified 0/20 live** through the worker's own code against Modal (token file deleted after). ✅ **Released 2026-10-12
(`03f72f8..cf9d2fb`)**; both LLM pods serve the new prompt. **Deployed code is `cf9d2fb`.** Owner's R6 rerun on it: **PASS**,
job 6 s, repeat run 6 s, every LLM call first-attempt, none capped (PRD-016 R6 → *Gate result*). `open-bugs.md` → BUG-022. **Next: Group D — job cutover (D.1)**; the C.12 click-through is still
owed. ✅ **Secrets closed 2026-10-12:** the leaked prod API key (`scrapeflow`) is revoked — confirmed by hash; the
Modal token is rotated (secret `--force` + an app **rollover** — `modal deploy` skips a secret-only change;
`scrapeflow-modal` README `7cb360e`) and re-registered as LLM key **`6f85a1a0-55b3-4417-98f4-6732ca187ec4`**
(`modal-qwen`); the old `ef982c64…` is deleted, so the R6 test pipelines that name it now fail on run.

🚀 **C.13 BUILT + C.14 — PIPELINE LANE RELEASED (2026-10-12, same session).** `main` `6675f17..1793c60`
(owner ran the ff — the classifier refuses it). **Deployed code is `1793c60`.** Detail: backlog C.13 and C.14 notes.

- **C.13 — owner's decision after three questions** (what is C.13 · what does `patched` mean · does it cover
  worker code): **"go with patched and the replay test"**. ADR-012 (Draft). 9 recorded histories
  (`api/tests/replay/histories/`), `test_workflow_replay.py`, a `replay` job that `build-api` needs. Proven:
  unwrapped change / swapped order / non-additive contract each fail; the same change in `patched()` passes.
- **The deploy rule (ADR-012, `CLAUDE.md` Key decisions):** wrap any workflow-body change that alters its
  activity calls/timers/branches in `workflow.patched("<id>")`; `deprecate_patch` after ≈3 h, then remove;
  **activity contracts additive only**; **never regenerate a history** — add one per new behaviour; restart
  the compose workflow worker after `app/` changes. A deploy keeping the workflow worker down > 60 s: switch
  the lane off first (`PIPELINES_ENABLED=false`) — every block has a 60 s `schedule_to_start` per attempt.
- **C.14:** `PIPELINES_ENABLED` kill switch (16d — the lane's only rollback); CI replay 10 passed; four
  Deployments on `1793c60`, 0 restarts; migrations 4.4 + 4.5 applied; pollers on `workflow` / `content` /
  `llm` from the new pods; `/pipelines` 401 unauthenticated.
- ~~**Open — owner-run:** the **R6 gate**~~ ✅ **PASS 2026-10-12** (above). ~~C.12 click-through~~ ✅ owner 2026-10-12 — one gap
  (pipeline outputs lacked Preview/Download), fixed with a shared `ContentViewer`; **released `28c881b`** (owner, rollout not watched).
- GitHub reported Dependabot alerts on the push (not triaged this session) — **10 open on `main`** (4 high, 4 moderate, 2 low) as of the BUG-022 release.
- **Follow-up — LLM warm-up margin (owner, 2026-10-12):** cold starts on the Modal endpoint now take **~140–150 s**
  (Qwen3-4B on an L4), against `llm_warmup_max_wait_seconds=180` — 30–40 s spare; `CLAUDE.md` still says 90–110 s.
  Past 180 s the call raises `WarmupTimeout` (transient → one retry, so no failure). Widening it is **coupled**: the
  pipeline LLM block's `start_to_close` (400 s, `catalog.py` `LLM_EXTRACT`) must stay ≥ warm-up + request (180 s), so a
  240 s warm-up needs ≥ 420 s there (and the budget/validator follow it). Not urgent.
- ⚠️ **R6 gate attempted 2026-10-12 — first attempts, no verdict** (superseded: PASS on the rerun, above). Two runs of `r6_gate.py` both hit a **new bug, to file as
  BUG-022**: (1) the OpenAI-compatible LLM call sets **no `max_tokens`** (`llm-worker/worker/llm.py`, Anthropic has
  4096), so the 4B Qwen model under JSON-schema decoding sometimes loops and generates for minutes; (2) the
  **180 s read timeout did not fire** against Modal (one call ran ~7 min until the owner cancelled it on Modal) —
  cause not verified. Both lanes share the code; the job lane hung until cancelled, the pipeline lane retried
  (Temporal's 400 s attempt limit holds). First gate's run 1 completed in 8 s; second gate's job completed in 6 s
  and its pipeline run 1 completed on attempt 3. **Everything stopped at the owner's request:** the last running
  workflow `pipeline-run-8efa14c6-d074-4028-b2f6-42e1a9016467` was **terminated** (not cancelled — a cancel lets the
  shielded LLM step keep calling Modal) and the `llm-worker-temporal` pod restarted to drop its open request.
  ~~**Leftover:** that run's row still `running`~~ ✅ **closed by hand 2026-10-12 at the owner's word** — run `cancelled`, `extract` `failed`, `notify` `skipped`, and its pipeline `r6-gate-1791746433` (`60c31b42…`) soft-deleted; no pipeline run is `running` now. **BUG-022 filed and fixed locally the same day** (`open-bugs.md`) — ✅ **released 2026-10-12
  (`1793c60..03f72f8`, llm-worker image only; both LLM Deployments rolled out, prod pod reads cap 4096 / deadline 180 s).
  Deployed code is `03f72f8`. Next: rerun the gate.** ⚠️ The owner's prod API key was
  typed into this transcript in a `!` command — ~~revoke it~~ ✅ revoked 2026-10-12.

🔷 **C.9 → C.12 — BUILT AND COMMITTED (2026-10-11, third session).** Local, `develop`: **`5b14291`** (C.9),
**`66abdeb`** (C.10), **`88e8024`** (C.11 + BUG-009), **`c2590af`** (C.12) + the docs closeout. **Not pushed, not
released.** Detail and every call: the backlog's four *Built* notes.

- **Owner's brief:** *"im slightly behind on the schedule; so i'll let you do everything until c13; no need
  for any walkthrough"* — so **no question was posed and every design call is mine and reversible.** Expect
  questions as the owner reads; the calls to know: webhook payload (`job_id` omitted; `pipeline_id` +
  `pipeline_run_id` added; `run_id` kept = the pipeline run id; `event: pipeline.result`) — recorded in
  PRD-016 R6; the webhook secret is **optional and user-set** (jobs generate theirs); open item 2 built on
  the TL reading (the activity writes `running`/`waiting` per attempt); a cancel **interrupts an effect
  block's retry wait** (`WAIT_CANCELLATION_COMPLETED` — an attempt in flight still finishes); cancel bound =
  one attempt once the engine is told; `?block=` on the result route (added); **BUG-009 pulled in and
  fixed** (open item 7's recommendation); BUG-018 **not** ridden, but new SPA code fetches a token per request.
- **Owner asked what C.13 is** — answered: Worker Versioning vs `patched()`, the Architect decision that
  must precede C.14 (a webhook parks a run ~2.6 h; a deploy inside that window would replay old history on
  new code). **Not started.**
- **Verified:** 484 API tests, 59 contract tests; 38 mutations across C.9–C.11 (15 + 10 + 13), every one
  caught after fixing two test-selection misses and removing one redundant guard. Live on compose: webhook
  405 → `waiting` → retries 30 s / 300 s apart → row cancel; endpoint cancel mid-backoff → `cancelled` in
  0.6 s; LISTEN backend killed → reconnect in 1 s; WS stream through a cancel; result + `?block=` on real
  MinIO. C.12: `tsc -b && vite build` only — **not clicked through** (Clerk).
- ⚠️ **Found:** the **workflow worker does not hot-reload** — restart it after any `app/` change, or it runs
  stale code (it sent `cancel_requested: false` until restarted). The catalog's 60 s `schedule_to_start`
  applies to webhook attempts though ADR-009 15c leaves it unset — noted for C.13's deploy rule.
- **Local stack:** unchanged set (`api`, `workflow-worker`, the three `-temporal` workers + deps); workflow
  worker restarted on the final code.
- **Next: C.13** — Worker Versioning: decide (Architect/owner), dynamicconfig entry, deployment-version stamp
  on the four workers, deploy rule. Then C.14, the release + R6 gate.

🔷 **C.8 — CLEAN + VALIDATE BUILT AND COMMITTED (2026-10-11, second session).** Local, `develop`
**`d75c7b2`** (code) + `6cfef04` (backlog note) + this closeout. **Not pushed, not released.** Detail and
every design call: backlog C.8 *Built* note.

- **Owner calls (asked before building, all took the recommendation):** Clean = **denylist MVP** (scored
  ladder later); object **`history/{artifact_id}/clean.md`** (ADR-011, not the backlog's older
  `pipelines/{run}/{block}.md`); **`jsonschema` in the worker and the API** — closes C.3's ⚠️.
- **Shape:** `Clean`/`Validate` on a **second `Worker` in the `llm-worker-temporal` process**, queue
  `content` — no new Deployment, no infra change; the next LLM image carries it. Validate is an effect
  block: stores nothing, passes its input ref on; a failing rule is non-retryable and names every failing
  rule by index. Save-time schema meta-validation lives in `validator.py`, **not** the catalog models (they
  also parse pinned versions at the trigger).
- **Verified:** 192 LLM-worker / 432 API / 59 contract tests; 15 mutations each caught by its own test.
  Live on compose: clean+validate `completed` (result = `clean.md`); a failing guard stops the run before the
  LLM block (`extract` `skipped`, no call); JSON rules on a json scrape `completed`; bad schema → 422 at save.
- ⚠️ **Traps found:** (1) mutation passes need `PYTHONDONTWRITEBYTECODE=1` — a same-length edit restored
  within the second leaves a valid stale `.pyc`, and 8 of my first results were false catches; (2) the API
  image does **not** sync deps at `uv run` — a new API dependency needs `docker compose build api
  workflow-worker` + `up -d --no-deps --force-recreate`; (3) my live script deleted its test user before
  releasing its objects (the user cascade drops ledger rows) — 5 dev objects orphaned, removed by hand.
  Release **before** deleting the user.
- **Known simplification:** Clean drops `<title>`; today's `example.com` has no `<h1>`, so its name is in no
  part of `clean.md`. Refactor candidate (backlog note).
- **Local stack:** `api`, `workflow-worker`, `llm-worker-temporal` rebuilt and recreated `--no-deps`; the NATS
  workers stay down.
- **Next: C.9** — Webhook activity (wire contract, SSRF per attempt, four-timeout ladder, `waiting`). Revisit
  `_finish()`'s shield there: 15d wants a Webhook's backoff interruptible.

🔷 **C.4–C.7 — PRODUCTION REFACTOR BUILT AND COMMITTED (2026-10-07 → 10-11, one session).** Local,
`develop`: `e60658b` (MVP code) + `1700e69` (MVP docs) + `4b230a3` (safety net) + **`7f3b1d5`
(refactor)** + this closeout. **Not pushed, not released.** Detail and every design call: backlog
*C.4–C.7 — production refactor* note (after the MVP note).

- **Owner calls:** safety net — unexpected exceptions labelled `internal error: <Type>: …`, and
  `NondeterminismError` left to the workflow task (test proves it). Then "build everything at once …
  do not commit" while AFK, so **the refactor's design calls are mine and reversible**. 2026-10-11:
  **"skip this review for now; whenever possible i'll read the code and ask … finish up to c7 and
  close this session"** → committed without the owner's code review. Expect questions as the owner reads.
- **Calls to know when the questions come:** block secrets stored per block as Fernet ciphertext
  (`"secrets"` map, config field `null`; GET lists names only; a kept block that omits a field keeps
  it); `on_storage_wall` folded into `record_storage`'s `{used, limit}` return; a Temporal cancel
  never aborts the running block (`_finish()` = `asyncio.shield` + re-await) — **revisit at C.9**, 15d
  wants a Webhook's backoff interruptible; `storage_headroom_bytes` = 50 MiB; pipeline limit → 429;
  unreadable stored definition → 422, no run; an unchanged definition on PATCH saves no version.
- **Concepts walked through:** why Temporal retries a failed workflow *task* forever (deterministic
  code + same history = same error; it waits for a deploy) and why no Temporal knob
  (`retry_policy`, `execution_timeout`, `failure_exception_types`) can replace an in-body net — each
  ends the workflow without running the mirror, so `pipeline_runs` stays `running`.
- ⚠️ **Test traps found:** a failing workflow task retries in **real** time (time-skipping cannot
  skip it) — bound such tests with a short `execution_timeout`; and the workflow's
  `execution_timeout` **caps every activity timeout**, so a short default hides the catalog values.
  Patching `socket.getaddrinfo` for SSRF breaks the DB driver — patch `app.core.security.socket`.
- **Verified:** 52 pipeline tests, 15 mutations each caught, **423 API tests**, 51 contract tests.
  Live on compose (2026-10-11, after the owner freed disk — on 10-07 the host disk was full and MinIO
  refused writes): scrape-only `completed`; scrape → LLM (fake key) `failed` at `extract` with 401;
  version-pinned re-run; ledger rows charged, counter = sum; cleanup released all three.
- **Local stack:** brought back up selectively (`api`, `workflow-worker`, `http-worker-temporal`,
  `llm-worker-temporal` + deps) — **not** a bare `up -d`, which would start the NATS workers on the
  ~1.69 M-message dev stream. `playwright-worker-temporal` needed `--force-recreate` (B.8's stale X lock).
- **Next: C.8** — Clean + Validate activities (LLM worker image, `content` queue). C.7 part 3 (old
  config shapes) waits for the first `V2` config.

🔷 **C.4–C.7 — MVP SLICE BUILT END TO END (2026-10-05 → 10-07, one session).** Local, `develop`,
**uncommitted** (owner: "do not commit yet" — read first). Not pushed, not released. Owner chose
**MVP mode**: a thin slice through C.4–C.7 first, refactor to the full specs next. Detail: backlog
*C.4–C.7 — MVP slice* note (between C.7 and C.8).

- **Works locally:** `POST/GET /pipelines`, `POST /pipelines/{id}/runs` → `PipelineWorkflow` →
  Scrape (Go) / LLMExtract (llm-worker) → mirror activities → `GET /pipelines/{id}/runs/{run_id}`.
  Live on compose: scrape-only `completed`; scrape → LLM with a fake key `failed` at `extract` (401).
- **Owner calls:** secret fields refused in the MVP (422); LLM key resolved at trigger, ciphertext in
  the workflow input (**open item 9 answered**); lazy Temporal client; failed run → pending blocks
  `skipped`. **Backlog additions:** C.4 — optional `version` on the run trigger (run two versions side
  by side; built with `PATCH`); C.7 — typed stored definitions + safety net (a `KeyError` in a
  workflow body fails the workflow *task*, retried forever — **verified** on the test server: the
  workflow stayed `RUNNING`).
- ⚠️ **Correction made mid-session:** I said the scrape workers check SSRF — **they don't**; the API
  is the only check. `create_run` checks every scrape URL and LLM `base_url`.
- **Concepts walked through** (owner learning): commit-before-start, `REJECT_DUPLICATE`, the
  mirror (why an activity, why the workflow queue), `start_workflow` vs `execute_workflow`, why
  `steps.py` is workflow code not an activity, the alias in the latest-version subquery, flush vs
  commit for the 409, multi-entity `select` → row tuples, run status vs block status.
- **393 API tests.** Compose `workflow-worker` restarted on the new code.
- **Next session: production refactor of C.4–C.7** to their full backlog specs (the MVP note's
  *Deferred* list + the two additions above), then commit. Build order is the owner's call.

🔷 **C.3 — BLOCK CATALOG + SAVE-TIME VALIDATOR (built 2026-10-02, walked through 2026-10-05).** Local,
`develop` **`9fc7198`** (code) + this closeout — built uncommitted while the owner was AFK, committed on "do the commit as two". Not pushed, not released. Detail and every
design call in the backlog's C.3 *Built* note.

- **Built:** `api/app/pipelines/catalog.py` (five `BlockType`s: versioned Pydantic configs, reference types
  `page:html|markdown|json` / `extraction`, `kind`, `bindable_fields`, `secret_fields`, `check_input`,
  `Timing` → per-block budget) + `validator.py` (`validate()` → normalized definition or every problem,
  each naming its block). Three settings; jobs' actions check extracted to `validate_page_actions()`.
- **Verified:** 60 tests, 13 mutations each caught by its own tests, **371 API tests**.
- **Owner feedback (memory saved):** (1) build a **working MVP end to end first**, then refactor to
  prod-ready — C.3 was built hardened before anything used it and was hard to follow; (2) when building,
  always give the **illustrated API call → rows → workflow → activities walkthrough** — that is what made
  C.3 make sense.
- ⚠️ **Open item 9 (backlog):** the LLM block's encrypted key has no route into the workflow — decide at
  C.5/C.7. For C.4: encrypt Scrape's `secret_fields`; key ownership + SSRF checks are C.4's.
- **Next: C.4** — Pipelines CRUD + versioning. Per the MVP rule, consider a thin C.7 slice (R6 recipe
  through the real workers) early so the remaining Group C pieces have something to plug into.

🔷 **C.2 — PIPELINE LANE ON THE THREE METERS (2026-10-01, second session).** Local, `develop`
**`b5d0f94`** (code) + this closeout, pushed to `origin/develop`; **not released** (`main` unchanged at `6675f17`).
Owner: "build this", then "close out c2 and commit". Detail in the backlog's C.2 *Built* note.

- **Owner calls (asked before building):** (a) **own revision** — migration 4.5 `9db1dcda44f7`, not
  folded into 4.4; (b) **a run holds a slot only if the run is `running` AND ≥1 block is `running`** —
  narrower than 15a's literal wording, so a block stranded `running` by a failed mirror write cannot
  pin a slot.
- **Built:** both views dropped and recreated with a `pipeline` arm (v1 arms byte-identical, diffed via
  `pg_get_viewdef`); `storage_objects.pipeline_run_block_id` + widened one-producer CHECK;
  `idx_pipeline_runs_user_id_running`; ledger `record_object(pipeline_run_block_id=…)` +
  `release_pipeline_run_objects`. Downgrade restores 4.2 exactly and fails while pipeline ledger rows exist.
- **Verified:** round trip, `alembic check` (dedup false positive only), 8 new tests each
  mutation-checked against its own wrong schema, **311 API tests**. Local dev DB is at `9db1dcda44f7`.
- Reconcile script needs no change (matches rows before attributing). `CLAUDE.md` view-binding column
  list now includes the pipeline columns.
- **Next: C.3** — block catalog, per-type config schemas, save-time validator (`api/app/pipelines/`).

🔷 **C.1 — PIPELINE SCHEMA BUILT; GROUP C OPENS (2026-10-01).** Local, `develop` **`9bdb3a5`**,
pushed to `origin/develop`; **not released** (`main` unchanged at `6675f17`). Mostly a concepts
session at the owner's request ("understanding the temporal way of building software").

- **Explained:** what a pipeline is (a user's saved recipe of blocks; `PipelineWorkflow` is an
  interpreter of a definition passed as its input), and that Group C is where the API → Temporal →
  Postgres bridge is first built end to end (C.5 client + trigger, C.6 mirror/ledger activities,
  C.11 notify) — Group D reuses it for `/jobs` as a fixed `JobWorkflow`, not as pipelines. Then all
  four C.1 tables; then failed-run artifacts (kept and charged, reachable per block) and the four
  retry layers (replay → activity `RetryPolicy` → run `failed`, no workflow retry → a user re-run is
  a new run from block 1, no resume in layer A).
- **Owner calls:** (a) `pipeline_runs.error` added, always set on `failed` (`"<block_id>: …"` when a
  block caused it); (b) `result_path` NULL unless `completed`; indexes delegated. Full record:
  backlog C.1 *Built* note.
- ⚠️ **I asserted a RESTRICT-vs-NO ACTION trap and it was wrong** — tested on dev Postgres 16 before
  building: identical, multi-path user cascade succeeds both ways. The FK explanation then had to be
  redone from scratch (owner: "you've mixed up everything") — one concept, each FK one row, then the
  four real deletes, then the race. Memory updated.
- **Built:** `api/app/models/pipeline.py` + migration 4.4 `cff9ec8fedbe`; round trip clean,
  `alembic check` = dedup false positive only, constraint behaviour tested in a rolled-back
  transaction, 303 API tests. Local dev DB is at `cff9ec8fedbe`.
- **Next: C.2** — both quota views + `storage_objects.pipeline_run_block_id`. My suggestion (not
  yet answered): its own revision, not folded into 4.4 — hand-written view SQL beside an
  autogenerated file is harder to review.

🔷 **B.9 — PLAYWRIGHT PORT RELEASED; GROUP B COMPLETE (2026-09-30, fourth session).** Owner: "yes
finish out with b9". `main` ff `1717032..a11cce6` (api + playwright-worker built, no migration);
infra rebased over Flux's two bumps, new manifest's tag hand-set → **`9ebb305`** (the classifier
allowed the push). `scrapeflow-playwright-worker-temporal` polls `scrape-playwright` in prod beside
the NATS worker (poller listed by `task-queue describe`). Detail in the backlog's B.9 *Done* note.

- **Owner calls this session:** graceful shutdown **630 s** / grace **660 s** (delegated to me —
  covers `timeout_seconds` 300 × 2 + upload; actions are uncapped, so nothing covers every job).
  Resources copied from the NATS Deployment as-is (CPU limits 191 → 216 %).
- **Prod `pip freeze` vs `playwright-worker/uv.lock`:** identical but `cryptography` 50.0.1 → 50.0.2
  and the Temporal additions; `patchright` 1.63.0 both. ⚠️ **The Chrome binary is not locked**
  (`patchright install chrome` = current stable at build). **Chrome 154.0.8037.92** in both pods
  after this release — first recorded value.
- ✅ **BUG-020 CLOSED** — owner's prod `probe_llm.py` with a fake key → `401 … API key is invalid.`
- **Probe:** `scripts/probe_scrape.py --engine http|playwright` (`a11cce6`).
- ✅ **B.9's gate passed** (owner ran it): v1 Playwright job and `probe_scrape --engine playwright`
  both `18f1a13f59dcc2ad` (12,747 B — example.com's script wraps each letter in a `<span>`; headed
  Chrome is byte-stable on it). A first v1 try was submitted as `http` by mistake (owner) — ignore it.
- ✅ **PyJWT RELEASED** — `main` ff `a11cce6..6675f17` (api image only; Flux `17a842b`, no infra
  change). Prod API pod runs **PyJWT 2.15.1**, `/health` 200, no error lines; all 10 alerts now
  `fixed`. Only **#119** (DOMPurify, low, `frontend/`, fixed in 3.4.16) is open — not touched.
  Dependabot now graphs `uv` on `/llm-worker` and `/playwright-worker` (BUG-006 note added).
- 🟡 *(Detail)* **10 Dependabot alerts on `api/uv.lock` — PyJWT 2.13.0 (1 critical, 5 high), published
  2026-09-30, fixed in 2.14.0.** Transitive via `clerk-backend-api` (JWKS → `RSAAlgorithm.from_jwk` →
  `jwt.decode(algorithms=['RS256'])`). Owner: "fix the pyjwt alerts" → `uv lock --upgrade-package
  pyjwt` → **2.15.1**, nothing else moved (`api: pyjwt …` commit). ⚠️ **Every API test mocks
  `authenticate_request`**, so the suite never runs PyJWT — verified instead by Clerk's real
  `verify_token` with a local RSA key and a stubbed `_fetch_jwks`: valid RS256 accepted; wrong key,
  expired, wrong `azp`, tampered payload, HS256-with-public-PEM and `alg: none` all rejected. 303 API
  + 51 contract tests. **Alerts close and prod is fixed only on a `main` release (api image).**
- Local: compose `playwright-worker-temporal` rebuilt (logs `graceful_shutdown_s=630.0`);
  `workflow-worker` restarted to load the new probe.
- **Next: Group C — C.1 (pipeline schema)** — owner: "we'll start c tomorrow".

🔷 **B.8 — PLAYWRIGHT `Scrape` ACTIVITY BUILT (2026-09-30, third session).** Local, committed on
`develop` as **`c405124`**, **not pushed, not released — B.9 ships it.** The owner wrote the activity's
first steps (robots) with Q&A, then "build activity.py", "mimic go; extract it", "build all". Detail
in the backlog's B.8 *Built* note. Notes:

- **Render pipeline now shared, as Go's `internal/scrape`:** `playwright-worker/worker/scrape.py`
  (`render()`, `decrypt_credentials()`, `BlockedPage`). `worker.py` (NATS) and `activity.py`
  (Temporal) keep only robots, transport and failure handling. A fix to the render goes in one
  place now. Three small NATS behaviour changes from the move (backlog note).
- **Error types:** `RobotsDisallowed`, `Blocked` (`blocked:<vendor>`), `ScrapeFailed` — all
  non-retryable — and `StorageTransient`. Robots sits above the `try`; decryption inside it.
- **`entrypoint.sh` unchanged** — both modes exec `worker.main`, which branches on `WORKER_MODE`.
  New `tests/test_entrypoint.py` pins the `exec python` / no-`xvfb-run` contract.
- **Lockfile** (`playwright-worker/uv.lock`, install-from-lock in the Dockerfile) — BUG-013 now has
  **two** manifests left unlocked (`coordinator/`, `mcp/`).
- **202 worker + 51 contract tests**, mutation-checked; compose `playwright-worker-temporal` is
  **running** and scraped example.com through `scrape-playwright` end to end.
- ⚠️ **Owner items before B.9:** (1) `playwright_graceful_shutdown_seconds = 150` is a placeholder —
  covers a default job, not the 300 s maximum; B.9's `terminationGracePeriodSeconds` must exceed the
  final value. (2) Compare prod's resolved versions against the lock (the classifier refused my
  read): `kubectl -n scrapeflow exec deploy/scrapeflow-playwright-worker -- /opt/venv/bin/pip
  freeze` — the lock has `patchright` 1.63.0; a jump changes the stealth layer.
- ⚠️ **Found, pre-existing, not fixed:** restarting a *stopped* compose playwright container fails —
  stale `/tmp/.X99-lock` → Xvfb refuses → Chrome `Missing X server`. Local only (prod mounts no
  `/tmp` volume). Use `up -d --force-recreate`. One-line entrypoint fix in the backlog note; the
  entrypoint was kept exactly as B.8 asked.
- **Next: B.9** — `app/playwright-worker-temporal.yaml` (copy the NATS one; hand-set the tag), the
  release, and B.4's probe with a queue argument on `scrape-playwright`.

🔷 **B.7 — LLM PORT RELEASED (2026-09-30, second session).** Owner: "okay do b7". `main` ff
`ef68942..1717032` (api + llm-worker built); infra rebased over Flux's two bumps (⚠️ `1807870`
conflicted with the api tag bump — kept both → `bbc101a`), new manifest's tag hand-set → `3179f48`;
**the classifier refused the infra push again — the owner pushed.** `scrapeflow-llm-worker-temporal`
polls `llm` in prod beside the unchanged NATS worker (poller listed by `task-queue describe`);
workflow worker's PID 1 = `/app/.venv/bin/python`. Detail in the backlog's B.7 *Done* note. Notes:

- **BUG-020 half-verified:** the NATS pod runs `anthropic` 1.9.0 with the fixed `llm.py`. **Open —
  the owner runs the prod probe** (fake Anthropic key → expect `LLMFailed … 401`, not `TypeError`):
  `kubectl -n scrapeflow exec -it deploy/scrapeflow-api -c api -- /app/.venv/bin/python -m
  scripts.probe_llm https://example.com --provider anthropic --model claude-haiku-4-5-20251001`.
  Close BUG-020 on its 401.
- Node CPU limits 185 % → ~191 % with the new pod (500m).
- The new worker logs `temporal_worker_started` ~7 s after `minio_connected` (500m CPU) — normal.
- **Next: B.8** — the Playwright `Scrape` activity on `scrape-playwright` (lockfile, bot wall raises
  non-retryable, entrypoint contract preserved exactly).

🔷 **B.6 — LLM `LLMExtract` ACTIVITY BUILT (2026-09-30). BUG-020 found and fixed on the way.**
Local only, committed on `develop` (`f2738fb` BUG-020, `fa43db2` B.6), **not pushed, not released —
owner: ship with B.7, no hotfix.** Mentoring first (design + how it mirrors NATS, five open questions
in plain terms), then owner: "agree on all your recommendations" → recorded as B.6 *Owner calls*, then
"build 1-5", then "do step 6". Detail in the backlog's B.6 *Built* note. Notes:

- **Owner calls (all recorded in B.6):** capped majors (`anthropic <2`, `openai <4`) + `uv.lock`;
  coarse error types `LLMFailed` / `LLMTransient` / `StorageTransient`; graceful shutdown ~400 s
  (B.7: `terminationGracePeriodSeconds` ~420 s); C.7 copies the NATS retry numbers (5 s / ×2 / 60 s /
  3 — written into C.7); decode failure accepted as retryable (confirmed in the SDK source + a test).
- 🔴 **BUG-020 — every `provider=anthropic` job fails in prod.** `anthropic` ≥ 1.4 (prod: 1.9.0,
  read in the pod) rejects the `httpx.Timeout` `llm.py` passed. Found by the fake-key probe run.
  Fixed: each SDK's own `Timeout` + real-client tests. **B.7's release carries it; its after-release
  check is in BUG-020 and B.7.** The prod pod's logs (since 09-29 17:44) show no LLM jobs.
- ⚠️ **PID 1 ignores a SIGTERM it has no handler for.** The llm-worker's imports take ~3.9 s, so an
  early SIGTERM stalled until the stop timeout (reproduced; in prod that is ~420 s). Fixed in
  `main.py` (handler before imports) + `temporal_main.py` (before connecting). **The api's
  `worker_main.py` (in prod) had it too — ✅ fixed (owner: "also fix the kill bug for api").** There
  the window was mostly **`uv run` as PID 1** ignoring SIGTERM during its own startup (~21 s in
  prod). Command now `/app/.venv/bin/python -m app.workflows.worker_main` — compose + **infra
  `1807870`, committed, NOT pushed** (push it at B.7) — plus the two handlers. Verified on the
  production-target image as `appuser`. ⚠️ The API Deployment still runs `uv run uvicorn` — same uv
  window; **filed as BUG-021, owner's call: fix later.**
- **New operator tool: `scripts/probe_llm.py`** (`LLMProbeWorkflow`: Scrape → LLMExtract). Key via
  `PROBE_LLM_API_KEY` or a prompt; prints the extraction; the **script** (not the workflow) deletes
  by prefix. Prod form needs `kubectl exec -it`. It is B.7's release check.
- **Cause chain across Temporal:** `ActivityError.cause` = our labelled `ApplicationError`; one level
  deeper = the original exception, also an `ApplicationError` typed by class name (C.7 note added).
- Local: compose `llm-worker-temporal` is **running**; the NATS `llm-worker` is not (the dev stream
  still holds ~1.69 M messages — do not start it). The llm-worker suite now downloads the Temporal
  test server on first use (~10 s).
- ~~`PYTHONUNBUFFERED=1` on the llm-worker image~~ — **withdrawn**: structlog flushes every line; the
  lines "lost" in the first smoke run were never written (the ignored SIGTERM). **Open instead:**
  `llm.py` logs via unconfigured stdlib `logging`, so the cold-start *"warm after"* INFO line is never
  printed and the truncation WARNING is unformatted — ✅ **switched to structlog the same day**
  (`llm_endpoint_warm`, `content_truncated`; verified on the stub). Ships with B.7.
- **Also this session, after the first close:** `llm.py` → structlog (`dc086a0` — the cold-start
  `llm_endpoint_warm` line was being dropped by unconfigured stdlib `logging`; the
  `PYTHONUNBUFFERED` idea was withdrawn, structlog already flushes); the **workflow worker's**
  early-SIGTERM stall fixed (`63e7fbe` + infra `1807870`); **BUG-021** filed for the API's own
  `uv run uvicorn` (owner: fix later). Owner confirmed: nothing in the Temporal path touches the
  app DB yet — activities use MinIO only; the first DB activities are C.6.
- **B.7 release ships:** api image (`LLMProbeWorkflow`, `worker_main.py`, contracts constants) +
  llm-worker image (B.6, BUG-020, structlog) — `paths-filter` builds those two. Infra: the new
  `app/llm-worker-temporal.yaml` + `1807870`. **Order (A.8's):** push `develop`, ff `main` → wait
  for Flux's tag-bump commit → `git pull --rebase` in the infra repo → **hand-set the new manifest's
  tag** to the new llm-worker image (the old image has no `WORKER_MODE`) → push infra → verify:
  `rollout status` on both llm-worker Deployments + workflow-worker; `/proc/1/cmdline` of the
  workflow-worker = venv python; NATS consumer `python-llm-worker` unchanged; BUG-020's check
  (`anthropic` 1.9.0 in the pod, fake-key `probe_llm.py` → 401 not `TypeError`) — the owner runs
  the prod probe (needs `kubectl exec -it`).
- **Next: B.7** — `app/llm-worker-temporal.yaml` (NATS env out, `LLM_REQUEST_TIMEOUT_SECONDS=180`,
  grace ~420 s), push infra `1807870` with it, then the release (ff `main` — also ships BUG-020), then the BUG-020 check and a
  prod `probe_llm.py` run.

🔷 **B.3 + B.4 + B.5 — GO PORT RELEASED (2026-09-29, fourth session).** `main` ff `ce614d8..ef68942`
(api, http-worker, playwright-worker, llm-worker built; no migration); B.3's manifest rebased, tag
hand-set, pushed as infra **`e70fbe9`**. `scrapeflow-http-worker-temporal` polls `scrape-http` in prod
beside the unchanged NATS worker; nothing routes to it yet. **B.4 gate passed:** `example.com` →
`a6cdea39c93062d1` on v1 and on the probe. Detail in the backlog's B.3/B.4/B.5 notes. Notes:

- ✅ **The workflow worker's SIGTERM drain is verified in prod** (A.8's open item) — old pod logged
  `stopping` → `stopped` through the rollout.
- ⚠️ **Gate URLs must be stable:** `govindappa.com` differs on every fetch (Cloudflare's injected
  `__CF$cv$params` ray/timestamp) — its v1 ≠ probe mismatch was the page, not the paths. Fetch a
  candidate twice before using it; match `output_format` on both sides.
- **The owner runs the prod probe** — `kubectl exec … -m scripts.probe_scrape` writes (then deletes)
  a MinIO object and the auto-mode classifier refuses it; reading prod DB rows needed the owner too.
- **Owner: activity name `Scrape` is reused for Playwright** on `scrape-playwright` (B.8 renamed from
  `PlaywrightScrape`; B.9 notes the probe needs a queue argument).
- **Next: B.6** — the LLM worker's `LLMExtract` activity (add a lockfile — BUG-013).

🔷 **B.2 — GO `Scrape` ACTIVITY BUILT (2026-09-29, third session).** Local only, not released.
One binary, `WORKER_MODE=nats|temporal` (default `nats`); `internal/scrape` = the shared pipeline +
classifier; `internal/activity/scrape.go` = the activity on `scrape-http`, name `Scrape`; compose
`http-worker-temporal` running. Decisions in the backlog's B.2 *Built* note. Notes:

- ⚠️ **Temporal Go SDK v1.49 needs Go 1.26** — Dockerfile builder bumped to `golang:1.26-alpine`.
- ⚠️ **The dev NATS stream holds ~1.69 M unprocessed messages and the compose `http-worker` is not
  running** (pre-existing — test runs publish to dev NATS). Starting any NATS-mode worker drains it.
- **Smoke-testing a Go activity from Python:** a throwaway workflow in the api container
  (`UnsandboxedWorkflowRunner`, own task queue) calling `execute_activity("Scrape", …,
  task_queue="scrape-http", result_type=ScrapeOutput)` — delete the object it writes afterwards.
- pre-commit's `golangci-lint` is still scoped to `^worker/` (never runs); `golangci-lint run` by
  hand finds two pre-existing errcheck hits in `worker_robots_test.go`.
- **Next: B.3** — the k8s Deployment `app/http-worker-temporal.yaml`; mind the tag ordering above.

🔷 **B.1 — ACTIVITY CONTRACTS BUILT (2026-09-29, third session). Group B opens.** Local only;
nothing calls them until B.2. `api/app/workflows/activities/contracts.py` (`ScrapeInput/Output`,
`LLMInput/Output`, `StoredObject`), a twin in each worker, `contracts/test_activity_contract.py` +
`contracts/fixtures/activity/`, and `pydantic_data_converter` on `client.connect()`. Decisions in
the backlog's B.1 *Built* note — Pydantic (owner), `engine` dropped (owner), failures raised not
returned, `size` per object, `content_hash` pinned to 16 hex. Notes:

- **D.3 corrected** (backlog): `JobWorkflow` must mirror `running` and `processing`, not only
  `completed` — the scrape worker no longer reports `running`, the workflow does via C.6's mirror
  activity; `running` now means *scheduled*, so the scrape call needs a `schedule_to_start_timeout`.
  And `dispatch.py`'s builders cannot produce `ScrapeInput` — D.3 adds one per lane.
- **Owner: no rationale docstrings in code** — terse trap comments only; decisions go in the backlog.
- ⚠️ The pre-commit `golangci-lint` hook is scoped to `files: ^worker/`, which does not exist — Go
  lint has never run in pre-commit. One-line fix (`^http-worker/`), not made.
- **Next: B.2** — the Go `Scrape` activity + `WORKER_MODE` flag; call `ScrapeInput.Validate()` first.

🔷 **A.8 — ENGINE UP RELEASED (2026-09-29, second session). Group A is complete; Temporal runs in
prod and `HelloWorkflow` completed there.** Owner: "go do prod deploy; this and k8s repo". `develop`
pushed, `main` ff `421cbfe..ce614d8` (24 commits, `api` the only image built, no migration). Flux
bumped the api tag (infra `8a5a729`), API `Recreate` green, `/health` 200, all five loops started.
A.6 rebased over the bump, **its tag hand-set to the new image before pushing** (the rebased file
still pinned `421cbfe` → a crash-loop until the next automation pass), pushed as infra **`ddde657`**
(the classifier allowed it). Worker pod Running, 0 restarts; one-off admin-tools pod → pollers listed,
`HelloWorkflow` `a8-engine-up-proof` → **COMPLETED, "Hello, production", 140 ms**. Full record in the
backlog's A.8 *Done* note. Notes:

- **Capacity** before → after: CPU requests 30 → 31 %, **limits 176 → 179 %**; memory limits 59 →
  60 %. §2d warning written beside the numbers: throttling on the history service looks like a
  workflow bug.
- **No backups exist for either Postgres** (Temporal's or the app's) — nothing in the infra repo.
  ⏸ **Owner's call: deferred until after the Temporal migration** ("the data is mostly junk as of
  now") — a `phase4-backlog.md` §4 row; revisit before the data stops being junk.
- The worker logs `started` ~21 s after `uv run`'s project build (250m CPU limit) — not a problem
  now, worth knowing when reading rollout timings.
- **A.8 review (same session) — found and recorded:** (1) 🔴 **C.5 never said the API Deployment
  needs `TEMPORAL_ADDRESS`/`TEMPORAL_NAMESPACE`** — the default is `localhost:7233`, so every prod
  trigger would fail to connect. **Owner: do it in Group A → new task A.9** — `app/api.yaml` gains
  the two env vars, infra `7ae6a9b`, **pushed and verified in prod** (API restarted cleanly; `connect()`
  from inside the API pod reached the server). Local needed nothing (`.env`); `connect()` from the compose api verified. C.5 step 6 keeps
  only the lazy-vs-eager decision.
  (2) Stale "next is engine up" lines in `phase4-backlog.md`, `temporal-full-migration.md`, this
  file's git block and the release-policy memory (which also said engine up needed no app release —
  it did). (3) No backup for the **app** Postgres either — both deferred (above).
  ⚠️ **Not yet verified in prod: the worker's SIGTERM drain under k8s** (verified locally with `uv`
  as PID 1). The next api release restarts it — `kubectl logs -f` the old pod through the rollout
  for `Workflow worker stopping` → `stopped`.
- **Next: B.1** — activity contracts (input/output types + the `contracts/` arm). Group B is the
  *worker port* §16 step: additive, nothing routes to it yet.

🔷 *(Superseded by A.8 above — pushed as `ddde657`.)* **A.6 was built and committed, NOT pushed (2026-09-29, second session) — held for A.8 by the
owner's call ("do A6 complete and dont push until A8").** Infra `a81b81c` on the infra repo's `main`,
1 ahead of `origin/main`: `app/workflow-worker.yaml` (Deployment `scrapeflow-workflow-worker`, api
image, `uv run python -m app.workflows.worker_main`, `RollingUpdate`, grace 30 s, `wait-for-temporal`
init container, 50m/128Mi → 250m/256Mi) + kustomization line + README *Workflow worker* section.
`kubectl apply --dry-run=server` clean. Notes:

- ⚠️ **Why it waits:** the manifest pins today's api tag (`421cbfe`), which has no `temporalio` and
  no `app/workflows/` — pushed now, the pod crash-loops on import. **A.8 order: push `develop`, ff
  `main` → wait for the new api image and Flux's tag-bump commit in the infra repo → rebase
  `a81b81c` over it → push infra → verify.**
- **No new `ImagePolicy`** — the `scrapeflow-api-policy` setter marker on the container is enough
  (the cleanup CronJob's precedent). The backlog's "add an ImagePolicy entry" was over-specified.
- **Both Fernet keys are in the env** — `app.settings` will not import without them (BUG-019's trap).
- **Verified locally on the production-target image** (the compose worker uses the `test` target, so
  it proved nothing about `appuser` or the prod stage): only the manifest's env → `Workflow worker
  started`; `HelloWorkflow` → `COMPLETED` with the compose worker stopped; SIGTERM → exit 0 in
  0.34 s. `uv run` builds the project into the venv on each start, same as the API CMD. The compose
  `workflow-worker` was restarted afterwards and is running.
- **Next: A.8** — the engine-up release (read its corrected text: admin-tools pod for the CLI; the
  A.6 push order above; capacity numbers; the backup owner item).

🔷 **A.5 is done, and A.7 with it (2026-09-26 → 09-29, one session) — the workflow worker exists
locally and `HelloWorkflow` has run on the compose server.** Local only; A.6 is its k8s half.
Built one checklist step at a time at the owner's direction, with the owner learning Temporal as it
went (the session spent as long on *what a workflow / worker / task queue / activity is* as on
code). Six commits on `develop`, **not pushed**: `9a365d0` (dep + settings + queue constant),
`831b22f` (client), `3eea07f` (`HelloWorkflow`), `a179e7c` (worker entrypoint), `c1ba298` (tests +
compose service), `147f3fb` (backlog). 283 API tests green (281 → 283). What exists:
`api/app/workflows/` — `queues.py` (`WORKFLOW_QUEUE = "workflow"`), `client.py` (`connect()`),
`hello.py`, `worker_main.py` (SIGTERM/SIGINT → 20 s drain, three log lines); compose
`workflow-worker` (`stop_grace_period: 30s`, no hot reload). Owner calls taken — all recorded in the
backlog's A.5 *Built* note:

- **Queues are named after the worker pool** — short, hyphenated, no prefix; all workflows share
  `workflow`. Later: `scrape-http`, `scrape-playwright`, `llm`, `content`.
- **Every activity call states `task_queue=` and a `RetryPolicy`** (Hello: `maximum_attempts=3`,
  arbitrary) — Temporal's default is unlimited retries. **Dataclass input per workflow and activity.**
- **`graceful_shutdown_timeout=20s`** (SDK default 0 cancels in-flight activities at once).
- **Not in the FastAPI lifespan yet** — the API gets a stored client at C.5, where lazy vs eager
  connect is still to decide (eager = a Temporal outage stops the whole API from starting).

Found in the build:

- ⚠️ **Bare `python` in the api image has no packages** (system interpreter; the deps are in
  `/app/.venv`) — BUG-019's trap again. **A.6's command in the backlog was `[python, -m, …]` and
  would have crash-looped** — corrected to `uv run python -m app.workflows.worker_main`. Earlier in
  this session I had also "corrected" the backlog's `uv run pytest` to `python -m pytest`; that was
  wrong and withdrawn — API tests are `docker compose exec api uv run pytest`.
- **`uv` as PID 1 forwards SIGTERM** — `docker compose stop` → exit 0 in 0.38 s. This is what k8s
  will do. **A.8's "start Hello from inside the workflow-worker pod" cannot work** (no `temporal` CLI
  in the api image) — corrected to a one-off admin-tools pod.
- **Time-skipping test server = an 81 MB binary downloaded on first use** into the container's
  `/tmp` (~13 s first run, ~1 s after, re-downloaded on container recreate). A separate in-memory
  server in the `default` namespace — tests never touch the compose Temporal. Retry test
  mutation-checked; 15 s of backoff ran in 0.2 s.
- Starting a workflow by hand: `docker compose run --rm --no-deps --entrypoint temporal
  temporal-namespace workflow execute --type HelloWorkflow --task-queue workflow --input
  '{"name": "…"}'` (borrows the admin-tools image and network). `hello-step8` is in the local UI.
- The local `workflow-worker` was left **running** in the dev stack.
- **Next: A.6** — the workflow-worker Deployment in the infra repo (read the corrected A.6 text
  first: `uv run`, ≥ 30 s grace period, app-DB + MinIO credentials, an `ImagePolicy` entry).

🔷 **A.4 is done on both halves (2026-09-25, second session) — Temporal Web UI, ClusterIP only.**
Owner: "code up both and commit and push; this to dev and k8s to prod". Local: `temporal-ui` in
compose (`temporalio/ui:${TEMPORAL_UI_VERSION:-2.54.1}`, `localhost:8080`). Prod: infra
`infrastructure/temporal-ui.yaml` (Deployment + ClusterIP `scrapeflow-temporal-ui:8080`, `/healthz`
probes, no Ingress) + kustomization line + README section and DNS row, infra `cd7b36c` — **the
infra push was allowed this time**. Flux applied it; rollout green; through a port-forward:
`/healthz` OK, namespace `scrapeflow` `REGISTERED` at 2592000 s (30 d), server 1.31.0; no real
error lines. Notes:

- **The UI is its own version line** (2.x) — not bumped with `TEMPORAL_VERSION`; separate compose var.
- **Service is `scrapeflow-temporal-ui`**, not the backlog's `temporal-ui` — namespace prefix convention.
  Port-forward: `kubectl -n scrapeflow port-forward svc/scrapeflow-temporal-ui 8081:8080` — **8081**,
  because the local compose UI holds 8080 (the owner hit the clash; the first README said 8080).
- **The forwarded port does not matter.** `TEMPORAL_CORS_ORIGINS=http://localhost:8080` is set on both
  halves but is not a gate for the UI's own pages: a terminate call carrying `Origin:
  http://localhost:8081` reached Temporal (404 *workflow not found*), and the same call without the
  CSRF token got 400 — the CSRF token is the gate. My first write-up said "keep 8080"; it was untested
  and wrong. Owner verified the prod UI in a browser on 8081: `scrapeflow`, 0 workflows, 2.54.1.
- **Next: A.5** — workflow-worker scaffold in `api/` + `HelloWorkflow` (first application code of Phase 4's build).

🔷 **A.3 is done on both halves (2026-09-25) — namespace `scrapeflow` registered, retention 30 d,
local and prod.** Owner's "build on both, don't commit", then "push and verify". Local:
`docker/temporal/create-namespace.sh` (canonical) + `temporal-namespace` one-shot in compose
(app commit on `develop`). Prod: infra `app/temporal-init-job.yaml` — ConfigMap (byte-identical
copy, `diff`-verified) + Job `scrapeflow-temporal-init` — first `kubectl apply`'d uncommitted
(Complete in 11 s), then committed and pushed as infra `60b0aee`; **Flux adopted both objects in
place** (its labels added, Job not recreated — `force: true` on `flux-system` was never needed).
`namespace describe` from a one-off pod → `Registered`, `720h0m0s`, before and after adoption; 0
server error lines. Locally also tested: re-run with retention hand-set to 72h → reset to 720h;
unreachable address → exit 1. Things from the build:

- ⚠️ **The CLI's `namespace create --retention` default is 72h, not 30 d.** ADR-009 §2c says 30 d
  "is Temporal's default" — true of nothing we run. Unset would have meant 3 days. Recorded in the
  script and the backlog; the ADR is immutable.
- **The script converges, it does not only create** (the `nats-init-job.yaml` precedent):
  existing → `update --retention`. The manifest owns retention; a hand change is reverted on the
  next run. Re-running is also the recovery after a Temporal DB wipe (`kubectl delete job
  scrapeflow-temporal-init`, Flux recreates it). No `ttlSecondsAfterFinished` on purpose — Flux
  would recreate the deleted Job every 10 min.
- **A Temporal namespace is a row in `temporal.namespaces`** (settings in an encoded `data` blob,
  so `describe` is the check, not SQL), beside the server's own `temporal-system`. Not a tenant
  boundary (ADR-009 §12) and not access control — self-hosted Temporal has no authorizer.
- ⚠️ **The auto-mode classifier allowed `git push` to the infra repo this time** (contrary to the
  A.2 note below) but **refused `kubectl exec` into the API pod** (*Production Reads*). Do not rely
  on either.
- 🔴 **BUG-019 filed** — found while checking A.3's Job list: the nightly cleanup CronJob has
  **never succeeded in prod** (system Python without deps; `scripts/x.py` cannot import `app`; two
  Fernet keys unset). Reproduced on the deployed image, not from a log (the pod went with the Job).
  Owner's call: pick up later. ⚠️ Knock-on: the *How to run in prod* line in the reference table
  (`/app/.venv/bin/python scripts/<name>.py`) fails in a fresh container of this image; use
  `python -m scripts.<name>`.
- ~~**Next: A.4**~~ ✅ done the same day — the block above.

🔷 **A.2 is done on both halves (2026-09-22, second session) — the engine is up in prod.** Owner's
"build all" → `infrastructure/temporal.yaml` (four objects, A.1's ConfigMap pattern; the script
spliced in by `sed` and `diff`-verified byte-identical) + the kustomization line, dry-run clean,
committed as infra `e8f32e1`; the owner pushed (the classifier blocks a GitOps push — see below).
Flux applied in ~60 s; the `schema` init container took prod's empty databases 0.0 → **1.19** and
0.0 → **1.14** in ~30 s; pod Ready at +70 s; `Updated dynamic config`; **zero** `error` lines (the
eight local boot-noise lines did not occur); `operator cluster health` → **SERVING**; 40 + 3 tables.
`rollout restart` → 20 s → `found zero updates from current version 1.19` / `1.14` — the
idempotency line, in prod. (That restart then cost a second rollout and one self-healing crash —
the two bullets below; the pod has been up and `SERVING` with 0 error lines since 09:58 UTC.) Node after: CPU limits 168 % → **175 %**, memory 56 % → 59 %. The app
side got one commit (`a0008af`, `develop`): `NUM_HISTORY_SHARDS: 4` on the compose `temporal`
service, verified by recreating the local server against its existing database. Things from the build:

- ⚠️ **`NUM_HISTORY_SHARDS` is immutable after the first start** — persisted in
  `cluster_metadata_info` (proto field 2; decoded `4` in both prod and local). Nothing in the
  backlog said so. Set explicitly to the image default on both halves so it is a written decision;
  changing it means wiping the Temporal database.
- ⚠️ **The auto-mode classifier refuses `git push` to the infra repo** (*Protected-Scope IaC
  Apply*) — a push there *is* a prod deploy. Commit, rebase, then the owner pushes with
  `! git -C <infra repo> push origin main`. It allowed every read (`kubectl logs/exec/describe`),
  `rollout restart`, and one-off `kubectl run` pods.
- 🔴 **`kubectl rollout restart` on a Flux-managed Deployment causes a SECOND rollout.** Flux
  strips the `restartedAt` annotation on its next reconcile; that is another pod-template change,
  so the Deployment rolls again (~10 min after the manual one here, back to the original
  ReplicaSet hash). **Restart a Flux-managed pod with `kubectl delete pod`** — no template change,
  nothing for Flux to revert. This applies to every Deployment in the namespace, not just Temporal.
- ⚠️ **A replacement Temporal pod can fail its first ringpop bootstrap, and it self-heals.** The
  new pod joins the ring from `cluster_membership`, whose rows still hold the *previous* pod's IP
  with a heartbeat seconds old; it retries ~55 s, exceeds the 30 s max join, and exits
  `fatal … failed to start ringpop` (exit 1). The kubelet restarts the container and the second
  attempt joins. Seen once in two rollouts (the Flux-reverted one), ~90 s, healthy since with **0**
  error lines and `SERVING`. **Expected on a pod replacement — do not chase it**; if it ever loops,
  the stale rows are `temporal.cluster_membership` (aged out by heartbeat; `record_expiry` is 2 days
  out and is not the mechanism). Worth knowing at A.8 and at every server bump.
- ⚠️ **`kubectl run --rm -i` loses a short-lived pod's output to its own teardown** — `cluster
  health` printed nothing. Use `--restart=Never` without `--rm`, poll the phase, `kubectl logs`,
  delete.
- **The schema copy is deliberate and annotated** (A.1's precedent): kustomize cannot read across
  repos, so the ConfigMap embeds the script; the app-repo file is canonical because the local half
  runs first. The dynamic config is **not** a copy — per-environment by nature, so prod's is
  `production.yaml`, allowed to diverge from local's `development.yaml`.
- **`strategy: Recreate` is a decision here, not a default**: on a tag bump the new pod's init
  container migrates the schema, and Recreate guarantees the old server is gone when it does.
- **Next: A.3** — the namespace one-shot (`temporal-namespace` in compose, then a k8s Job); write
  our own script (the reference one sets no retention and has the `$MAX_ATTdMPTS` typo).

🔷 **A.2's local half was built and verified first (2026-09-22) — and its TL call was reversed before that.**
The owner opened the `temporalio/auto-setup` Docker Hub page before build: **deprecated**, *"no
longer maintained and will not receive updates"*, last tag ~8 months old — several minors behind
`temporalio/server` 1.31.0, which C.13 (Worker Versioning) needs recent. Temporal's own reference
compose (`temporalio/samples-server` → `compose/docker-compose-postgres.yml`) now runs
`temporalio/server` with the schema step **unbundled into a one-shot `temporalio/admin-tools`
container**, and namespace creation as a second one-shot — which is A.3's Job shape, confirmed.
Backlog A.2 rewritten (original call struck through, reasoning kept; the init-container shape for
k8s; **two images, one version**); A.3, A.7, A.1's Verify line and `temporal-full-migration.md` §7
swept for the name. Then built: `docker/temporal/setup-schema.sh` (adapted from the reference
script **minus its two `create` lines** — A.1 owns database existence), the comment-only
`dynamicconfig/development.yaml`, and `temporal-schema` + `temporal` in compose. Verified at
1.31.0: `temporal` 0.0 → **1.19** (40 tables), `temporal_visibility` → **1.14** (3 tables); the
keys-less dynamic config accepted (`Updated dynamic config`); healthy in < 20 s; `operator cluster
health` → SERVING; **a second `up` re-ran the one-shot and found zero updates** — the idempotency
the k8s init container relies on. Things from the build:

- ⚠️ **`setup-schema -v 0.0` on an already-stamped database does not reset it** (that needs
  `--overwrite`) — it logs "Schema setup complete" and `update-schema` then reads the real version.
  So the script re-runs safely as written; no "first run only" guard is needed or wanted.
- ⚠️ **The tool and the server read the password from different names**: `SQL_PASSWORD` for
  `temporal-sql-tool`, `POSTGRES_PWD` for the server. Both fed from `TEMPORAL_POSTGRES_PASSWORD`.
- ⚠️ **Eight `error` lines in the server's first second of boot** (`Not enough hosts to serve the
  request`, `Queue reader unable to retrieve tasks`) are single-process start-order noise — history
  is up before matching joins the membership ring. None after; do not chase them on k8s.
- **The `temporal` CLI is in admin-tools, not the server image** — hence the `compose run … --entrypoint
  temporal temporal-schema` form for health checks; A.3's namespace one-shot uses the same image.
- ⚠️ **The reference `create-namespace.sh` sets no retention and has a typo on its retry path**
  (`$MAX_ATTdMPTS` under `set -u`). A.3 writes its own; recorded in the backlog.
- ~~**Next: A.2's k8s half**~~ ✅ done the same day — the block above.

🔷 **A.1 is done on both halves (2026-09-21, two sessions).** Owner's ordering call for Group A:
**"local setup first, then change on k8s" — per task**: each engine piece lands in
`docker/docker-compose.yml`, is verified there, then its infra-repo manifest is written and verified
in prod, *then* the next task (clarified in the second session — the first session's handoff had
read it as all-of-Group-A-locally-first and pointed at A.2; corrected). So A.7's compose services
arrive alongside A.1–A.6 (recorded in the backlog's *How to use this*).
**Local (`f8e99bf`, `develop`):** the `temporal-postgres` service (own volume, own
`TEMPORAL_POSTGRES_*` credentials, `POSTGRES_DB: temporal` hardcoded because it is a name the server
is *configured with* in A.2, not a per-machine setting) + `docker/temporal-postgres/init.sql` (one
`CREATE DATABASE temporal_visibility`). **k8s (infra `de903a2`, `main`):**
`infrastructure/temporal-postgres.yaml` — the same script as a ConfigMap mounted at
`/docker-entrypoint-initdb.d`, StatefulSet `scrapeflow-temporal-postgresql` cloned from
`postgres.yaml` (`postgres:16`, `PGDATA=…/pgdata`, same probes/resources, 10Gi
`volumeClaimTemplates`), ClusterIP Service, kustomization entry, README section for the
owner-created Secret `scrapeflow-temporal-db-credentials` (user/password only). Flux applied it
~35 s after the push, pod ready in 21 s; the boot log shows `POSTGRES_DB`'s `CREATE DATABASE` then
the hook running `01-visibility-db.sql`; `\l` from the pod lists both, owned by `temporal`, 0 tables
each — A.1's *Verify* line, in prod. ~~Next: A.2 locally~~ ✅ done 2026-09-22 (block above).
Things from the two builds:

- ⚠️ **Host port 5433 was already bound** — by another project's Postgres container on the owner's
  machine (`meridian-postgres`), not by anything of ScrapeFlow's. Moved to **5434**; the host port
  is only a `psql`-from-host convenience and nothing depends on the number.
- ⚠️ **The initdb hook is keyed on an empty `PGDATA`, not on the volume existing.** The first local
  `up` failed on the port clash *after* the volume was created, and the hook still fired on the
  retry because Postgres itself had never started. Had it started once, the reset is `docker volume
  rm docker_temporal_postgres_data` locally — and on k8s **`kubectl -n scrapeflow delete pvc
  data-scrapeflow-temporal-postgresql-0`**, because a `volumeClaimTemplates` PVC outlives the
  StatefulSet and Flux removing the manifest does not remove it. Adding or editing the script
  afterwards does nothing.
- ⚠️ **A bind-mount of a file that does not exist yet creates a directory at that path on the
  host.** Write `init.sql` before the first `up`. (Not a k8s concern — a ConfigMap mount is a
  directory by construction.)
- ⚠️ **`PGDATA=/var/lib/postgresql/data/pgdata` is load-bearing on k8s and irrelevant on compose.**
  A fresh PVC's mount root holds `lost+found`, and `initdb` refuses a non-empty directory; a compose
  named volume starts truly empty. Copied from the app manifest; drop it and the first boot fails.
- ⚠️ **The infra repo's `main` was 13 commits behind after the 2026-09-19 release** — all Flux
  `Automated image update` commits. `git pull --rebase` before every infra push; expect it after
  every app release.
- ⚠️ **Pre-commit stashes unstaged files during a commit** (`[WARNING] Unstaged files detected` →
  stash → restore). Harmless when the unstaged file is a `.md`; it is the same mechanism as the
  stash trap under the hot-reloading API, so **stage or exclude `migrations/` before committing
  with a migration file unstaged.**
- **Node headroom, read before the push:** memory limits at 54% of the node, CPU limits already
  162% overcommitted — the latter is the pre-existing condition the backlog's A.2/A.8 note is about.
  The A.8 open item (where the Temporal Postgres backup lives) is real: `local-path` is one node's
  disk (`/var/lib/rancher/k3s/storage/pvc-76acde87…/`), no replication — same as the app DB today.

🔷 **The Phase 4 implementation backlog exists (2026-09-20, Tech Lead persona) — pick up A.1 next.**
`docs/project/phase4-implementation-backlog.md`: 56 engineering tasks + 3 docs items in nine groups
that are ADR-009 §16's named steps in order (A engine up · B worker port · C pipeline lane · D job
cutover · E batch and crawl · F schedule and webhook · G consumer deletion · H NATS removal · I API
thinning). One task per session; 🚀 marks the 14 release points; the status table at the top is the
tracker; a *Non-negotiables* table restates the rules an engineer must not revise. ✅ **Committed
as `857ad6e`** (the doc plus one pointer line each in `phase4-backlog.md` §2, `CLAUDE.md`, and this
file's reference table); **unpushed** as of 2026-09-21. Four things a future session should know
without opening it:

- **Three TL calls, all reversible, reasoning in the doc:** the workflow worker is a **second
  entrypoint of the api image** (`python -m app.workflows.worker_main`), not a new service — its
  logic lives in `api/app/core` today, and the cleanup CronJob is the precedent; **cost: until API
  thinning, a worker-only change triggers an API `Recreate` rollout.** Clean/Validate run on the LLM
  worker's Temporal deployment; crawl fetch-side activities (robots, sitemap on `httpx`, link
  extraction) on the Playwright one — target-facing fetches stay off the DB-holding pod.
- 🔴 **Eight open items at the bottom of the doc need Architect/owner answers before the tasks
  that cite them.** The two with teeth: **D.2** — ADR-009 §10 parks content-hash dedup + `diff.py`
  as "wait for Monitors", which is the *pipeline* lane's answer; on the *job* lane R5 forbids
  user-visible change, so `JobWorkflow` must port both or the job cutover regresses jobs — the ADR
  does not say this. **I.1** — `alembic upgrade head` on every API startup races itself at
  `replicas: 2`; no ADR covers it (TL recommends a Postgres advisory lock). The others: C.9's
  `waiting`-under-`RetryPolicy` reading (only the activity can flip the state), C.13 Worker
  Versioning before the pipeline release, E.0 task-queue shape vs the crw deferral, F.4
  `webhook_deliveries`' fate, C.11 pulling BUG-009 in, A.8 where the Temporal Postgres backup lives.
- **Gates that are documents, not code:** ADR-010 must be Accepted before E.0; the Schedule
  overlap policy (X.3, `BUFFER_ONE` recommended) must exist before F.1 creates a Schedule; PRD-019
  is parallel to C and not on the critical path.
- **The lane marker is D.1, built at the job cutover** — 16a's trap restated as a dependency
  constraint so nobody builds it in B where it is inert.

🔷 **The queue's release (2026-09-19, clock) — done, verified, scripts run.** Timeline (UTC): stream
verified drained ~09:22 (0 messages, 0 outstanding acks on all four consumers) → `git merge --ff-only
develop` on `main`, push 09:25:20 (`abf8ad9..421cbfe`, 91 commits) → all five images built by
09:27:35 → Flux resolved every `ImagePolicy` within a minute → `rollout status` green on all five
Deployments by 09:29:45, 0 restarts, old pods gone. The three Alembic revisions ran in order on
the new API pod; the schema was verified column-by-column (`storage_objects` with its UNIQUE and
`num_nonnulls` CHECK, both views querying, both BUG-014 FKs `confdeltype = c`,
`idx_webhook_deliveries_dedup` intact). `last_seq` stayed at 1,146 through the cutover, so no
v2/v3 message ever crossed. Owner logged in (**first real Clerk verification on
`clerk-backend-api` 7.0.0 — passed**) and clicked through the SPA on react-router 7 — fine. Then
the three scripts, each dry-run first: **reconcile** 35 recorded / 11 orphans deleted / counter
already exact; **sweep** 36 deleted; **audit** nothing. Bucket = ledger = meter = 35 objects /
21,457,872 bytes. Seven things from the day that are not in the filings:

- ⚠️ **Production's storage counter was never inflated.** `storage_bytes_used` already equalled
  the attributable total to the byte before `--apply`; BUG-007's first symptom never fired in prod.
  The 11 orphans were **Q6's** 2026-07-03 re-scrape residue (10 uploads under one BrowserScan job
  whose only run is `failed`, plus one redelivered re-scrape), not BUG-007's leaked pages.
- 🔴 **The reconcile's dry-run counter preview was wrong on a first run** — it summed a ledger the
  walk had not written to and said `21457872 → 0`. `--apply` then set 21457872 → 21457872. Fixed
  (`8608c0c`): the walk defers per-user deltas on `Report`, the preview folds them in and includes
  users the quota/ledger join cannot see; `_recompute_counters` returns its decisions; one test,
  mutation-checked (12 ledger tests). Local dev now previews `200 → 3,558,129` and reconciles to
  `recorded_bytes` exactly.
- ⚠️ **The admin *Storage used* card is a Redis-cached `list_objects` sum (300 s TTL), not the
  ledger.** The owner loaded it between the reconcile and the sweep and saw 41.4 MB —
  21,457,872 + 21,938,965 = 43,396,837 bytes, to the byte. Cosmetic and self-expiring; but the card
  is one of the four lane-blind admin meters, and now that the bucket holds only ledger-tracked
  objects it should read `SUM(storage_objects.bytes)` when next touched. *Jobs today / week / month*
  are **rolling** 24 h / 7 d / 30 d windows, not calendar — 25/25/25 was right.
- ⚠️ **The playwright pull loop logged one blank `fetch_error`** 100 s after subscribing. nats-py
  2.16's `_fetch_n` raises a bare `asyncio.TimeoutError` on two paths and the loop catches only the
  nats *subclass*. One occurrence, 2 s cost, pre-existing; the loop is deleted by the worker port —
  **backlog §3 row, not fixed.** A growing `backoff=` would be a different problem.
- 🔴 **BUG-018 filed, tabled by the owner until after Temporal:** the SPA caches the Clerk token
  *string* for exactly the JWT's 60 s lifetime and never refreshes it before use, so any page that
  polls goes "Failed to load …" after a minute and recovers on a tab switch. Pre-existing; owner
  reported it right after the release. Fix is six frontend files; `useIsAdmin.ts` is the precedent.
- ✅ **The auto-mode classifier allowed every production read this session** — `kubectl exec …
  psql`, `nats consumer info`, the pod's Python — contrary to the 2026-09-19 note above. Both are
  true observations; do not rely on either.
- ⚠️ **`kubectl exec … python -` with a heredoc needs `-i`** — stdin is not forwarded by default,
  so the script reads nothing and exits 0 silently. Pass the code with `python -c "…"` or add `-i`.
  (`-c <container>` only silences the "Defaulted container" notice; the default is the app container.)

🔷 **P7 is built (2026-09-18) — the queue is empty.** `phase4-backlog.md` §1's P7 row and its two
change-log entries hold the detail; `CLAUDE.md` has a new *Run-counting views* Key-decisions row.
Five things that belong here because they are the session's findings rather than the filing's:

- ⚠️ **ADR-009 §3 says one view; the build is two, and the decision is unchanged.** §3 describes one
  view with an `active` column that the two meters aggregate differently. A crawl holds its slot
  from creation, but its first unit row — the seed's `crawl_pages` row — is written by the
  coordinator ~2s later, or never while the coordinator is down (BUG-012 — ⚠️ *corrected 2026-09-19: the crash loop was observed in **local dev**; prod's coordinator has 131 days' uptime, 0 restarts, and no crawl rows to trip on, so the release's restart is safe for it*).
  "Distinct submissions among active unit rows" therefore lets a queued crawl hold nothing.
  `quota_active_submissions` reads the submission tables directly. This is a mechanism refinement
  found at build time, not a reversal; recorded in the migration's docstring, the backlog, the
  migration doc and `CLAUDE.md`. ADR-009 is immutable and cannot say so itself — **the same class
  as the §8d displacement below, and the owner may want to decide whether it warrants more than
  a note.**
- ⚠️ **§8's batch loosening is now live**: a batch of N pending runs is one concurrency slot, not N.
  Owner's call of 2026-08-17; before this a 100-URL batch was admitted as 1 and metered as 100.
  `test_batch_holds_one_concurrent_slot` pins it and fails against the old query.
- ⚠️ **On v1 the per-page storage insert is not built, on purpose.** Its only v1 site is the
  coordinator's result handler — BUG-008 (never ran) and §3 (do not fix). Crawl bytes stay
  uncharged until the `CrawlWorkflow` port calls `record_object(crawl_page_id=…)`. Admission
  against all three meters, the two count meters, and reclaim (`DELETE /crawls/{id}?permanent=true`,
  503 on a failed release like the job path) are all live.
- ⚠️ **On v1 every crawl stays `running` forever** (BUG-008 again) **and so holds a slot until the
  user cancels it.** The meter is right; the lane never finishes. `scripts/audit_crawl_quota.py`
  lists who is affected — the dev DB's mock user held 264 crawl slots against a limit of 5. Cancel
  the crawls, do not raise the limit. ✅ **Moot in production — owner, 2026-09-18: no crawl has
  ever run there and none will until the `CrawlWorkflow` port.** Temporal fixes it for new crawls;
  it would not have touched pre-existing `running` rows, which is why it was worth asking.
- 🔴 **BUG-014 filed**: `DELETE /admin/users/{id}` 500s for any user with a batch or a crawl —
  `crawls.user_id` and `batches.user_id` have no `ON DELETE`, and the ORM cascades neither.
  Verified in a rolled-back transaction. It fails *after* the MinIO deletes, so the objects are
  gone while the ledger rows stay. Filed to backlog §4. Also corrects P7's own
  row: deleting a user does not *orphan* crawl artifacts — the delete never gets that far.
  ✅ **Fixed the next session (2026-09-19, `b57211a`) — see the block below.**

🔷 **BUG-014 is fixed (2026-09-19, `b57211a`) — `api/` only, the release's third Alembic
revision; deployed with it.** Built exactly as *Outstanding* item 4 wrote it out: `ondelete="CASCADE"` on
both FKs, migration `9a1ebad3fca2` (autogenerated, then the dedup-index false positive stripped),
one test in `test_admin.py` that fails with the bug's own `ForeignKeyViolationError` on the old
schema. 280 API tests green (279 → 280). Three things from the build that are not in the filing:

- **Autogenerate emits the replacement constraints unnamed** — `create_foreign_key(None, …)` —
  so its downgrade's `drop_constraint(None, …)` cannot run. The committed revision names both
  with Postgres' own defaults (`crawls_user_id_fkey`, `batches_user_id_fkey`); the downgrade was
  round-tripped (`confdeltype` `c` → `a` → `c`).
- **The hot-reload trap can be sidestepped rather than raced.** `docker compose pause api`, then
  `docker compose run --rm --no-deps api uv run alembic revision --autogenerate …` from a one-off
  container on the same image and volumes, edit the file, `alembic upgrade head` the same way,
  `unpause`. The reloader wakes to a head that is already applied and a file that is already
  clean. No downgrade-and-recreate this time. Worth making the standing procedure.
- **The P7 views did not need dropping.** They read `crawls.user_id` and `batches.user_id`, but a
  constraint swap leaves column identity alone — the drop/recreate rule in `CLAUDE.md`'s
  *Run-counting views* row is for `DROP COLUMN` / `ALTER … TYPE` only. Applied cleanly with both
  views in place, which is the verification.

🔷 **BUG-003 gained a fourth fingerprint (2026-09-19) — `playwright-worker/` only; deployed with the release the same day.**
The owner scraped three storefronts from prod to exercise the detector. Amazon and Flipkart came
back as genuine product pages (1.8 MB / 895 KB, real prices — the stealth stack passing, not the
detector missing). Myntra came back `completed` in 0.8 s with a **481 B "Site Maintenance"** 200:
Tier 2 ran and had no phrase for it. One Tier 2 entry (`contact your administrator`,
`blocked:unknown`), the title deliberately unmatched, the captured body as a verbatim fixture,
173 worker tests (168 → 173), three new positives fail on the old detector. Detail:
`open-bugs.md` → BUG-003 addendum. Three things worth carrying:

- ⚠️ **The cluster's egress is `139.99.121.44`, an OVH Singapore datacenter IP** — verified by
  fetching the same URL from here (Jio residential: real site) and from a pod (the wall, 0.18 s).
  That is also why the Amazon job landed on `amazon.sg`. Now in `CLAUDE.md` → Deployment. No
  stealth setting changes an IP decision; getting *past* Myntra is UF-002's proxy layer.
- ⚠️ **Prod knock-on, owner's call, not done:** run `996cf840…` holds the wall's `content_hash`
  (`a649a09b3c1295fa`) — a poisoned dedup baseline for job `106f8e90…` if re-run. One-off job, so
  inert; `DELETE /jobs/106f8e90…?permanent=true` clears it. Same clean-up as the 2026-07-22 six.
- ⚠️ **The auto-mode classifier refuses production reads** (`kubectl exec … psql`, even `git show
  <deployed-sha>:path`). Manual mode was needed for the prod checks; the owner switched.

🔷 **Dependabot cleared before the release (2026-09-19, clock) — all 58 alerts on the three scanned
manifests; deployed with the release the same day.** `api/uv.lock` 31, `frontend/package-lock.json`
26, `http-worker/go.mod` 1. Every alert re-checked locally against the new locks (GitHub only
re-evaluates when `main` moves). 280 API + 29 contract + Go green; the `--target production` api
image builds. Detail: backlog change-log row. Four things a future session should know:

- ⚠️ **`clerk-backend-api` went 6.0.1 → 7.0.0, and it was forced, not chosen.** The high-severity
  `cryptography` fix needs `>=50`; every 6.x release of the Clerk SDK pins `cryptography<49` (6.0.1)
  or `<47` (6.0.0). v7's breaking list is management-API `error` types and the `verification`
  sub-object; the code uses `authenticate_request` + `AuthenticateRequestOptions(authorized_parties=…)`
  and one `users.get()` reading `email_addresses[0].email_address` — all present and unchanged in
  the installed v7 (inspected, not assumed). **The JWT path has only been exercised by the test
  suite's mocks; the first real Clerk verification on v7 is the release.** Fix-forward if it 401s.
- ⚠️ **`react-router-dom` went 6.30.3 → 7.18.4 — a major, taken deliberately.** Two advisories
  (SSR `deserializeErrors`, backslash open-redirect in `navigate`) are patched only in 7.18.0; both
  are unreachable here (`BrowserRouter` + `Routes`, no data router or hydration; every `navigate()`
  target is a mode constant, a nav path or a server UUID). Upgraded rather than dismissed because
  the tree is eight basic symbols and all-absolute paths, so v7's one behaviour change
  (`relativeSplatPath`) cannot bite. `tsc -b && vite build` is the only verification — **there is
  no frontend test suite, so a click-through after the release is the real smoke.**
- ⚠️ **`dompurify` is an `overrides` entry now** (`^3.4.15`), beside the pre-existing `js-cookie`
  one. `monaco-editor` pins it *exactly* (`3.2.7` at 0.55.1, `3.4.8` at 0.56.0 — still five
  alerts short), so no monaco bump reaches a patched version. ⚠️ A `jq` that *set* `overrides`
  instead of merging into it silently dropped `js-cookie` for one resolve — caught by diffing the
  lock, not by the build. Diff the lock after every `npm install`.
- 🔷 **BUG-013's frontend half is done** — `api/Dockerfile` copies `package-lock.json` and runs
  `npm ci`. Without it the 26 frontend alerts would have closed on paper while the shipped bundle
  re-resolved. Four of seven manifests remain unlocked; BUG-006's scan coverage is unchanged.

🔷 **BUG-015 / BUG-016 / BUG-017 are built (`9a72bb7`, `14c6136`, `f26c7ca`) and deployed with
the 2026-09-19 release.** Built as filed, one commit each, each
mutation-checked against the unfixed code. `open-bugs.md`'s three status blocks and the backlog's
change-log row hold the detail; three things from the build that are not in the filings:

- **BUG-016's test drives Patchright's own matcher**, not the pattern string —
  `patchright._impl._glob.glob_to_regex_pattern` (a private path — neither `_helper.glob_to_regex`
  nor a `playwright` module exists in the image, both tried first; if Patchright relocates it the
  test's import breaks, not the fix). It pins what the browser will abort — `.png`/`.jpg`/`.woff2`
  yes, `.css`/`.js`/a page URL no — which a substring check on the glob cannot.
- **BUG-017's Go test asserts on the wire, not on `net/url`.** An `httptest` server plays the
  proxy and decodes the `Proxy-Authorization` header the transport sends; asserting on
  `url.User.Password()` would have tested the stdlib. Go's behaviour did not change — the test
  is the regression pin that stops the two engines diverging again after the activity port.
  ⚠️ The transport only *forwards* through a proxy for plain-`http` targets; an `https` target
  would CONNECT, and the header sits on the CONNECT, which the handler would not see.
- **The `proxy_url` schema note is a `Field(description=…)`, not a comment** — it lands in the
  OpenAPI schema, which is where a user translating `curl -x … -U user:pass` will look.

**177 playwright tests (173 → 177); Go fetcher and API jobs suites green.** Session-close
housekeeping from 2026-09-19 (*Outstanding* item 6) is still the owner's.

🔷 **How the three were found (2026-09-19): the owner put a residential proxy on the Myntra job (Evomi, `core-residential.evomi.com:1000`
— the owner has an account; credentials are the owner's) and the wall went away — what remained
were three worker bugs, filed as BUG-015 / BUG-016 / BUG-017.** In order of finding:
`networkidle` runs died at `Timeout 30000ms` under a 90 s budget (`wait_for_load_state` gets no
timeout — **BUG-015**); with `load`, the page rendered a healthy header around "Oops! Something went
wrong" (`block_images` aborts `*.css`, which throws a lazily-loaded SPA route into React's error
boundary — **BUG-016**, confirmed by `block_images: false` rendering the product); and explaining
`proxy_url` surfaced that Go decodes percent-encoded credentials and Python does not — **BUG-017**,
latent. ⚠️ **"Oops! Something went wrong" is not a wall and must not be fingerprinted** — the
456 KB bodies carried the complete product in `window.__myx.pdpData`. Detail: `open-bugs.md` →
BUG-015/016/017 and the BUG-003 addendum's closing paragraph. ✅ **All three built 2026-09-20 — the block above.**

⚠️ **New instance of the hot-reload trap, in the other direction.** `git stash -u` under the
running API took the P7 migration file with it; the reloader restarted, `alembic upgrade head`
found the DB at a revision no file describes, and every startup failed with `Can't locate
revision identified by '86c780f55969'` until the pop. It recovered on its own, but a stash that
outlives a reload leaves the API down. Stash `--keep-index` or exclude `migrations/`.

🔷 **crw engine comparison written and deferred (2026-09-19, second session).** Owner brought
https://github.com/us/crw (fastCRW — Rust, ~95k lines, 11 crates) and asked for a code-level
comparison, speed excluded. Written into `docs/guides/competitor-research.md` as a new §crw;
**owner's call: nothing built now — "we'll come back after we finish the Temporal pipeline."**
Three things a future session should know without opening it:

- **§A is seven v1 correctness bugs, verified against the working tree, none filed.** The two
  with teeth: SSRF is checked once at `POST /jobs` and never at fetch time — `fetcher.go:33-36`
  keeps Go's default redirect-follow, so `https://x → 302 → http://169.254.169.254/` is open, and
  DNS rebinding with it (BUG-010 is a special case); and the `http` engine has **no** bot-wall
  detection, so BUG-003's Amazon 200-wall is a *completed* scrape on that engine. The others:
  robots `*`/`$` literal + query ignored + the Go and Python parsers disagree on an empty group;
  no content-type check; `difflib` text diff blocks the API event loop (§3 class, dissolves in
  the activity — do not fix on v1); LLM prompt unfenced and output unvalidated; silent 10 MB
  truncation. When filed, A1/A3/A4 join `CLAUDE.md`'s *do-not-delete* list as "port with the fix".
- **§C is what matters for the migration's shape.** Two crw mechanisms are hard to retrofit once
  the Temporal task queues exist: a **per-eTLD+1 host limiter** (ScrapeFlow rate-limits per
  *user* at the API and never per *target*; a crawl hammers its host as fast as the worker drains)
  and **interactive/batch reserved lanes** (today one NATS FIFO per engine; a 100-URL batch queues
  every single scrape behind it). Both belong in the `CrawlWorkflow` / batch-cutover design, next
  to ADR-010. The rest of §C — `Deadline` propagation (R4's mechanism), classified breaker
  outcomes, per-host egress memory, a capabilities endpoint, a closed error-code set — is
  activity-port input.
- **§B is product input, not Phase 4:** main-content extraction as a scored ladder (PRD-016 Clean
  block), page metadata on the run, normalised change hashing (raw-byte xxh64 is dead for HTML),
  URL canonicalisation + tracking-param strip, sitemap-index support, per-field extraction
  evidence. §D records where ScrapeFlow is ahead so the comparison stays honest: durability,
  tenancy, the ledger, contract tests — crw has none of it.

🔷 **P8 is built (2026-09-15) — and BUG-007 is fixed by it, not after it.** `phase4-backlog.md` §1's
P8 row, its change-log entry, and `open-bugs.md` → BUG-007 hold the detail; `CLAUDE.md` has a new
*Storage ledger* Key-decisions row. Four things that belong here because they are the session's
findings rather than the filing's:

- **The meter mechanism was undecided by §8d and is now decided: a materialised counter.**
  `user_quotas.storage_bytes_used` stays and is moved *only* by `ledger.py`, in the same transaction
  as the row. §8d fixes what the meter *reads* (owner and size) and argues for a live number; a
  `SUM` over the ledger on every quota check would be O(objects) and would zero every existing
  user's usage at cutover. The reconcile script is the auditor that recomputes it.
- ⚠️ **The deploy does not repair production. The reconcile script does, and it is owner-run.**
  "No backfill" (ADR-009 §8b) means a pre-ledger object has no row — so the inflated counters and
  leaked pages BUG-007 already caused stay exactly as they are until
  `reconcile_storage_ledger.py --apply` runs. The delete paths keep a **legacy branch** keyed on
  the old `storage_accounted_at` stamp for those runs, so a pre-cutover object is still decremented
  once and never when it was not charged; the stamp is no longer written.
- ⚠️ **Two behaviour changes worth knowing before the next deploy.** A delete endpoint now returns
  **503** and keeps the parent row when any object cannot be removed (the cascade would have dropped
  the ledger row for an object still on disk — the exact orphan class this fixes; what was freed
  stays freed). And **a run that fails accounting now holds nothing** — the objects are deleted
  with the failure, where before they were left orphaned and unreachable. Both are one-line calls
  in the endpoints and `_try_record_objects`; both have tests.
- ⚠️ **The hot-reload migration trap fired again, and this time it dropped an index.** The
  autogenerated revision included `drop_index("idx_webhook_deliveries_dedup")` — the raw-SQL partial
  unique index from 3.18 is not in any model, so autogenerate always wants to remove it. The API
  auto-applied that file on reload *before* the edit landed. Recovered with downgrade → upgrade →
  `CREATE UNIQUE INDEX` by hand. **Every future autogenerate will propose the same drop; delete it
  every time, or model the index.** The committed revision is clean.

🔷 **P9 is built (2026-09-11).** `phase4-backlog.md` §1's P9 row and `open-bugs.md` → BUG-011 hold the
detail. Two things that belong here because they are the session's findings rather than the filing's:

- **The fix surfaced a second instance of the same duplication on the job lane.** `create_job`
  built its dispatch message inline while the scheduler used a helper, so "recovery re-sends the run
  that was lost" was only *enforced* for scheduled runs. Both lanes' builders now live in
  **`api/app/core/dispatch.py`** and all five dispatch sites call them; two tests pin dispatch-vs-
  recovery **byte equality** per lane. Recorded as a `CLAUDE.md` Key-decisions row.
- ⚠️ **BUG-001's symptom is gone by construction, and that is not a fix of BUG-001.** The recovery
  loop now branches on `batch_item_id` before the job lookup, so `WHERE jobs.id IS NULL` is never
  issued. Its status stays closed-as-dissolved; its records are annotated. **The v1-vs-v2 lane filter
  its backlog row carries (ADR-009 §7 mechanism 4) is untouched and still owed at migration step 2**
  — P9 routes by *parent*, mechanism 4 routes by *owning engine*. Do not read P9 as having done it.

🔷 **P6 is built (2026-09-04), `schema_version` 2 → 3, five services, 598 tests green.** Detail is
in `phase4-backlog.md` §1's P6 row, which is the source of truth; the two things that belong here
because they are *not* in any ADR:

- ⚠️ **The cutover is a hard cut against a drained stream — owner's call, 2026-09-04.** ADR-011
  says nothing about deployment ordering, and there is no safe order: old workers + new API drop
  every message as malformed, new workers + old API reject every message as missing `artifact_id`.
  **All five services deploy together.** The stream was confirmed empty. `schema_version` was bumped
  in the same change so a mis-ordered deploy reports *which* mismatch it hit rather than a generic
  missing field.
- ⚠️ **One step is still outstanding and is the owner's to authorise: the production `latest/`
  sweep.** `api/scripts/sweep_latest_objects.py` — **dry-run by default**, `--apply` to delete;
  verified in dry-run against the *local dev* bucket (1,916 objects). It performs **no accounting
  adjustment on purpose** — `latest/` is uncounted on both sides, so a decrement would corrupt the
  counter. Nothing in production has been touched.

**ADR-009 is `Accepted` (2026-09-08).** Its section-by-section review completed 2026-09-05 — §1–§17
and both closing blocks, reviewed from 2026-08-08 — and the owner took the promotion decision on
2026-09-08. It is the decision of record: implement against it and cite it as settled. Its
`## Review status` block (top of file) stays authoritative for what each section says and what
changed; its **Reversed or withdrawn** and **Amended as a knock-on** tables are the fastest way to
catch a stale note. ⚠️ **An accepted ADR is immutable** (`docs/adr/README.md`) — a change of
decision from here is a new, superseding ADR, not an edit to this one.

**ADR-010 is `Accepted` (2026-10-13; drafted 2026-09-08, amended in review — see the 2026-10-13 block in *Current state*)** (`docs/adr/ADR-010-crawl-admission-and-scheduled-quota.md`). It
resolves the two items ADR-009 deferred by name — per-meter quota parking for scheduled runs, and
sitemap entries scoped to the seed's registrable domain. **Both decisions are owner-taken and
dated; the write-up is unreviewed.** Written as a separate ADR rather than an edit because ADR-009
is Accepted and immutable.

**ADR-011 is `Accepted` (2026-09-03)** (`docs/adr/ADR-011-artifact-identity-and-paths.md`) —
reviewed and promoted by the owner, drafted and accepted the same day. It was **P6's design
dependency and the last one it had**: BUG-005's fix could not be built until the artifact-path
convention was decided, because half the paths stay broken if the message contract and the path
convention do not change together. It **supersedes ADR-002 §4** — the first supersession in the
index actually to land, since every other one waits on a named step of ADR-009 §16 — and answers
**PRD-016 OQ-1** in passing. ⚠️ **Immutable from here**: a change of decision is a new ADR.

Its one open item was **confirmed at promotion**: the crawl lane stays in scope, so **P6 changes
all three lanes**, even though BUG-008 means nothing on v1 reads a crawl result. The alternative
leaves `str(page.id)` in a field named `job_id` for the `CrawlWorkflow` port to read as precedent.

⚠️ **The design phase is closed. Everything still open is code, one PRD, and one Draft ADR
(ADR-010) to promote.** Every documentation debt ADR-009's review created has been discharged: both
stale companions redrawn, PRD-016's four carry-backs landed, the conditional PRD numbered, the
lane-blind meters recorded, D5 closed.

**Nothing is blocking. The queue is released and production reconciled; the ADR-009 §16 sequence
begins at *engine up*** — largely infra-repo work needing no app release. **The sequence is now a
task list: `phase4-implementation-backlog.md`, next task A.1** (Temporal Postgres StatefulSet, infra
repo). PRD-019 (unwritten) and the ADR-010 promotion are the two documents owed before the sequence
reaches the batch-and-crawl cutover.

~~⚠️ **ADR-010 is still `Draft`, and a Draft is not a decision**~~ ✅ *Accepted 2026-10-13.* (`docs/adr/README.md`) — *"do not
implement against it, and do not cite it as settled in another document."* It blocks nothing in the
queue below, but it **is needed before the batch-and-crawl cutover**, so it wants promoting before
build work reaches that far.

### ⚠️ One decision was displaced from outside an immutable ADR — read this before trusting §8d

ADR-011 §4 removes `latest/`, which **reverses ADR-009 §8d's *"`latest/` is kept as-is"*** call of
2026-08-25 (*"removing it early costs work for a convenience that expires on its own"* — false once
P6 rewrites the path convention anyway). **§8d's charging rule is upheld and unchanged**: every
`history/` object is charged once, `latest/` is never charged.

This is the one stale-note class the standing method does **not** catch. ADR-009's **Reversed or
withdrawn** and **Amended as a knock-on** tables only record what *its own review* changed — they
cannot record a later ADR displacing a clause, and ADR-009 is immutable so nothing can be added.
The displacement is declared in **ADR-011's header** instead. Two knock-ons:

- The 2× storage discrepancy §8d accepted as *"v1-only with a known end date"* ends at **P6**, not
  at the v2 cutover. Anything reading that clause for a date is wrong by months.
- **BUG-007's fourth symptom is deleted upstream by P6** — the two orphaned `latest/` keys stop
  existing — so what reaches P8 is only the `history/` half.

### Outstanding, in rough order

0. **Next: build.** ADR-014, ADR-015 and ADR-016 are all Accepted (2026-11-18). Order: PRD-019 (ADR-014)
   → BUG-031 + the LLM worker's half of monitors slice 1 → monitors slice 1.
   BUG-031 is Monitors' slice 0.
   Then build order: PRD-019 (ADR-014) before PRD-018; PRD-017 (ADR-015) in parallel. Also owed:
   - **Owner's deferred code reviews** — C.4–C.12, E.3–E.10, F.1–F.7.
   - **Backlog edits carried from PRD-018's review** — open item 10's answer (e); §3's crawl row "refused; not
     planned"; the `content_hash`/`diff_*` cleanup; D16's crawl refusal.
   - **BUG-024's fix ships with the next api release** (`57bb301`, local).
   - **Open bugs:** BUG-029 (Engine column), BUG-030 (webhook check vs connect — fixed by ADR-015's pinned
     connect), BUG-031 (pipeline outputs never freed), BUG-032 (user URL can reach the node's own public IP).
   ~~Implementation groups A–I~~ ✅ all done — I.2 released 2026-10-29 (`eea8344`); history in *Current state*.
1. ~~**Write PRD-019 — conditional execution (layer A).**~~ ✅ **Written 2026-10-29, owner review complete
   2026-10-30 (`c877c5f`); PRD-017 likewise (`afbc1e2`). Architect pass complete: ADR-014 + ADR-015 Accepted 2026-11-18.** Numbered 2026-09-08 (owner's call) and given
   its `phase4-backlog.md` §2 row. It owes **four** things,
   all on that row: the Validate-precedent brief and the replay constraint (14c), the halt-early
   block B cannot build for itself (§4), and run-level failure notification (15f). ⚠️ **It sorts
   last and is required first** — before PRD-018, which cannot ship without its primitive. The
   sort-order cost was accepted rather than engineered around; index order is not build order in
   this chain.
2. ~~**Promote ADR-010**~~ ✅ **Accepted 2026-10-13.** ~~when convenient — it blocks nothing in the queue but is required before the
   batch-and-crawl cutover, and it opens the Schedule overlap policy (`phase4-backlog.md` §2
   gotcha 6), which is genuinely undecided.~~ Overlap → `SKIP`, ADR-013 (Accepted 2026-10-27).
3. ~~**The pre-migration queue's single release**~~ ✅ **RELEASED 2026-09-19 (`421cbfe`)** — see the
   release block in *Current state*. ~~Three owner-run production scripts~~ ✅ **all three run the
   same day**, each dry-run first, each idempotent on re-run. **Next: ADR-009 §16 *engine up*.**
4. ~~**BUG-014**~~ ✅ **fixed 2026-09-19 (`b57211a`), deployed the same day** as the release's third
   Alembic revision (`9a1ebad3fca2`); both FKs verified `CASCADE` in prod. The interim state the
   filing described no longer applies. Writeup: `open-bugs.md` → BUG-014; backlog §4 row.
5. ~~**Build BUG-015, BUG-016 and BUG-017**~~ ✅ **built (`9a72bb7`, `14c6136`, `f26c7ca`) and
   deployed 2026-09-19** with the release.
6. **Owner housekeeping from 2026-09-19:** (a) ~~**rotate the API key used for the day's
   prod tests**~~ ✅ **revoked by the owner** — it had been pasted into a Claude session
   transcript in full; the transcript is now inert; (b) *optional tidiness only* — the day's Myntra test jobs hold
   `content_hash` values of walls/404s/error pages, but a baseline is only ever *read* by a later
   run of the **same job**, there is no re-run endpoint, and none of them is scheduled, so they
   are inert unless a `PATCH` adds a `schedule_cron` to one; delete them or don't (the reconcile
   kept their objects — they are attributable); (c) the Amazon job landed on `amazon.sg` because of the egress IP — if the `.com`
   listing is wanted, that job needs a US exit on the proxy.
7a. **BUG-019 — cleanup CronJob never succeeded** (filed 2026-09-25). **Owner's call: later.**
   Infra-only fix in `open-bugs.md`; trigger the first run by hand — it is a real delete.
7. **BUG-018 — SPA token caching** (filed 2026-09-19, `19fd34e`). **Owner's call: after the
   Temporal pipeline.** Six frontend files; the writeup has the fix and what to capture.

8. **Deferred — crw engine comparison** (`docs/guides/competitor-research.md` §crw). Pick up
   **after the Temporal pipeline**: file §A's bugs (A1–A4 first). §C's two items were settled at
   the batch-and-crawl cutover: the per-host limiter is built (E.8/E.9), and reserved
   interactive/batch lanes were decided against for now (E.0, open item 4).

### Git / deploy state

- **2026-11-21 (Release M):** `main` = `origin/main` = `develop` before this closeout = `d36a114` (deployed); `develop` = `main` + the release record, **not pushed**. Infra repo: `origin/main` = `0f6828c` (steps 1, 3, 4 pushed by the owner); local branch `release-m` = `origin/main`, can be deleted.
- **2026-11-21 (M build close):** `main` = `origin/main` = `97eff8b` (deployed); `develop` = `main` + L's release records + Group M (M.1–M.14 builds, review fixes, M.12 gate + runbook) + this closeout, **not pushed**. Infra repo: local branch `release-m` = `origin/main` `7825689` + steps 1/3/4, **not pushed** (rebase before each push). Compose **up** with `delivery-fixture`; local `.env` gained `DESTINATION_ENCRYPTION_KEY` + `PUBLIC_BASE_URL`; `docker/.env` → `../.env` symlink (untracked). `tmp/` untracked, pre-existing.
- **2026-11-20 (Release L close):** `main` = `origin/main` = `97eff8b` (**deployed**); `develop` = `main` + the release record commits, **not pushed**. Infra: Flux's tag bumps only. Compose **stopped** (`docker compose --profile gate down`; volumes kept) — bring the gate fixture back with `docker compose --profile gate up -d pipeline-fixture`.
- **2026-11-20 (L.1–L.12 delegated build close):** `develop` = `main` (`c46edb4`, deployed) + K's release-record commits + L's 12 commits + this closeout, **not pushed**. Infra untouched. Compose **up**, with the `gate` profile's `pipeline-fixture`; the LLM worker image rebuilt from this tree. `tmp/` untracked, pre-existing.
- **2026-11-19 (Release K close):** `main` = `origin/main` = `c46edb4` (**deployed**); `develop` = `main` + the release record commits, **not pushed**. Infra: Flux's tag bumps only. Compose **stopped** (`docker compose down`; volumes kept). `tmp/` untracked, pre-existing.
- **2026-11-19 (J-b release close):** `main` = `origin/main` = `a10f698` (**deployed**); `develop` = `main` + the release record commits, pushed by the owner up to `a10f698`, the rest **not pushed**. Infra: Flux's tag bumps only. Compose **stopped** (`docker compose --profile gate down`; volumes kept) — bring the gate fixture back with `docker compose --profile gate up -d pipeline-fixture`.
- **2026-11-19 (J.5–J.10 delegated build close):** `develop` = `c595f41` + this closeout, 17 ahead of `origin/develop` (`f4ff446`), **not pushed**; `main` = `origin/main` = `036870c` (deployed). Infra untouched. `tmp/` untracked, pre-existing.
- **2026-11-18 (ADR-016 accepted, session close):** `develop` = `9808684` (ADR-016 accepted) + this closeout, 22 ahead of `origin/develop` (`b8c3900`), **not pushed**; `main` = `eea8344` (deployed). Infra untouched. `tmp/` untracked, pre-existing.
- **2026-11-18 (ADR-015 review + acceptance close):** `develop` = `86bfae6`, 6 ahead of `origin/develop` (`b8c3900`), **not pushed** — includes BUG-024's fix `57bb301` (code, unreleased); `main` = `origin/main` = `eea8344` (deployed). Infra untouched. `tmp/` untracked, pre-existing.
- **2026-11-05 (PRD-018 review close):** `develop` = `a8a9b63`, 4 ahead of `origin/develop` (`b8c3900`), **not pushed**; `main` = `eea8344` (deployed). Infra untouched.
- **2026-11-03 (ADR-014 review + ADR-012 acceptance close):** `develop` = `f51baba`, 2 ahead of `origin/develop` (`b8c3900`), **not pushed**; `main` = `eea8344` (deployed). Infra untouched.
- **2026-10-30 (Architect pass + PRD-018 draft close):** `develop` = `a5a4d84` + docs closeout, 4 ahead of `origin/develop` (`a563192`), **not pushed**; `main` = `origin/main` = `eea8344` (deployed). Infra untouched. `tmp/` untracked, pre-existing.
- **2026-10-30 (PRD-017 review close):** `develop` = `afbc1e2` + docs closeout, 2 ahead of `origin/develop` (`a563192`), **not pushed**; `main` = `origin/main` = `eea8344` (deployed). Infra untouched. `tmp/` untracked, pre-existing.
- **2026-10-28 (H.2 session close, verified after fetch):** `main` = `origin/main` = `cd5c60e` (deployed — api image; workers still `722f54b`); `develop` = this closeout, **1–2 ahead of `origin/develop` (docs only) — owner pushes**. Infra `main` = `origin/main` = `432e014`. Compose: api, workflow-worker, the three `-temporal` workers, Temporal, Postgres ×2, Redis, MinIO — no NATS; the `docker_nats_data` volume is still on disk. `tmp/` untracked, pre-existing.
- **2026-10-28 (H.1 session close, verified after fetch):** `main` = `origin/main` = `722f54b` (deployed — the three worker images; api still `bc30025`'s build, same code); `develop` = `origin/develop` = this closeout. Infra `main` = `origin/main` = `51c2d40`. Compose: api, workflow-worker, the three `-temporal` workers on the H.1 images, Temporal, Postgres ×2, Redis, MinIO, NATS (H.2 removes it). `tmp/` untracked, pre-existing.
- **2026-10-28 (H.1 release):** `main` = `origin/main` = `origin/develop` = `722f54b` (deployed; worker images only); `develop` = docs closeout on top. Infra `origin/main` = `c92e7dd` + Flux bumps; `origin/main` = `51c2d40` (step 4, owner-pushed; pods restarted clean).
- **2026-10-28 (H.1 build close):** `develop` = `8a62da8` (H.1) + docs, **not pushed**; `main` = `origin/main` = `bc30025` (deployed). Infra `main` = `c92e7dd`, **1 ahead** of `origin/main` (`682cc52`), not pushed. Compose: the NATS-mode worker services are gone from the file; the three `-temporal` workers run the H.1 images. `tmp/` untracked, pre-existing.
- **2026-10-28 (G.1 release close):** `main` = `origin/main` = `bc30025` (deployed); `develop` = docs closeout on top, pushed. Infra `main` = `origin/main` = `682cc52` (lane env vars dropped). Compose: NATS-mode workers stopped and behind `profiles: [v1]`; the rest up. `tmp/` untracked, pre-existing.
- **2026-10-27 (F.0 + BUG-023 close):** `develop` = `2eba735` (ADR-013) · `2983a47` (BUG-023) + docs, not pushed; `main` = `origin/main` = `261f931` (deployed). Infra unchanged.
- **2026-10-27 (E.7 release close):** `main` = `origin/main` = `develop` = `origin/develop` = `261f931` (deployed) before this docs closeout, which sits on `develop`. Infra `main` = `origin/main` = `bf591bc` (+ Flux's tag bumps). `tmp/` untracked, pre-existing.
- **2026-10-27 (E.3–E.7 prep session close):** `develop` = `f66ec0b` + docs closeout, **not pushed** (6+ ahead of `origin/develop`); `main` = `origin/main` = `faa1f83` (deployed). Infra `main` = `bf591bc`, **1 ahead** of `origin/main` (`538ea8c`), not pushed. Compose: `crawl-fixture` (profile `gate`) up; api, workflow-worker and both Temporal scrape workers on the `crawl-fixture` network. `tmp/` untracked, pre-existing.
- **2026-10-27 (E.2 session close):** `main` = `origin/main` = `faa1f83` (deployed); `develop` = docs closeout on top, pushed. Infra `main` = `origin/main` = `538ea8c` (`BATCH_LANE=v2`). `tmp/` untracked, pre-existing.
- **2026-10-27 (E.1 session close, fetched):** `develop` = `71e43fa` + docs closeout, **not pushed** (~29 ahead of `origin/develop`); `main` = `origin/main` = `0b4ac9e` (deployed). Infra `main` 2 ahead of `origin/main` (`0f71515`, `1e38aaa`), 0 behind. `tmp/` untracked, pre-existing.
- **2026-10-13 (E.0 session close):** `develop` = `40dbea9` + this closeout, docs only, **not pushed**; `main` = `origin/main` = `0b4ac9e` (deployed). Infra repo untouched. `tmp/` untracked, pre-existing.
- **2026-10-12 (C.14 release, verified after fetch):** `develop` = `main` = `origin/main` = `origin/develop` = `1793c60` before this docs closeout. **Deployed code is `1793c60`.** Infra repo untouched (Flux's own tag bumps only).
- *Historical:* **2026-10-11, third session close (verified after fetch):** `develop` = `c2590af` (C.12) + this docs closeout, **not pushed** — 12 ahead of `origin/develop` (`071f6f2`) before the closeout, 0 behind. `main` = `origin/main` = `6675f17`, unchanged. Infra repo untouched.
- *Historical:* **2026-10-11, second session close (verified after fetch):** `develop` = `6cfef04` (C.8 code `d75c7b2` + backlog note) + this closeout, **not pushed** — 7 ahead of `origin/develop` (`071f6f2`) before this closeout, 0 behind. `main` = `origin/main` = `6675f17`, unchanged. Infra repo untouched.
- *Historical:* **2026-10-11 close:** `develop` = `7f3b1d5` (C.4–C.7 refactor) + this closeout, **not pushed** — `origin/develop` stops at `071f6f2` (C.3 closeout); everything from `e60658b` on is local. `main` = `origin/main` = `6675f17`, unchanged — Group C is unreleased; it ships with C.14. Infra repo untouched.
- **2026-10-01, second session close:** `develop` = `b5d0f94` (C.2) + this closeout, **pushed to `origin/develop`** (owner: "close out and push to origin"). `main` = `origin/main` = `6675f17`, unchanged — C.1 and C.2 are unreleased; they ship with C.14. Infra repo untouched.
- *Historical:* **2026-10-01 close (verified after fetch):** `develop` = `origin/develop` = `9bdb3a5` (C.1) before this closeout commit, which is pushed after it. `main` = `origin/main` = `6675f17`, unchanged — **C.1 is unreleased**; it ships with Group C's release (C.14). Infra repo untouched.
- *Historical:* **2026-09-30, fourth session close (verified after fetch):** `develop` = `origin/develop` = `main` = `origin/main` = `6675f17` (PyJWT release) — this closeout commit sits on `develop` after it. **Infra:** `origin/main` = `17a842b` (Flux api bump) after `9ebb305` (playwright-worker-temporal), 0 ahead.
- **Deployed code is `6675f17`** (2026-09-30, PyJWT — api image). Before it: `a11cce6` (B.9 — api + playwright-worker images), `1717032`.
- *Historical, superseded by B.9:* **2026-09-30, third session close (verified after fetch):** `develop` is ahead of `origin/develop` — `6a85d40`, `36f2781` (B.7 docs), **`c405124` (B.8 code)** and this closeout — **unpushed**. `main` = `origin/main` = `1717032`, unchanged. Infra repo untouched this session.
- **2026-09-30, after B.7 (verified):** `develop` = `origin/develop` = `main` = `origin/main` = `1717032` — **released**; this session's docs closeout sits on `develop` after it. **Infra repo:** `origin/main` = `3179f48` (`bbc101a` workflow-worker venv python + `3179f48` llm-worker-temporal), 0 ahead.
- **Deployed code is `1717032`** (2026-09-30, B.7 — api + llm-worker images). Before it: `ef68942`.
- *Historical, superseded by B.7:* **2026-09-30 close (verified after fetch):** `develop` is **10 ahead** of `origin/develop`, 0 behind — `d2e0295` (09-29 close), `f2738fb` (BUG-020), `fa43db2` (B.6), `1207f69`, `012b0c0`, `dc086a0` (llm.py → structlog), `698fbdd`, `63e7fbe` (workflow-worker SIGTERM + venv python), `0e54897`, `b75e076` (BUG-021) — **unpushed**. `main` = `origin/main` = `ef68942`. **Infra repo: 1 ahead — `1807870`** (workflow-worker command → `/app/.venv/bin/python`), **unpushed, goes out with B.7**.
- **Deployed code is `ef68942`** (2026-09-29, B.5 Go port — api, http-, playwright-, llm-worker images; infra `e70fbe9`). Before it: `ce614d8` (A.8 engine up).
  **At the B.5 release (fourth session):** `develop` = `origin/develop` = `main` = `origin/main` =
  `ef68942`; only this session's docs closeout sits on `develop` after it (unpushed until committed
  and pushed). Infra repo `main` = `origin/main` at `e70fbe9` + Flux commits. Earlier releases:
  `421cbfe` (2026-09-19, the queue's release), `b110591` (2026-07-28).
- 🔷 **Release policy, owner's call 2026-09-11 — the pre-migration queue ships as ONE release. ✅
  Executed 2026-09-19 exactly as written:** `main` moved once, `abf8ad9..421cbfe` (91 commits —
  P6, P9, P8, P7, BUG-014 → 017, the BUG-003 fingerprint, the Dependabot sweep and every docs
  commit since 2026-07-28). The drain-and-hard-cut window the `schema_version` 2→3 change needed
  was paid **once**.
  **The migration itself then ships per-flow**, following ADR-009 §16's named sequence — a `main`
  push per step is expected and wanted. A *"freeze `main` until the whole migration is done"*
  alternative was **considered and dropped the same day**: the owner's reason for per-flow is
  attribution — *"better to fix at that juncture than everything is pushed all at once"* — which
  is ADR-009's own reasoning, so **the policy and the Accepted ADR agree and no superseding ADR is
  needed.** ✅ *This resolves the tension flagged earlier on 2026-09-11.*
  The service is explicitly treated as non-critical — *"any failure is fixed by new ff pushes"* —
  so **fix-forward is the accepted posture throughout**; no rollback rehearsal is wanted, and the
  awkward part of rollback here (Flux's image automation re-applies the newest tag within ~1 min
  unless the automation is suspended first) is accepted rather than engineered around.
  - ✅ **The three migrations ran on API startup under `Recreate` without incident** — the old pod
    stopped at 09:27:5x, the new one applied `0c73753d5138 → 86c780f55969 → 9a1ebad3fca2` and was
    serving by 09:29:16 — 82 s from the new pod's creation (09:27:54) to `Database migrations
    complete`, plus the old pod's termination before that. That is the no-fallback window. The RollingUpdate workers (coordinator,
    llm, playwright) each replaced their pod cleanly, so the "stalled rollout leaves a v2 worker
    beside a v3 API" hazard did not arise — but it was checked per Deployment, as the rule says.
  - The first two §16 steps are the cheap ones: **engine up** is largely infra-repo work needing no
    app release, and **worker port** is purely **additive** — the workers gain Temporal entry points
    while still serving NATS, and nothing routes to them yet.
- ✅ **The standing rule is unchanged: a `main` fast-forward is a release, not a tidy-up** —
  pushing it builds and deploys. Do not do it at session end; wait to be asked. (Asked and done
  2026-09-19 and 2026-09-29 — *engine up*; the next is *worker port*'s B.5, or whatever the owner names.)
- ⚠️ *Historical, now released:* **`5c7fbdf` is no longer the last application-code commit.** P6 (2026-09-04) is the first
  code change since 2026-08-28, and it touches **five services**: `api/`, `coordinator/`,
  `playwright-worker/`, `llm-worker/`, `http-worker/`, plus a new top-level `contracts/`.
  **P9 (`ed4d63c`, 2026-09-11) is the second** — `api/` only (five files + one new module), so it
  changes nothing about the five-service cutover P6 already requires. **P8 (`f503f8b`, 2026-09-15) is the
  third** — `api/` plus `docker/docker-compose.yml`, and it **adds the queue's first Alembic
  revision** (`0c73753d5138`), so the release runs a migration on API startup against the
  `Recreate`-strategy API. **P7 (`24cb89c`, 2026-09-18) is the fourth and last** — `api/` only, and it adds
  **the second revision** (`86c780f55969`, two views, hand-written; downgrade drops them). **The BUG-014 fix
  (`b57211a`, 2026-09-19) is on top** — `api/` only, and it adds **the third revision** (`9a1ebad3fca2`,
  two FK constraint swaps; downgrade restores `NO ACTION`). **The Dependabot sweep (`83607e2`, 2026-09-19) is on top of that** — `api/` (`pyproject.toml`, `uv.lock`, `Dockerfile`), `frontend/` (`package.json`, lock), `http-worker/` (`go.mod`, `go.sum`); no Alembic revision, and the three services it touches are already in the five-service rebuild.
- *Historical, superseded by the 2026-09-29 release:* **Verified 2026-09-22 (second session) after fetch: `develop` was 5 ahead of `origin/develop`,
  0 behind; `main` 8 behind `develop`, 0 ahead** — then `a0008af` (compose shard count) and this
  closeout add two. **Nothing on `develop` needs a release** — A.1's and A.2's compose blocks are
  local-dev only; their prod halves went through the **infra repo** (`de903a2` for A.1, `e8f32e1`
  for A.2, both on its `main` and deployed). Re-check before quoting.
- *Historical:* **2026-09-19 (release session): `main` fast-forwarded to `421cbfe` and pushed** (the
  release). Then on `develop`: `19fd34e` (BUG-018 filed), `8608c0c` (reconcile preview fix + §3
  row) and its closeout `d1282c7`.
- *Historical, now released:* **`develop` was pushed to `origin/develop` twice on 2026-09-19**: `8ba7e85..51c8428` (14 commits —
  BUG-014, the BUG-003 fingerprint, BUG-015/016/017 and their closeouts) at session start, then the
  Dependabot sweep (`83607e2`), its docs closeout (`4a665e3`) and the session-close commit
  (`421cbfe`) — which is the commit that became the release.
- *Historical, now pushed:* **`develop` was pushed to `origin/develop` on 2026-09-18** (`0daf956..08655fd`, 13 commits —
  P9, P8, P7 and their closeouts). **After the push: 0 ahead, 0 behind; `main` 71 behind, 0 ahead.**
  ⚠️ **Since then, unpushed on `develop`: the BUG-014 fix (`b57211a`) and its docs closeout
  (`c2f0542`), the owner's own `c90d943`, the BUG-003 fourth fingerprint (`2ee84ea`) and its
  closeout (`4469b44`), the session-close docs commit filing BUG-015/016/017 (`8f75ecf`) and
  three docs follow-ups, then the three fixes (`9a72bb7`, `14c6136`, `f26c7ca`).** Verified
  after fetch at `f26c7ca`: **`develop` 12 ahead of `origin/develop`, 0 behind; `main` 86
  behind, 0 ahead** — this closeout adds one to each. The fingerprint and the three fixes touch
  `playwright-worker/`, which P6 already rebuilds; BUG-017's `http-worker/` change is a test
  file and its `api/` change is a schema description — no change to the five-service cutover
  and no fourth Alembic revision.
  The previous push was 2026-09-09 (`fa3c18d..a57e395`, ten commits, including P6). ⚠️ *Historical,
  now pushed — kept for the commit list:* between those two pushes, on `develop`: four docs-only commits from the first
  2026-09-11 session (`e9304b9`, `43c828a`, `2e822d9`, `f724162`), then **P9's code (`ed4d63c`)**
  and its docs closeout (`7ae5b18`), then **P8's code (`f503f8b`)** and its docs closeout
  (`34027df` + `a629b64`), then **P7's code (`24cb89c`, 2026-09-18)** and its docs closeout.
  **Verified 2026-09-18 after fetch, before the P7 commits: `develop` was 9 ahead of
  `origin/develop`, 0 behind; `main` 67 behind, 0 ahead** — the two P7 commits add two to each. ⚠️ Re-check against the remote before quoting these — that is the
  standing rule below, and this line has already been stale once in this file.
- ⚠️ **Pushing `develop` builds and deploys nothing.** `.github/workflows/build-push.yml` triggers
  on `push: branches: ["main"]` only. **That is what makes a `main` fast-forward a release** — and
  because P6 touched `api/`, `http-worker/`, `playwright-worker/`, `llm-worker/` **and**
  `coordinator/`, its `paths-filter` matches **all five** service jobs. The five-service
  simultaneous build the cutover needs is therefore what a `main` fast-forward already produces;
  what it does **not** do is drain the stream first, which is still a manual step.
- ✅ **The ADR-011 promotion is committed** as `a0714f6` (ten files, all docs, no application code),
  with this file's own follow-up on top. **Unpushed**; `main` untouched.
- ✅ *Historical:* **Deploying P6 was a five-service simultaneous release against a drained stream** —
  done 2026-09-19; the drain check is the `nats-box` pod (`kubectl -n scrapeflow exec
  scrapeflow-nats-box-… -- nats --server nats://scrapeflow-nats:4222 stream info SCRAPEFLOW`, then
  `consumer info … --json` per durable for `num_ack_pending`).
- ⚠️ **The document timeline runs ahead of git, and has for several sessions.** Work dated
  2026-09-04 → 2026-09-08 across the ADRs, backlog and this file was committed on **2026-09-02**.
  Everything created on 2026-09-03 (ADR-011, BUG-011) is dated from the clock, so ADR-011 (09-03)
  sorts *after* ADR-010 (09-08) in the registry while carrying an earlier date. That is the
  pre-existing drift showing, not a mistake in either record — **do not "correct" one into the
  other.** Decide which timeline is real before dating the next artifact. ⚠️ The session log now has **three `2026-09-03` rows** for this reason — the top two are the clock (two separate sessions on the same day), the bottom one is the doc timeline.
- ⚠️ **Re-check ahead/behind against the remote before quoting numbers** — two consecutive handoffs
  once carried counts stale by two months. Fetch first, quote second.
- Untracked `tmp/architecture.md` predates all current work (May) and is deliberately left alone.

**Tags** (annotated; the older `v1.0.0` / `v2.0.0` are lightweight):

| Tag | Commit | Marks |
|---|---|---|
| `v3.0.0` | `d9e1edb` (2026-05-13) | End of Phase 3 |
| `prephase4` | `1965953` (2026-07-28) | Pre-Phase 4 queue closed, immediately before PRD-016. Its message records what the system *is* at that point — NATS + the five hand-rolled loops, the thing the migration replaces |

⚠️ **`prephase4` and `v3.0.0` are annotated tags, so `git rev-parse --short <tag>` returns the
*tag object's* SHA, not the commit's** (`473fb68` and `a6a39d4` respectively). The table above
holds **commits**. Use `git rev-list -n1 <tag>` to get one. `v1.0.0` / `v2.0.0` are lightweight,
where both commands agree.

---

## Where the detail lives

This handoff deliberately holds **no** review findings. Every one is written out authoritatively
somewhere else, and a second copy here is how they go stale:

| Looking for | Read |
|---|---|
| What a given ADR-009 section decided, and what its review changed | ADR-009 `## Review status` → the section itself |
| Whether a note you are holding is now wrong | ADR-009's **Reversed or withdrawn** + **Amended as a knock-on** tables. ⚠️ **They cover only what ADR-009's own review changed** — a *later* ADR displacing one of its clauses cannot appear there, and one has: ADR-011 §4 vs §8d's `latest/` sequencing. Check the superseding ADR's header too |
| The live artifact-path convention | **ADR-011** — not ADR-002 §4. ✅ **Live code implements it as of 2026-09-04** (P6, `81afbb9`), across all three lanes, and **production runs it since 2026-09-19** (`421cbfe`). Historical objects keep their old-format `result_path` strings forever (no backfill, by design); the reconcile attributes both shapes |
| Phase 4 scope, sequencing, what is do-not-fix | `phase4-backlog.md` (§1 queue · §2 migration · §3 **do NOT fix** · §4 survives) |
| A bug's root cause and fix plan | `open-bugs.md` |
| How storage is counted and released, and why the meter is a materialised sum | `CLAUDE.md` → Key decisions → *Storage ledger (P8)*; the code's own docstring in `api/app/core/ledger.py` |
| What the two count meters count, per lane, and why there are two views | `CLAUDE.md` → Key decisions → *Run-counting views (P7)*; the migration's docstring (`86c780f55969`); `api/app/core/quota.py`'s module docstring |
| Why a production trap exists | `CLAUDE.md` → Key decisions (44 rows; the rationale column *is* the trap) |
| The two deferrals ADR-009 named and did not answer | `ADR-010` (Draft) — and the Schedule overlap policy it opened, in `phase4-backlog.md` §2 gotcha 6 |
| What shipped when | `git log` |

---

## Session log

Docs-only from 2026-08-04 **to 2026-09-03**; **2026-09-04 breaks that run** — P6 is the first
application-code change since `5c7fbdf` (2026-08-28), and it spans five services. Verdicts live in
ADR-009's review log; this table is only *what a session produced*.

| Date | Session produced | Commits |
|---|---|---|
| 2026-12-10 *(clock)* | **Ops: k3s leaf certificates expired (08:36 UTC) → owner restarted k3s, new expiry 2027-12-10; runbook added. Post-restart alert emails traced to Docker Hub 5xx on image scans → excluded from the `flux-errors` Alert.** | infra `dee053c`, `1bef4fb` |
| 2026-11-30 *(clock)* | **🚀 Dependabot majors (anthropic 2, mcp 2, monaco 0.58, React 19 + TS 7), 🚀 remaining minors (openai 3.60, temporalio 1.37, Go SDK 1.52) + Clerk `signInFallbackRedirectUrl`, 🚀 every pyproject floor aligned to its lock (74).** BUG-036 found and fixed (MCP logs on the stdio channel). A Flux health-check false alarm traced to one 5-min `tofu init`; infra timeout 5m → 15m. Zero open Dependabot PRs. | `33461b7` `84f7ce5` `0656211` `394c1be` `9b361ea` `24f1dc0` `8af4eeb` `9268e40` `496fb92` `1df6b6c` `54cd911` `7723c10` `d54ed67` `cae0545`; infra `841be82` |
| 2026-11-29 → 11-30 *(clock)* | **🚀 Postgres backups, 🚀 email alerts, 🚀 Dependabot minor bumps; bug list closed out.** Backups: `backup/` image (pg_dump → age → rclone, Temporal before app) + nightly CronJob to R2; the bucket, lifecycle and bucket-scoped tokens became OpenTofu via tofu-controller at the owner's ask (GitOps, not manual); first backup + restore drill passed. Alerts: Healthchecks dead man's switch on the backup + Flux failure alerts, by email, as OpenTofu; email test landed. BUG-018 closed; BUG-006/013/021 shown as released; stale §4 rows fixed; GitHub sign-in confirmed done; engine comparison re-checked, five gaps deferred past Phase 4 (memory); cluster metrics → §4 future. 21 minor Dependabot PRs released (`c134d79`), majors next session | app `aca3352` … `abb4ea4`; infra `19e68bb`, `d809643`, `635a90f`, `74e0da1`, `bae87a5`, `c8f5112`, `277cc1d` |
| 2026-11-21 *(clock, twenty-third)* | **🔧 M.1–M.14 built (one builder subagent per task, me orchestrating), 🧪 M.12 compose gate 66/66, 🚀 Release M RELEASED — Group M closed.** Destinations, the isolated delivery worker, bucket sink + undo, email sending, destination test, sinks + rollback in `PipelineWorkflow`, monitor notices to a destination, reads + SPA; infra steps 1/3/4 (M.13 = the scrape workers' NetworkPolicy). Owner ran the runbook; NetworkPolicy gate passed; MinIO `console` user removed | `8f69d11` … `d36a114` (in order in *Build state before the release*), release record |
| 2026-11-20 *(clock, twenty-second)* | **🔧 L.1–L.11 built, 🧪 L.12 compose gate passed, 🚀 Release L RELEASED — Group L closed** (delegated build, no walkthrough). Monitors slice 1: shared run builder; migration 4.12; the change gate at save; monitors API + Schedules + shared cap; delete interlocks; counter/self-pause/events; `MonitorCheckWorkflow` + admission; the check in `PipelineWorkflow` (`monitor-check`); Check now; reads + admin; SPA; monitor gate harness (24 measured checks: 3 LLM calls, 3 copies, 3 messages, 24 units). Owner pushed `main` `c46edb4..97eff8b` and verified the prod checks. Owner's rule saved: the background list waits for the backlog's end | `b7e3e7e`, `3d6aeb4`, `882b94f`, `55a0a28`, `3960e67`, `68f84ca`, `cfdc6b0`, `36b003f`, `1831909`, `03df39c`, `da1bb92`, `f0331f6`, `97eff8b`, `afa354c`, `a96eb4f`, `ec10596`, `51d0b5a`, `97bf532`, closeout |
| 2026-11-19 *(clock, twenty-first)* | **🔧 K.1–K.3 + Y.2 built, 🚀 Release K RELEASED — Group K closed** (delegated build, no walkthrough). BUG-031's run delete + permanent pipeline delete (deleted run reads as cancelled; `record_storage` locks the run); the `changed` rule + SHA-256 fingerprint; Diff + Capture; migration 4.11 drops the job lane's diff columns + `crawls.schedule_cron`. K.4 runbook; owner pushed `main` `a10f698..c46edb4` and verified a permanent delete freeing exactly its ledger bytes, plus the SPA deletes. BUG-031 closed | `04d98f1`, `30efd8f`, `eeb6f22`, `2f436fc`, `f385cf4`, `7a67bfd`, `0f86fe4`, `33599ae`, `8ddd7cc`, `362826e`, `c46edb4`, `97e948d`, `b66106b`, `19712c9`, `4de0890`, closeout |
| 2026-11-19 *(clock, twentieth)* | **🔧 J.5–J.9 built, 🧪 J.10 compose gate passed** (delegated build, no walkthrough). Mirrors record endings; the stop path (`validate-stop`); failure alerts + alert-only skip (`webhook-events`); BUG-030 (`core/egress`); run reads + SPA + BUG-018; the pipeline gate harness (42/42, worker kill, could-not-start). J-b runbook written | `3b427d6`, `936be65`, `1f0f736`, `19f78b5`, `f2a1513`, `c298014`, `fe75dd8`, `bac7a16`, `12fad79`, `6abc040`, `4fc099f`, `dd0676a`, `491a15b`, `6106207`, `ac3c1ef`, `c595f41`, closeout |
| 2026-11-18 *(clock, nineteenth)* | **🚀 J-a RELEASED; J.3 + J.4 built.** J.1 (Validate three answers, `negate`, stop mode + verdict) and Y.1 (crawl `schedule_cron` refused, four columns unmapped) explained, built, mutation-checked; J.2 runbook; owner pushed `main` `eea8344..036870c` and verified all five checks; step 0 count 0. J.3 migration 4.10 (reason/verdict/undo columns, pipeline alert rows) and J.4 (stop/negate/events config, typed run inputs) explained, built, mutation-checked | `045f598`, `3308397`, `8774907`, `9b08d49`, `036870c`, `a929340`, `0341771`, `4b58bc7`, `f5d550d`, `a037a53`, closeout |
| 2026-11-18 *(clock, seventeenth)* | **📐 ADR-016 drafted (Monitors, PRD-018's Architect pass), then 📝 owner review complete (12 rounds) and ✅ Accepted.** Handoff staleness fixed first (`217ffcf`). PRD-018, ADR-014/015 and the code read; OQ-1–14 + the LLM-key carry answered; ~20 corrections from code checks; G1–G8 answered; backlog row for pipeline admin stats | `217ffcf`, `defe073`, `574fd7a`…`dd8a984` (rounds 1–11), `2da69b7` (review complete), `9808684` (accepted), closeout |
| 2026-11-18 *(clock, sixteenth)* | **📐 ADR-015 owner review — 9 rounds, complete; ADR-014 + ADR-015 Accepted.** Plain-words walkthrough per section with examples, each claim checked against code; F1–F5 accepted; httpx `sni_hostname` pin tested; LLM-key deletion under a monitor carried to ADR-016. **🔧 BUG-024 fixed locally** (public unicast only, NAT64 judged as its IPv4; 37 tests, suite 783, mutation 4/4). **BUG-032 filed.** Owner's stance on Monitors/destinations saved to memory | `57bb301`, `86bfae6` + handoff refresh |
| 2026-11-03 → 11-05 *(clock, fifteenth)* | **📝 PRD-018 owner review — 16 rounds, complete.** Read-in from the handoff; plain-words walkthrough per section with examples and illustrations, each claim checked against code (deleted result consumer, `diff.py`, `cleaner.py`, `pipeline.py`, `PipelineEditor.tsx`, job permanent delete, schedule admission, kill switch, settings). Baseline rule rebuilt (unchanged / pre-gate / expired / superseded never baseline), version+inputs fixed, change gate renamed, fingerprint not an input, start values, waiting-check comparison, notices once per situation, OQ-14 added; Q1 = (e) drops slice 3 and OQ-12; scheduled crawls not planned. Owner steer: simplify, move polish to "not yet" | `74aa2d9` + this closeout |
| 2026-11-03 *(clock, fourteenth)* | **📝 ADR-014 owner review — 10 rounds, complete.** Owner asked for a todo list of owed reviews (design docs, ADR-012's text, four delegated code builds), then "adr 14 sec by sec". Each section checked against code: contracts' unknown-field handling, `rules.py`, the trigger and its input models (Pydantic coercion tested in the api container), the views (migration tested in a rolled-back transaction), `ledger.release_objects` / `delete_minio_object`, `_finish` and the cancel route, `webhook_deliveries` + both senders. Seven corrections, four new traps, E1–E6 answered; shared webhook send carried to ADR-015. **Then ADR-012 read in plain words, corrected ×4, retirement rule added, Accepted** | `94c2396` + this closeout |
| 2026-10-30 *(clock, thirteenth)* | **📐 Architect pass drafted (ADR-014, ADR-015) + PRD-018 drafted by a PM subagent.** Owner asked whether the pass is a review or ADRs, and whether to wait for PRD-018 → ADRs now, Draft, acceptance held until PRD-018 is drafted; no PRD acceptance step. Read both PRDs, ADR-009 §4/§14/§15, ADR-012, `pipeline.py`, `db.py`, `webhook.py`, `catalog.py`, the Validate activity, the trigger, the views, `webhook_deliveries`, admin meters, infra (no NetworkPolicies). PM handshake (new endings) folded into ADR-014 §5. | `a5a4d84`, docs closeout |
| 2026-10-30 *(clock, twelfth)* | **📝 PRD-017 owner review — 17 rounds, complete.** Read-in (handoff a day stale; caught up from git). Plain-words walkthrough per section with code checks (`webhook.py` payload, `catalog.py` timings computed in the api container, `validator.py` linear-chain rule, pipeline delete path). Added D12, D13, the reader's contract, `block_id` + `deliveries`, webhook destinations, rollback reserve, 13 success checks; corrected 2.6 h → ~3 h and the fan-out non-goal; D1–D11 agreed. **BUG-031 filed** (pipeline outputs never freed). CLAUDE.md banner + PRD bullets updated | `afbc1e2` + this closeout |
| 2026-10-28 *(clock, ninth)* | **🚀 H.1 RELEASED** (owner: infra push, `main` ff `bc30025..722f54b`; jobs + crawl verified; BUG-029 filed; step 4 `51c2d40` pushed). **🔧 H.1 BUILT.** NATS mode removed from the three workers (Go `internal/worker`, Python `worker.py`/`models.py`, `temporal_main` → `main`, NATS settings + deps), compose v1 services and the contracts NATS arm deleted; render tests ported to `test_scrape.py` (BUG-015/016/017 coverage), two Go tests to the activity; mutation 12/12; compose e2e on all three workers + a crawl; infra Deployments removed locally | `8a62da8` + docs; infra `c92e7dd` (local) |
| 2026-10-28 *(clock, eighth)* | **🚀 G.1 RELEASED.** `result_consumer.py`, the v1 dispatch arms and `JOB_LANE`/`BATCH_LANE` deleted; autouse `mock_temporal`; suite 739; mutation 20/20 (two gaps closed); compose e2e; dev drain hazard found (NATS workers behind `profiles: [v1]`); owner ran the runbook + `main` ff; infra step 3 pushed; env verified gone | `65fc93f`, `bc30025`, `fad0e7d` + closeout; infra `682cc52` |
| 2026-10-27 *(clock, sixth)* | **📐 F.0 done — ADR-013 Accepted; 🔧 BUG-023 fixed.** Plain walkthrough of F.0 and the catch-up window; owner took §5 as recommended (cap 20, paused not counted, catch-up 365 d). Then BUG-023 explained and built (per-user lock, 8 tests, 7/7 mutations). `2eba735`; BUG-023 `2983a47` |
| 2026-10-27 *(clock, fifth)* | **🚀 E.7 RELEASED, Group E closed.** Infra push (coordinator pruned), owner's `main` ff `faa1f83..261f931`, rollouts + migration 4.7 watched; owner verified a crawl and the SPA pages. Bugs closed in the docs. | docs closeout; infra `bf591bc` pushed |
| 2026-10-27 *(clock, fourth)* | **🔧 E.3–E.6 + E.10 BUILT, E.7 READY.** Owner: "plan and build from e3-e6 … get ready to deploy at e7; if possible also build e10". Crawl frontier + admission, crawl-queue activities on the Playwright worker, `CrawlWorkflow`, E.6 fixture gate (passed on compose, both engines), `coordinator/` deleted (+ infra local), SPA batches/crawls pages; BUG-024 filed, BUG-025 fixed. 695 API tests, corpus 31. | `c36bf95`, `aefc1d4`, `56cff93`, `6c1b847`, `f66ec0b`; infra `bf591bc` |
| 2026-10-27 *(clock, third)* | **🚀 E.2 RELEASED + FLIPPED.** Owner: "lets do e2". Owner ran infra push, `main` ff (`0b4ac9e..faa1f83`) and the flip push (`538ea8c`); I watched CI, rollouts, ran the budget audit (clean), the drain gate (clean) and checked the owner's 3-URL batch end to end (3/0, v2, NATS untouched). | infra `538ea8c` + this closeout |
| 2026-10-27 *(clock, later)* | **🔧 E.1 BUILT, E.2 READY.** Owner: "build it and get ready to deploy for e2 by making changes in infra repo too". `BatchWorkflow` + `finish_batch` + batch-aware job-run activities + `BATCH_LANE` + unified cancel; 24 tests (636), 26/26 mutations, 3 replay histories (26), live on compose. Infra `1e38aaa` `BATCH_LANE: 'v1'` (local). Found: E.9's pre-release audit cannot run before the release — moved to E.2 step 1 | `71e43fa` + infra `1e38aaa` + docs closeout |
| 2026-10-13 *(clock)* | **📐 ADR-010 reviewed and Accepted; ADR-013 drafted; BUG-023 filed.** Owner: "explain ADR10 in simpler words" → plain walkthrough with diagrams. Owner challenged §1's month-long parking (backlog pile-up, 10,000 jobs) → option 1, `monthly_runs` skips; found the quota check-then-insert race → BUG-023. Owner: per-user scheduled-jobs cap; `SKIP` over `BUFFER_ONE` (timelines for parked vs overrun) → ADR-013 Draft (SDK defaults verified in the api container). §2: `tldextract` 5.4.0 tested in a throwaway container → three requirements; sitemap-file gating, submitted-seed scope, drop counts agreed. Summary of both sections, then promotion. | `4723627`, `9930660`, `74da031`, `a27bee6` + this closeout |
| 2026-10-12 *(clock, later)* | **BUG-022 prompt fix built, verified live (0/20), released (`cf9d2fb`); R6 rerun PASS; secrets closed; C.12 click-through + fix released (`28c881b`); stuck run closed.** Owner: "lets fix up this bug first" → extraction instruction in the user turn (not system — templates); owner's Modal token rotated (secret `--force` + rollover; README `7cb360e` in `scrapeflow-modal`), new LLM key `6f85a1a0…`; leaked `sf_` key confirmed revoked by hash. Click-through: pipeline outputs lacked Preview/Download → shared `ContentViewer`. Stuck run `8efa14c6…` closed and pipeline `60c31b42…` soft-deleted by SQL at the owner's word. Owner released `28c881b` and closed the session without a rollout watch. | `fa24fee`, `9173837`, `cf9d2fb`, `d96193c`, `b405c00`, `b61632b`, `28c881b`, `5800c7e` + this closeout |
| 2026-10-12 *(clock)* | **🚀 C.13 built, C.14 released, BUG-022 filed/fixed/released, R6 PASS.** Owner: "go with patched and the replay test; build c13 and do c14". ADR-012 (Draft), replay corpus + CI gate, `PIPELINES_ENABLED`; owner ran the `main` ff (`6675f17..1793c60`). R6's first runs found BUG-022 → fixed, released (`03f72f8`). R6 script fixes (`7e1cfaf`). Loop investigation against the owner's Modal endpoint (token file deleted after): system instruction 0/20 vs 4/10, not built. Owner's full rerun: **R6 PASS**, recorded in PRD-016, backlog C.14, `CLAUDE.md`, `open-bugs.md`, this file. | `c86a9d9`, `3325534`, `626192b`, `1793c60`, `4965e9d`, `03f72f8`, `c62f5a4`, `7e1cfaf`, `3dae1fd`, `def7156` + this closeout |
| 2026-10-11 *(clock, third session)* | **🔷 C.9 → C.12 built (local).** Read-in; owner: "i'll let you do everything until c13; no need for any walkthrough"; asked what C.13's check is → answered (Worker Versioning, Architect call before C.14). Built one task at a time, each tested, mutation-checked, live-checked on compose and committed: C.9 Webhook activity, C.10 cancel endpoint, C.11 reads + WS + BUG-009, C.12 SPA pages + reconnecting socket. Docs: backlog (four rows, four *Built* notes, open items 2 and 7, stale C.8 row), PRD-016 R6 payload decision, `open-bugs.md` + `phase4-backlog.md` (BUG-009), `CLAUDE.md`, this file. | `5b14291`, `66abdeb`, `88e8024`, `c2590af` + this closeout |
| 2026-10-11 *(clock, second session)* | **🔷 C.8 built (local).** Read-in; owner: "do c8". Illustrated scrape → clean → validate → LLM walkthrough; three calls asked before building (denylist MVP, `history/{artifact_id}/clean.md`, `jsonschema` in worker + API) — all took the recommendation. Built worker activities on a `content` queue in the LLM worker process, API contracts + workflow branches, save-time schema meta-validation, contract arms, tests; 15 mutations (stale-`.pyc` false catches found and re-run); live on compose, three pipelines + a 422. Owner: "commit it as two", then "close this session". *(Rows for the C.3 → C.7 sessions were never added; their record is the Current-state blocks.)* | `d75c7b2`, `6cfef04` + this closeout |
| 2026-10-01 *(clock, second session)* | **🔷 C.2 built (local).** Read-in. Two open questions asked before building: own revision (4.5) and the slot rule (run `running` AND a `running` block) — both took the recommendation. Built models, migration 4.5 (views + CHECK hand-written), ledger kwarg + release helper, 8 tests; round trip with `pg_get_viewdef` diffs, five schema mutations each failing its own test, 311 tests. Owner: "close out c2 and commit". | `b5d0f94` + this closeout |
| 2026-10-01 *(clock)* | **🔷 C.1 built (local) — Group C opens.** Read-in. Concepts at the owner's request: what a pipeline is (recipe of blocks, `PipelineWorkflow` as interpreter, Group C = the API→Temporal→Postgres bridge, D reuses it); the four C.1 tables; failed-run artifacts and the four retry layers. Owner calls: run-level `error`, `result_path` only on `completed`, indexes delegated. My RESTRICT-vs-NO ACTION "trap" tested on dev Postgres and withdrawn; FK explanation redone from scratch after the owner said it mixed everything. Built models + migration 4.4 (round trip, `alembic check`, constraint behaviour in a rolled-back transaction, 303 tests); owner: "commit and push dev". | `9bdb3a5` + this closeout |
| 2026-09-30 *(clock, fourth session)* | **🔷 B.9 — PLAYWRIGHT PORT RELEASED; Group B complete. BUG-020 closed. PyJWT released.** Read-in; owner's prod `pip freeze` matched the lock (`patchright` 1.63.0; Chrome binary unlocked — noted). Owner delegated the graceful-shutdown call → 630 s / grace 660 s. BUG-020 closed on the owner's prod probe (401). B.9: probe `--engine`, infra manifest, release `a11cce6` + infra `9ebb305`, both Playwright Deployments green, poller listed, Chrome 154.0.8037.92; gate passed (`18f1a13f59dcc2ad` both; a first v1 try sent as `http` by mistake is ignored). PyJWT 2.13.0 → 2.15.1 (10 alerts), verified through Clerk's real `verify_token`, released `6675f17`, alerts fixed. | `cdbb8c2`, `43be066`, `a11cce6`, `5da9460`, `33bb2db`, `e57f163`, `6675f17`, this closeout; infra `9ebb305` |
| 2026-09-30 *(clock, third session)* | **🔷 B.8 built (local).** Read-in; owner: "build b8 but dont commit", then took over ("im building this myself"). Q&A while the owner wrote the robots step: raise, don't return (Go's empty struct is only a placeholder); four fixes to the draft (missing `await`, fail-open, structlog call, activity name `Scrape`); why robots sits above the `try` (nothing to clean up or classify). Owner: "only build activity.py" → full activity; "do the temporal_main edits" → entry point, duplicate heartbeat setting removed, shutdown placeholder; live against compose Temporal. "mimic go; extract it" → `worker/scrape.py` shared by both modes. "build all" → lockfile, `WORKER_MODE`, API queue + contract, tests (activity, entrypoint, NATS wall — mutation-checked, the NATS branch was uncovered), compose service end to end. Found the stale-Xvfb-lock restart failure (local only). Prod `pip freeze` refused by the classifier → owner item | `c405124` + this close |
| 2026-09-30 *(clock, second session)* | **🔷 B.7 — LLM PORT RELEASED.** Read-in; owner: "okay do b7". Infra `app/llm-worker-temporal.yaml` (grace 420 s, no NATS env) + kustomization + README; 120 llm-worker / 50 contract / 302 API green; prod baseline taken. `main` ff `ef68942..1717032` (api + llm-worker); Flux bumps; infra rebase — `1807870` conflicted with the api tag bump, kept both; tag hand-set; classifier refused the infra push, owner pushed `3179f48`. Verified: poller on `llm`, workflow-worker PID 1 = venv python, NATS consumer unchanged, `anthropic` 1.9.0 with the fix. **Open: the owner's prod `probe_llm.py` 401 closes BUG-020.** | `6a85d40`, close; infra `bbc101a`, `3179f48` |
| 2026-09-30 *(clock)* | **🔷 B.6 built (local) + BUG-020 filed and fixed.** Read-in; mentoring on B.6's design and its NATS mirror; the five open questions re-explained in plain terms → owner agreed all five (recorded). Built steps 1–5 (lockfile + caps, settings, activity, Temporal entry point, tests — mutation-checked); smoke test found the PID-1 early-SIGTERM stall (fixed). Step 6: compose service + `LLMProbeWorkflow`/`probe_llm.py`; stub cold-start run green; fake-key run found **BUG-020** (Anthropic broken in prod, `anthropic` 1.9.0) → fixed, filed. Owner: release waits for B.7. Then: "what would PYTHONUNBUFFERED do" → withdrawn (structlog flushes), found `llm.py`'s stdlib logging dropping INFO → switched to structlog; "also fix the kill bug for api" → reproduced a `uv run` PID-1 stall on the workflow worker, fixed (venv python + handlers, verified on the prod target as `appuser`), infra `1807870` held for B.7; API's own `uv run uvicorn` → **BUG-021** (fix later). | `f2738fb`, `fa43db2`, `1207f69`, `012b0c0`, `dc086a0`, `698fbdd`, `63e7fbe`, `0e54897`, `b75e076` + this close; infra `1807870` |
| 2026-09-29 *(clock, fourth session)* | **🔷 B.3 → B.4 → B.5 — GO PORT RELEASED.** Read-in. B.3 ("no need to explain"): infra manifest, dry-run clean, verified the manifest's exact env on the local image; owner Q&A on RollingUpdate vs Recreate (Ready ≠ works without a readiness probe) and on Flux setter markers (enough; `update.path` covers `app/`). B.4 built on "build b4; script deletes the object": workflow, two constants, script, two tests (mutation-checked), 300 API tests, compose end-to-end. Owner: reuse activity name `Scrape` for Playwright (B.8 renamed). **B.5 on "do b5 prod release":** `main` ff, four images, five rollouts green, B.3 rebased with hand-set tag and pushed, `go-worker` unchanged, workflow-worker drain verified in prod. Prod probe and DB read refused by the classifier → owner ran both. Gate: `example.com` equal on both paths; `govindappa.com` mismatch traced to Cloudflare's per-request script | `ccb277d`, `d7138cb`, `ef68942` (released) · infra `e70fbe9` (deployed) + this closeout |
| 2026-09-29 *(clock, third session)* | **🔷 B.1 + B.2 built — Group B opens.** Read-in; mentoring on B.1's field set (why `engine` goes: the task queue picks the worker as the subject does today). Owner: Pydantic, drop `engine`, "build ScrapeInput" → then ScrapeOutput, LLM contracts, the three worker twins and the `contracts/` arm (fixtures both directions, mutation-checked; Go fixture regen needs `-count=1`). Owner: **no rationale docstrings** (memory). Q&A on showing `running` under Temporal → mirror activity (ADR-009 §11) → **D.3 corrected** (mirror `running`/`processing`; `running` = scheduled; `ScrapeInput` builders). Owner caught that I had settled two posed questions myself → asked, all confirmed as built (memory: ask before building). **B.2:** shared `internal/scrape`, `Scrape` activity, `WORKER_MODE`, Go 1.26 for SDK v1.49, cross-language smoke from a Python workflow, SIGTERM drain; owner code walkthrough (entrypoints, why three packages, activity name vs queue, registration); owner calls: two log lines, compose service in B.2. Found: dev NATS backlog ~1.69 M with no dev http-worker; pre-commit's golangci-lint path dead | `01c2087`, `21fcf26`, `804ccca`, `ecc968e`, `aa09e54` + this closeout (all `develop`, unpushed) |
| 2026-09-29 *(clock, second session)* | **🔷 A.6 built, then A.8 — ENGINE UP RELEASED, then A.9 — GROUP A COMPLETE.** Read-in; flagged that prod's api image predates A.5, so A.6 cannot go out before A.8's ff. Owner: "do A6 complete and dont push until A8" → manifest + kustomization + README in the infra repo, server dry-run clean, committed unpushed. Verified the exact k8s command and env on a locally built **production-target** image as `appuser` against the compose Temporal: started, ran `HelloWorkflow`, drained on SIGTERM. Found: no new `ImagePolicy` needed (setter marker); both Fernet keys required. Docs: backlog (A.6 status + *Built* note, A.8 push order), this file. **Then owner: "go do prod deploy; this and k8s repo"** → `develop` pushed, `main` ff to `ce614d8`, api image built + Flux-bumped + rolled out, A.6 rebased with its tag hand-bumped and pushed (`ddde657`), worker Running, `HelloWorkflow` COMPLETED in prod, capacity before/after recorded, no backups found for either Postgres (owner item). Docs: backlog (A.6/A.8 status, A.8 *Done* note), `CLAUDE.md` (status banner, deployed code), this file. Owner Q&A in plain words: `worker_main` is the entrypoint of the *workflow-worker pool* only (scrape/LLM activities stay in their own services on their own queues); why it lives in the api image (shared domain logic, not only DB/MinIO calls); one image, two Deployments, two commands. **Owner: "do a review if we have missed anything"** → found C.5 never put the Temporal env on the API Deployment (default `localhost:7233`), stale engine-up pointers in three docs + memory, no backup for the app Postgres either; SIGTERM drain unverified in prod. **Owner: backups deferred post-Temporal (§4 row); "do 1 as part of stage A"** → **A.9** — `app/api.yaml` env, infra `7ae6a9b`, pushed on "push", API restarted cleanly, `connect()` verified from inside the prod API pod. Memory: release-policy corrected (engine up needed an app release; the new-manifest-tag rule; BUG-019 script form) and the test-command index line fixed | `ce614d8` (released) · infra `ddde657`, `7ae6a9b` (deployed) · docs `0ed557c`, `5df9839`, `39d84fa`, `05c37c9` + this closeout |
| 2026-09-26 → 09-29 *(clock, one session over four days)* | **🔷 A.5 built and verified locally; A.7 complete.** Read-in; owner: "list the A items as a checkbox", then "break up A5 into small parts" → a nine-step checklist, worked **one step (often one sub-item) at a time**, each committed on "commit". Long concept detours at the owner's request, all in plain words and diagrams mapped onto today's `/jobs` → NATS → workers → `result_consumer` flow: what a task queue is (a named to-do list on the server; workers poll), server vs workflow vs worker vs activity, why a worker is not generic (it runs only what it registered), why the LLM worker hosts no workflow, fixed vs variable recipes (`PipelineWorkflow` interprets a stored block list — ADR-009 §4/§6, Group C), the pipeline endpoints, the `app.state` client (C.5, not now), the signal/drain code line by line, the `docker compose run --entrypoint temporal` idiom, and that tests run on a private in-memory server. Owner decisions: queue naming, `RetryPolicy(maximum_attempts=3)`, dataclass inputs, 20 s drain, `WORKFLOW_QUEUE` in tests, the failure-path test. Owner ran 6h by hand from a printed procedure. **Found:** bare `python` in the api image has no packages → A.6's command corrected; A.8's CLI-in-pod step corrected; my own wrong "correction" of the test command withdrawn. 283 API tests. Docs: backlog (A.5/A.7 status, A.5 *Built* note, A.6/A.7/A.8 corrections), this file | `9a365d0`, `831b22f`, `3eea07f`, `a179e7c`, `c1ba298`, `147f3fb` + this closeout (all `develop`, unpushed) |
| 2026-09-25 *(clock, second session)* | **🔷 A.4 — Temporal Web UI built, deployed, verified in prod; A.4 ✅.** Read-in; owner: "code up both and commit and push; this to dev and k8s to prod" → compose `temporal-ui` (2.54.1, own version var) verified against the local server and namespace; infra manifest (ClusterIP only, `/healthz` probes), kustomization line, README section + DNS row, `--dry-run=server` clean, committed and pushed; Flux applied, rollout green, verified through a port-forward. Owner opened it in a browser on 8081 (local compose holds 8080) → the README's "keep 8080" advice (mine, untested) tested and withdrawn: writes are CSRF-token gated, not origin-gated; docs now say `8081:8080`. Docs: backlog (A.4/A.7 status, A.4 body), infra README, this file. Session closed at the owner's "finish this session"; next is A.5 | infra `cd7b36c`, `eb94302` · app `fd71f69`, `26731eb` + this closeout |
| 2026-09-25 *(clock)* | **🔷 A.3 — namespace registration built, deployed, verified in prod; A.3 ✅. BUG-019 filed.** Read-in; owner asked where a namespace lives, what a namespace is, and whether other services' namespaces collide → explained (a row in `temporal.namespaces`; isolates IDs/queues/retention per namespace, not compute or access). Owner: "start A.3; build on both local and server but do not commit" → script + compose one-shot verified locally (create, drift-reset, unreachable → exit 1), k8s Job `kubectl apply`'d and verified. Spotted the cleanup CronJob `Failed`; owner: "check the logs" → pod gone, reproduced on the deployed image: never succeeded (BUG-019). Owner: "file it … push and verify on prod … commit dev and push origin, not prod" → BUG-019 filed, infra pushed + Flux adoption verified, app committed on `develop` and pushed. | infra `60b0aee` · app (this commit) |
| 2026-09-22 *(clock, second session)* | **🔷 A.2 — k8s half built, deployed, verified in prod; A.2 ✅.** Read-in; owner: "lets do a2 k8s part; explain your approach" → the four-object manifest, the compose→k8s mapping (init container not Job; `Recreate` as a decision; tcpSocket probes; the two password names; mount the subdirectory only), sizing against the node (168 % CPU limits), and two things the backlog lacked: `NUM_HISTORY_SHARDS` is immutable after first start, and the CLI lives in admin-tools. "how will bind the setup and dynamicconfig files" → ConfigMap → volume → volumeMount, no exec bit, directory not subPath so dynamic config refreshes live. "ah okay we are duplicating it?" → yes for the script (kustomize cannot cross repos; A.1's precedent; app repo canonical), no for dynamic config (per-environment). "okay build all but dont commit" → manifest (script spliced by `sed`, `diff`-identical), kustomization line, `--dry-run=server` clean, compose `NUM_HISTORY_SHARDS: 4`, local server recreated and SERVING. "do all" → both commits; the classifier blocked the infra push (owner pushed). Flux ~60 s; schema 0.0 → 1.19 / 1.14; Ready +70 s; zero boot errors; SERVING; `rollout restart` → zero updates. Node 168 → 175 % CPU limits. Docs: backlog (A.2/A.7 rows, A.2 body, A.7 progress), infra README, this file | `a0008af` + this closeout; infra `e8f32e1` (`main`, deployed) |
| 2026-09-22 *(clock)* | **🔷 A.2 — TL call reversed, then local half built and verified.** Read-in, then owner: "whats auto setup mode?" → explained the auto-setup entrypoint (wait → create → setup/update-schema ×2 → namespace → exec server) as Alembic-on-startup for Temporal. Owner: the Docker Hub page says **deprecated** → verified (last tag ~8 months old) and read the replacement — `samples-server/compose/docker-compose-postgres.yml`: `temporalio/server` + two `admin-tools` one-shots (schema, namespace). "update the backlog" → A.2 rewritten with the original call struck through, init-container shape for k8s, two-images-one-version trap, no-`create` rule; A.3 gains the reference confirmation + the typo warning; A.7 / A.1 / `temporal-full-migration.md` §7 swept. Explained dynamic config (static vs dynamic, value/constraints, what C.13/E.0 will add, what must *not* go there — `limit.blobSize`, retry policies, retention). Then, one block at a time on "go": `setup-schema.sh` → compose services → bring-up. Verified: schema 1.19 / 1.14, dynamic config accepted, SERVING, second `up` = zero updates. Docs: backlog (status, A.2 body, A.7), this file | A.2 commit + this closeout |
| 2026-09-21 *(clock, second session)* | **🔷 A.1 — k8s half built and verified in prod; A.1 ✅.** Owner: "are we done with a1? we only did local setup; we also need to do k8s too right?" → the ordering is **per task** (local → k8s → next), not all-of-Group-A-locally-first; the previous handoff's "next: A.2 locally" corrected. Explained the local→k8s mapping (StatefulSet/PVC/Secret/ConfigMap, the `PGDATA` and PVC-outlives-StatefulSet traps) and that the *entrypoint*, not the StatefulSet, creates both databases; on "build it" wrote `infrastructure/temporal-postgres.yaml` + kustomization line + README Secret section in the infra repo, `kubectl apply --dry-run=server` clean, node headroom read. Owner created the Secret; push needed a rebase over 13 Flux image-update commits; Flux applied in ~35 s, pod ready in 21 s, boot log + `\l` from the pod = the Verify line. Committed A.1's local half + backlog on `develop`. Answered "where did we mention the volume" — `volumeClaimTemplates` → PVC `data-…-0`, `local-path`. | `f8e99bf` (app, `develop`); infra `de903a2` (`main`) |
| 2026-09-21 *(clock)* | **🔷 A.1 — local half built.** Owner: "lets start with A.1 … lets first do local setup first and then change on k8s" → the Group A ordering call, recorded in the backlog. Explained the why (a second *instance*, two *databases*, who owns database existence vs schema) and let the owner drive; on "write only the docker-compose for new db" wrote the `temporal-postgres` service + volume; on "write the init script and bring up the new db" wrote `docker/temporal-postgres/init.sql` and started the service — first `up` failed on a host-port clash (5433 held by another project's container → 5434), second `up` ran the hook: `\l` lists `temporal` and `temporal_visibility`, 0 tables each. Answered "how does temporal know which db is which" — by name, `DBNAME`/`VISIBILITY_DBNAME` in A.2. Docs: backlog (ordering note, A.1/A.7 statuses and bodies), this file. Session closed at the owner's "i'll start a new session for next" | *(uncommitted at close; committed the next session as `f8e99bf` + this closeout)* |
| 2026-09-20 *(clock)* | **🔷 Tech Lead persona — the Phase 4 implementation backlog written.** Owner: "take the persona of tech lead and divide the temporal stuff into a backlog list and i'll go through 1 by 1". Read ADR-009 (§2, §3–§11, §13, §15, §16, the closing blocks), `phase4-backlog.md` §2, `temporal-full-migration.md`, PRD-016 R1–R6, ADR-010's header, the infra repo's manifest layout and the code sites the tasks cite. Produced `docs/project/phase4-implementation-backlog.md` — 56 tasks + 3 docs items, nine groups = the §16 named steps, per-task why/location/what/verify/depends-on/cites, 14 🚀 release points, a status-table tracker, a non-negotiables table. **Three TL calls** (workflow worker = api-image entrypoint; Clean/Validate on the LLM deployment; crawl fetches on the Playwright deployment) and **eight open items** raised, two with teeth (D.2 dedup/diff must port at the job cutover for R5; I.1 Alembic-on-startup races at two replicas). Pointers added in `phase4-backlog.md` §2, `CLAUDE.md`, this file. Session closed at the owner's "done for now"; **uncommitted** | *(uncommitted at close)* |
| 2026-09-19 *(clock, release session)* | **🔷 THE QUEUE'S RELEASE — `main` fast-forwarded to `421cbfe`, five services deployed, production reconciled and swept.** Owner: "drain the nats queue" (verified empty: 0 messages, 0 outstanding acks, 4 consumers) → "do ff main and watch rollout; also verify the prod tables" → all five `rollout status` green in 4.5 min, three Alembic revisions applied, schema verified column-by-column, `last_seq` unmoved through the cutover. Owner logged in (Clerk SDK 7.0.0's first real verification — passed) and clicked through the SPA. Then the three scripts, dry-run then `--apply` at the owner's "yes" each time: reconcile (35 recorded, 11 Q6-era orphans deleted, **counter already exact**), sweep (36 `latest/` deleted), audit (nothing). Bucket = ledger = meter. **Found on the way:** the reconcile's dry-run preview read an empty ledger and said `→ 0` (fixed, `8608c0c`, one mutation-checked test); the admin *Storage used* card is a 300 s Redis-cached bucket sum and showed the mid-sweep figure to the byte; one blank playwright `fetch_error` (nats-py's bare `asyncio.TimeoutError`, §3 row); **BUG-018 filed** (SPA caches the Clerk token for its own 60 s lifetime — owner's pre-existing "Failed to load" report; tabled until after Temporal). Docs swept: `CLAUDE.md` (status banner, queue bullet, six statuses, two key-decisions rows), backlog (banner, §1, §3, §4, Sequencing, two change-log rows), `open-bugs.md` (eight status blocks + BUG-018), `temporal-full-migration.md` (entry condition), this file | `19fd34e`, `8608c0c` + this closeout |
| 2026-09-19 *(clock)* | **🔷 Dependabot cleared — 58/58 on the three scanned manifests, before the release.** Owner: "lets push dev to origin first" (done, `8ba7e85..51c8428`), then "lets deal with dependabot now before we merge with main". `api/`: seven packages re-locked, direct floors raised; the `cryptography>=50` fix **forced `clerk-backend-api` 7.0.0** (no 6.x allows it) — v7 inspected in a scratch venv, the two auth symbols and `users.get()`'s `email_addresses` shape unchanged. `frontend/`: `dompurify` via `overrides` (monaco pins it exactly), `react-router-dom` **→ 7.18.4** (two advisories have no 6.x patch; unreachable here; tree is trivially portable), three browserslist-family transitives. `http-worker/`: `x/net` 0.55.0. **BUG-013 step 3 folded in** — `npm ci` from the lock in `api/Dockerfile`, verified by a production-target build. Every alert re-checked locally against the new locks. 280 API + 29 contract + Go green. ⚠️ Caught in the audit: a `jq` set `overrides` rather than merging, dropping the `js-cookie` pin for one resolve. Docs: `open-bugs.md` (BUG-013 status + fix list), backlog (change-log row, §4 row), `CLAUDE.md` (BUG-006/013 in the open list), this file | `83607e2` + docs closeout |
| 2026-09-20 *(clock)* | **🔷 BUG-015, BUG-016, BUG-017 BUILT.** Built one at a time at the owner's direction ("lets fix bug15; do not state the approach fix it and test it" → "pick up bug16" → "explain bug 17" → "build it"), each committed before the next, docs batched at the end. BUG-015: `wait_for_load_state(wait_state, timeout=timeout_ms)`; two tests on the kwarg (explicit 90 s and the worker default), both `KeyError: 'timeout'` on the old worker. BUG-016: `css` out of the route glob; the test feeds the registered glob to Patchright's own `glob_to_regex_pattern` and asserts per-URL, failing on the old glob with `route-chunk.css must not be aborted`; primer field row corrected. BUG-017: `unquote()` on both credential fields; `Field(description=…)` on `proxy_url`; playwright test asserts the decoded pair at `new_context`, Go `TestWithProxy` asserts the decoded `Proxy-Authorization` header at an `httptest` proxy (Go unchanged — a regression pin). **177 playwright (173 → 177), Go fetcher, 68 API job tests green.** At close the owner revoked the API key pasted on 2026-09-19 (*Outstanding* 6a). Docs swept: `open-bugs.md` (three status blocks), backlog (change-log row, three §4 rows, the sequencing line), `CLAUDE.md` (open list), this file | `9a72bb7`, `14c6136`, `f26c7ca` + docs closeout |
| 2026-09-19 *(clock, second session)* | **🔷 crw engine comparison — written, deferred.** Owner brought fastCRW (`us/crw`) and asked what ScrapeFlow lacks or could have done better, speed excluded. Cloned and read the engine's policy modules (SSRF, deadline, reserved semaphore, detector, egress latch, preference, breaker, host limiter, URL filter, robots, sitemap, untrusted-content fence, structured extraction + basis, diff/snapshot, capabilities, error taxonomy) against the corresponding ScrapeFlow code; every finding anchored to a `file:line`, the SSRF range gaps verified on the API's Python 3.12. Written as a new §crw in `docs/guides/competitor-research.md` (A: seven v1 bugs, none filed · B: output-quality gaps → PRD-016/018 · C: mechanisms → Phase 4 decisions · D: where ScrapeFlow is ahead). **Owner's call: deferred until the Temporal pipeline is finished.** Swept: `CLAUDE.md` Phase 4 bullet; this file's reference table, current state, *Outstanding* item 5 | docs-only |
| 2026-09-19 *(clock)* | **🔷 BUG-014 FIXED.** Built at the owner's direction ("lets fix bug14") from the pick-up the previous handoff wrote out, then audited. `ondelete="CASCADE"` on `crawls.user_id` + `batches.user_id`; migration `9a1ebad3fca2` (autogenerated from a one-off container with the api **paused**, so the hot-reload trap never fired; dedup-index false positive stripped; the unnamed replacement constraints named so the downgrade runs); one test deleting a user who holds a crawl page and a batch run, each with a ledger row — mutation-checked by downgrading the DB, where it fails with the bug's own `ForeignKeyViolationError`. **280 API tests green** (279 → 280); `alembic check` reports only the standing dedup false positive. **Decision resolved by placement, not taken:** the filing left "rides the release or ships later" to the owner — it is on `develop` before the release, so it rides it as the third revision. **Found by the build:** the P7 views read both columns and need no drop/recreate for a constraint swap; the pause-then-`run` procedure sidesteps the hot-reload race entirely. Docs swept: `open-bugs.md` (BUG-014 fixed, two build notes), backlog (change-log row, §4 row, Sequencing's revision count), `CLAUDE.md` (open list, queue bullet), this file. **Then, same session: BUG-003 fourth fingerprint.** Owner exercised the detector against Amazon, Flipkart (both genuine — stealth passing) and Myntra (a 481 B "Site Maintenance" 200 stored as `completed` — a Tier 2 list miss). Root-caused by fetching the URL from a residential IP and from a pod: **egress is an OVH Singapore datacenter IP**, Myntra denies it with an outage-shaped page. One Tier 2 entry (`contact your administrator`), verbatim fixture, 173 worker tests, mutation-checked. Docs: `open-bugs.md` (BUG-003 addendum), backlog (change-log row, P2 row), `CLAUDE.md` (Deployment egress bullet, bot-wall row trap), this file. **Then, with the owner's residential proxy on the job: three worker bugs filed, none built — BUG-015** (wait strategy ignores `timeout_seconds`), **BUG-016** (`block_images` aborts CSS → SPA error boundary, confirmed by toggling it), **BUG-017** (proxy credentials decoded by Go, not Python — found by reading). Session-close audit also corrected the handoff's "coordinator crash-loops in prod" (local dev; prod has 0 restarts in 131 d) and recorded the owner housekeeping (rotate the pasted API key, delete the poisoned test jobs). Session closed long; **building is next session's first item** | `b57211a`, `c2f0542`, `2ee84ea`, `4469b44` + session-close docs |
| 2026-09-18 *(clock)* | **🔷 P7 BUILT — the pre-migration queue is empty.** Built straight through at the owner's direction ("fix this"), then audited as a whole. Migration `86c780f55969` creates **two views** — `quota_run_units` (fetches, monthly) and `quota_active_submissions` (submissions, concurrency) — read through `Table` objects on a private `MetaData` (`app/models/quota_views.py`; `compare_metadata` confirmed autogenerate sees only the standing `idx_webhook_deliveries_dedup` false positive); `core/quota.py`'s two count queries name no table; `check_crawl_quota` on `POST /crawls` (monthly pre-checked with `batch_count=max_pages`); `DELETE /crawls/{id}?permanent=true` through `ledger.release_crawl_objects` with the job path's 503 rule, deleting the crawl with a Core `DELETE` so Postgres cascades (the ORM would NULL the children's NOT NULL `crawl_id`); `scripts/audit_crawl_quota.py` (read-only). **279 API + 29 contract tests green** (266 → 279: 9 quota + 4 crawl); the three meter-change tests were mutation-checked against the old queries and fail exactly as they should; `EXPLAIN` confirmed the `user_id` predicate is pushed into every view arm. **Decisions taken in the build, not in any filing:** two views not one (queued crawl has no unit row — ADR-009 §3's mechanism refined, decision unchanged, and the ADR cannot say so itself); the per-page storage insert deferred to the `CrawlWorkflow` port (its only v1 site is BUG-008). **Found by the build:** 🔴 **BUG-014** (admin user delete 500s on the `crawls`/`batches` FKs — verified in a rolled-back transaction, filed to §4, not fixed); on v1 every crawl holds a slot forever (BUG-008, the audit script says so); a stashed migration file under the hot-reloading API fails every startup until it is back; "for a year" nearly went into a docstring again (crawls shipped 2026-04-17 — five months). Docs swept: backlog (P7 row, two change-log entries, queue, sequencing, BUG-014 row), `open-bugs.md` (BUG-014, two P7 notes under BUG-008/BUG-012), `temporal-full-migration.md` (view entry, entry condition), `CLAUDE.md` (queue, P7 bullet, a new Key-decisions row, BUG-014 in the open list), this file | `24cb89c` + docs closeout |
| 2026-09-15 *(clock)* | **🔷 P8 BUILT — the storage ledger, and BUG-007 with it.** Built straight through at the owner's direction ("fix this completely"), then audited as a whole. `storage_objects` + migration `0c73753d5138`; `app/core/ledger.py` as the single writer/releaser; the consumer records every stored object — the LLM extraction *and* `screenshot_paths`, which it had ignored since the field was added (BUG-004 facet 2 closes for free); all three delete endpoints and the nightly cleanup enumerate rows; `reconcile_storage_ledger.py` for production's history. **266 API + 29 contract tests green** (255 → 266: 6 converted, 11 new); the two load-bearing tests were mutation-checked. **Decisions taken in the build, not in any filing:** materialised counter (not a live `SUM`); 503 on a failed release; a run that fails accounting holds nothing; `crawl_page_id` added now so P7 is a consumer. **Found by the build:** the hot-reload migration trap dropped `idx_webhook_deliveries_dedup` (recovered by hand — see *Current state*); `api/scripts/` was never mounted into the api container, so script imports and the P6-era "verified" sweep ran the image's baked copy (mounted now). Docs swept: `open-bugs.md` (BUG-007 fixed, BUG-004 facet 2), backlog (P8 row, queue, change log, sequencing), `CLAUDE.md` (queue + a new Key-decisions row), this file | `f503f8b` + docs closeout |
| 2026-09-11 *(clock, second session)* | **🔷 P9 / BUG-011 BUILT — the second code item of the pre-migration queue.** Built piecemeal at the owner's direction (job branch → batch branch → builder move → tests), then audited as a whole. `_recover_stale_pending` routes by whichever FK is set; batch runs rebuild from `batch_items` + `batches`; all four skip sites log at warning; the SAWarning that was BUG-011 showing in the test output is gone. **One finding not in the filing:** `create_job` had its own inline message builder, so the job lane already had the duplication the batch lane was about to gain — both lanes' builders moved to **`api/app/core/dispatch.py`** and all five dispatch sites call them (owner accepted the scope). Two tests pin dispatch-vs-recovery byte equality per lane; mutation-checked. **255 API + 29 contract tests green.** 🔷 **Knock-on recorded, not claimed as a fix: BUG-001's symptom is gone by construction**; mechanism 4 is untouched. Two small things caught in the audit: a docstring I wrote said batch went unrecovered "for a year" (it shipped 2026-04-22 — under five months; corrected), and `ScrapeMessage`'s docstring listed dispatchers by file (stale after the move; corrected). Docs swept: `open-bugs.md` (BUG-011 fixed, BUG-001 annotated), backlog (P9 row, queue, change log, BUG-001 §3 row — its `scheduler.py:131` pointer dropped), `CLAUDE.md` (queue bullet + a new Key-decisions row), this file | `ed4d63c` + docs closeout |
| 2026-09-11 *(clock)* | **Docs + decisions only — no application code.** Deploy-path audit of what a `main` fast-forward actually does, against the infra repo: **the deploy is automatic** (five `ImagePolicy` objects at 1m + `ImageUpdateAutomation` writing tags back to the infra repo), so a push needs no manual tag bump. **Four findings, none of them in any doc.** 🔴 **`api` and `http-worker` are `strategy: Recreate` at `replicas: 1`** — the old pod stops *before* the new one starts, so there is a real outage window on every release **and no fallback if the new image fails**; ⚠️ **the other three default to `RollingUpdate`, which at `replicas: 1` resolves to maxSurge 1 / maxUnavailable 0**, so a crash-looping image **stalls the rollout and leaves the old pod running** — good for uptime, **wrong for the P6 cutover**, because it silently leaves a **v2 worker against a v3 API**, and a bad `schema_version` is *acked and discarded*, not retried. **So verify `rollout status` per Deployment, not pod health.** ✅ The `flux-system` Kustomization has **no `wait: true`**, so a crash-looping coordinator (BUG-012) cannot block the other four reconciling — **ignoring crawls is safe**. ✅ The nightly `scrapeflow-cleanup` CronJob runs **from the API image** with MinIO delete rights and upgrades silently with it — checked and **unaffected by ADR-011**: it reads `result_path` from the DB and matches `startswith("history/")`, never constructing or parsing a path. ✅ **Zero Alembic revisions `main..develop`** — this release runs no migration. 🔷 **BUG-013 filed** (5 of 7 dependency manifests resolve at build time, so the tested image and the deployed image are different artifacts) — **carved out of BUG-006 deliberately: visibility vs reproducibility, neither closes the other.** Its new half is the **frontend**, which BUG-006 counts among the three *scanned* manifests: `api/Dockerfile` copies only `package.json` before `npm install`, so **the lockfile is absent from the step that resolves versions** and those 21 alerts have never described the shipped bundle. 🔷 **Two release-cadence decisions taken** — the pre-migration queue ships as **one** `main` fast-forward, and the migration then ships **per-flow, one push per ADR-009 §16 step**; a `main` freeze was weighed and dropped, so **§16 stands as written and no superseding ADR is needed** | `e9304b9`, `43c828a`, `2e822d9` |
| 2026-09-04 | **🔷 P6 / BUG-005 BUILT — the first code of Phase 4's pre-migration queue.** `schema_version` 2 → 3 across five services; 598 tests green (API 251 · **cross-service contract 29** · Go · playwright 168 · llm 101 · coordinator 49). Two typed producer models (`api/app/messages.py`) with all seven dict-construction sites routed through them; `artifact_id` on the wire, `job_id` off it; `run_id` optional and absent on the crawl lane; stage-named objects; `latest/` deleted from three workers and the delete path; the result-consumer parse-order move. **The ADR-011 §6 contract test exists** (`contracts/`) and was mutation-checked in both directions — it catches a reverted Go guard and a stale Go fixture. **Three findings not in the ADR**, all from the code rather than the docs: 🔴 the Go worker's `history/` write **depended on `latest/`** via `CopyObject`, so the removal is a rewrite there, not a deleted line; dropping the timestamp from screenshot keys makes redelivery **idempotent**, shrinking **BUG-004** by construction the way `latest/`'s removal shrank BUG-007; and 🔴 **ADR-011 decides nothing about deployment ordering, and no safe order exists** — owner's call taken to hard-cut against a drained stream, which is why the version was bumped. ⚠️ **The production `latest/` sweep did not ship** — written as `api/scripts/sweep_latest_objects.py`, dry-run by default, owner-authorised. **Then the deploy rehearsal found two pre-existing bugs, neither from P6.** 🔴 **BUG-012 filed** — `reenqueue_stalled` deletes `crawl_pages` while `crawl_queue` still references them, so the **coordinator crash-loops on startup** and cannot self-clear (31 restarts, 194 stalled items observed). Owner **declined the §3 override**; filed to §3, dissolves cleanly. **Its unit test pins the broken order as correct** — the second instance of that shape after BUG-005's. 🔴 **BUG-006 addendum** — `llm-worker` imported `httpx` without declaring it; the provider SDKs jumped majors and moved to **`httpx2`**, so a rebuild produced an image with no `httpx` and the worker crash-looped. Fixed (`1c456a4`); **lockfiles, not scanning, are BUG-006's real fix**, and the SDK majors are now unpinned and undecided | `81afbb9`, `d4330f4`, `1c456a4`, `427f7ce`, `5d91134` |
| 2026-09-03 ⬅ *clock, second session* | **🔷 ADR-011 reviewed and promoted to `Accepted` (owner decision) — P6's last design dependency is closed and nothing blocks the pre-migration queue.** Its one open item confirmed by name: **the crawl lane stays in scope**, so P6 changes all three lanes. Promotion sweep across ten files (ADR-002 → `Partially Superseded`; both ADR indexes; `CLAUDE.md`; backlog; `open-bugs.md`; `temporal-full-migration.md`; `docs/process/`). **Three stale premises corrected, none found by reading the passage that was marked** — the `run_id` recommendation ADR-011 rejects by name, `latest/` listed under *what does NOT change*, and 🔴 **an undeclared reversal of a clause in the Accepted ADR-009 §8d**. The third is a new class and has its own section above; the method lesson is in *Trimming the docs*. Also recorded: the `latest/` sweep is a **production data deletion**, owner-authorised; ADR-003's `result_path` shape has drifted but is **not** superseded | `a0714f6` |
| 2026-09-03 ⬅ *clock, first session* | **🔷 Owner decisions taken on artifact identity, written up as ADR-011 (Draft)** — artifacts key on the producing row via a lane-neutral `artifact_id`; `job_id` leaves the wire; objects named by **stage**; **`latest/` removed**; the crawl lane's fabricated `run_id` removed. **This closes P6's last design dependency.** Two findings that changed the design mid-session, neither from reading the docs: a flat `history/{artifact_id}.{ext}` would have **silently reintroduced the collision** (the LLM worker hardcodes `ext="json"`, so an `output_format=json` job's extraction overwrites its own scraped page — only the timestamp prevents it today, and only because LLM calls are slow); and **`run_id` cannot be the universal key**, because the coordinator fabricates one with `uuid4()` for a lane that creates no `job_runs` rows, so `crawl_pages.id` is in the message twice — once honestly, once as `job_id`. **BUG-011 filed as P9**: stale-pending recovery silently skips every batch run, under a comment asserting the case is impossible — **BUG-005's fix does not close it**, since that removes the cause of stuck items rather than the hole in the net. A contracts package was weighed and **not taken**, recorded in ADR-011 §6 with the trigger to revisit (pipelines). Also verified: change detection is **path-agnostic** — "which run came before" is a SQL query and the differs take opaque paths, so the convention change needs **no backfill** | `fa3c18d`, `b00e0f2` |
| 2026-09-08 | **🔷 Two owner decisions taken: ADR-009 promoted to `Accepted`, and the conditional-execution PRD numbered `PRD-019`** (sort-order cost accepted; index order is not build order). **Both stale companions redrawn** — `temporal-full-migration.md` (five 🔴 divergences resolved, plus three the redraw found: Web UI exposure, tenancy, the SPA contract) and `workflows-scoping.md` (six 🔴 cleared, §9's open questions turned into a table of answers). ADR-009's three pre-redraw notes **corrected in place**, which is what surfaced that the second document was owed a redraw at all. **PRD-016 carry-back pass** — four items ADR-009 owed it, no decision changed. Draft caveat cleared from the ADR header and eight downstream documents. **The four lane-blind admin meters recorded** as cutover gotchas — which also caught gotcha 3 still describing the rejected NATS bridge. **ADR-009's D5 closed**: both deferrals decided by the owner and written up as **ADR-010** (Draft), which opens one new item — a Schedule overlap policy | `1d94d5d`, `041921d`, `33d58f2`, `c76edf8`, `c8f381f` |
| 2026-09-07 | This handoff condensed 250,550 → ~15,000 chars (−94%); `phase4-backlog.md`'s header change log 9,882 → ~2,500. Corrected the `prephase4` hash back to `1965953` | `2404193` |
| 2026-09-06 | `CLAUDE.md` cleanup — the duplicated ADR-009 summary stripped, 93,141 → 27,527 chars (−70%); backlog's ADR-009 row 16,500 → 914 | `530fca3`, `e201980` |
| 2026-09-05 | Both closing blocks reviewed (14 corrections, no decision changed) — **the section review closes**; then ADR-009 condensed, review log 476 → 83 lines as `## Review status` | `3e7f32e`, `21fadd2`, `3b91bab` |
| 2026-09-04 | §17 reviewed; `ADR-002 §8` → **§4** corrected across five live docs | `87d2396` |
| 2026-09-03 *(doc timeline — see the drift note above; this row is an earlier session)* | §16 reviewed — the sequence becomes **named, not numbered** | `400cda7` |
| 2026-09-01 → 09-02 | §14 and §15 reviewed | `9b2df55` |
| 2026-08-28 | §13 reviewed; BUG-010 filed; one live fix shipped | `e4a19fc`, `5c7fbdf`, `205acd4` |
| 2026-08-26 | §10 and §11 reviewed; BUG-009 filed; consistency sweep for the §8/§9 reversals | `4d27475`, `7b9f9d5`, `1770b70`, `a40b89b` |
| 2026-08-25 | §8's two blockers closed (4 owner calls); **P8 filed**; BUG-008 filed | `2caaddc`, `9f37992`, `7e6d9ec` |
| 2026-08-23 | §9 **reversed** — the NATS bridge rejected, workers port first | `72432b2` |
| 2026-08-17 | §8 **reversed** — the meter measures bytes on disk; BUG-007 filed | `2849da3` |
| 2026-08-10 | §4–§7 reviewed; §7 gains a fourth mechanism | `8a31ec5` |
| 2026-08-08 | §2, §3, §12 reviewed (§12 **reversed**); P7 filed | — |
| 2026-08-04/05 | ADR-009 drafted; BUG-005 and BUG-006 filed | — |

---

## Historical notes not recorded elsewhere

**Clerk production cutover (2026-07-03).** The load-bearing facts are in `CLAUDE.md` → Deployment
(key split, manual grey-cloud DNS, own OAuth credentials, the `JWK_FAILED_TO_LOAD` trap, the
rotation runbook). Two things only recorded here:

- **Fresh start**: prod Postgres app tables were truncated and MinIO `scrapeflow-results` emptied
  on 2026-07-03 (schema + `alembic_version` preserved, bucket kept) — a prod Clerk instance issues
  **new `sub` IDs**, so `users` rows keyed on the dev `clerk_id` would have been orphaned. The
  Fernet keys (`llm-key-encryption-key`, `credentials-encryption-key`) were **not** rotated, which
  is why encrypted-at-rest data survived.
- ~~**Loose end**: GitHub OAuth custom credentials unconfigured.~~ **Done** — GitHub sign-in works in production (owner confirmed 2026-11-29; configured at an unrecorded date).

**Q5 / Q6 / Q7 are closed in code and production**; Q8 is closed as do-not-fix (the code holding
it is deleted by the migration). Status blocks and the reusable NATS consumer-recreate procedure
are in `open-questions.md`; the recreate rules are also a Key decisions row in `CLAUDE.md`.

---

## ⚠️ Trimming the docs — the method, and what it keeps catching

Used three times now (ADR-009's review log, `CLAUDE.md`, this file). **Run it in this order; the
verification is the part worth trusting, not the reading.**

1. **Forward sweep** — extract distinctive tokens from the text you mean to cut (backticked
   identifiers, `file:line` refs, figures, IDs) and confirm each has a home in the authoritative
   doc. ⚠️ **Match across newlines** — a line-wrapped `ADR-002\n§8` survived one line-based pass.
2. **Only then cut.**
3. **Reverse sweep** — check that nothing which left is now homeless, and re-verify every path
   and link in the result.

**What it has caught, none of it by reading:**

- ⚠️ **The copy being cut may be the one holding the correction.** The Backlog said Dependabot
  scanned "3 of 6" manifests; the ADR-009 bullet had corrected it to **7**. Deleting the corrected
  copy would have left the wrong number standing alone. Fixed to **3 of 7** (2026-09-06).
- ⚠️ **Line-number pointers rot faster than anyone re-checks them.** `result_consumer.py:125` had
  already drifted to ~`:126`. Keep the fact, drop the line number.
- ⚠️ **Two near-identical hashes are in play; do not "correct" one into the other.** `5c7fbdf`
  (2026-08-28) is the crawl page status-filter fix, cited in ADR-009. `5cb8c7f` (2026-07-01) is
  the **Q8 LLM-dispatch-loop source guard**, cited in `open-questions.md`. Both are correct where
  they stand. Verified 2026-09-07.
- 🔴 **A sweep can manufacture a defect, and this one did.** The 2026-09-06 pass reported
  `CLAUDE.md`'s `prephase4` hash `1965953` as wrong "because the tag resolves to `473fb68`", and
  dropped it. **`1965953` was correct.** `prephase4` is an *annotated* tag, so
  `git rev-parse --short` returned the **tag object's** SHA; the tag points at commit `1965953`.
  `git log -1 473fb68` then showed the right commit — git silently dereferences the tag object —
  which made the bogus finding look confirmed. ⚠️ **Verify a hash with the command that answers
  the question you are actually asking** (`git rev-list -n1 <tag>` for "which commit"), and treat
  a sweep finding as a hypothesis until a second, differently-shaped check agrees. Caught
  2026-09-07 while re-verifying this file; nothing downstream was affected, because the same pass
  had dropped the hash from `CLAUDE.md` rather than writing the wrong one in.

**What must NOT be trimmed further:**

- ⚠️ **`CLAUDE.md`'s 44 Key-decisions rows, in full.** *(Re-counted 2026-09-18 by `awk` over the table: 44 — P8 and P7 each added one since the 2026-09-11 count of 43, so one of those counts was off by one; the awk number is the one to trust.)* The rationale column is not explanatory
  padding — it is the trap that stops the bug returning, and cutting it is the one edit that would
  make that file worse. Specifically: `xvfb-run`-as-pid-1, the **`nats consumer info --json`**
  requirement, the `llm_max_retries=0` pin and why the Q6 pin and the timeout bump are *safe
  together and unsafe apart*, the aiohttp-vs-`S3Error.code` split, the Go `*uploadError` scoping,
  and bot-wall posture being the **inverse** of the LLM classifier.
- ⚠️ **ADR-009's eight `✅ Settled on review` blockquotes** (103 lines total). They sit directly
  beneath the detail they summarise, which is the right home for a summary.
- ⚠️ **Repeated facts across ADR-009 sections** (BUG-005 ×15, the ≈2.6 h horizon ×15, the
  light-worker rule ×6) were checked and left. Each is a **cross-reference doing local work**;
  removing them would make sections stop being self-contained, which is worse than the repetition.

**Done, in order:** ADR-009's review log (2026-09-05) → `CLAUDE.md` (09-06) → this handoff and
`phase4-backlog.md`'s header change log (09-07). Nothing obvious is left; the remaining large
documents are load-bearing content rather than duplicated summary.

### The same discipline, applied to reconciling rather than trimming (2026-09-08)

Redrawing two documents against the Accepted ADR turned up four things, **none of them by reading
the passages that were marked**:

- 🔴 **A 🔴 marker is not a fix, and it outlives the thing it was meant to prompt.** The rejected
  NATS bridge survived in **five** places — `temporal-full-migration.md`, `workflows-scoping.md`
  (twice), ADR-009's own §14 table, and `phase4-backlog.md`'s cutover gotcha 3. Some were marked;
  the marked ones still read as live recommendations underneath the marker, and the gotcha was not
  marked at all. **Search for the rejected thing by name, not for its markers.**
- ⚠️ **One instruction covering two documents gets acted on for one.** §14's disposition said
  *"🔴 markers now, one redraw after the review closes"* about `temporal-full-migration.md` **and**
  `workflows-scoping.md`. Only the first was on any list. Nothing in either marker would ever have
  surfaced the other.
- ⚠️ **A reversed premise under an unchanged conclusion is invisible.** Two PRD-016 passages argued
  from ADR-009 §8's *"only the final artifact is charged"* — reversed 2026-08-17 — and reached the
  right answer anyway. They read as sound because they *are* sound; nothing flags them until
  someone reuses the stale rule on a lane where it gives a different answer. **Grep for the
  withdrawn wording, not for wrong conclusions.**
- ⚠️ **Line pointers rotted again**, second confirmed instance: `routers/crawls.py:70` had drifted
  to `:75`. Five of six spot-checked refs were exact, which is the trap — a mostly-accurate set
  invites trusting the rest. Dropped the numbers, kept the fact, per the standing rule.

### The same discipline, applied to promoting an ADR (2026-09-03)

Promoting ADR-011 and sweeping its knock-ons through ten files turned up three stale premises.
**None was found by reading the passage that was marked** — the standing lesson, third confirmation
— but one of them is a class the method did not previously cover:

- 🔴 **An immutable record can be displaced from OUTSIDE, and it cannot say so itself.** ADR-011 §4
  reverses ADR-009 §8d's *"`latest/` is kept as-is"*. ADR-009's **Reversed or withdrawn** table —
  the thing this handoff tells you to check first — records only what *its own review* changed, and
  the ADR is immutable, so nothing can be added to it. **A `git grep` for the withdrawn wording
  finds §8d reading as live and correct.** The only place the displacement can live is the
  *superseding* ADR's header. ⚠️ **So when promoting an ADR, grep for what its decisions
  contradict, not only for what it supersedes by name** — ADR-011's `Supersedes:` line said
  "ADR-002 §4" and was complete on its own terms while silently reversing a second record.
- ⚠️ **A reversal usually splits a call in half, and the halves travel together.** §8d settled
  *charge one copy* **and** *keep `latest/` for now* in one owner call. Only the second is reversed.
  Recording "§8d is reversed" would have been as wrong as recording nothing — the tracker entry in
  `open-bugs.md` had them in a single bullet, which is how they would have gone together.
- ⚠️ **A superseded document's stale copies are not all in the ADRs.** `docs/process/tech-lead.md`
  still described ADR-002 as the current contract for MinIO paths — a persona starter prompt, not
  a design doc, and on nobody's list. **Sweep `docs/process/` too.**
