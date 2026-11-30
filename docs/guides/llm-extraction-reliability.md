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
- **No `temperature`.** So vLLM uses the model's own defaults, which for Qwen are not zero **(to verify on the
  Modal app)**.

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

### e. Greedy decoding (needs code — the LLM worker + the LLM block's config)

Send `temperature: 0` for extraction (an option on the LLM block, default 0).

### f. Validate inside the worker (needs code)

The worker returns `json.loads(...)` of the answer without checking it against the schema. The engine comparison
(`competitor-research.md` §crw, §A: "LLM prompt unfenced + output unvalidated") already lists this.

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

1. Re-run the experiment with the **schema in 5a** (and a Clean block) — no code change — and see how stable it is.
2. Measure it as in section 6.
3. Then decide whether 5d–5f (the worker changes) are worth building, and whether to look at the Modal deployment
   (section 7) first.
