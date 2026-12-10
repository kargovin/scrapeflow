"""
Unit tests for worker/llm.py — decryption, provider routing, and LLM dispatch.

No live LLM calls are made. The Anthropic and OpenAI SDK constructors are
patched at 'worker.llm.anthropic.AsyncAnthropic' and 'worker.llm.AsyncOpenAI'
respectively — the name as it appears in the module under test.

Fernet key/ciphertext pairs are generated inline per test so each test is
fully self-contained and independent of the conftest-bootstrapped settings key.
"""

import asyncio
import json
import time
import openai
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from cryptography.fernet import Fernet
from structlog.testing import capture_logs

from worker.config import settings
from worker.errors import LLMOutputTruncated, LLMRequestTimeout
from worker.llm import (
    EXTRACTION_INSTRUCTION,
    _anthropic_client,
    _call_anthropic,
    _call_openai_compatible,
    _decrypt_key,
    _openai_client,
    call_llm,
)


# ---------------------------------------------------------------------------
# _decrypt_key
# ---------------------------------------------------------------------------


def test_decrypt_key_returns_plaintext():
    """_decrypt_key must correctly Fernet-decrypt the stored ciphertext."""
    key = Fernet.generate_key()
    plaintext = "sk-real-api-key-12345"
    encrypted = Fernet(key).encrypt(plaintext.encode()).decode()

    with patch.object(settings, "llm_key_encryption_key", key.decode()):
        result = _decrypt_key(encrypted)

    assert result == plaintext


def test_decrypt_key_raises_on_wrong_key():
    """Decrypting with the wrong key must raise an exception."""
    key_a = Fernet.generate_key()
    key_b = Fernet.generate_key()
    encrypted = Fernet(key_a).encrypt(b"secret").decode()

    with patch.object(settings, "llm_key_encryption_key", key_b.decode()):
        with pytest.raises(Exception):
            _decrypt_key(encrypted)


# ---------------------------------------------------------------------------
# call_llm — provider routing
# ---------------------------------------------------------------------------


async def test_call_llm_routes_anthropic_provider():
    """provider='anthropic' must dispatch to _call_anthropic, not _call_openai_compatible."""
    key = Fernet.generate_key()
    encrypted = Fernet(key).encrypt(b"api-key").decode()

    with patch.object(settings, "llm_key_encryption_key", key.decode()):
        with patch("worker.llm._call_anthropic", new_callable=AsyncMock) as mock_a:
            with patch(
                "worker.llm._call_openai_compatible", new_callable=AsyncMock
            ) as mock_o:
                mock_a.return_value = {"result": "from-anthropic"}
                result = await call_llm(
                    encrypted_api_key=encrypted,
                    provider="anthropic",
                    base_url=None,
                    model="claude-3-5-sonnet-20241022",
                    content="some content",
                    output_schema={"type": "object"},
                )

    mock_a.assert_called_once()
    mock_o.assert_not_called()
    assert result == {"result": "from-anthropic"}


async def test_call_llm_routes_openai_compatible_provider():
    """provider='openai_compatible' must dispatch to _call_openai_compatible."""
    key = Fernet.generate_key()
    encrypted = Fernet(key).encrypt(b"api-key").decode()

    with patch.object(settings, "llm_key_encryption_key", key.decode()):
        with patch(
            "worker.llm._call_anthropic", new_callable=AsyncMock
        ) as mock_a, patch("worker.llm.ensure_ready", new_callable=AsyncMock):
            with patch(
                "worker.llm._call_openai_compatible", new_callable=AsyncMock
            ) as mock_o:
                mock_o.return_value = {"result": "from-openai"}
                result = await call_llm(
                    encrypted_api_key=encrypted,
                    provider="openai_compatible",
                    base_url="https://api.openai.com/v1",
                    model="gpt-4o",
                    content="some content",
                    output_schema={"type": "object"},
                )

    mock_o.assert_called_once()
    mock_a.assert_not_called()
    assert result == {"result": "from-openai"}


