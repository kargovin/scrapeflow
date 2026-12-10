"""The pipeline block catalog (PRD-016 R2; ADR-009 §4, §5, §15c).

Pure: no settings, no I/O. Imported by the API's save-time validator and by the workflow body.

Config-schema versioning (ADR-009 §4, §6). A pipeline version is pinned for every run made from
it, so a definition saved today must still validate and run after this file changes:
- New field, optional or required: add it **with a default**. A saved definition has no value
  for it. The version number does not move.
- Removing, renaming or retyping a field: add a new model under the next version number in
  ``config_versions`` and keep the old one. Never edit a model a saved definition may name.
"""

import math
import uuid
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from typing import Annotated, Any, Literal, Protocol

from pydantic import (
    AnyHttpUrl,
    BaseModel,
    ConfigDict,
    Discriminator,
    Field,
    StrictBool,
    StrictFloat,
    StrictInt,
    StrictStr,
    StringConstraints,
    Tag,
    field_serializer,
    field_validator,
    model_validator,
)

from app.models.job import OutputFormat
from app.schemas.jobs import Engine, PlaywrightOptions, validate_page_actions
from app.workflows.activities.contracts import (
    BUCKET_DELIVER_ATTEMPT_SECONDS,
    BUCKET_UNDO_ATTEMPT_SECONDS,
    EMAIL_SEND_ATTEMPT_SECONDS,
    POSTGRES_DELIVER_ATTEMPT_SECONDS,
    POSTGRES_UNDO_ATTEMPT_SECONDS,
)

# Reference types: what a block's output object holds (ADR-009 §5 — types of reference, not
# payload). A page keeps the format Scrape wrote it in.
PAGE_HTML = "page:html"
PAGE_MARKDOWN = "page:markdown"
PAGE_JSON = "page:json"
EXTRACTION = "extraction"
PAGES = frozenset({PAGE_HTML, PAGE_MARKDOWN, PAGE_JSON})
JSON_DOCUMENTS = frozenset({PAGE_JSON, EXTRACTION})
ALL_REFS = PAGES | {EXTRACTION}

# Per-attempt queue wait (schedule_to_start), as the probe workflows use: a queue nobody polls
# fails the attempt instead of waiting out the whole budget.
SCHEDULE_TO_START_SECONDS = 60
# Scrapes queue behind other runs' fan-out (E.0); 5 min still catches a queue nobody polls.
SCRAPE_SCHEDULE_TO_START_SECONDS = 300

# A Scrape block's wait for a per-host slot before its activity starts: the wait cap plus the
# last acquire and the release (pipeline.py asserts it covers steps.py's numbers).
HOST_SLOT_SECONDS = 660

# Allowance per block for C.6's mirror and accounting activities around it. C.6's own timeouts
# must fit inside this, or the run budget no longer composes.
BLOCK_OVERHEAD_SECONDS = 60
# One app-DB activity's whole budget (workflows/pipeline.py's _db); three fit a block's overhead.
DB_ACTIVITY_SECONDS = 20


# --- run-input bindings (ADR-009 §4) -------------------------------------------------------


