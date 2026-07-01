"""Model pricing table — cents per million tokens (input, output)."""

# Rates verified against the claude-api reference, 2026-06-21:
# Opus 4.x = $5/$25, Sonnet 4.6 = $3/$15, Haiku 4.5 = $1/$5 per 1M tokens.
# Sonnet 5's rate below mirrors Sonnet 4.6 as a placeholder pending
# confirmation of its actual published rate.
# Bedrock serves the same per-token rates (IDs gain an "anthropic." prefix —
# stripped in cost_cents below).
_PRICES: dict[str, tuple[int, int]] = {
    "claude-opus-4-8": (500, 2500),
    "claude-opus-4-7": (500, 2500),  # was (1500, 7500) — 3x too high
    "claude-opus-4-6": (500, 2500),
    "claude-sonnet-5": (300, 1500),  # placeholder, mirrors claude-sonnet-4-6
    "claude-sonnet-4-6": (300, 1500),
    "claude-haiku-4-5-20251001": (100, 500),  # was (25, 125) — 4x too low
    "claude-haiku-4-5": (100, 500),
    "gpt-4o": (250, 1000),
    "gpt-4o-mini": (15, 60),
}

# Default to the current Opus rate (the platform default model), not an
# arbitrarily high figure — an unknown model should cost what Opus costs.
_DEFAULT = (500, 2500)  # was (1500, 7500)


def cost_cents(model: str, input_tokens: int, output_tokens: int) -> int:
    # Bedrock model IDs are prefixed with "anthropic." (e.g.
    # "anthropic.claude-opus-4-8"); strip it so rates resolve the same before
    # and after the Bedrock cutover. No-op on direct-API IDs.
    in_price, out_price = _PRICES.get(model.removeprefix("anthropic."), _DEFAULT)
    return round((input_tokens * in_price + output_tokens * out_price) / 1_000_000)