async def test_call_llm_truncates_content_over_limit():
    """Content exceeding llm_max_content_chars must be truncated before the LLM call."""
    key = Fernet.generate_key()
    encrypted = Fernet(key).encrypt(b"api-key").decode()
    long_content = "x" * (settings.llm_max_content_chars + 500)

    with patch.object(settings, "llm_key_encryption_key", key.decode()):
        with patch(
            "worker.llm._call_anthropic", new_callable=AsyncMock
        ) as mock_a, capture_logs() as logs:
            mock_a.return_value = {}
            await call_llm(
                encrypted_api_key=encrypted,
                provider="anthropic",
                base_url=None,
                model="claude-3-5-sonnet-20241022",
                content=long_content,
                output_schema={},
            )

    # _call_anthropic(api_key, model, content, output_schema) — content is args[2]
    called_content: str = mock_a.call_args.args[2]
    assert len(called_content) == settings.llm_max_content_chars
    [event] = [e for e in logs if e["event"] == "content_truncated"]
    assert event["log_level"] == "warning"
    assert event["original_len"] == settings.llm_max_content_chars + 500
    assert event["truncated_to"] == settings.llm_max_content_chars


async def test_call_llm_does_not_truncate_content_under_limit():
    """Content within llm_max_content_chars must be passed through unchanged."""
    key = Fernet.generate_key()
    encrypted = Fernet(key).encrypt(b"api-key").decode()
    short_content = "hello world"

    with patch.object(settings, "llm_key_encryption_key", key.decode()):
        with patch("worker.llm._call_anthropic", new_callable=AsyncMock) as mock_a:
            mock_a.return_value = {}
            await call_llm(
                encrypted_api_key=encrypted,
                provider="anthropic",
                base_url=None,
                model="claude-3-5-sonnet-20241022",
                content=short_content,
                output_schema={},
            )

    called_content: str = mock_a.call_args.args[2]
    assert called_content == short_content


# ---------------------------------------------------------------------------
# _call_anthropic — tool-use structured output
# ---------------------------------------------------------------------------


async def test_call_anthropic_returns_tool_input():
    """
    _call_anthropic must return response.content[0].input — the ToolUseBlock
    dict produced by Anthropic's forced tool_choice. No json.loads needed.
    """
    expected = {"name": "Alice", "age": 30}

    mock_tool_block = MagicMock()
    mock_tool_block.input = expected

    mock_response = MagicMock()
    mock_response.content = [mock_tool_block]

    mock_client = AsyncMock()
    mock_client.messages.create = AsyncMock(return_value=mock_response)

    with patch("worker.llm.anthropic.AsyncAnthropic", return_value=mock_client):
        result = await _call_anthropic(
            api_key="sk-ant-test",
            model="claude-3-5-sonnet-20241022",
            content="Extract data from: <p>Alice, age 30</p>",
            output_schema={"type": "object"},
        )

    assert result == expected


# ---------------------------------------------------------------------------
# _call_openai_compatible — json_schema response_format
# ---------------------------------------------------------------------------


async def test_call_openai_compatible_parses_json_response():
    """
    _call_openai_compatible must json.loads the string in
    response.choices[0].message.content and return the resulting dict.
    """
    expected = {"title": "Example", "price": 9.99}

    mock_message = MagicMock()
    mock_message.content = json.dumps(expected)

    mock_choice = MagicMock()
    mock_choice.message = mock_message

    mock_response = MagicMock()
    mock_response.choices = [mock_choice]

    mock_client = AsyncMock()
    mock_client.chat.completions.create = AsyncMock(return_value=mock_response)

    with patch("worker.llm.AsyncOpenAI", return_value=mock_client):
        result = await _call_openai_compatible(
            api_key="sk-openai-test",
            base_url=None,
            model="gpt-4o",
            content="Extract data from: Example product, $9.99",
            output_schema={"type": "object"},
        )

    assert result == expected


