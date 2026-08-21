"""Report how close each agent runs to its `max_tokens` ceiling.

Written for the 2026-08-21 truncation audit (roadmap §4). The method rests
on one fact: a call cut off at the ceiling emits *exactly* `max_tokens`
output tokens. So `count(*) WHERE output_tokens >= ceiling` is the
truncation count, and it is recoverable retroactively from `llm_usage`
across the whole retention window — no log scraping, and it works for
calls that happened before anyone was watching.

Usage (Render dashboard Shell on `clarumen-api`, from /app):

    python -m scripts.measure_max_tokens_headroom [--days 90]

Runs in the API container rather than via psql: the image is
`python:3.13-slim` with no `postgresql-client`, and `clarumen-db` has
accepted no external connections since 2026-08-21 (`ipAllowList: []`),
so `app.db.SessionLocal` is the available path to the database.

CEILINGS must be kept in step with the `max_tokens=` values in
`app/agents/*.py`. It is a hand-maintained map because the ceilings are
code constants that never reach the database — `llm_usage` records what
was generated, not what was allowed. An agent missing from the map still
prints, with `?` in the ceiling column.

The 2026-08-21 reading, for comparison on the next run: cover_letter was
the only agent raised (3540/4000 → ceiling 8000); assessor peaked at 8238
against the 16000 it had been raised to the day before, above the 8000 it
carried until then; `coach` sat at exactly 2400/2400 (handled — see the
`truncated` flag in api/coach.py) and `interview` at 5104/6000 (left
alone pending latency data, not token data).
"""
from __future__ import annotations

import argparse

from sqlalchemy import text

from app.db import SessionLocal

# agent_name as written to llm_usage.agent -> the max_tokens constant in code
CEILINGS = {
    "achievements_extract": 8000,
    "assessor": 16000,
    "career_base_extract": 8000,
    "career_brief": 4000,
    "classifier": 200,
    "coach": 2400,
    "coach_commitment_extract": 500,
    "coach_memory_compact": 3000,
    "coach_synthesize": 24000,
    "cover_letter": 8000,
    "cv_composer": 9000,
    "cv_splitter": 12000,
    "enrich_clean": 6000,
    "interview": 6000,
    "linkedin": 4000,
    "linkedin_extract": 4000,
    "normalizer": 8000,
    "tailoring": 12000,
}

# Flag threshold. The assessor raise that prompted this script was justified
# at 11%; 5% is deliberately below that so a trend is visible before it bites.
FLAG_PCT = 5.0

_SUMMARY = """
    SELECT agent, count(*) AS calls,
           max(output_tokens) AS peak,
           round(avg(output_tokens))::int AS mean
    FROM llm_usage
    WHERE ok AND created_at > now() - make_interval(days => :days)
    GROUP BY agent ORDER BY agent
"""
_AT_CEILING = """
    SELECT count(*) FROM llm_usage
    WHERE ok AND agent = :agent AND output_tokens >= :ceiling
      AND created_at > now() - make_interval(days => :days)
"""


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--days", type=int, default=90, help="lookback window (default 90)")
    args = ap.parse_args()

    db = SessionLocal()
    try:
        rows = db.execute(text(_SUMMARY), {"days": args.days}).all()
        if not rows:
            print(f"No llm_usage rows in the last {args.days} days.")
            return
        w = max([len(r[0]) for r in rows] + [5])
        print(f"{'agent':<{w}} {'calls':>6} {'peak':>7} {'mean':>6} {'ceil':>6} {'trunc':>6}   pct")
        print("-" * (w + 48))
        for agent, calls, peak, mean in rows:
            ceiling = CEILINGS.get(agent)
            if ceiling is None:
                print(f"{agent:<{w}} {calls:>6} {peak:>7} {mean:>6} {'?':>6} {'?':>6}     -")
                continue
            hits = db.execute(
                text(_AT_CEILING),
                {"agent": agent, "ceiling": ceiling, "days": args.days},
            ).scalar() or 0
            pct = 100.0 * hits / calls if calls else 0.0
            flag = "  <-- RAISE" if pct >= FLAG_PCT else ""
            print(
                f"{agent:<{w}} {calls:>6} {peak:>7} {mean:>6} "
                f"{ceiling:>6} {hits:>6} {pct:5.1f}%{flag}"
            )
        missing = sorted(set(CEILINGS) - {r[0] for r in rows})
        if missing:
            print(f"\nNo calls in window: {', '.join(missing)}")
        unmapped = sorted({r[0] for r in rows} - set(CEILINGS))
        if unmapped:
            print(f"Not in CEILINGS (add them): {', '.join(unmapped)}")
    finally:
        db.close()


if __name__ == "__main__":
    main()