class InputBinding(BaseModel):
    """``{"$input": "<name>"}`` in place of a bindable config field's value."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    input: str = Field(alias="$input")


def is_binding(value: Any) -> bool:
    return isinstance(value, dict) and "$input" in value


# Tags start with "<" so error formatting can drop them from a location.
_LITERAL_TAG = "<literal>"
_BINDING_TAG = "<binding>"


def _binding_or_literal(value: Any) -> str:
    if isinstance(value, InputBinding) or is_binding(value):
        return _BINDING_TAG
    return _LITERAL_TAG


BindableUrl = Annotated[
    Annotated[InputBinding, Tag(_BINDING_TAG)] | Annotated[AnyHttpUrl, Tag(_LITERAL_TAG)],
    Discriminator(_binding_or_literal),
]

# A run input's value, as the trigger admits it against the declared type (ADR-014 §4).
RunInputType = Literal["url", "number", "text"]
RunInputValue = StrictStr | StrictInt | StrictFloat


# --- timing (PRD-016 R4; ADR-009 §15c) -----------------------------------------------------


@dataclass(frozen=True)
class Timing:
    """What C.7 passes to ``execute_activity`` for one block. Seconds throughout."""

    start_to_close: int
    maximum_attempts: int
    initial_interval: int
    backoff_coefficient: float
    maximum_interval: int
    heartbeat: int | None = None
    schedule_to_start: int = SCHEDULE_TO_START_SECONDS
    # Time the run spends around the block outside its activity (a host-slot wait).
    host_slot: int = 0
    # Time the run spends after the activity: a stop's release of stored outputs (ADR-014 §6).
    after: int = 0
    # False: the block calls no activity on a worker queue — an alert-only Webhook (ADR-014
    # §8d), an Approval (ADR-016 §9a).
    calls_activity: bool = True
    # A workflow-driven loop's own DB activities (ADR-015 §4, §6): before every try
    # (load_destination), and between tries (mirror waiting, mirror running).
    db_per_try: int = 0
    db_between_tries: int = 0
    # The block's own app-DB activities, once each (an Approval's request and resolve).
    db_steps: int = 0

    @property
    def budget(self) -> int:
        """Every attempt at its limit plus every backoff wait — the block's ``schedule_to_close``.

        A shorter ``schedule_to_close`` would cut the retry policy off early without an error (Q6).
        """
        waits = sum(
            min(self.initial_interval * self.backoff_coefficient**n, self.maximum_interval)
            for n in range(self.maximum_attempts - 1)
        )
        per_attempt = self.schedule_to_start + self.start_to_close
        return self.maximum_attempts * per_attempt + math.ceil(waits)

    @property
    def loop_db(self) -> int:
        """The DB activities a workflow-driven loop runs around its tries, at their limit."""
        tries = self.maximum_attempts
        return (tries * self.db_per_try + (tries - 1) * self.db_between_tries) * DB_ACTIVITY_SECONDS

    @property
    def need(self) -> int:
        """What the run budgets for the block: its budget, its host-slot wait, the DB overhead."""
        own_db = self.db_steps * DB_ACTIVITY_SECONDS
        if not self.calls_activity:
            return own_db + BLOCK_OVERHEAD_SECONDS
        return (
            self.budget
            + self.host_slot
            + self.after
            + self.loop_db
            + own_db
            + BLOCK_OVERHEAD_SECONDS
        )


def _delivery_retry(start_to_close: int, **extra: int) -> Timing:
    # ADR-009 §15b/§15c, every delivery and undo (ADR-015 §6): 30 s x10 capped at 7200 s, 5 tries.
    return Timing(
        start_to_close=start_to_close,
        maximum_attempts=5,
        initial_interval=30,
        backoff_coefficient=10,
        maximum_interval=7200,
        **extra,
    )


def _worker_retry(start_to_close: int, heartbeat: int | None = None, **extra: int) -> Timing:
    # The v1 workers' transient-retry numbers, on all three: 5 s, x2, 60 s cap, 3 attempts.
    return Timing(
        start_to_close=start_to_close,
        maximum_attempts=3,
        initial_interval=5,
        backoff_coefficient=2,
        maximum_interval=60,
        heartbeat=heartbeat,
        **extra,
    )


# --- config schemas ------------------------------------------------------------------------


class _Config(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ScrapeConfigV1(_Config):
    url: BindableUrl
    output_format: OutputFormat = OutputFormat.html
    engine: Engine = Engine.http
    playwright_options: PlaywrightOptions | None = None
    respect_robots: bool = False
    # Write-only on jobs; see BlockType.secret_fields.
    proxy_url: str | None = None
    cookies: list[dict] | None = None
    actions: list[dict] | None = None

    @field_validator("actions")
    @classmethod
    def _actions(cls, v: list[dict] | None) -> list[dict] | None:
        return validate_page_actions(v)

    @field_serializer("url")
    def _url(self, v: InputBinding | AnyHttpUrl) -> Any:
        return v.model_dump(by_alias=True) if isinstance(v, InputBinding) else str(v)

    @model_validator(mode="after")
    def _playwright_only(self) -> "ScrapeConfigV1":
        if self.engine != Engine.playwright:
            for name in ("actions", "playwright_options"):
                if getattr(self, name):
                    raise ValueError(f"{name} require engine: playwright")
        return self


class CleanConfigV1(_Config):
    pass


class LLMExtractConfigV1(_Config):
    llm_key_id: uuid.UUID
    model: str = Field(min_length=1, max_length=200)
    output_schema: dict[str, Any]
    # OpenAI-compatible keys only: Anthropic models refuse it, so it is never sent there.
    # null = not sent (OpenAI's reasoning models refuse any value but their own).
    temperature: float | None = Field(default=0.0, ge=0, le=2)

    @field_validator("output_schema")
    @classmethod
    def _object_root(cls, v: dict[str, Any]) -> dict[str, Any]:
        # Both providers take the schema as an object: Anthropic as a tool's input_schema,
        # OpenAI-compatible as response_format.json_schema.
        if v.get("type") != "object":
            raise ValueError('output_schema must have "type": "object" at its root')
        return v


# RFC 6901 JSON Pointer; "" is the whole document.
JsonPointer = Annotated[str, Field(pattern=r"^(/([^/~]|~[01])*)*$", max_length=500)]
Scalar = str | int | float | bool | None
CONTAINS_TEXT_MAX = 1000
ContainsText = Annotated[str, StringConstraints(min_length=1, max_length=CONTAINS_TEXT_MAX)]
ORDERED_OPS = frozenset({"lt", "le", "gt", "ge"})

BindableScalar = Annotated[
    Annotated[InputBinding, Tag(_BINDING_TAG)] | Annotated[Scalar, Tag(_LITERAL_TAG)],
    Discriminator(_binding_or_literal),
]
BindableText = Annotated[
    Annotated[InputBinding, Tag(_BINDING_TAG)] | Annotated[ContainsText, Tag(_LITERAL_TAG)],
    Discriminator(_binding_or_literal),
]


class _Rule(_Config):
    # Flips met and not met; "cannot be checked" stays (ADR-014 §3). Strict: "yes" is not true.
    negate: StrictBool = False


class JsonSchemaRule(_Rule):
    kind: Literal["json_schema"]
    schema_: dict[str, Any] = Field(alias="schema")

    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class PresentRule(_Rule):
    kind: Literal["present"]
    path: JsonPointer


class TypeRule(_Rule):
    kind: Literal["type"]
    path: JsonPointer
    type: Literal["string", "number", "integer", "boolean", "object", "array", "null"]


class CompareRule(_Rule):
    kind: Literal["compare"]
    path: JsonPointer
    op: Literal["eq", "ne", "lt", "le", "gt", "ge"]
    value: BindableScalar

    @model_validator(mode="after")
    def _ordered_needs_number(self) -> "CompareRule":
        # A bound value is checked against its input's declared type instead (the validator).
        if isinstance(self.value, InputBinding):
            return self
        if self.op in ORDERED_OPS and (
            isinstance(self.value, bool) or not isinstance(self.value, int | float)
        ):
            raise ValueError(f"op {self.op!r} compares numbers; value must be a number")
        return self


class ContainsRule(_Rule):
    kind: Literal["contains"]
    text: BindableText


class MinLengthRule(_Rule):
    kind: Literal["min_length"]
    chars: int = Field(ge=1)


class ChangedRule(_Rule):
    """Met when the block's input differs from every earlier check's (ADR-016 §5a).

    Any input: it compares the bytes. Saved only alone, in stop mode, not negated (§5a).
    """

    kind: Literal["changed"]


Rule = Annotated[
    JsonSchemaRule
    | PresentRule
    | TypeRule
    | CompareRule
    | ContainsRule
    | MinLengthRule
    | ChangedRule,
    Field(discriminator="kind"),
]
JSON_RULES = frozenset({"json_schema", "present", "type", "compare"})
TEXT_RULES = frozenset({"contains", "min_length"})


class ValidateConfigV1(_Config):
    rules: list[Rule] = Field(min_length=1, max_length=50)
    when_unmet: Literal["fail", "stop"] = "fail"
    # Stop mode only. Saved explicitly: a stop without it is stored as "keep".
    on_stop_outputs: Literal["keep", "delete"] | None = None

    @model_validator(mode="after")
    def _outputs_only_with_stop(self) -> "ValidateConfigV1":
        if self.when_unmet == "fail" and self.on_stop_outputs is not None:
            raise ValueError("on_stop_outputs applies only when when_unmet is 'stop'")
        if self.when_unmet == "stop" and self.on_stop_outputs is None:
            self.on_stop_outputs = "keep"
        return self


def is_change_gate(config: BaseModel) -> bool:
    return isinstance(config, ValidateConfigV1) and any(r.kind == "changed" for r in config.rules)


class _HasConfig(Protocol):
    id: str
    config: Any


def first_change_gate(blocks: Iterable[_HasConfig]) -> str | None:
    """The first Validate in chain order holding a ``changed`` rule — the save-time check and
    the workflow both derive it from the pinned block list (ADR-016 §5a)."""
    return next((b.id for b in blocks if is_change_gate(b.config)), None)


WEBHOOK_EVENTS = ("pipeline.result", "pipeline.failed")
WEBHOOK_RESULT_EVENT = "pipeline.result"


class WebhookConfigV1(_Config):
    """``url`` (+ ``secret``) inline, or a saved webhook destination — exactly one (ADR-015 §2b)."""

    url: AnyHttpUrl | None = None
    # HMAC-SHA256 key for X-ScrapeFlow-Signature; none signs with b"" (the header is always sent).
    secret: str | None = Field(default=None, max_length=500)
    destination_id: uuid.UUID | None = None
    events: list[Literal["pipeline.result", "pipeline.failed"]] = Field(
        default_factory=lambda: ["pipeline.result"], min_length=1
    )

    @field_validator("events")
    @classmethod
    def _no_repeats(cls, v: list[str]) -> list[str]:
        if len(set(v)) != len(v):
            raise ValueError("each event may be listed once")
        return v

    @model_validator(mode="after")
    def _one_target(self) -> "WebhookConfigV1":
        if (self.url is None) == (self.destination_id is None):
            raise ValueError("give either url (with an optional secret) or destination_id")
        if self.destination_id is not None and self.secret is not None:
            raise ValueError("secret goes with url; a webhook destination holds its own")
        return self

    @field_serializer("url")
    def _url(self, v: AnyHttpUrl | None) -> str | None:
        return None if v is None else str(v)


class EmailConfigV1(_Config):
    """An smtp destination; the result as one message to its recipients (ADR-015 §5, §7)."""

    destination_id: uuid.UUID
    events: list[Literal["pipeline.result", "pipeline.failed"]] = Field(
        default_factory=lambda: ["pipeline.result"], min_length=1
    )

    @field_validator("events")
    @classmethod
    def _no_repeats(cls, v: list[str]) -> list[str]:
        if len(set(v)) != len(v):
            raise ValueError("each event may be listed once")
        return v


class BucketConfigV1(_Config):
    # A bucket destination; the key under its prefix is the run's and the block's (ADR-015 §5).
    destination_id: uuid.UUID


class PostgresConfigV1(_Config):
    # A postgres destination; one row keyed by (run_id, block_id) in its table (ADR-015 §5).
    destination_id: uuid.UUID


class ApprovalConfigV1(_Config):
    """ADR-016 §9a. The maximum is an operator setting, so the validator checks it."""

    deadline_hours: StrictInt = Field(default=24, ge=1)
    # Where the request and the other approval messages go (§9c); none = the SPA only.
    destination_id: uuid.UUID | None = None


# --- the catalog ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Sink:
    """A block that delivers outside ScrapeFlow (PRD-017 R1, R2)."""

    reversible: bool
    # The undo's timing, reversible only: one undo, as rollback runs it (ADR-014 §7, ADR-015 §6).
    undo: Timing | None = None


@dataclass(frozen=True)
class BlockType:
    name: str
    # ADR-009 §5: content blocks write an object; effect blocks pass their input reference on.
    kind: Literal["content", "effect"]
    config_versions: Mapping[int, type[BaseModel]]
    # Reference types accepted as input. Empty = a source block, which takes no input.
    consumes: frozenset[str]
    # Output reference type, given the config and the input's type. Effect blocks return the input.
    produces: Callable[[Any, str | None], str]
    timing: Callable[[Any], Timing]
    # Config fields that may hold an InputBinding (ADR-009 §4 — narrow on purpose), each with
    # the run-input types it takes, given the object holding it: the config, or the list item
    # for a "<list>[].<field>" path. An empty set refuses the binding there.
    bindable_fields: Mapping[str, Callable[[Mapping[str, Any]], frozenset[str]]] = field(
        default_factory=dict
    )
    # Config fields holding user secrets — C.4 must not store or return them in plaintext.
    secret_fields: frozenset[str] = frozenset()
    # Extra save-time checks that need the input's reference type; returns problem messages.
    check_input: Callable[[Any, str], list[str]] = field(default=lambda _config, _ref: [])
    sink: Sink | None = None
    # The destination kinds a config's ``destination_id`` may name (ADR-015 §2b).
    destination_kinds: tuple[str, ...] = ()
    # Configs whose timing GET /pipelines/catalog shows, by label: model_construct() overrides.
    catalog_configs: Mapping[str, Mapping[str, Any]] = field(
        default_factory=lambda: {"default": {}}
    )

    @property
    def current_version(self) -> int:
        return max(self.config_versions)

    @property
    def is_source(self) -> bool:
        return not self.consumes

    @property
    def destination_kind(self) -> str | None:
        """The one kind its destination must be; None when it takes none or several."""
        return self.destination_kinds[0] if len(self.destination_kinds) == 1 else None


def _scrape_timing(config: ScrapeConfigV1) -> Timing:
    extra = {
        "schedule_to_start": SCRAPE_SCHEDULE_TO_START_SECONDS,
        "host_slot": HOST_SLOT_SECONDS,
    }
    if config.engine == Engine.playwright:
        # goto and wait_for_load_state each get timeout_seconds (BUG-015), + actions and upload.
        render_s = (config.playwright_options or PlaywrightOptions()).timeout_seconds
        # The activity heartbeats every 30 s.
        return _worker_retry(2 * render_s + 60, heartbeat=90, **extra)
    return _worker_retry(90, **extra)


def _pass_through(_config: Any, ref: str | None) -> str:
    # Never a starting block (the validator's rule), so there is always an input.
    assert ref is not None
    return ref


def _compare_value_types(rule: Mapping[str, Any]) -> frozenset[str]:
    if rule.get("kind") != "compare":
        return frozenset()
    return frozenset({"number"}) if rule.get("op") in ORDERED_OPS else frozenset({"number", "text"})


def _contains_text_types(rule: Mapping[str, Any]) -> frozenset[str]:
    return frozenset({"text"}) if rule.get("kind") == "contains" else frozenset()


# The release a stop with "delete" runs after the Validate activity (J.6's release_run_outputs).
RELEASE_OUTPUTS_TIMING = _worker_retry(60)


def _validate_timing(config: ValidateConfigV1) -> Timing:
    after = RELEASE_OUTPUTS_TIMING.budget if config.on_stop_outputs == "delete" else 0
    return _worker_retry(60, after=after)


def _validate_check_input(config: ValidateConfigV1, ref: str) -> list[str]:
    problems = []
    for i, rule in enumerate(config.rules):
        if rule.kind in JSON_RULES and ref not in JSON_DOCUMENTS:
            problems.append(f"rules[{i}] ({rule.kind}) needs JSON input; this block receives {ref}")
        elif rule.kind in TEXT_RULES and ref not in PAGES:
            problems.append(f"rules[{i}] ({rule.kind}) needs a page; this block receives {ref}")
    return problems


SCRAPE = BlockType(
    name="scrape",
    kind="content",
    config_versions={1: ScrapeConfigV1},
    consumes=frozenset(),
    produces=lambda config, _ref: f"page:{config.output_format.value}",
    timing=_scrape_timing,
    bindable_fields={"url": lambda _config: frozenset({"url"})},
    secret_fields=frozenset({"proxy_url", "cookies"}),
    catalog_configs={"http": {}, "playwright": {"engine": Engine.playwright}},
)

CLEAN = BlockType(
    name="clean",
    kind="content",
    config_versions={1: CleanConfigV1},
    consumes=frozenset({PAGE_HTML}),
    produces=lambda _config, _ref: PAGE_MARKDOWN,
    timing=lambda _config: _worker_retry(60),
)

LLM_EXTRACT = BlockType(
    name="llm_extract",
    kind="content",
    config_versions={1: LLMExtractConfigV1},
    consumes=PAGES,
    produces=lambda _config, _ref: EXTRACTION,
    # >= warm-up + request: 180 + 180 s in prod (LLMExtract's docstring). The activity heartbeats.
    timing=lambda _config: _worker_retry(400, heartbeat=90),
)

VALIDATE = BlockType(
    name="validate",
    kind="effect",
    config_versions={1: ValidateConfigV1},
    consumes=ALL_REFS,
    produces=_pass_through,
    timing=_validate_timing,
    bindable_fields={"rules[].value": _compare_value_types, "rules[].text": _contains_text_types},
    check_input=_validate_check_input,
    catalog_configs={
        "default": {},
        "stop, delete outputs": {"when_unmet": "stop", "on_stop_outputs": "delete"},
    },
)

WEBHOOK = BlockType(
    name="webhook",
    kind="effect",
    config_versions={1: WebhookConfigV1},
    consumes=ALL_REFS,
    produces=_pass_through,
    secret_fields=frozenset({"secret"}),
    # ADR-009 §15b/§15c: 10 s POST inside a ~20 s attempt; 30 s x10 capped at 7200 s, 5 attempts.
    timing=lambda config: _delivery_retry(20, calls_activity=WEBHOOK_RESULT_EVENT in config.events),
    sink=Sink(reversible=False),
    destination_kinds=("webhook",),
    catalog_configs={"default": {}, "alert only": {"events": ["pipeline.failed"]}},
)

# ADR-015 §6: one try = load_destination + the attempt; a retry adds mirror waiting and running.
BUCKET_UNDO_TIMING = _delivery_retry(BUCKET_UNDO_ATTEMPT_SECONDS, db_per_try=1)

BUCKET = BlockType(
    name="bucket",
    kind="effect",
    config_versions={1: BucketConfigV1},
    consumes=ALL_REFS,
    produces=_pass_through,
    timing=lambda _config: _delivery_retry(
        BUCKET_DELIVER_ATTEMPT_SECONDS, db_per_try=1, db_between_tries=2
    ),
    sink=Sink(reversible=True, undo=BUCKET_UNDO_TIMING),
    destination_kinds=("bucket",),
)

POSTGRES_UNDO_TIMING = _delivery_retry(POSTGRES_UNDO_ATTEMPT_SECONDS, db_per_try=1)

POSTGRES = BlockType(
    name="postgres",
    kind="effect",
    config_versions={1: PostgresConfigV1},
    # One JSON value in one parameter (ADR-015 §7).
    consumes=JSON_DOCUMENTS,
    produces=_pass_through,
    timing=lambda _config: _delivery_retry(
        POSTGRES_DELIVER_ATTEMPT_SECONDS, db_per_try=1, db_between_tries=2
    ),
    sink=Sink(reversible=True, undo=POSTGRES_UNDO_TIMING),
    destination_kinds=("postgres",),
)

EMAIL = BlockType(
    name="email",
    kind="effect",
    config_versions={1: EmailConfigV1},
    consumes=ALL_REFS,
    produces=_pass_through,
    # ADR-015 §6: 60 s tries on the delivery ladder; an alert-only Email calls nothing (ADR-014 §8d).
    timing=lambda config: _delivery_retry(
        EMAIL_SEND_ATTEMPT_SECONDS,
        db_per_try=1,
        db_between_tries=2,
        calls_activity=WEBHOOK_RESULT_EVENT in config.events,
    ),
    sink=Sink(reversible=False),
    destination_kinds=("smtp",),
    catalog_configs={"default": {}, "alert only": {"events": ["pipeline.failed"]}},
)

# ADR-016 §9a: request_approval and resolve_approval, each one DB step; the wait is not in it (§9d).
APPROVAL_TIMING = Timing(
    start_to_close=DB_ACTIVITY_SECONDS,
    maximum_attempts=1,
    initial_interval=0,
    backoff_coefficient=1,
    maximum_interval=0,
    calls_activity=False,
    db_steps=2,
)

APPROVAL = BlockType(
    name="approval",
    kind="effect",
    config_versions={1: ApprovalConfigV1},
    consumes=ALL_REFS,
    produces=_pass_through,
    timing=lambda _config: APPROVAL_TIMING,
    # §9c: a POST or an email, as a monitor notice.
    destination_kinds=("webhook", "smtp"),
)

CATALOG: Mapping[str, BlockType] = {
    t.name: t
    for t in (SCRAPE, CLEAN, LLM_EXTRACT, VALIDATE, WEBHOOK, BUCKET, POSTGRES, EMAIL, APPROVAL)
}


def run_need_seconds(timings: Iterable[Timing]) -> int:
    """What a run needs when it declares no ceiling: every block's need."""
    return sum(t.need for t in timings)


