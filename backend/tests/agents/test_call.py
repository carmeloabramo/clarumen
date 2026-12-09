"""Tests for the `call()` LLM wrapper in app.agents.__init__.

`call()` is the single chokepoint every agent goes through. The contract under
test:

1. Budget check runs first; BudgetExceeded propagates and no API call is made.
2. On success, the model's text content is returned and usage is recorded.
3. Empty model responses raise LLMError.
4. APIConnectionError / RateLimitError retry once, then raise.
5. Usage is recorded for failed calls too (with input_tokens=0, ok=False).

The Anthropic client and the SessionLocal-backed `_record_usage` are mocked.
No real network or DB calls are made.
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch
from uuid import uuid4

import pytest
from anthropic import APIConnectionError

from app.agents import BudgetExceeded, LLMError, _extract_json, call


def _fake_anthropic_message(text: str, in_tok: int = 100, out_tok: int = 50) -> MagicMock:
    """Build a mock that mimics the shape of `client.messages.create()` output."""
    block = MagicMock()
    block.type = "text"
    block.text = text
    msg = MagicMock()
    msg.content = [block]
    msg.usage = MagicMock(input_tokens=in_tok, output_tokens=out_tok)
    return msg


@pytest.fixture
def fake_db() -> MagicMock:
    return MagicMock()


@pytest.fixture
def patches(fake_db: MagicMock):
    """Patch the three external dependencies `call()` reaches for: budget, the
    Anthropic client, and `_record_usage`. Yields the three mocks so individual
    tests can configure them.
    """
    with (
        patch("app.services.budget.check") as budget_check,
        patch("app.agents.Anthropic") as anthropic_cls,
        patch("app.agents._record_usage") as record_usage,
    ):
        client = MagicMock()
        anthropic_cls.return_value = client
        yield {
            "budget_check": budget_check,
            "anthropic_cls": anthropic_cls,
            "client": client,
            "record_usage": record_usage,
        }


class TestBudgetGuard:
    def test_budget_exceeded_propagates_and_skips_api_call(self, patches, fake_db) -> None:
        patches["budget_check"].side_effect = BudgetExceeded("profile", "you spent too much")

        with pytest.raises(BudgetExceeded, match="too much"):
            call(
                "test-agent",
                fake_db,
                uuid4(),
                system_blocks=[{"type": "text", "text": "system"}],
                user_text="hello",
            )

        # The expensive part — the LLM client — must never have been constructed.
        patches["anthropic_cls"].assert_not_called()
        patches["record_usage"].assert_not_called()


class TestSuccessPath:
    def test_returns_text_and_records_usage(self, patches, fake_db) -> None:
        patches["client"].messages.create.return_value = _fake_anthropic_message(
            "the answer is 42", in_tok=120, out_tok=30
        )
        account_id = uuid4()

        out = call(
            "test-agent",
            fake_db,
            account_id,
            system_blocks=[{"type": "text", "text": "system"}],
            user_text="hello",
        )

        assert out == "the answer is 42"
        patches["record_usage"].assert_called_once()
        args, kwargs = patches["record_usage"].call_args
        # _record_usage(account_id, agent, model, in, out, latency, ok, request_id)
        assert args[0] == account_id
        assert args[1] == "test-agent"
        assert args[3] == 120  # input_tokens
        assert args[4] == 30   # output_tokens
        assert args[6] is True  # ok

    def test_requires_user_text_or_messages(self, patches, fake_db) -> None:
        with pytest.raises(ValueError, match="user_text or messages"):
            call(
                "test-agent",
                fake_db,
                uuid4(),
                system_blocks=[{"type": "text", "text": "system"}],
            )

    def test_messages_param_passes_through(self, patches, fake_db) -> None:
        patches["client"].messages.create.return_value = _fake_anthropic_message("ok")
        msgs = [{"role": "user", "content": "first"}, {"role": "assistant", "content": "reply"}]

        call(
            "test-agent",
            fake_db,
            uuid4(),
            system_blocks=[{"type": "text", "text": "system"}],
            messages=msgs,
        )

        kwargs = patches["client"].messages.create.call_args.kwargs
        assert kwargs["messages"] == msgs

    def test_extra_message_keys_stripped_before_api_call(self, patches, fake_db) -> None:
        """Regression: persisted coach turns carry a custom `stage` key (GROW
        stage, migration 0063) alongside `role`/`content`. Anthropic rejects
        any unknown key with `400: messages.N.<key>: Extra inputs are not
        permitted`, so the helper must whitelist role/content before send.
        Without this, every coach turn after the first 400s and the user
        sees the generic 'AI service is temporarily unavailable' banner."""
        patches["client"].messages.create.return_value = _fake_anthropic_message("ok")
        # Mirrors what coach.py persists into CoachSession.messages and replays.
        persisted = [
            {"role": "user", "content": "first user turn"},
            {"role": "assistant", "content": "first reply", "stage": "goal"},
            {"role": "user", "content": "second user turn"},
        ]

        call(
            "test-agent",
            fake_db,
            uuid4(),
            system_blocks=[{"type": "text", "text": "system"}],
            messages=persisted,
        )

        sent = patches["client"].messages.create.call_args.kwargs["messages"]
        assert sent == [
            {"role": "user", "content": "first user turn"},
            {"role": "assistant", "content": "first reply"},
            {"role": "user", "content": "second user turn"},
        ]
        # Explicit: the `stage` key must not survive into the outbound payload.
        for m in sent:
            assert set(m.keys()) == {"role", "content"}


class TestExtractJson:
    """`_extract_json` is the shared parser used by every agent that expects
    a JSON object back from the LLM — including `safety.check_distress` and
    `topic_classifier.classify`, which historically used a bare `json.loads`
    and failed open on every coach turn (the NAS logs showed
    `JSONDecodeError: Extra data` on each Haiku reply with trailing prose).
    Hardening both classifiers to route through `_extract_json` means
    these tests guard the behaviour they now depend on."""

    def test_plain_json_object(self) -> None:
        assert _extract_json('{"on_topic": true}') == {"on_topic": True}

    def test_trailing_prose_after_object(self) -> None:
        """The exact Haiku failure mode from the NAS logs — Sonnet/Haiku
        sometimes appends a sentence after the JSON. Bare `json.loads`
        raises `JSONDecodeError: Extra data`."""
        raw = '{"on_topic": true}\n\nLet me know if you need more detail.'
        assert _extract_json(raw) == {"on_topic": True}

    def test_leading_prose_before_object(self) -> None:
        raw = 'Sure, here is the classification: {"distress": false, "severity": "low"}'
        assert _extract_json(raw) == {"distress": False, "severity": "low"}

    def test_json_code_fence(self) -> None:
        raw = '```json\n{"on_topic": false, "reason": "off-topic"}\n```'
        assert _extract_json(raw) == {"on_topic": False, "reason": "off-topic"}

    def test_plain_code_fence(self) -> None:
        raw = '```\n{"distress": true, "severity": "high"}\n```'
        assert _extract_json(raw) == {"distress": True, "severity": "high"}

    def test_nested_object_uses_outermost_braces(self) -> None:
        raw = '{"a": 1, "b": {"c": 2}}'
        assert _extract_json(raw) == {"a": 1, "b": {"c": 2}}

    def test_no_braces_raises_llmerror(self) -> None:
        with pytest.raises(LLMError, match="No JSON object"):
            _extract_json("Sorry, I can't help with that.")

    def test_malformed_json_inside_braces_raises_llmerror(self) -> None:
        with pytest.raises(LLMError, match="Invalid JSON"):
            _extract_json('{"missing_quote: true}')


class TestEmptyResponse:
    def test_empty_content_raises_llmerror(self, patches, fake_db) -> None:
        empty = MagicMock()
        empty.content = []  # no text blocks
        empty.usage = MagicMock(input_tokens=10, output_tokens=0)
        patches["client"].messages.create.return_value = empty

        with pytest.raises(LLMError, match="Empty response"):
            call(
                "test-agent",
                fake_db,
                uuid4(),
                system_blocks=[{"type": "text", "text": "system"}],
                user_text="hello",
            )


class TestRetry:
    def test_retries_once_then_raises_llmerror(self, patches, fake_db) -> None:
        # APIConnectionError requires a `request` kwarg; httpx.Request works.
        import httpx
        req = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
        patches["client"].messages.create.side_effect = APIConnectionError(request=req)

        with patch("app.agents.time.sleep"):  # don't actually sleep 2s in tests
            with pytest.raises(LLMError, match="unavailable after retry"):
                call(
                    "test-agent",
                    fake_db,
                    uuid4(),
                    system_blocks=[{"type": "text", "text": "system"}],
                    user_text="hello",
                )

        # Two attempts: initial + one retry.
        assert patches["client"].messages.create.call_count == 2
        # Failed call still records usage with ok=False.
        patches["record_usage"].assert_called_once()
        assert patches["record_usage"].call_args.args[6] is False

    def test_retry_then_succeed(self, patches, fake_db) -> None:
        import httpx
        req = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
        good = _fake_anthropic_message("recovered")
        patches["client"].messages.create.side_effect = [APIConnectionError(request=req), good]

        with patch("app.agents.time.sleep"):
            out = call(
                "test-agent",
                fake_db,
                uuid4(),
                system_blocks=[{"type": "text", "text": "system"}],
                user_text="hello",
            )

        assert out == "recovered"
        # Success records usage with ok=True.
        assert patches["record_usage"].call_args.args[6] is True


class TestPromptTag:
    """Migration 0287: usage rows say which prompt kind and version ran."""

    def test_usage_row_carries_prompt_kind_and_version(self, patches, fake_db) -> None:
        import app.agents as agents

        row = MagicMock(content="body", model=None, thinking_effort=None, version=7)
        fake_db.execute.return_value.scalar_one_or_none.return_value = row
        agents._PROMPT_CACHE.pop("tag_test_kind", None)
        patches["client"].messages.create.return_value = _fake_anthropic_message("ok")
        try:
            call(
                "test-agent",
                fake_db,
                uuid4(),
                system_blocks=[{"type": "text", "text": "system"}],
                user_text="hello",
                prompt_kind="tag_test_kind",
            )
        finally:
            agents._PROMPT_CACHE.pop("tag_test_kind", None)
        kwargs = patches["record_usage"].call_args.kwargs
        assert kwargs["prompt_kind"] == "tag_test_kind"
        assert kwargs["prompt_version"] == 7

    def test_no_prompt_kind_records_none(self, patches, fake_db) -> None:
        patches["client"].messages.create.return_value = _fake_anthropic_message("ok")
        call(
            "test-agent",
            fake_db,
            uuid4(),
            system_blocks=[{"type": "text", "text": "system"}],
            user_text="hello",
        )
        kwargs = patches["record_usage"].call_args.kwargs
        assert kwargs["prompt_kind"] is None and kwargs["prompt_version"] is None
