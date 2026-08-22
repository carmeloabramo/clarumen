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


class TestCacheAwarePricing:
    """Cached prompt segments are billed, and were not being counted.

    `input_tokens` from the Messages API covers only the UNCACHED portion of a
    request. Eleven agent modules attach `cache_control` to the shared
    `_strategy_context` block, so the tokens omitted were the large, repeated
    ones — the visible symptom was ~3.4k average input tokens on accounts whose
    prompts carry a full career history. Migration 0195 stores them.
    """

    def test_cache_args_default_to_zero_so_old_callers_are_unchanged(self) -> None:
        """Historical rows and any caller that has not been updated must price
        exactly as before, or the fix silently rewrites the past."""
        assert cost_cents("claude-sonnet-4-6", 1_000_000, 0) == 300
        assert cost_cents("claude-sonnet-4-6", 1_000_000, 0, 0, 0) == 300

    def test_cache_writes_cost_more_than_plain_input(self) -> None:
        """1.25x the input rate — writing an entry is dearer than just sending
        the tokens, which is why a cached prompt is not automatically cheaper."""
        plain = cost_cents("claude-sonnet-4-6", 1_000_000, 0)
        written = cost_cents("claude-sonnet-4-6", 0, 0, 1_000_000, 0)
        assert written == round(plain * 1.25)
        assert written > plain

    def test_cache_reads_cost_a_tenth_of_plain_input(self) -> None:
        plain = cost_cents("claude-opus-4-8", 1_000_000, 0)
        read = cost_cents("claude-opus-4-8", 0, 0, 0, 1_000_000)
        assert read == round(plain * 0.10)

    def test_cache_tokens_are_priced_at_the_model_rate_not_a_flat_rate(self) -> None:
        """Opus cache reads must cost more than Haiku cache reads. A flat cache
        rate would make the expensive models look artificially cheap — the exact
        error this whole reconciliation was chasing."""
        opus = cost_cents("claude-opus-4-8", 0, 0, 0, 10_000_000)
        haiku = cost_cents("claude-haiku-4-5", 0, 0, 0, 10_000_000)
        assert opus > haiku

    def test_a_context_heavy_call_now_costs_more_than_it_used_to(self) -> None:
        """The regression this fixes, stated as a number: a call sending 2k
        uncached tokens on top of a 40k cached block was priced as if the 40k
        did not exist."""
        before = cost_cents("claude-sonnet-4-6", 2_000, 500)
        after = cost_cents("claude-sonnet-4-6", 2_000, 500, 0, 40_000)
        assert after > before, "cached input is still being billed as free"
