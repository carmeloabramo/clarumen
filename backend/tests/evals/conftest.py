"""Eval-test conftest:

1. Skip every test in this directory unless a real ANTHROPIC_API_KEY
   is set. The placeholder 'sk-test-placeholder' from the root conftest
   is enough for unit tests with mocked clients, but useless for real
   Haiku calls. We treat any key starting with 'sk-test-' or 'sk-ci-'
   as a placeholder.

2. Autouse fixture monkey-patching `_resolve_system` on the optional-db
   classifiers (safety, topic_classifier) to return the latest audit
   migration's v2 body. Without this fixture, the eval suites would
   exercise only the v1 bootstrap fallback (because they call
   check_distress/classify without a db argument). Production paths
   read v2 from prompt_templates via get_prompt — this fixture lets
   the eval suite reach the same body via the same code path, without
   DB infrastructure. Auto-promotes on future audits (the migration-
   walking helper picks the newest match per kind). See the
   2026-05-20 ADR (commit 7cbc2d5) for the gap rationale and the
   decision to go with the monkey-patch approach over a test-DB seed.
"""

from __future__ import annotations

import json
import os
import pathlib
import re

import pytest

# NOTE: evaluated at module-import time. If a future CI pipeline injects the
# real key after the test process has started, this check would already have
# returned False. Not an issue today (CI loads env before pytest); flagged so
# the next reader doesn't wonder why mid-session env changes have no effect.
_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")
_HAS_REAL_KEY = bool(_API_KEY) and not (
    _API_KEY.startswith("sk-test-") or _API_KEY.startswith("sk-ci-")
)


# Production moved to Bedrock (docs/07, 2026-08-20). Evals written against the
# direct Anthropic client still need ANTHROPIC_API_KEY; evals marked
# `bedrock_ok` route through `app.agents._get_client()` and run wherever the
# app itself can call a model — a Bedrock-configured environment included.
_HAS_BEDROCK = os.environ.get("LLM_PROVIDER", "").strip().lower() == "bedrock" and bool(
    os.environ.get("AWS_ACCESS_KEY_ID") or os.environ.get("AWS_PROFILE")
)


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    if _HAS_REAL_KEY:
        return
    skip_direct = pytest.mark.skip(reason="no real ANTHROPIC_API_KEY set (placeholder detected)")
    skip_all = pytest.mark.skip(
        reason="no real ANTHROPIC_API_KEY and LLM_PROVIDER is not bedrock with AWS credentials"
    )
    for item in items:
        if "eval" not in item.keywords:
            continue
        if _HAS_BEDROCK and "bedrock_ok" in item.keywords:
            continue
        item.add_marker(skip_direct if _HAS_BEDROCK else skip_all)


# ── Latest-audit-body resolver + autouse fixture ───────────────────────────

_ALEMBIC_DIR = pathlib.Path(__file__).parent.parent.parent / "alembic" / "versions"


def _extract_quoted_body(src: str, marker: str) -> str | None:
    """Extract a JSON-quoted string literal assigned to `marker` in the
    migration source. Returns the decoded body or None if not found.
    Audit migrations embed _NEW_CONTENT via json.dumps() in the builder
    script, so the literal is always a JSON string we can decode.

    LATENT-DEFECT NOTE: the hand-walked escape scanner handles `\\\\` and
    `\\"` correctly but does not interpret `\\uXXXX` Unicode escape
    sequences. Today's _NEW_CONTENT bodies are ASCII prose, so this is
    fine. If a future audit introduces a prompt body containing
    non-ASCII characters (emojis, smart quotes, IT/ES/FR idioms),
    json.dumps will emit `\\uXXXX` escapes that the slice extraction
    would skip over, producing a malformed slice that `json.loads`
    then rejects (returning None). Surfaced in the 6e587fe postmortem
    as a preventive note — switch to a proper JSON-literal parser if
    a v3 audit introduces non-ASCII content."""
    # Anchor to a line-start assignment (`^_NEW_CONTENT =`). A bare
    # substring `find` would match the SAME constant name mentioned in an
    # audit migration's Builder-extraction docstring (e.g. "_NEW_CONTENT =
    # that body with the anchor spliced ...") before the real assignment,
    # then decode `""` and return it — a silent false body. The real
    # constant is always at column 0; docstring mentions never are.
    m = re.search(rf'^{re.escape(marker)}\s*=\s*', src, re.MULTILINE)
    if m is None:
        return None
    quote_start = src.find('"', m.end())
    if quote_start < 0:
        return None
    i = quote_start + 1
    while i < len(src):
        ch = src[i]
        if ch == "\\":
            i += 2  # skip escape + next char
            continue
        if ch == '"':
            break
        i += 1
    if i >= len(src):
        return None
    return json.loads(src[quote_start:i + 1])


def latest_db_body(kind: str) -> str:
    """Walk audit migrations newest-first; return _NEW_CONTENT of the
    latest one whose _KIND == kind. Audit migrations carry both _KIND
    and _NEW_CONTENT constants since the templating in 0068.

    Extracts via regex/JSON-decode rather than importing the migration
    module — alembic.op is not importable outside an alembic runtime
    context, so importlib-loading the migration raises ImportError.

    Raises RuntimeError when no audit migration touches the kind — the
    case before the first audit on a freshly-seeded prompt (the eval
    would use the bootstrap fallback in that state)."""
    # GLOB-EXPIRY NOTE: `0[0-9][0-9][0-9]` matches 0000–0999. The prior
    # `00[0-9][0-9]` bound expired at migration 0100 — it silently stopped
    # seeing new audits (0100+), so the fixture fell back to the last
    # ≤0099 body per kind and prompt changes shipped "tested" but unseen
    # (B21 postmortem, 2026-05-28). Bump to `[0-9]{4}` semantics before
    # migration 1000 ships. Same expiry-vigilance applies to any glob /
    # regex / numeric range whose width is intentional but bounded.
    candidates = sorted(_ALEMBIC_DIR.glob("0[0-9][0-9][0-9]_*.py"), reverse=True)
    for path in candidates:
        src = path.read_text(encoding="utf-8")
        m = re.search(r'^_KIND\s*=\s*"([^"]+)"', src, re.MULTILINE)
        if m and m.group(1) == kind:
            body = _extract_quoted_body(src, "_NEW_CONTENT")
            if body is not None:
                return body
    raise RuntimeError(f"no audit migration found for kind={kind!r}")


@pytest.fixture(autouse=True)
def use_latest_audited_prompts(monkeypatch):
    """Autouse: monkey-patch `_resolve_system` on both optional-db
    classifiers to return the latest audit migration's v2 body.

    Scoped to tests/evals/ via co-location of this conftest. Runs for
    every test in this directory, exercising the v2 production prompts
    via real Haiku calls without DB infrastructure.
    """
    from app.agents import safety, topic_classifier
    safety_body = latest_db_body("safety_distress")
    topic_body = latest_db_body("topic_classifier")
    monkeypatch.setattr(safety, "_resolve_system", lambda db: safety_body)
    monkeypatch.setattr(topic_classifier, "_resolve_system", lambda db: topic_body)
