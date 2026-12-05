"""CV claim provenance — an independent verifier, not emitted markers.

Compounding-loop Step 3 (2026-09-06). Tailoring forbids fabrication in its
prompt, but nothing after generation checked that a bullet traces to a
Career Base item, and the user never saw which lines were unsourced. This
module runs a separate Haiku pass over the FINISHED tailored CV against an
evidence index built from the account's achievements and roles.

Why a verifier and not markers in the markdown: markers would show in the
TipTap editor, break on the first edit, and rely on the generating model's
self-report. A second pass costs ~EUR 0.005 per tailoring, leaves
`tailored_cv_md`, the tailoring prompt and its cached prefix untouched, and
gives an honest unsourced-claim rate. Edited bullets simply stop matching
and the panel shows them as "edited by you".

The model proposes; the code disposes. The model only ever sees short keys
(A1.., R1..); the key→uuid map stays in Python, unknown keys resolve to
null, counts are computed here. Routed through `call()` (no bypass — it
runs inside a request, so budget gating applies).
"""

from __future__ import annotations

import hashlib
import re
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents import LLMError, _extract_json, _wrap_user_data, call, get_prompt
from app.models.achievement import Achievement
from app.models.career_role import CareerRole

PROMPT_KIND = "cv_provenance"
_MAX_TOKENS = 4000
_MAX_BULLETS = 60
_NOTE_CHARS = 120
_CONFIDENCE = ("high", "medium", "low")

_EMPHASIS = re.compile(r"(\*\*|__|\*|_|`)")
_HEADING = re.compile(r"^(#{2,3})\s+(.*?)\s*$")
_BULLET = re.compile(r"^\s*[-*+]\s+(.*\S)\s*$")

# `## …` section titles that hold the role bullets. Headings follow the CV
# language (tailoring and cv_composer write them in the target language), so
# matching only "experience" silently skipped every Italian, Spanish, French
# and German CV and the Sources panel reported nothing to check.
_EXPERIENCE_WORDS = (
    "experience", "expérience", "experiencia", "esperienz", "erfahrung",
    "work history", "employment", "parcours professionnel", "trayectoria",
)
# The narrative "Other experiences" section carries no bullets by design.
_OTHER_PREFIXES = (
    "other", "additional", "altre", "altri", "otras", "otros", "autres",
    "weitere", "sonstige",
)


def is_experience_heading(title: str) -> bool:
    low = title.lower().strip()
    if low.startswith(_OTHER_PREFIXES):
        return False
    return any(w in low for w in _EXPERIENCE_WORDS)


def sha256_of(markdown: str) -> str:
    return hashlib.sha256((markdown or "").encode("utf-8")).hexdigest()


def strip_emphasis(text: str) -> str:
    return _EMPHASIS.sub("", text).strip()


def split_experience_bullets(markdown: str) -> list[dict[str, str]]:
    """Bullets under any `## …Experience…` section (in any supported CV
    language, see `is_experience_heading`), each with its nearest
    `###` role heading. Summary, Skills, Education and the narrative
    "Other experiences" paragraph carry no bullets and are excluded by
    construction; a bullet outside an experience section is ignored.
    Stored `text` is emphasis-stripped so it matches the editor's plain
    rendering when the panel looks for "edited by you"."""
    out: list[dict[str, str]] = []
    in_experience = False
    role_heading = ""
    for raw in (markdown or "").splitlines():
        h = _HEADING.match(raw)
        if h:
            level, title = h.group(1), strip_emphasis(h.group(2))
            if level == "##":
                in_experience = is_experience_heading(title)
                role_heading = ""
            elif in_experience:
                role_heading = title
            continue
        if not in_experience:
            continue
        b = _BULLET.match(raw)
        if b:
            out.append({"text": strip_emphasis(b.group(1)), "role_heading": role_heading})
            if len(out) >= _MAX_BULLETS:
                break
    return out


def build_evidence_index(db: Session, account_id: UUID) -> tuple[str, dict[str, tuple[str, UUID]]]:
    """Achievements as A1..An and roles as R1..Rn in `(created_at, id)` order —
    deterministic so the same account renders the same index. Returns the
    rendered block and the key → (kind, uuid) map that stays in Python."""
    roles = list(
        db.execute(
            select(CareerRole)
            .where(CareerRole.account_id == account_id)
            .order_by(CareerRole.created_at, CareerRole.id)
        ).scalars()
    )
    achievements = list(
        db.execute(
            select(Achievement)
            .where(Achievement.account_id == account_id)
            .order_by(Achievement.created_at, Achievement.id)
        ).scalars()
    )
    role_label = {r.id: f"{r.title} at {r.company}" for r in roles}
    keys: dict[str, tuple[str, UUID]] = {}
    lines: list[str] = []
    for i, a in enumerate(achievements, start=1):
        key = f"A{i}"
        keys[key] = ("achievement", a.id)
        parts = [a.title.strip()]
        if a.context:
            parts.append(f"context: {a.context.strip()}")
        if a.metric:
            parts.append(f"metric: {a.metric.strip()}")
        if a.role_id and a.role_id in role_label:
            parts.append(f"role: {role_label[a.role_id]}")
        lines.append(f"{key}: " + " — ".join(parts))
    for i, r in enumerate(roles, start=1):
        key = f"R{i}"
        keys[key] = ("role", r.id)
        start = r.start_date.isoformat() if r.start_date else "?"
        end = r.end_date.isoformat() if r.end_date else "present"
        span = f"{start}–{end}"
        bullets = "; ".join(b.strip() for b in (r.summary_bullets or []) if b and b.strip())
        summary = bullets or (r.summary or "").strip()
        tail = f" — {summary}" if summary else ""
        lines.append(f"{key}: {r.title} at {r.company} ({span}){tail}")
    rendered = "\n".join(lines) if lines else "(no evidence on file)"
    return rendered, keys