async def test_call_openai_compatible_passes_base_url():
    """base_url must be forwarded to the AsyncOpenAI constructor for custom endpoints."""
    mock_client = AsyncMock()
    mock_response = MagicMock()
    mock_response.choices = [MagicMock(message=MagicMock(content='{"ok": true}'))]
    mock_client.chat.completions.create = AsyncMock(return_value=mock_response)

    custom_url = "https://vllm.example.com/v1"

    with patch("worker.llm.AsyncOpenAI", return_value=mock_client) as mock_cls:
        await _call_openai_compatible(
            api_key="sk-test",
            base_url=custom_url,
            model="Qwen/Qwen2.5-72b",
            content="some content",
            output_schema={},
        )

    _, kwargs = mock_cls.call_args
    assert kwargs["base_url"] == custom_url


# ---------------------------------------------------------------------------
# SDK retry pin (Q6) — both provider clients default to max_retries=2, which
# would make one call_llm() up to three *billable* attempts against the user's
# own API key, invisibly, and triple the wall-clock ceiling the activity's
# timeouts are sized against. Retry must live in exactly one visible layer.
# ---------------------------------------------------------------------------


async def test_call_anthropic_pins_max_retries():
    """AsyncAnthropic must be constructed with our explicit max_retries, not the SDK default of 2."""
    mock_response = MagicMock()
    mock_response.content = [MagicMock(input={"ok": True})]

    mock_client = AsyncMock()
    mock_client.messages.create = AsyncMock(return_value=mock_response)

    with patch.object(settings, "llm_max_retries", 0):
        with patch(
            "worker.llm.anthropic.AsyncAnthropic", return_value=mock_client
        ) as mock_cls:
            await _call_anthropic(
                api_key="sk-ant-test",
                model="claude-3-5-sonnet-20241022",
                content="some content",
                output_schema={},
            )

    _, kwargs = mock_cls.call_args
    assert kwargs["max_retries"] == 0


async def test_call_openai_compatible_pins_max_retries():
    """AsyncOpenAI must be constructed with our explicit max_retries, not the SDK default of 2."""
    mock_client = AsyncMock()
    mock_response = MagicMock()
    mock_response.choices = [MagicMock(message=MagicMock(content='{"ok": true}'))]
    mock_client.chat.completions.create = AsyncMock(return_value=mock_response)

    with patch.object(settings, "llm_max_retries", 0):
        with patch("worker.llm.AsyncOpenAI", return_value=mock_client) as mock_cls:
            await _call_openai_compatible(
                api_key="sk-test",
                base_url=None,
                model="gpt-4o",
                content="some content",
                output_schema={},
            )

    _, kwargs = mock_cls.call_args
    assert kwargs["max_retries"] == 0


# ---------------------------------------------------------------------------
# Real SDK clients — every other test here mocks the constructors, which is how
# anthropic>=1.4 rejecting an httpx.Timeout reached production unnoticed.
# ---------------------------------------------------------------------------


def test_real_anthropic_client_accepts_our_timeout_and_retry_pin():
    client = _anthropic_client("sk-ant-test")

    assert client.timeout.read == float(settings.llm_request_timeout_seconds)
    assert client.timeout.connect == 10.0
    assert client.max_retries == settings.llm_max_retries


@pytest.mark.parametrize("base_url", [None, "https://model--x.modal.run/v1"])
def test_real_openai_client_accepts_our_timeout_and_retry_pin(base_url):
    client = _openai_client("sk-test", base_url)

    assert client.timeout.read == float(settings.llm_request_timeout_seconds)
    assert client.timeout.connect == 10.0
    assert client.max_retries == settings.llm_max_retries


# ---------------------------------------------------------------------------
# BUG-022 — an output cap on both providers, and a wall-clock deadline per call
# ---------------------------------------------------------------------------


def _openai_mock(content='{"ok": true}', finish_reason="stop"):
    client = AsyncMock()
    choice = MagicMock(message=MagicMock(content=content), finish_reason=finish_reason)
    client.chat.completions.create = AsyncMock(return_value=MagicMock(choices=[choice]))
    return client


