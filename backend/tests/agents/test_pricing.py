"""Unit tests for the LLM pricing table in app.agents.pricing.

Guards the per-token rates (corrected 2026-06-21 against the claude-api
reference: Opus 4.x $5/$25, Sonnet 4.6 $3/$15, Haiku 4.5 $1/$5) and the
Bedrock "anthropic." prefix handling.
"""

from __future__ import annotations

from app.agents.pricing import _DEFAULT, cost_cents

# 1M input + 1M output makes the expected cents equal (input_rate + output_rate).
ONE_M = 1_000_000


class TestPerModelRates:
    def test_opus_48(self) -> None:
        assert cost_cents("claude-opus-4-8", ONE_M, ONE_M) == 3000  # 500 + 2500

    def test_opus_47_corrected(self) -> None:
        # Regression guard: was (1500, 7500) → 9000; correct rate is (500, 2500).
        assert cost_cents("claude-opus-4-7", ONE_M, ONE_M) == 3000

    def test_opus_46(self) -> None:
        assert cost_cents("claude-opus-4-6", ONE_M, ONE_M) == 3000

    def test_sonnet_5(self) -> None:
        assert cost_cents("claude-sonnet-5", ONE_M, ONE_M) == 1800  # 300 + 1500

    def test_sonnet_46(self) -> None:
        assert cost_cents("claude-sonnet-4-6", ONE_M, ONE_M) == 1800  # 300 + 1500

    def test_haiku_45_full_id_corrected(self) -> None:
        # Regression guard: was (25, 125) → 150; correct rate is (100, 500).
        assert cost_cents("claude-haiku-4-5-20251001", ONE_M, ONE_M) == 600

    def test_haiku_45_bare_alias(self) -> None:
        assert cost_cents("claude-haiku-4-5", ONE_M, ONE_M) == 600


class TestBedrockPrefix:
    def test_prefixed_id_matches_bare(self) -> None:
        # Post-Bedrock-cutover IDs gain an "anthropic." prefix; rates must match.
        assert cost_cents("anthropic.claude-opus-4-8", ONE_M, ONE_M) == cost_cents(
            "claude-opus-4-8", ONE_M, ONE_M
        )

    def test_prefixed_opus_value(self) -> None:
        assert cost_cents("anthropic.claude-opus-4-8", ONE_M, ONE_M) == 3000


class TestDefaultAndRounding:
    def test_unknown_model_uses_opus_default(self) -> None:
        assert _DEFAULT == (500, 2500)
        assert cost_cents("some-unknown-model", ONE_M, ONE_M) == 3000

    def test_realistic_small_call_rounds(self) -> None:
        # 10k in + 2k out on Opus = (10000*500 + 2000*2500) / 1e6 = 10 cents.
        assert cost_cents("claude-opus-4-8", 10_000, 2_000) == 10

    def test_zero_tokens(self) -> None:
        assert cost_cents("claude-opus-4-8", 0, 0) == 0
