"""Model pricing table — cents per million tokens (input, output)."""

_PRICES: dict[str, tuple[int, int]] = {
    "claude-opus-4-7": (1500, 7500),
    "claude-sonnet-4-6": (300, 1500),
    "claude-haiku-4-5-20251001": (25, 125),
    "gpt-4o": (250, 1000),
    "gpt-4o-mini": (15, 60),
}

_DEFAULT = (1500, 7500)


def cost_cents(model: str, input_tokens: int, output_tokens: int) -> int:
    in_price, out_price = _PRICES.get(model, _DEFAULT)
    return round((input_tokens * in_price + output_tokens * out_price) / 1_000_000)