def _anthropic_mock(stop_reason="tool_use"):
    client = AsyncMock()
    response = MagicMock(
        content=[MagicMock(input={"ok": True})], stop_reason=stop_reason
    )
    client.messages.create = AsyncMock(return_value=response)
    return client


async def test_both_providers_cap_the_answer_length():
    openai_client, anthropic_client = _openai_mock(), _anthropic_mock()
    with (
        patch.object(settings, "llm_max_output_tokens", 1234),
        patch("worker.llm.AsyncOpenAI", return_value=openai_client),
        patch("worker.llm.anthropic.AsyncAnthropic", return_value=anthropic_client),
    ):
        await _call_openai_compatible("sk-test", None, "m", "page", {"type": "object"})
        await _call_anthropic("sk-ant-test", "m", "page", {"type": "object"})

    assert openai_client.chat.completions.create.call_args.kwargs["max_tokens"] == 1234
    assert anthropic_client.messages.create.call_args.kwargs["max_tokens"] == 1234


async def test_both_providers_send_the_extraction_instruction_in_one_user_turn():
    openai_client, anthropic_client = _openai_mock(), _anthropic_mock()
    with (
        patch("worker.llm.AsyncOpenAI", return_value=openai_client),
        patch("worker.llm.anthropic.AsyncAnthropic", return_value=anthropic_client),
    ):
        await _call_openai_compatible(
            "sk-test", None, "m", "<p>page</p>", {"type": "object"}
        )
        await _call_anthropic("sk-ant-test", "m", "<p>page</p>", {"type": "object"})

    for kwargs in (
        openai_client.chat.completions.create.call_args.kwargs,
        anthropic_client.messages.create.call_args.kwargs,
    ):
        assert "system" not in kwargs
        [message] = kwargs["messages"]
        assert message["role"] == "user"
        assert message["content"].startswith(EXTRACTION_INSTRUCTION)
        assert message["content"].endswith("<p>page</p>")


@pytest.mark.parametrize("temperature", [0.0, 0.7])
async def test_openai_compatible_sends_the_temperature(temperature):
    client = _openai_mock()
    with patch("worker.llm.AsyncOpenAI", return_value=client):
        await _call_openai_compatible(
            "sk-test", None, "m", "page", {"type": "object"}, temperature
        )

    assert client.chat.completions.create.call_args.kwargs["temperature"] == temperature


async def test_openai_compatible_omits_a_temperature_of_none():
    client = _openai_mock()
    with patch("worker.llm.AsyncOpenAI", return_value=client):
        await _call_openai_compatible("sk-test", None, "m", "page", {"type": "object"})

    assert "temperature" not in client.chat.completions.create.call_args.kwargs


async def test_call_llm_never_sends_a_temperature_to_anthropic():
    key = Fernet.generate_key()
    encrypted = Fernet(key).encrypt(b"api-key").decode()
    client = _anthropic_mock()
    with (
        patch.object(settings, "llm_key_encryption_key", key.decode()),
        patch("worker.llm.anthropic.AsyncAnthropic", return_value=client),
    ):
        await call_llm(
            encrypted_api_key=encrypted,
            provider="anthropic",
            base_url=None,
            model="claude-sonnet-5-5",
            content="page",
            output_schema={"type": "object"},
            temperature=0.0,
        )

    assert "temperature" not in client.messages.create.call_args.kwargs


async def test_call_llm_passes_the_temperature_to_openai_compatible():
    key = Fernet.generate_key()
    encrypted = Fernet(key).encrypt(b"api-key").decode()
    with (
        patch.object(settings, "llm_key_encryption_key", key.decode()),
        patch("worker.llm._call_openai_compatible", new_callable=AsyncMock) as call,
    ):
        call.return_value = {}
        await call_llm(
            encrypted_api_key=encrypted,
            provider="openai_compatible",
            base_url=None,
            model="m",
            content="page",
            output_schema={"type": "object"},
            temperature=0.0,
        )

    assert call.await_args.args[5] == 0.0