class _Block(Protocol):
    id: str
    type: Any
    config: Any


def _type_of(block: _Block) -> BlockType:
    return block.type if isinstance(block.type, BlockType) else CATALOG[block.type]


def rollback_reserve(blocks: Iterable[_Block]) -> tuple[int, int]:
    """(seconds, undos): every reversible sink's undo at its limit, newest first (ADR-015 §6).

    An undo's need includes BLOCK_OVERHEAD_SECONDS, for its undo-status mirrors.
    """
    undos = [s.undo for b in blocks if (s := _type_of(b).sink) and s.reversible and s.undo]
    return sum(u.need for u in undos), len(undos)


def announces(block: _Block) -> bool:
    """An irreversible sink that sends on a run's way through — not an alert-only Webhook."""
    block_type = _type_of(block)
    sink = block_type.sink
    return (
        sink is not None and not sink.reversible and block_type.timing(block.config).calls_activity
    )


def destination_refs(blocks: Iterable[_Block]) -> list[tuple[str, uuid.UUID, tuple[str, ...]]]:
    """(block id, destination id, the kinds it may be) for each block naming a destination."""
    refs = []
    for block in blocks:
        kinds = _type_of(block).destination_kinds
        destination_id = getattr(block.config, "destination_id", None)
        if kinds and destination_id is not None:
            refs.append((block.id, destination_id, kinds))
    return refs


