"""One-off quality A/B: `thinking_effort` `medium` vs `low`.

Migrations 0057 + 0058 lowered thinking_effort from medium → low on
interview_prep / assessment / cv_composer / cover_letter to mitigate
504s. The change shipped on a latency hypothesis without a quality
A/B in front of it. This script runs each affected kind at both
effort levels against 3 real jobs and writes paired markdown files
that the founder grades by hand. The verdict drives whether the
0057/0058 stand or get reverted per kind (new migration 0059_*).

Usage:
    python -m scripts.eval_thinking_effort \
        --account-id <UUID> \
        --job-ids <UUID>,<UUID>,<UUID> \
        [--out tmp/eval-quality] \
        [--variant a]

Account picks up: real Career Base, master CVs, achievements,
positioning. No test seeding required — the founder's own account is
the fixture. The variant flag picks which master CV slot drives
cv_composer + cover_letter (defaults to whichever has the most
context if not specified).

Outputs land in `tmp/eval-quality/{kind}_paired.md`, one file per kind
with all 3 jobs × 2 efforts side-by-side and a grading rubric inline.
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path
from uuid import UUID

from sqlalchemy import select

# Allow `python -m scripts.eval_thinking_effort` from `backend/`.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.agents import assessor, cover_letter, cv_composer, interview  # noqa: E402
from app.db import SessionLocal  # noqa: E402
from app.models.account import Account  # noqa: E402
from app.models.job import Job  # noqa: E402
from app.models.strategy import MasterCV  # noqa: E402


KINDS = ("assessment", "interview_prep", "cv_composer", "cover_letter")
EFFORTS = ("medium", "low")


def _job_short(job_id: UUID) -> str:
    return str(job_id)[:8]


def _job_label(job: Job) -> str:
    parts = [p for p in (job.company, job.title) if p]
    return " · ".join(parts) or "(unnamed job)"


def _format_section(
    job: Job,
    effort: str,
    output: str,
    latency_s: float,
    error: str | None = None,
) -> str:
    if error is not None:
        body = f"**ERROR**: `{error}`"
    else:
        body = output.strip() if output else "_(empty output)_"
    return (
        f"### `{effort}` effort\n\n"
        f"_latency: {latency_s:.1f}s · {len(output)} chars_\n\n"
        f"{body}\n"
    )


def _run_assessment(db, account_id: UUID, job: Job, effort: str) -> tuple[str, float, str | None]:
    t0 = time.monotonic()
    try:
        out = assessor.assess_job(db, account_id, job.raw_text, effort_override=effort)
        # assess_job returns a dict; pretty-print JSON for grading.
        import json
        text = json.dumps(out, indent=2, ensure_ascii=False)
        return text, time.monotonic() - t0, None
    except Exception as e:
        return "", time.monotonic() - t0, repr(e)


def _run_interview(db, account_id: UUID, job: Job, assessment_md: str, effort: str) -> tuple[str, float, str | None]:
    t0 = time.monotonic()
    try:
        out = interview.interview_prep(
            db, account_id, job.raw_text, assessment_md, effort_override=effort
        )
        return out, time.monotonic() - t0, None
    except Exception as e:
        return "", time.monotonic() - t0, repr(e)


def _run_cv_composer(db, account_id: UUID, cv: MasterCV, effort: str) -> tuple[str, float, str | None]:
    t0 = time.monotonic()
    try:
        out = cv_composer.compose_master_cv(
            db,
            account_id,
            role_ids=list(cv.role_ids or []),
            achievement_ids_by_role=dict(cv.achievement_ids_by_role or {}),
            target_audience=cv.target_audience,
            positioning_override=cv.positioning_override,
            effort_override=effort,
        )
        return out, time.monotonic() - t0, None
    except Exception as e:
        return "", time.monotonic() - t0, repr(e)


def _run_cover_letter(db, account_id: UUID, job: Job, variant: str, effort: str) -> tuple[str, float, str | None]:
    t0 = time.monotonic()
    try:
        out = cover_letter.write_cover_letter(
            db, account_id, job.raw_text, variant, effort_override=effort
        )
        return out, time.monotonic() - t0, None
    except Exception as e:
        return "", time.monotonic() - t0, repr(e)


_RUBRIC = """### Founder grade

- Accuracy (1-5 each, medium / low): _ / _
- Depth: _ / _
- ATS / structural fit: _ / _
- Notes:

