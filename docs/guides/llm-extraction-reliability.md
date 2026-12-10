# Making LLM extraction reliable — notes to read first

> **Written 2026-12-01, at the end of a session, for the owner to read fresh.** Not a decision and not a backlog
> item yet: it explains what happened in one experiment, why, and what could be done. Claims marked **(to verify)**
> are my understanding, not something tested in this repo. Read the short version, then as much of the rest as
> is useful.

## The short version

You ran the same pipeline (scrape `karthik.co` → LLM extract, your Qwen model on Modal) several times with one
schema, and saw two things:

1. **`experience` came back with different text every run.**
2. **`projects` was left out entirely until you marked it `required`.**

Neither means the model is broken. Both come from how the request is built:

| What you saw | The main reason, in one line |
|---|---|
| `experience` different every run | The model *samples* (picks words with some randomness), and "experience" as one free-text string has no single right answer |
| `projects` missing | An optional field is allowed to be skipped, and a small model often takes the shortcut |
| (both, underneath) | The model probably never sees your schema — it only discovers each key as it is forced to write it (to verify) |

What you can do today, without changing any code: **ask for structured data instead of free text, make every
field required (with `null` when absent), put a Clean block before the LLM, and a Validate block after it.**
What needs code: **show the model the schema, and send `temperature: 0`.**

---

## 1. The experiment

Pipeline: Scrape `https://karthik.co` → LLM Extract (OpenAI-compatible, `base_url` = the Modal app, model Qwen).
The schema:

```json
{
  "type": "object",
  "required": ["github", "projects"],
  "properties": {
    "github":     { "type": "string" },
    "projects":   { "type": "string" },
    "experience": { "type": "string" }
  }
}
```

Run it several times → `experience` is worded differently each time; before `projects` was in `required`, some
runs had no `projects` key at all.

## 2. How ScrapeFlow asks the model today

The LLM worker (`llm-worker/worker/llm.py`) sends, for an OpenAI-compatible endpoint:

```python
client.chat.completions.create(
    model=model,
    messages=[{"role": "user", "content": instruction + "\n\nPage:\n\n" + page}],
    response_format={"type": "json_schema", "json_schema": {"name": "extraction", "schema": output_schema}},
    max_tokens=4096,
)
```

Three things to notice:

