"""Model pricing table — cents per million tokens (input, output)."""

# Rates verified against the claude-api reference, 2026-06-21:
# Opus 4.x = $5/$25, Sonnet 4.6 = $3/$15, Haiku 4.5 = $1/$5 per 1M tokens.
# Sonnet 5's rate below mirrors Sonnet 4.6 as a placeholder pending
# confirmation of its actual published rate.
# Bedrock serves the same per-token rates (IDs gain an "anthropic." prefix —
# stripped in cost_cents below).
_PRICES: dict[str, tuple[int, int]] = {
    # Claude API reference (bundled claude-api skill), 2026-12-07:
    # Sonnet 5.5 $2/$10, Haiku 5.5 $0.10/$0.50 per 1M (prompts <= 100K tokens).
    "claude-sonnet-5-5": (200, 1000),
    "claude-haiku-5-5": (10, 50),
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


# Prompt-cache multipliers on the INPUT rate. Writing a cache entry costs more
# than sending the tokens plainly; reading one costs far less. Both are billed —
# neither is free, which is why they were worth counting (migration 0195).
_CACHE_WRITE_MULT = 1.25
_CACHE_READ_MULT = 0.10


def cost_cents(
    model: str,
    input_tokens: int,
    output_tokens: int,
    cache_creation_tokens: int = 0,
    cache_read_tokens: int = 0,
) -> int:
    """Cost of one call, in whole cents.

    ``input_tokens`` is the UNCACHED input only — the API reports cached
    segments separately, and until migration 0195 this function never saw them,
    so every context-carrying call was undercharged by the size of the cached
    block.

    The cache arguments default to 0 so existing callers and historical rows
    behave exactly as before. Rounding to whole cents is preserved rather than
    fixed here: it loses sub-cent calls entirely (some agents log $0.00 across
    several calls), but changing the column type is a separate migration. The
    token columns are exact, so cost stays recomputable at full precision.
    """
    # Bedrock model IDs are prefixed with "anthropic." (e.g.
    # "anthropic.claude-opus-4-8"); strip it so rates resolve the same before
    # and after the Bedrock cutover. No-op on direct-API IDs.
    in_price, out_price = _PRICES.get(model.removeprefix("anthropic."), _DEFAULT)
    total = (
        input_tokens * in_price
        + output_tokens * out_price
        + cache_creation_tokens * in_price * _CACHE_WRITE_MULT
        + cache_read_tokens * in_price * _CACHE_READ_MULT
    )
    return round(total / 1_000_000)