def _normalise(
    raw: Any, bullets: list[dict[str, str]], keys: dict[str, tuple[str, UUID]]
) -> list[dict[str, Any]]:
    """Code disposes: every claim the model makes about a bullet is coerced
    into the stored shape; unknown keys → unsourced with note 'unresolved'."""
    by_n: dict[int, dict] = {}
    items = raw.get("bullets") if isinstance(raw, dict) else None
    for item in items if isinstance(items, list) else []:
        if not isinstance(item, dict):
            continue
        try:
            n = int(item.get("n"))
        except (TypeError, ValueError):
            continue
        by_n[n] = item
    out: list[dict[str, Any]] = []
    for i, b in enumerate(bullets, start=1):
        item = by_n.get(i, {})
        key = str(item.get("source") or "").strip().upper() or None
        confidence = str(item.get("confidence") or "low").strip().lower()
        if confidence not in _CONFIDENCE:
            confidence = "low"
        note = str(item.get("note") or "").strip()[:_NOTE_CHARS]
        overreach = bool(item.get("overreach"))
        source_kind: str | None = None
        source_id: str | None = None
        if key is not None:
            hit = keys.get(key)
            if hit is None:
                note = note or "unresolved"
                confidence = "low"
            else:
                source_kind, source_id = hit[0], str(hit[1])
        out.append(
            {
                "text": b["text"],
                "role_heading": b["role_heading"],
                "source_kind": source_kind,
                "source_id": source_id,
                "confidence": confidence,
                "overreach": overreach,
                "note": note,
            }
        )
    return out


def summarise(provenance: dict[str, Any] | None) -> dict[str, int]:
    """Counts the UI and analytics use. `unsourced` counts only high- and
    medium-confidence unsourced bullets — a low-confidence null is a
    question, not a finding, and never reaches the export interstitial."""
    bullets = (provenance or {}).get("bullets") or []
    sourced = sum(1 for b in bullets if b.get("source_id"))
    unsourced = sum(
        1 for b in bullets
        if not b.get("source_id") and b.get("confidence") in ("high", "medium")
    )
    overreach = sum(1 for b in bullets if b.get("overreach"))
    return {
        "bullets": len(bullets),
        "sourced": sourced,
        "unsourced": unsourced,
        "overreach": overreach,
        "unchecked": bool((provenance or {}).get("unchecked")),
    }


def has_any_bullets(markdown: str) -> bool:
    return any(_BULLET.match(line) for line in (markdown or "").splitlines())


def check_cv_provenance(db: Session, account_id: UUID, tailored_md: str) -> dict[str, Any]:
    """Run the verifier over `tailored_md`. Returns the stored shape
    (`checked_at`, `source_md_sha256`, `bullets`) plus `summary`."""
    bullets = split_experience_bullets(tailored_md)
    checked_at = datetime.now(UTC).isoformat()
    sha = sha256_of(tailored_md)
    if not bullets:
        # Zero experience bullets on a CV that still has bullets means the
        # section heading wasn't recognised, not that every line checks out.
        # `unchecked` makes the panel say "couldn't check" instead of
        # reading as an empty all-clear.
        stored: dict[str, Any] = {
            "checked_at": checked_at,
            "source_md_sha256": sha,
            "bullets": [],
        }
        if has_any_bullets(tailored_md):
            stored["unchecked"] = True
        return {**stored, "summary": summarise(stored)}
    index, keys = build_evidence_index(db, account_id)
    numbered = "\n".join(
        f"{i}. [{b['role_heading'] or '—'}] {b['text']}" for i, b in enumerate(bullets, start=1)
    )
    prompt = get_prompt(db, PROMPT_KIND)
    system = [{"type": "text", "text": prompt}]
    user = (
        f"# Evidence index\n\n{_wrap_user_data('evidence_index', index)}\n\n"
        f"# Tailored CV bullets (numbered)\n\n{_wrap_user_data('cv_bullets', numbered)}"
    )
    out = call(
        "cv_provenance", db, account_id,
        system_blocks=system, user_text=user, max_tokens=_MAX_TOKENS, prompt_kind=PROMPT_KIND,
    )
    try:
        raw = _extract_json(out)
    except LLMError:
        out2 = call(
            "cv_provenance", db, account_id,
            system_blocks=system,
            user_text=(
                user + "\n\nReturn ONLY a single valid JSON object matching the schema. "
                "First character must be `{`, last character must be `}`. No code fences. "
                "No prose. ASCII straight quotes only. No trailing commas."
            ),
            max_tokens=_MAX_TOKENS,
            prompt_kind=PROMPT_KIND,
        )
        raw = _extract_json(out2)
    result_bullets = _normalise(raw, bullets, keys)
    stored = {"checked_at": checked_at, "source_md_sha256": sha, "bullets": result_bullets}
    return {**stored, "summary": summarise(stored)}