def block_outputs(blocks: Iterable[_Block]) -> dict[str, str]:
    """Each block's output reference type, by id, along the chain."""
    outputs: dict[str, str] = {}
    ref: str | None = None
    for block in blocks:
        ref = _type_of(block).produces(block.config, ref)
        outputs[block.id] = ref
    return outputs


# ADR-016 §6c: the two activities a monitor check runs that no block owns (content queue).
DIFF_TIMING = _worker_retry(120)
CAPTURE_TIMING = _worker_retry(60)


def approval_after_first_gate(blocks: Iterable[_Block]) -> bool:
    """A later check can supersede one waiting for approval (ADR-016 §9e) only when the first
    change gate comes before the Approval block: the supersede is at that gate."""
    blocks = list(blocks)
    gate = first_change_gate(blocks)
    ids = [b.id for b in blocks]
    approval = next((b.id for b in blocks if _type_of(b) is APPROVAL), None)
    return gate is not None and approval is not None and ids.index(gate) < ids.index(approval)


def monitor_allowance_seconds(blocks: Iterable[_Block], capture_blocks: Iterable[str]) -> int:
    """What a check needs beyond its blocks: a Diff at the first change gate and after each
    llm_extract (each recording its diff.json), a Capture per distinct ``from_block``, and the
    supersede at the first gate when an Approval follows it."""
    blocks = list(blocks)
    diffs = int(first_change_gate(blocks) is not None)
    diffs += sum(1 for b in blocks if _type_of(b) is LLM_EXTRACT)
    captures = len(set(capture_blocks))
    supersede = DB_ACTIVITY_SECONDS if approval_after_first_gate(blocks) else 0
    return (
        diffs * (DIFF_TIMING.budget + DB_ACTIVITY_SECONDS)
        + captures * CAPTURE_TIMING.budget
        + supersede
    )