- **The prompt is the instruction + the page.** The instruction is generic ("Extract the requested data … return
  only a JSON object matching the schema …"). **The schema itself is not in the prompt.**
- **`response_format` carries the schema.** On vLLM (which the Modal app runs), this turns on *constrained
  decoding*: at every step, tokens that would break the schema are forbidden. So the output is always valid JSON
  with allowed keys. But **constraining is not the same as telling** — vLLM does not paste the schema into the
  prompt (OpenAI's hosted API does) **(to verify)**.
- **No `temperature`.** So vLLM uses the model's own defaults, which for Qwen are not zero — **verified
  2026-12-04: 0.7, from the model's `generation_config.json`; the Modal app now overrides it to 0 (§9)**.

## 3. Why `experience` changed every run

**a. Sampling.** A model produces text one token at a time. With a temperature above 0 it picks among likely next
tokens with some randomness — great for chat, bad for extraction. With `temperature: 0` it always takes the most
likely token ("greedy"), so the same input gives (almost) the same output. Not perfectly: GPU arithmetic and
batching can still flip a near-tie now and then.

**b. A free-text field has no single right answer.** "experience" could mean a one-line summary, a list of
employers, or "5+ years". Nothing says which, so each run compresses four jobs into a string its own way. Even with
temperature 0, any small change (a page edit, a different model) changes the whole string. **Free text is the least
stable kind of field there is.**

**c. The model doesn't know what you meant.** Because the schema isn't in the prompt (section 2), the model learns
the key is called `experience` only at the moment it is forced to write it — no description, no example. It
guesses.

## 4. Why `projects` was skipped

Constrained decoding enforces exactly what the schema says. A property that isn't in `required` is *allowed* to
be missing. At each step after a value, the model may write the next key **or** close the object with `}` — and a
small model often closes early. Adding `projects` to `required` removed that option, which is why it then always
appeared. `experience` is still optional, so it can vanish the same way.

## 5. What makes it reliable

### a. Ask for the data's real shape, not prose (no code change)

Copying is stable; summarising is not. Ask for things that have one right answer on the page, and require
everything:

```json
{
  "type": "object",
  "additionalProperties": false,
  "required": ["github", "projects", "experience"],
  "properties": {
    "github":   { "type": ["string", "null"], "pattern": "^https://github\\.com/" },
    "projects": {
      "type": "array", "maxItems": 10,
      "items": {
        "type": "object", "additionalProperties": false,
        "required": ["name", "status"],
        "properties": {
          "name":   { "type": "string", "maxLength": 80 },
          "status": { "type": "string", "enum": ["in production", "built", "in progress", "planned", "exploring"] }
        }
      }
    },
    "experience": {
      "type": "array", "maxItems": 10,
      "items": {
        "type": "object", "additionalProperties": false,
        "required": ["company", "title", "start", "end"],
        "properties": {
          "company": { "type": "string" },
          "title":   { "type": "string" },
          "start":   { "type": "string", "pattern": "^[A-Z][a-z]{2} \\d{4}$" },
          "end":     { "type": ["string", "null"], "description": "null = present" }
        }
      }
    }
  }
}
```

What each trick does:

| Schema feature | Effect |
|---|---|
| arrays of objects instead of one string | each value is *copied* from the page ("Wiser Solutions", "Nov 2021") — runs agree |
| every key in `required`, `null` allowed | a key can never silently disappear; "not on the page" becomes an explicit `null` |
| `enum` | the value must be one of a fixed list |
| `pattern` | the value must look a certain way (a GitHub URL, "Nov 2021") |
| `maxItems` / `maxLength` | stops runaway output |
| `additionalProperties: false` | no invented keys |

### b. Give the model less noise (no code change)

Put a **Clean** block between Scrape and LLM Extract. Less navigation, script and footer text means fewer
distractions and a shorter prompt (cheaper, faster).

### c. Check the answer (no code change)

Put a **Validate** block after LLM Extract with a `json_schema` rule (the same schema) and `when_unmet: fail`.
Constrained decoding already guarantees the *shape* on vLLM, but Validate also catches what a grammar may not
enforce (`pattern`, `maxItems`, an empty array where you expected items) — and on a provider without constrained
decoding it is the only check.

### d. Show the model the schema (needs code — the LLM worker)

Put the schema (with each field's `description`) into the prompt as well as `response_format`. Then the model
knows what each field means *before* it starts, instead of only being steered while writing.

> ✅ **Built 2026-12-10 (`87f7056`, local, unreleased).** The prompt is the instruction, then `Schema:` and the
> schema as indented JSON (key order kept, non-ASCII unescaped), then `Page:` and the page — on both providers and
> both lanes (jobs too). Not yet measured: re-run v9 against it once released.

### e. Greedy decoding (needs code — the LLM worker + the LLM block's config)

Send `temperature: 0` for extraction (an option on the LLM block, default 0).

> ✅ **Built 2026-12-10 (`09c5bfa` worker + contract, `322ccee` block config; local, unreleased).** `llm_extract` config gains
> `temperature` (0–2, **default 0**, owner's call: a block saved without it runs at 0); `null` = not sent. Sent
> to OpenAI-compatible endpoints only: current Claude models answer 400 to any sampling parameter, so the Anthropic
> path never sends it. ⚠️ OpenAI's hosted reasoning models refuse any temperature but their own — a pipeline on
> one fails with a 400 until its author sets `temperature: null`. Jobs' `llm_config` has no temperature (my call):
> they send none, as before. Found on the way: **BUG-038** (the Anthropic path's forced tool call).

### f. Validate inside the worker (needs code)

The worker returns `json.loads(...)` of the answer without checking it against the schema. The engine comparison
(`competitor-research.md` §crw, §A: "LLM prompt unfenced + output unvalidated") already lists this.

> ⛔ **Not to be built — owner's call 2026-12-10.** 5b and 5c (pipeline changes, no code) are the owner's to try
> another day.

## 6. How to tell whether it got better — measure

"It looks different each time" becomes a number:

1. Run the same pipeline on the same page N times (say 10).
2. For each field, compare the runs:
   - exact fields (`company`, `title`, `start`, `github`): % of runs that agree with the most common answer;
   - lists (`projects[].name`): overlap between runs (items in common ÷ items in either);
   - free text: don't expect agreement — judge it differently, or avoid it.
3. Change one thing (schema, Clean block, temperature) and run again. Keep what moves the numbers.

This is a small **eval**: the habit that turns "feels flaky" into "field X agrees 10/10, field Y 6/10".

## 7. Things to learn / decide next (the LLM-deploy side)

You said you haven't thought much about how the model is deployed. Questions worth answering first:

- **What exactly runs on Modal?** Which Qwen model and size, which vLLM version, which structured-output backend,
  what default sampling settings. (`docs/guides/modal-llm-inference.md` is the original setup guide, from April.)
- **Does the model "think" first?** Qwen3 models have a thinking mode. Under constrained JSON decoding the output
  must start with JSON, so thinking is either off or fights the grammar — worth knowing which **(to verify)**.
- **Is the schema really absent from the prompt on vLLM?** A 10-minute test: ask for a field whose meaning only
  its `description` explains, with and without the schema in the prompt.
- **Which knobs should a pipeline author control?** temperature, a field-description-aware prompt, maybe the model
  per block (already the case) — and which should ScrapeFlow simply always do.
- **Bigger vs. better-asked:** a bigger model helps, but a better schema + temperature 0 often helps more for
  extraction, and costs nothing.

## 8. Where to start next session

~~1. Re-run the experiment with the schema in 5a — no code change — and see how stable it is.~~
~~2. Measure it as in section 6.~~ Done 2026-12-01 → 12-04: section 9.

3. ~~Decide whether 5d–5f (the worker changes) are worth building.~~ Decided 2026-12-10: 5d and 5e built, 5f
   not. Next: re-run v9 after the release, to see what 5d changes. Section 9's evidence points at **5d** (the model
   reads key names, not descriptions) and **5c/5f** (an impossible schema went through unnoticed).
4. Before any model comparison: a harder eval set (3–5 pages — a messy one, a long one, one where fields are absent
   and should be `null`). karthik.co is now answered correctly, so it cannot tell a better model apart.
5. The Modal-side items in section 9 → *Later*.

## 9. Results — 2026-12-01 → 2026-12-04

Pipeline `dep-bump-check` (`68b6610c-0d93-477e-b0c9-3057c0226daf`): Scrape `karthik.co` (http, html) → LLM Extract,
`Qwen/Qwen3-4B-Instruct-2507` on the Modal app. 10–12 runs per version, scored as in section 6 and checked against
the live page. No Clean block in any of them.

### What each version changed

| Version | Change | Result |
|---|---|---|
| v6 | the 5a schema | names, status, company, title, start 12/12. `github` = `"https://github.com/"` **12/12 — wrong every time** (the pattern `^https://github\.com/` only checked the prefix). `end`: `"Present"` 11/12, one run wrote `"2024-08"` for a current job |
| v7 | `github` pattern = a full profile URL; a `pattern` on `end`; a `summary` field (`maxLength` 200, description "One sentence: what the project does.") | `github` right 11/11. The "summaries" were the page's project blurbs **copied word for word and cut at exactly 200 characters**, with junk at the cut (`蒽`, a `}` inside the string). `end` = `"Aug 2024"` 11/11 — the pattern forbade "Present" and the model never chose `null`. Copied fields moved closer to the page's exact text but split (`"Meridian News"` 9/11, the Rutgers title 6/11) |
| v8 | `end` pattern allows `Present`; `summary` replaced by a key named `one_sentence_description_in_your_own_words`, `maxLength` 400 | `end` right 11/11. Every description rewritten: one sentence, own words, nothing cut, every fact on the page. Still split: `"Meridian News"` 8/11, the `·` in a title 5/11. ⚠️ `required` still named `summary` — **no object could match the schema**; vLLM ignored the impossible rule and ScrapeFlow's save check accepted it |
| v9 | `required` fixed; Modal app: `--override-generation-config '{"temperature": 0}'` | Every copied field **10/10**. The first two descriptions identical 10/10; the later ones in 2–4 versions. One meaning reversed and now fixed 10/10: `"exposing LLMs as MCP tools"` where the page says *exposed **to** LLMs as MCP tools* |

v9's first run (`21b9fa75`) started before the temperature-0 engine came up and looks sampled; it was left out of
the count.

### What it showed

- **Agreement is not correctness.** v6's `github` (12/12, wrong) and v9's MCP sentence (10/10, wrong). Stable runs
  say the setup is steady; only a check against the page says the answer is right.
- **The model reads key names, not descriptions.** The v7 description asked for one sentence and was ignored; the v8
  key name asked for it and was followed. Also v6: `"Present"` instead of the description's `null`. Strong evidence
  that the schema is not in the prompt on vLLM (section 2) — the case for 5d.
- **`maxLength` cuts, it does not shorten.** Under constrained decoding it is a wall the model doesn't know about:
  it writes until it hits it. Use it as a runaway guard set well above the expected length, never to ask for
  brevity.
- **A free-text field changes the fields next to it** (v7): once the model is copying long text, it copies the short
  fields more literally — closer to the page, less consistent.
- **An impossible schema passes silently.** The save check proves the schema is well-formed, not that any answer
  can satisfy it, and vLLM's grammar dropped the rule it could not meet. Only a Validate block (5c) would have
  failed it.
- **The server default was temperature 0.7** — Qwen's `generation_config.json` (`temperature 0.7, top_k 20,
  top_p 0.8`), which vLLM's default `--generation-config auto` loads. After the override the startup log reads
  `Default vLLM sampling parameters have been overridden by the model's generation_config.json: {'temperature': 0,
  'top_k': 20, 'top_p': 0.8}` (the message names the model's file, but the 0 is the flag's).
- **Temperature 0 is not fully deterministic.** See *Later*, below.
- **A useful habit:** test at 0.7 to find the weak fields (runs that disagree mark where the model is unsure), run
  at 0.

### Later

- **Batch-dependent output at temperature 0.** In v9, three runs took the less common version of three descriptions
  *together*, and the first two descriptions never varied. Likely cause: overlapping requests are batched together,
  the batch changes the GPU arithmetic slightly, a near-tie between two tokens flips, and since all fields are one
  answer written in order, everything after the flip differs. Free text only; copied fields were 10/10.
  1. Confirm first: run v9 five times **one after another**, each waiting for the last. All identical → batching is
     the cause.
  2. Then pick: vLLM's batch-invariant mode (recent vLLM has one, switched on by an environment variable — **to
     verify for 0.21.0**, and it costs throughput); or accept it, since Validate (5c) checks meaning rather than
     wording.
- **Cold start.** The engine compiles and captures CUDA graphs for 51 batch sizes up to 512
  (`cudagraph_capture_sizes`); ScrapeFlow sends about 3 at a time. Trimming that list, or `--enforce-eager` (no
  compile, slower decoding), shortens cold starts — they sit close to the LLM worker's 180 s warm-up budget.
- **L4 queue waits.** Modal held the function "waiting to be scheduled on a GPU_L4 worker" for ~10 minutes on
  2026-12-04 (others reported the same, Oct–Nov 2026). `gpu=["L4", "A10G"]` lets Modal take whichever is free (A10G
  has the same 24 GB). Its own deploy — a different card can shift outputs slightly.
- **Repetition at temperature 0.** Greedy decoding makes a loop repeat on every run of that page. If one shows up,
  add `presence_penalty` (e.g. 0.5) to the same override rather than raising the temperature. BUG-022's output cap
  and per-call deadline already stop a loop from running long.
- **Model comparison** (e.g. Qwen3.5-4B, March 2026) — after the harder eval set (section 8), as a second Modal app
  beside this one, with its own LLM key and a copy of the pipeline. Saved blocks name the model, so swapping it in
  place breaks every pipeline that names the old one.