**Verdict** (circle one): keep `low` · revert to `medium` · split (specify)
"""


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--account-id", required=True, help="Account UUID")
    parser.add_argument(
        "--job-ids",
        required=True,
        help="Comma-separated job UUIDs (typically 3).",
    )
    parser.add_argument(
        "--out",
        default="tmp/eval-quality",
        help="Output directory (default: tmp/eval-quality)",
    )
    parser.add_argument(
        "--variant",
        default=None,
        help="Master CV slot for cv_composer + cover_letter (a/b/c). "
        "Default: first composed slot for the account.",
    )
    args = parser.parse_args()

    account_id = UUID(args.account_id)
    job_ids = [UUID(s.strip()) for s in args.job_ids.split(",") if s.strip()]
    if not job_ids:
        print("error: no job IDs provided", file=sys.stderr)
        return 2

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    db = SessionLocal()
    try:
        acc = db.get(Account, account_id)
        if not acc:
            print(f"error: account {account_id} not found", file=sys.stderr)
            return 2

        jobs: list[Job] = []
        for jid in job_ids:
            j = db.get(Job, jid)
            if not j or j.account_id != account_id:
                print(f"error: job {jid} not found or not owned by account", file=sys.stderr)
                return 2
            jobs.append(j)

        # Pick the master CV slot for cv_composer + cover_letter.
        if args.variant:
            cv = db.execute(
                select(MasterCV).where(
                    MasterCV.account_id == account_id, MasterCV.variant == args.variant
                )
            ).scalar_one_or_none()
        else:
            cv = db.execute(
                select(MasterCV)
                .where(
                    MasterCV.account_id == account_id,
                    MasterCV.content_md.is_not(None),
                    MasterCV.content_md != "",
                )
                .order_by(MasterCV.updated_at.desc())
                .limit(1)
            ).scalar_one_or_none()

        if not cv:
            print(
                "error: no composed master CV slot found. Compose one in Strategy "
                "Library or pass --variant explicitly.",
                file=sys.stderr,
            )
            return 2
        print(f"using master CV slot: variant={cv.variant} title={cv.title!r}")

        # Per-kind output accumulators. Each is a list of (job, effort, output, latency, error).
        results: dict[str, list[tuple[Job, str, str, float, str | None]]] = {
            k: [] for k in KINDS
        }

        # For interview_prep: use the medium assessment as the fixed input
        # to BOTH effort levels so the comparison isolates interview_prep's
        # own effort change instead of confounding it with upstream.
        assessment_md_by_job: dict[UUID, str] = {}

        for job in jobs:
            print(f"\n=== Job {_job_short(job.id)} · {_job_label(job)} ===")

            # 1. assessment × {medium, low}
            for eff in EFFORTS:
                print(f"  assessment ({eff})…", flush=True)
                text, lat, err = _run_assessment(db, account_id, job, eff)
                results["assessment"].append((job, eff, text, lat, err))
                if eff == "medium" and not err:
                    assessment_md_by_job[job.id] = text

            # 2. interview_prep × {medium, low}, using medium-assessment as input.
            base_assessment = assessment_md_by_job.get(job.id, job.assessment_md or "")
            for eff in EFFORTS:
                print(f"  interview_prep ({eff})…", flush=True)
                text, lat, err = _run_interview(db, account_id, job, base_assessment, eff)
                results["interview_prep"].append((job, eff, text, lat, err))

            # 3. cv_composer × {medium, low}. Same config across jobs (the
            #    cv_composer call doesn't depend on the job — it composes a
            #    master CV. We still loop per job for parallel layout in the
            #    output file, but the inputs are identical, so the first job's
            #    pair is sufficient. Run once per effort to save 2/3 of the
            #    LLM cost on this kind.
            if job is jobs[0]:
                for eff in EFFORTS:
                    print(f"  cv_composer ({eff})…", flush=True)
                    text, lat, err = _run_cv_composer(db, account_id, cv, eff)
                    results["cv_composer"].append((job, eff, text, lat, err))
            else:
                # Carry-forward placeholder so the per-job grid stays aligned.
                results["cv_composer"].append((job, "medium", "(see Job A)", 0.0, None))
                results["cv_composer"].append((job, "low", "(see Job A)", 0.0, None))

            # 4. cover_letter × {medium, low} — depends on the JD.
            for eff in EFFORTS:
                print(f"  cover_letter ({eff})…", flush=True)
                text, lat, err = _run_cover_letter(db, account_id, job, cv.variant, eff)
                results["cover_letter"].append((job, eff, text, lat, err))

        # Write paired markdown per kind.
        for kind in KINDS:
            entries = results[kind]
            # Group by job: 2 entries (medium, low) per job.
            by_job: dict[UUID, list[tuple[Job, str, str, float, str | None]]] = {}
            for entry in entries:
                by_job.setdefault(entry[0].id, []).append(entry)

            lines = [f"# {kind} — `medium` vs `low` effort\n"]
            lines.append(f"_Variant for cv_composer + cover_letter: `{cv.variant}` · {cv.title}_\n")
            for job in jobs:
                pair = by_job.get(job.id, [])
                lines.append(f"\n## Job · {_job_label(job)} (`{_job_short(job.id)}`)\n")
                for j, eff, text, lat, err in pair:
                    lines.append(_format_section(j, eff, text, lat, err))
                    lines.append("\n---\n")
                lines.append(_RUBRIC)

            target = out_dir / f"{kind}_paired.md"
            target.write_text("\n".join(lines), encoding="utf-8")
            print(f"wrote {target}")

        print(
            "\nDone. Grade each tmp/eval-quality/{kind}_paired.md by hand. "
            "If any kind reverts to medium, draft migration 0059_partial_thinking_revert.py."
        )
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
