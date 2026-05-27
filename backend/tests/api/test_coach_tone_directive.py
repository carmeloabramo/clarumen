"""Static guards on the B25 `_TONE_DIRECTIVES` dict in `agents/coach.py`.

The dict drives the directive block appended to the coach prompt when
a session has a non-NULL tone. Three invariants:

1. The dict must declare exactly the three keys the DB CHECK constraint
   (migration 0103) permits: `facilitative` / `balanced` / `directive`.
   A typo here means the lookup in `_build_system` silently no-ops.
2. Each value must contain the literal `TONE PREFERENCE:` anchor so
   any future output-filter regression test can fingerprint a leaked
   directive in the LLM's reply (the anchor doubles as the
   self-describing header for the prompt itself).
3. Each value must contain its own tone-name token — catches the
   copy/paste regression where two entries share the same body text.

AST-only — does not import `app.agents.coach`, which transitively pulls
in the Anthropic SDK and would fail collection in environments where
the SDK is not installed. The shape mirrors `test_coach_tone_wiring.py`.
"""
from __future__ import annotations

import ast
from pathlib import Path

_COACH_AGENT_PY = (
    Path(__file__).resolve().parents[2] / "app" / "agents" / "coach.py"
)
_TREE = ast.parse(_COACH_AGENT_PY.read_text(encoding="utf-8"))

_EXPECTED_KEYS = ("facilitative", "balanced", "directive")
_ANCHOR = "TONE PREFERENCE:"


def _find_tone_directives_dict() -> ast.Dict:
    """Locate the module-level assignment `_TONE_DIRECTIVES = {...}`
    and return the `ast.Dict` node. Asserts the assignment exists and
    is a literal Dict (no comprehension / merge / call-build shape).
    """
    for node in _TREE.body:
        if not isinstance(node, (ast.Assign, ast.AnnAssign)):
            continue
        targets = (
            node.targets if isinstance(node, ast.Assign) else [node.target]
        )
        for target in targets:
            if not (isinstance(target, ast.Name) and target.id == "_TONE_DIRECTIVES"):
                continue
            value = node.value
            assert isinstance(value, ast.Dict), (
                "_TONE_DIRECTIVES must be declared as a Dict literal so "
                "the static-guard tests can introspect it without "
                "importing the agent module."
            )
            return value
    raise AssertionError(
        "_TONE_DIRECTIVES not found in agents/coach.py at module scope."
    )


def _string_value(node: ast.expr | None) -> str:
    """Collapse a Constant or a chain of string-only BinOp(Add)/JoinedStr
    pieces to a single str. The dict values use Python's implicit
    string concatenation across multiple lines, which the parser
    reports as a single `Constant` — no special handling needed there.
    The helper exists in case a future edit folds in an f-string or
    parenthesised concat.
    """
    if node is None:
        return ""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        # Best-effort: concat the literal parts; FormattedValue parts
        # contribute their source text would-be-irrelevant for the
        # anchor / tone-name checks below.
        parts: list[str] = []
        for v in node.values:
            if isinstance(v, ast.Constant) and isinstance(v.value, str):
                parts.append(v.value)
        return "".join(parts)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        return _string_value(node.left) + _string_value(node.right)
    raise AssertionError(
        f"unexpected value shape in _TONE_DIRECTIVES: {ast.dump(node)}"
    )


def _directive_strings() -> dict[str, str]:
    d = _find_tone_directives_dict()
    out: dict[str, str] = {}
    for key_node, value_node in zip(d.keys, d.values, strict=True):
        assert isinstance(key_node, ast.Constant) and isinstance(key_node.value, str), (
            "_TONE_DIRECTIVES keys must be string literals."
        )
        out[key_node.value] = _string_value(value_node)
    return out


def test_tone_directives_has_expected_keys() -> None:
    """The dict must contain exactly the three enum values the DB
    CHECK constraint (migration 0103) permits — no more, no less.
    """
    directives = _directive_strings()
    assert set(directives.keys()) == set(_EXPECTED_KEYS), (
        f"_TONE_DIRECTIVES keys {sorted(directives.keys())} must match "
        f"the DB CHECK constraint values {sorted(_EXPECTED_KEYS)}."
    )


def test_each_directive_carries_anchor_header() -> None:
    """Every directive value must begin its body with the
    `TONE PREFERENCE:` anchor — gives the output-filter regression
    suite a stable fingerprint to flag on if a model echoes the
    directive into its reply.
    """
    directives = _directive_strings()
    for key, body in directives.items():
        assert _ANCHOR in body, (
            f"_TONE_DIRECTIVES['{key}'] is missing the '{_ANCHOR}' "
            "anchor required for output-filter fingerprinting."
        )


def test_each_directive_names_its_own_tone() -> None:
    """Each value must contain its own key as a substring — catches
    the copy/paste regression where two entries share the same body
    text (the literal anchor includes the tone name, so this is also
    a check that the anchor was edited consistently).
    """
    directives = _directive_strings()
    for key, body in directives.items():
        assert key in body, (
            f"_TONE_DIRECTIVES['{key}'] does not contain its own tone "
            "name — likely a copy/paste from another entry."
        )
