"""Spot a job the account already has before adding it again (MCP Phase 1).

The Phase 0 test found the same Adyen posting four times in one account, each
copy spending a slot of the job allowance. Both doors (the app's Add job and
the MCP `add_job` tool) go through `POST /jobs`, which calls this twice:

1. `find_by_url` before the allowance is reserved and before any LLM call:
   the same posting, recognised from its link. Known job boards carry a
   posting id (Greenhouse, Lever, Ashby, Workday, LinkedIn, Indeed, ...), so
   tracking parameters and host variants do not matter. Any other link is
   compared on host + path, without query or fragment.
2. `find_by_title_company` after the ad is read: same title and company
   (case and punctuation folded) added in the last `TITLE_WINDOW_DAYS`. This
   catches the same ad pasted without a link or from another board.

No column or migration: an account holds hundreds of jobs at most, and the
check reads only id, link, title, company and date.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlparse
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.job import Job

TITLE_WINDOW_DAYS = 60

_DIGITS = re.compile(r"^\d+$")
_NON_WORD = re.compile(r"[^\w]+", re.UNICODE)


@dataclass(frozen=True)
class Duplicate:
    job_id: UUID
    title: str
    company: str
    status: str
    created_at: datetime
    matched_on: str  # "link" | "title_company"

    def detail(self) -> dict:
        """The 409 body both doors show."""
        return {
            "code": "duplicate_job",
            "message": "This job is already in your list.",
            "job_id": str(self.job_id),
            "title": self.title,
            "company": self.company,
            "status": self.status,
            "created_at": self.created_at.isoformat(),
            "matched_on": self.matched_on,
        }


def _segments(path: str) -> list[str]:
    return [s for s in path.split("/") if s]


def posting_key(url: str | None) -> str | None:
    """A stable key for the posting a link points at, or None for no link."""
    raw = (url or "").strip()
    if not raw:
        return None
    parsed = urlparse(raw if "://" in raw else f"https://{raw}")
    host = (parsed.hostname or "").lower().removeprefix("www.")
    if not host:
        return None
    segs = _segments(parsed.path)
    query = parse_qs(parsed.query)

    def q(name: str) -> str | None:
        vals = query.get(name)
        return vals[0].strip() if vals and vals[0].strip() else None

    # Greenhouse ids are global, so the board name is left out on purpose:
    # boards.greenhouse.io/x/jobs/1, job-boards.greenhouse.io/x/jobs/1 and a
    # company page with ?gh_jid=1 are the same posting.
    if host.endswith("greenhouse.io"):
        if "jobs" in segs:
            i = segs.index("jobs")
            if i + 1 < len(segs) and _DIGITS.match(segs[i + 1]):
                return f"greenhouse:{segs[i + 1]}"
        if q("token"):
            return f"greenhouse:{q('token')}"
    if q("gh_jid") and _DIGITS.match(q("gh_jid") or ""):
        return f"greenhouse:{q('gh_jid')}"
    if host in ("jobs.lever.co", "jobs.eu.lever.co") and len(segs) >= 2:
        return f"lever:{segs[1].lower()}"
    if host == "jobs.ashbyhq.com" and len(segs) >= 2:
        return f"ashby:{segs[1].lower()}"
    if host.endswith(".myworkdayjobs.com") and segs:
        return f"workday:{host.split('.')[0]}:{segs[-1].lower()}"
    if host.endswith("linkedin.com"):
        if q("currentJobId"):
            return f"linkedin:{q('currentJobId')}"
        if len(segs) >= 3 and segs[0] == "jobs" and segs[1] == "view":
            m = re.search(r"(\d{6,})$", segs[2])
            if m:
                return f"linkedin:{m.group(1)}"
    if host.endswith("indeed.com") or ".indeed." in f".{host}":
        jk = q("jk") or q("vjk")
        if jk:
            return f"indeed:{jk.lower()}"
    if host.endswith("smartrecruiters.com") and len(segs) >= 2:
        m = re.match(r"(\d{6,})", segs[1])
        if m:
            return f"smartrecruiters:{m.group(1)}"
    if host.endswith("workable.com") and "j" in segs:
        i = segs.index("j")
        if i + 1 < len(segs):
            return f"workable:{segs[i + 1].lower()}"
    if host.endswith("recruitee.com") and "o" in segs:
        i = segs.index("o")
        if i + 1 < len(segs):
            return f"recruitee:{host.split('.')[0]}:{segs[i + 1].lower()}"
    path = "/".join(segs).lower()
    return f"url:{host}/{path}"


def _fold(text: str | None) -> str:
    return _NON_WORD.sub(" ", (text or "").casefold()).strip()


def _as_dup(row, matched_on: str) -> Duplicate:  # noqa: ANN001
    return Duplicate(
        job_id=row.id,
        title=row.title,
        company=row.company,
        status=row.status,
        created_at=row.created_at,
        matched_on=matched_on,
    )


def find_by_url(db: Session, account_id: UUID, source_url: str | None) -> Duplicate | None:
    key = posting_key(source_url)
    if key is None:
        return None
    rows = db.execute(
        select(Job.id, Job.title, Job.company, Job.status, Job.created_at, Job.source_url)
        .where(Job.account_id == account_id, Job.source_url != "")
        .order_by(Job.created_at.desc())
    ).all()
    for row in rows:
        if posting_key(row.source_url) == key:
            return _as_dup(row, "link")
    return None


def find_by_title_company(
    db: Session, account_id: UUID, title: str | None, company: str | None
) -> Duplicate | None:
    t, c = _fold(title), _fold(company)
    if not t or not c:
        return None  # without a company, a title alone is too weak a match
    since = datetime.now(UTC) - timedelta(days=TITLE_WINDOW_DAYS)
    rows = db.execute(
        select(Job.id, Job.title, Job.company, Job.status, Job.created_at)
        .where(Job.account_id == account_id, Job.created_at >= since)
        .order_by(Job.created_at.desc())
    ).all()
    for row in rows:
        if _fold(row.title) == t and _fold(row.company) == c:
            return _as_dup(row, "title_company")
    return None
