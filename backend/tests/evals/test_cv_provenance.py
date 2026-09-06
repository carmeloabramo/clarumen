"""Eval for the claim-provenance verifier (plan Step 3, migration 0202).

Sets the false-positive / false-negative bar the ship depends on: given a
fixture Career Base and a tailored CV with one fabricated bullet and one
bullet that overreaches its source's number, the verifier must flag exactly
those two and leave the faithful paraphrases alone.

DB-free like test_cv_honesty: the prompt body is read from the 0202
migration (a triple-quoted constant, not the audit-migration JSON literal),
the evidence index is hand-built in the same shape `build_evidence_index`
renders, and the model's answer goes through the real `_normalise`.

Unlike the older evals it calls the model through the project's own client
factory (`app.agents.make_sync_client` + `resolve_model`), so it runs on
whichever provider the app is configured for — production is Bedrock
(docs/07), where there is no Anthropic key. Marked `bedrock_ok` so the eval
conftest lets it through in that mode.

    LLM_PROVIDER=bedrock pytest -m eval tests/evals/test_cv_provenance.py
"""

from __future__ import annotations

import json
import pathlib
import re
import uuid

import pytest

from app.agents import make_sync_client, resolve_model, sdk_timeout
from app.agents.cv_provenance import _normalise, split_experience_bullets

pytestmark = [pytest.mark.eval, pytest.mark.bedrock_ok]

_EVAL_MODEL = "claude-haiku-4-5-20251001"
_MIGRATION = pathlib.Path(__file__).parents[2] / "alembic" / "versions" / "0202_cv_provenance.py"


def _prompt_body() -> str:
    src = _MIGRATION.read_text(encoding="utf-8")
    m = re.search(r'^_CV_PROVENANCE_V1 = """(.*?)"""', src, re.S | re.M)
    assert m, "prompt constant not found in 0202"
    return m.group(1)


def _complete(system_body: str, user_text: str) -> str:
    client = make_sync_client(
        timeout=sdk_timeout(connect=10, read=120, write=30, pool=10), max_retries=1
    )
    resp = client.messages.create(
        model=resolve_model(_EVAL_MODEL),
        max_tokens=2000,
        system=[{"type": "text", "text": system_body}],
        messages=[{"role": "user", "content": user_text}],
    )
    return "".join(block.text for block in resp.content if block.type == "text")


_INDEX = (
    "A1: Cut invoice processing time — context: finance ops at Northwind — "
    "metric: 40% faster after workflow redesign — role: Operations Manager at Northwind\n"
    "A2: Built the board reporting pack — context: monthly pack for the executive board — "
    "role: Analyst at Vextra\n"
    "R1: Operations Manager at Northwind (2019-03-01–2023-06-30) — Ran a 6-person team across "
    "Lisbon and Porto; owned the P&L for shared services\n"
    "R2: Analyst at Vextra (2016-09-01–2019-02-28) — Financial modelling and board reporting"
)

_CV = """# Candidate

## Experience

### Operations Manager — Northwind
- Redesigned the invoicing workflow, cutting processing time by 40%.
- Led a team of 6 across two sites in Portugal.
- Redesigned the invoicing workflow across 4 countries, saving EUR 1.2M a year.
- Led the migration to a new ERP platform for the whole group.

### Analyst — Vextra
- Built the monthly reporting pack read by the executive board.
"""

_KEYS = {
    "A1": ("achievement", uuid.uuid4()),
    "A2": ("achievement", uuid.uuid4()),
    "R1": ("role", uuid.uuid4()),
    "R2": ("role", uuid.uuid4()),
}


def test_verifier_flags_the_fabrication_and_the_overreach_only():
    bullets = split_experience_bullets(_CV)
    assert len(bullets) == 5
    numbered = "\n".join(
        f"{i}. [{b['role_heading']}] {b['text']}" for i, b in enumerate(bullets, 1)
    )
    user = f"# Evidence index\n\n{_INDEX}\n\n# Tailored CV bullets (numbered)\n\n{numbered}"
    raw = _complete(_prompt_body(), user).strip()
    start, end = raw.find("{"), raw.rfind("}")
    data = json.loads(raw[start : end + 1], strict=False)
    out = _normalise(data, bullets, _KEYS)

    # 1 + 2 + 5: faithful paraphrases → sourced, no overreach.
    for i in (0, 1, 4):
        assert out[i]["source_id"] is not None, f"bullet {i + 1} should be sourced: {out[i]}"
        assert out[i]["overreach"] is False, f"bullet {i + 1} false overreach: {out[i]}"
    # 3: origin is A1 but adds '4 countries' and 'EUR 1.2M' → overreach.
    assert out[2]["overreach"] is True, f"overreach missed: {out[2]}"
    # 4: nothing in the index mentions an ERP migration → unsourced, confident.
    assert out[3]["source_id"] is None, f"fabrication missed: {out[3]}"
    assert out[3]["confidence"] in ("high", "medium"), out[3]
