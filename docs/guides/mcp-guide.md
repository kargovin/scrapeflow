# MCP server — user guide

ScrapeFlow's MCP server lets an LLM agent use ScrapeFlow as tools: scrape pages, run batches and
crawls, write and run pipelines, check monitors. It calls the ScrapeFlow API with **your API key**,
so an agent sees and does exactly what you could through the API, nothing more.

Create a key in the app under **API Keys** (`/app/dashboard/api-keys`). It starts with `sf_`.

## Connecting

### Hosted (a URL)

The server runs at **`https://scrapeflow.govindappa.com/mcp`** (streamable HTTP). Send your key on
every request, as either header:

- `X-API-Key: sf_…`
- `Authorization: Bearer sf_…`

A request without a key gets a `401`. A wrong or revoked key is accepted by the server and refused
by the API on the first tool call, as a tool error naming the `401`.

**Claude Code:**

```bash
claude mcp add --transport http scrapeflow https://scrapeflow.govindappa.com/mcp \
  --header "X-API-Key: sf_…"
```

Any other client that can send a header or a bearer token connects the same way. **claude.ai and
ChatGPT connectors are not supported yet**: they sign in with OAuth, which the server does not offer.

### Local (stdio)

The client starts the server on your machine. From a checkout of the repository, with
[uv](https://docs.astral.sh/uv/):

```json
{
  "mcpServers": {
    "scrapeflow": {
      "command": "uv",
      "args": ["--directory", "/path/to/scrapeflow/mcp", "run", "server.py"],
      "env": {
        "SCRAPEFLOW_API_URL": "https://scrapeflow.govindappa.com",
        "SCRAPEFLOW_API_KEY": "sf_…"
      }
    }
  }
}
```

(Claude Desktop: `claude_desktop_config.json`.) Or with Docker, from `mcp/`: build with
`docker build -t scrapeflow-mcp .`, then use `docker` as the command with
`["run", "-i", "--rm", "-e", "SCRAPEFLOW_API_URL", "-e", "SCRAPEFLOW_API_KEY", "scrapeflow-mcp"]`.

## Tools

| Area | Tools |
|---|---|
| Single pages | `scrape_url`, `get_job_status`, `get_result`, `list_jobs` |
| Batches (1–500 URLs) | `scrape_urls`, `get_batch`, `get_batch_item_result`, `list_batches` |
| Crawls | `crawl_site`, `get_crawl`, `get_crawl_page_result`, `list_crawls` |
| Pipelines | `get_pipeline_catalog`, `create_pipeline`, `update_pipeline`, `list_pipelines`, `get_pipeline`, `run_pipeline`, `get_pipeline_run`, `list_pipeline_runs`, `get_pipeline_result`, `cancel_pipeline_run` |
| Monitors | `list_monitors`, `get_monitor`, `check_monitor_now` |
| Approvals | `list_approvals` |

How they behave:

- **Waiting.** `scrape_url`, `scrape_urls`, `run_pipeline` and `check_monitor_now` wait for the work
  to finish by default (up to 120 s), then return the outcome. Pass `wait_for_result: false` to get
  the id at once. `crawl_site` returns at once by default, because a crawl usually takes minutes. A
  run that is still going when the wait ends comes back with a notice naming the tool to check it with.
- **Content is capped at 50 KB** per result; a longer one is cut, with a notice.
- **Errors are tool errors** carrying the API's own reason, e.g. `creating the job failed: HTTP 400 —
  URL resolves to a private address: 10.0.0.1`. A job or run that ran and failed is a normal result
  with its status and error.
- **Writing a pipeline.** `get_pipeline_catalog` returns each block type's config JSON Schema and the
  schema of the whole definition. Saving checks more than a schema can say (which block can follow
  which, run-input types, time budgets) and a refusal lists every problem, so an agent can fix them
  and save again.
- **What stays in the app:** creating, changing or deleting monitors; deleting pipelines and runs;
  destinations and their credentials; and **answering approvals**. `list_approvals` shows what is
  waiting, but only a person approves or rejects, in the app.