async def test_both_providers_show_the_schema_with_its_descriptions_before_the_page():
    schema = {
        "type": "object",
        "required": ["end", "company"],
        "properties": {
            "end": {"type": ["string", "null"], "description": "null = présent"},
            "company": {"type": "string"},
        },
    }
    openai_client, anthropic_client = _openai_mock(), _anthropic_mock()
    with (
        patch("worker.llm.AsyncOpenAI", return_value=openai_client),
        patch("worker.llm.anthropic.AsyncAnthropic", return_value=anthropic_client),
    ):
        await _call_openai_compatible("sk-test", None, "m", "<p>page</p>", schema)
        await _call_anthropic("sk-ant-test", "m", "<p>page</p>", schema)

    for kwargs in (
        openai_client.chat.completions.create.call_args.kwargs,
        anthropic_client.messages.create.call_args.kwargs,
    ):
        content = kwargs["messages"][0]["content"]
        shown = content[content.index("Schema:") : content.index("Page:")]
        assert json.loads(shown.removeprefix("Schema:")) == schema
        assert "null = présent" in shown  # not escaped to \u00e9
        assert shown.index('"end"') < shown.index('"company"')


async def test_an_answer_cut_off_by_the_cap_is_named_not_a_json_error():
    # The runaway's shape: whitespace until the cap, so the JSON never closes.
    client = _openai_mock(content='{"title": "x"' + " " * 50, finish_reason="length")
    with patch("worker.llm.AsyncOpenAI", return_value=client):
        with pytest.raises(LLMOutputTruncated, match="max_tokens"):
            await _call_openai_compatible(
                "sk-test", None, "m", "page", {"type": "object"}
            )

    with patch(
        "worker.llm.anthropic.AsyncAnthropic",
        return_value=_anthropic_mock("max_tokens"),
    ):
        with pytest.raises(LLMOutputTruncated):
            await _call_anthropic("sk-ant-test", "m", "page", {"type": "object"})


class RedirectLoop:
    """An OpenAI-compatible endpoint that never answers: every request gets a 303 after a pause
    shorter than the client's read timeout — how a long request on Modal looks to the SDK."""

    def __init__(self, pause: float):
        self.pause, self.requests = pause, 0

    async def _handle(self, reader, writer):
        await reader.readuntil(b"\r\n\r\n")
        self.requests += 1
        await asyncio.sleep(self.pause)
        writer.write(
            b"HTTP/1.1 303 See Other\r\nLocation: /v1/poll\r\nContent-Length: 0\r\n"
            b"Connection: close\r\n\r\n"
        )
        await writer.drain()
        writer.close()

    async def __aenter__(self):
        self.server = await asyncio.start_server(self._handle, "127.0.0.1", 0)
        self.base_url = f"http://127.0.0.1:{self.server.sockets[0].getsockname()[1]}/v1"
        return self

    async def __aexit__(self, *exc):
        self.server.close()
        await self.server.wait_closed()


async def test_the_deadline_stops_a_call_that_keeps_being_redirected():
    key = Fernet(settings.llm_key_encryption_key).encrypt(b"sk-test").decode()
    async with RedirectLoop(pause=0.3) as endpoint:
        with (
            patch.object(settings, "llm_request_timeout_seconds", 2),
            patch.object(settings, "llm_warmup_enabled", False),
            # A local endpoint, reached directly: the egress proxy is the compose gate's.
            patch("worker.llm._egress_http_client", openai.DefaultAsyncHttpxClient),
        ):
            started = time.monotonic()
            with pytest.raises(LLMRequestTimeout, match="within 2s"):
                # The outer bound only keeps a regression from hanging the suite.
                await asyncio.wait_for(
                    call_llm(
                        key, "openai_compatible", endpoint.base_url, "m", "page", {}
                    ),
                    15,
                )
            elapsed = time.monotonic() - started

    # Every hop was well inside the 2 s read timeout, so only the wall clock could stop it.
    assert endpoint.requests > 3
    assert elapsed < 4
