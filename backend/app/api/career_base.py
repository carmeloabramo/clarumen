import io
import logging
import zipfile
from datetime import UTC, date, datetime
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents import LLM_USER_FACING_ERROR, BudgetExceeded, LLMError
from app.agents import enrich as enrich_agent
from app.agents.role_summary_restructurer import restructure_role_summary
from app.api.deps import (
    _quota_detail,
    account_in_good_standing,
    current_account_id,
    require_good_standing,
    require_paid,
)
from app.db import get_db
from app.models.account import Account
from app.models.achievement import Achievement
from app.models.career_role import CareerRole
from app.models.strategy import CareerBaseDoc
from app.services import injection_filter, rate_limit
from app.services.background_import import (
    _persist_extracted_contact,
    _persist_extracted_credentials,
    _persist_extracted_education,
)
from app.services.career_render import sync_achievement_doc, sync_career_base_doc
from app.services.quotas import QuotaExceeded, reserve_quota

log = logging.getLogger(__name__)

# Cap CV uploads before reading the whole body into memory. A CV PDF/DOCX is
# well under this; the point is to stop a 500MB upload being read fully into
# RAM (the per-process mem_limit would then OOM the api container) before the
# post-extraction 100k-char ceiling ever applies.
MAX_UPLOAD_BYTES = 10 * 1024 * 1024  # 10 MiB

router = APIRouter(prefix="/career-base", tags=["career-base"])


class CareerBaseOut(BaseModel):
    content_md: str


class CareerBaseUpdate(BaseModel):
    # 100k-char ceiling matches the import-path `RawTextIn.raw_text` cap.
    # The direct-edit PUT slipped through Round 3's length-cap pass and is
    # closed here alongside the Round 1 #2 injection-filter ship.
    content_md: str = Field(max_length=100_000)


class RawTextIn(BaseModel):
    # 100k-char ceiling for pasted career-base text (same rationale as the
    # CV-seed endpoint; one user, one career history). Pre-launch P0 #10.
    raw_text: str = Field(min_length=10, max_length=100_000)


EmploymentType = Literal["full-time", "part-time", "contract", "freelance", "internship"]


class RoleIn(BaseModel):
    """Phase E slice 5: dropped the inline `achievements` list. Achievements
    linked to a role now live in the structured Achievement table (Phase C);
    the user manages them via the Achievements tab in StrategyLibrary."""
    company: str = Field(min_length=1, max_length=200)
    title: str = Field(min_length=1, max_length=200)
    # Optional since 0220 (owner decision 2026-12-05): an imported role with
    # no date is kept with start_date null and flagged in the UI.
    start_date: date | None = None
    end_date: date | None = None
    location: str | None = Field(default=None, max_length=200)
    employment_type: EmploymentType | None = None
    summary: str = Field(min_length=1, max_length=4000)
    # `extra="forbid"` — an unknown field is a 422, not a silent drop.
    #
    # Closes the TODO(2026-06-15) that sat here for two months: this class used
    # `extra="ignore"` so that frontend bundles cached from before commit
    # a57d145 — which still sent an inline `achievements` list — kept working
    # during the Phase E slice-5 transition. That condition is long satisfied:
    # two months and many Cloudflare Pages build hashes have passed, and the
    # live client sends exactly this field set (`RolePayload` in
    # `components/RoleEditModal.tsx` is TypeScript-enforced to these seven keys,
    # and `emptyPayload()` matches).
    #
    # Flipped rather than merely lifted to the Pydantic default: the default is
    # itself `ignore`, so removing the line would have changed nothing. Silent
    # field-dropping is the failure mode where a client sends `sumary` and gets
    # a 200 with the summary unchanged — the request looks accepted and is not.
    #
    # ⚠ This model has TWO callers with opposite contracts, and the original
    # TODO only documented one of them:
    #   1. The HTTP body of POST/PUT /career-base/roles — client-controlled, so
    #      strict is correct and is the point of this change.
    #   2. `_extract_roles_into_db`, which feeds it LLM-extractor output that
    #      legitimately carries an `achievements` key (read at the `raw_achievements`
    #      line below and persisted as Achievement rows).
    # Caller 2 must therefore filter to `model_fields` before constructing — see
    # the comment at that call site. Without it, `extra="forbid"` makes every
    # extracted role raise into the `skipped += 1` branch and vanish on import.
    model_config = {"extra": "forbid"}


class RoleOut(BaseModel):
    id: UUID
    company: str
    title: str
    start_date: date | None
    end_date: date | None
    location: str | None
    employment_type: str | None
    summary: str | None
    summary_bullets: list[str] = []
    # Populated only by create_role when manual-create auto-extraction runs;
    # 0 everywhere else (update_role, list, etc.). The frontend uses it to toast
    # "N achievements extracted" after adding a role by hand.
    achievements_created: int = 0

    model_config = {"from_attributes": True}


class ExtractResult(BaseModel):
    created: int
    skipped: int
    # Achievements lifted out of the extracted roles' nested `achievements[]`
    # and persisted as structured Achievement rows linked to the role. Before
    # this field the extractor's captured metrics were silently dropped (only
    # CareerRole rows were saved) — see the 2026-05-29 ADR.
    achievements_created: int = 0
    # Education + credentials mined from the same source (career_base_extract
    # v3). Seed-only: 0 when the respective table already had rows.
    education_created: int = 0
    credentials_created: int = 0
    # Account contact fields seeded from the CV (v4). Seed-only per field: count
    # of fields filled (0 when all were already set manually).
    contact_updated: int = 0


class ImportResult(BaseModel):
    """Response for the import endpoints. Import now persists content_md AND
    auto-extracts roles in the same request (when the career base is empty), so
    the user lands on populated roles instead of a separate "Reformat" step.

    `extract_attempted` is True when auto-extract ran (career base was empty +
    content non-empty); False means it was skipped because roles already
    existed. `extract_failed` is True when the attempt raised. The frontend
    uses these to tell "no roles produced — guide the user" apart from "roles
    already present — say nothing": a 0 `roles_created` with
    `extract_attempted=True` means the import found nothing / failed, so the
    user is nudged toward Reformat or manual entry instead of being left with a
    silent empty list. content_md is always saved regardless."""

    content_md: str
    roles_created: int = 0
    roles_skipped: int = 0
    achievements_created: int = 0
    education_created: int = 0
    credentials_created: int = 0
    contact_updated: int = 0
    extract_attempted: bool = False
    extract_failed: bool = False


class ExtractedAchievementIn(BaseModel):
    """The per-role achievement shape emitted by the `career_base_extract`
    prompt: `{"text", "metric", "skills"}`. Note the LLM uses `text`, while the
    structured Achievement model / AchievementIn use `title` — we map across on
    persist. Caps mirror AchievementIn (strategy.py): title 300, metric 600,
    skills 12. Unknown keys are ignored so a prompt tweak that adds a field
    doesn't 422 the whole import."""

    text: str = Field(min_length=1, max_length=300)
    metric: str | None = Field(default=None, max_length=600)
    skills: list[str] = Field(default_factory=list, max_length=12)

    model_config = {"extra": "ignore"}


def _get_or_create(db: Session, aid: UUID) -> CareerBaseDoc:
    row = db.execute(
        select(CareerBaseDoc).where(CareerBaseDoc.account_id == aid)
    ).scalar_one_or_none()
    if not row:
        row = CareerBaseDoc(account_id=aid, content_md="")
        db.add(row)
        db.commit()
        db.refresh(row)
    return row


@router.get("", response_model=CareerBaseOut)
def get_career_base(
    aid: UUID = Depends(current_account_id), db: Session = Depends(get_db)
) -> CareerBaseOut:
    row = _get_or_create(db, aid)
    return CareerBaseOut(content_md=row.content_md)


@router.put("", response_model=CareerBaseOut)
def update_career_base(
    body: CareerBaseUpdate,
    aid: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> CareerBaseOut:
    row = _get_or_create(db, aid)
    row.content_md = body.content_md
    db.commit()
    matched = injection_filter.scan(body.content_md)
    if matched:
        injection_filter.flag(db, aid, "PUT /career-base", "content_md", body.content_md, matched)
    return CareerBaseOut(content_md=row.content_md)


#: Upload guards beyond the 10 MiB byte cap. A small file can still be a large
#: job: a PDF with thousands of pages, or a DOCX (a zip) whose XML expands to
#: gigabytes. A real CV is a handful of pages and well under a megabyte of XML.
MAX_PDF_PAGES = 40
MAX_DOCX_UNCOMPRESSED_BYTES = 30 * 1024 * 1024
MAX_DOCX_MEMBERS = 2000


def _check_docx_size(data: bytes) -> None:
    """Reject a DOCX whose declared uncompressed size is implausible, before
    python-docx inflates it into memory."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            infos = z.infolist()
    except zipfile.BadZipFile as e:
        raise HTTPException(
            status_code=422, detail="Could not read that DOCX — try copy/paste instead"
        ) from e
    if (
        len(infos) > MAX_DOCX_MEMBERS
        or sum(i.file_size for i in infos) > MAX_DOCX_UNCOMPRESSED_BYTES
    ):
        raise HTTPException(
            status_code=413,
            detail="That document is too large to import. Try copy/paste instead.",
        )


def _extract_text_from_file(filename: str, data: bytes) -> str:
    name = filename.lower()
    if name.endswith(".pdf"):
        try:
            import pdfplumber
        except ImportError as e:
            raise HTTPException(status_code=500, detail="PDF support not installed") from e
        try:
            with pdfplumber.open(io.BytesIO(data)) as pdf:
                if len(pdf.pages) > MAX_PDF_PAGES:
                    raise HTTPException(
                        status_code=413,
                        detail=(
                            f"That PDF has more than {MAX_PDF_PAGES} pages. "
                            "Upload your CV only, or try copy/paste instead."
                        ),
                    )
                pages = [page.extract_text() or "" for page in pdf.pages]
        except HTTPException:
            raise
        except Exception as e:
            # A malformed PDF used to surface as a 500 with a parser traceback.
            log.info("PDF import failed to parse: %s", type(e).__name__)
            raise HTTPException(
                status_code=422, detail="Could not read that PDF — try copy/paste instead"
            ) from e
        text = "\n".join(pages).strip()
        if not text:
            raise HTTPException(
                status_code=422, detail="Could not extract text from PDF — try copy/paste instead"
            )
        return text
    if name.endswith(".docx"):
        try:
            from docx import Document
        except ImportError as e:
            raise HTTPException(status_code=500, detail="DOCX support not installed") from e
        _check_docx_size(data)
        try:
            doc = Document(io.BytesIO(data))
        except Exception as e:
            log.info("DOCX import failed to parse: %s", type(e).__name__)
            raise HTTPException(
                status_code=422, detail="Could not read that DOCX — try copy/paste instead"
            ) from e
        text = "\n".join(p.text for p in doc.paragraphs if p.text.strip()).strip()
        if not text:
            raise HTTPException(
                status_code=422, detail="Could not extract text from DOCX — try copy/paste instead"
            )
        return text
    raise HTTPException(status_code=415, detail="Unsupported file type — upload PDF or DOCX")


@router.post("/import/file", response_model=ImportResult)
def import_from_file(
    file: UploadFile = File(...),
    aid: UUID = Depends(current_account_id),
    account: Account = Depends(account_in_good_standing),
    db: Session = Depends(get_db),
) -> ImportResult:
    rate_limit.check(aid)
    # Free-tier quota (lifetime allowance, admin-editable). Both import routes
    # share the counter — they are the same billable action, differing only in
    # how the text arrives.
    try:
        reserve_quota(db, aid, "cv_uploads", account=account)
    except QuotaExceeded as e:
        raise HTTPException(status_code=402, detail=_quota_detail(e)) from e
    # Read at most MAX_UPLOAD_BYTES + 1 so an oversized file never lands fully
    # in memory; the extra byte lets us detect "exceeds the cap".
    #
    # Plain `def`, not `async def`: PDF/DOCX parsing and the enrich model call
    # below are synchronous and can take tens of seconds. As a coroutine this
    # ran on the event loop and froze every other request for that long;
    # FastAPI runs a `def` endpoint on the threadpool. `file.file` is the
    # underlying spooled temp file, readable synchronously.
    data = file.file.read(MAX_UPLOAD_BYTES + 1)
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=413,
            detail="File too large — max 10 MB. Try copy/paste instead.",
        )
    raw_text = _extract_text_from_file(file.filename or "", data)
    try:
        content_md = enrich_agent.clean_career_base(db, aid, raw_text)
    except BudgetExceeded as e:
        raise HTTPException(status_code=429, detail=e.payload()) from e
    except LLMError as e:
        # P0 #13: don't leak Anthropic error detail to clients; log for
        # ops + return a fixed user-facing string.
        log.warning("LLM call failed: %s", e, exc_info=True)
        raise HTTPException(status_code=502, detail=LLM_USER_FACING_ERROR) from e
    return _persist_imported_content(db, aid, content_md, "POST /career-base/import/file")


@router.post("/import/text", response_model=ImportResult)
def import_from_text(
    body: RawTextIn,
    aid: UUID = Depends(current_account_id),
    account: Account = Depends(account_in_good_standing),
    db: Session = Depends(get_db),
) -> ImportResult:
    rate_limit.check(aid)
    # Free-tier quota (lifetime allowance, admin-editable). Both import routes
    # share the counter — they are the same billable action, differing only in
    # how the text arrives.
    try:
        reserve_quota(db, aid, "cv_uploads", account=account)
    except QuotaExceeded as e:
        raise HTTPException(status_code=402, detail=_quota_detail(e)) from e
    try:
        content_md = enrich_agent.clean_career_base(db, aid, body.raw_text)
    except BudgetExceeded as e:
        raise HTTPException(status_code=429, detail=e.payload()) from e
    except LLMError as e:
        # P0 #13: don't leak Anthropic error detail to clients; log for
        # ops + return a fixed user-facing string.
        log.warning("LLM call failed: %s", e, exc_info=True)
        raise HTTPException(status_code=502, detail=LLM_USER_FACING_ERROR) from e
    return _persist_imported_content(db, aid, content_md, "POST /career-base/import/text")


def _persist_imported_content(
    db: Session, aid: UUID, content_md: str, endpoint: str
) -> ImportResult:
    """Persist freshly-imported/cleaned career-base markdown to
    `CareerBaseDoc.content_md`, then auto-extract structured roles in the same
    request so the user lands on populated roles (no separate "Reformat" click).

    Mirrors the persist + injection-scan in `update_career_base`. Auto-extract
    runs only when the career base has no roles yet (otherwise we'd 409 /
    duplicate) and the content is non-empty. The extract is best-effort: the
    content_md commit happens first, so an LLM failure leaves the content saved
    and the user can fall back to the manual reformat banner."""
    row = _get_or_create(db, aid)
    row.content_md = content_md
    db.commit()
    matched = injection_filter.scan(content_md)
    if matched:
        injection_filter.flag(db, aid, endpoint, "content_md", content_md, matched)

    source_md = (content_md or "").strip()
    if source_md and not _list_roles(db, aid):
        try:
            res = _extract_roles_into_db(db, aid, source_md)
            return ImportResult(
                content_md=content_md,
                roles_created=res.created,
                roles_skipped=res.skipped,
                achievements_created=res.achievements_created,
                education_created=res.education_created,
                credentials_created=res.credentials_created,
                contact_updated=res.contact_updated,
                extract_attempted=True,
            )
        except Exception as exc:  # noqa: BLE001 — auto-extract is best-effort
            db.rollback()
            # Log the exception class so ops can tell an LLM failure (LLMError →
            # HTTPException 502) apart from a DB/session failure without parsing
            # the traceback.
            log.warning(
                "auto-extract on import failed (%s); content_md persisted, "
                "manual reformat available",
                type(exc).__name__,
                exc_info=True,
            )
            return ImportResult(
                content_md=content_md, extract_attempted=True, extract_failed=True
            )
    return ImportResult(content_md=content_md)


def _list_roles(db: Session, aid: UUID) -> list[CareerRole]:
    return (
        db.execute(
            select(CareerRole)
            .where(CareerRole.account_id == aid)
            .order_by(
                CareerRole.start_date.desc().nulls_last(),
                CareerRole.end_date.is_(None).desc(),
                CareerRole.end_date.desc(),
                # Stable order for undated roles (0220): the rendered Career
                # Base must not reshuffle between runs.
                CareerRole.created_at,
                CareerRole.id,
            )
        )
        .scalars()
        .all()
    )


def _to_out(role: CareerRole) -> RoleOut:
    return RoleOut.model_validate(role)


@router.get("/roles", response_model=list[RoleOut])
def list_roles(
    aid: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> list[RoleOut]:
    return [_to_out(r) for r in _list_roles(db, aid)]


@router.post("/roles", response_model=RoleOut, status_code=201)
def create_role(
    body: RoleIn,
    aid: UUID = Depends(current_account_id),
    _sub: UUID = Depends(require_good_standing),
    db: Session = Depends(get_db),
) -> RoleOut:
    # Two LLM calls (summary restructure + achievement extraction), and the
    # restructurer bypasses call() budget accounting, so cap it here.
    rate_limit.check(aid)
    if body.end_date and body.start_date and body.end_date < body.start_date:
        raise HTTPException(status_code=422, detail="end_date cannot precede start_date")
    role = CareerRole(
        id=uuid4(),
        account_id=aid,
        company=body.company,
        title=body.title,
        start_date=body.start_date,
        end_date=body.end_date,
        location=body.location,
        employment_type=body.employment_type,
        summary=body.summary,
        summary_bullets=restructure_role_summary(body.summary, db=db, account_id=aid),
        user_edited_at=datetime.now(UTC),
    )
    db.add(role)
    db.commit()
    db.refresh(role)
    matched = injection_filter.scan(body.summary)
    if matched:
        injection_filter.flag(db, aid, "POST /career-base/roles", "summary", body.summary, matched)
    # Snapshot the response BEFORE sync_career_base_doc commits a second
    # time. SQLAlchemy's default expire_on_commit=True expires ORM
    # attributes on every commit, so any attribute access in _to_out()
    # after the sync call would trigger a lazy reload SELECT per write.
    out = _to_out(role)
    sync_career_base_doc(db, aid)
    # Mine achievements from the pasted summary so a hand-added role gets the
    # same treatment as an imported one (best-effort — never fails the create).
    out.achievements_created = _extract_achievements_for_role(
        db, aid, role.id, body.summary
    )
    return out


@router.put("/roles/{role_id}", response_model=RoleOut)
def update_role(
    role_id: UUID,
    body: RoleIn,
    aid: UUID = Depends(current_account_id),
    _sub: UUID = Depends(require_good_standing),
    db: Session = Depends(get_db),
) -> RoleOut:
    if body.end_date and body.start_date and body.end_date < body.start_date:
        raise HTTPException(status_code=422, detail="end_date cannot precede start_date")
    role = db.get(CareerRole, role_id)
    if not role or role.account_id != aid:
        raise HTTPException(status_code=404, detail="Role not found")
    role.company = body.company
    role.title = body.title
    role.start_date = body.start_date
    role.end_date = body.end_date
    role.location = body.location
    role.employment_type = body.employment_type
    summary_changed = (role.summary or "") != body.summary
    if summary_changed:
        # The restructurer bypasses call() budget accounting; cap it here.
        rate_limit.check(aid)
    role.summary = body.summary
    if summary_changed:
        role.summary_bullets = restructure_role_summary(body.summary, db=db, account_id=aid)
    role.user_edited_at = datetime.now(UTC)
    db.commit()
    db.refresh(role)
    matched = injection_filter.scan(body.summary)
    if matched:
        injection_filter.flag(db, aid, "PUT /career-base/roles", "summary", body.summary, matched)
    out = _to_out(role)  # snapshot before sync's second commit expires attrs
    sync_career_base_doc(db, aid)
    return out


@router.post("/roles/{role_id}/regenerate-bullets", response_model=RoleOut)
def regenerate_role_bullets(
    role_id: UUID,
    aid: UUID = Depends(current_account_id),
    _paid: object = Depends(require_paid()),
    db: Session = Depends(get_db),
) -> RoleOut:
    role = db.get(CareerRole, role_id)
    if not role or role.account_id != aid:
        raise HTTPException(status_code=404, detail="Role not found")
    if not role.summary:
        raise HTTPException(status_code=422, detail="Role has no summary to restructure")
    role.summary_bullets = restructure_role_summary(role.summary, db=db, account_id=aid)
    role.user_edited_at = datetime.now(UTC)
    db.commit()
    db.refresh(role)
    out = _to_out(role)  # snapshot before sync's second commit expires attrs
    sync_career_base_doc(db, aid)
    return out


@router.delete("/roles/{role_id}", status_code=204)
def delete_role(
    role_id: UUID,
    aid: UUID = Depends(current_account_id),
    db: Session = Depends(get_db),
) -> None:
    role = db.get(CareerRole, role_id)
    if not role or role.account_id != aid:
        raise HTTPException(status_code=404, detail="Role not found")
    db.delete(role)
    db.commit()
    sync_career_base_doc(db, aid)


def _persist_extracted_achievements(
    db: Session,
    aid: UUID,
    role_id: UUID,
    raw_achievements: object,
) -> int:
    """Persist the `achievements[]` nested under one extracted role as
    structured Achievement rows linked to `role_id`. Maps the prompt's `text`
    onto `title`, passes `metric`/`skills` through, and leaves `context` and
    `user_edited_at` null (consistent with the markdown-extract path). Invalid
    or over-length entries are skipped individually — never drops the role.
    Returns the number of achievements created."""
    if not isinstance(raw_achievements, list):
        return 0
    count = 0
    for item in raw_achievements:
        if not isinstance(item, dict):
            continue
        try:
            parsed = ExtractedAchievementIn(**item)
        except ValidationError:
            continue
        db.add(
            Achievement(
                id=uuid4(),
                account_id=aid,
                role_id=role_id,
                title=parsed.text,
                context=None,
                metric=parsed.metric,
                skills=parsed.skills,
            )
        )
        count += 1
        # Per-field scan (2026-06-06 review S2 sweep — last scan_many
        # call site): flags every matching field; raw always contains
        # its own match.
        for field, text in (("title", parsed.text), ("metric", parsed.metric)):
            if not text:
                continue
            matched = injection_filter.scan(text)
            if matched:
                injection_filter.flag(
                    db, aid, "POST /career-base/roles/extract-from-markdown", field, text, matched
                )
    return count


def _extract_achievements_for_role(
    db: Session, aid: UUID, role_id: UUID, prose: str
) -> int:
    """Best-effort: mine achievements from one role's free-text summary and
    persist them linked to `role_id`. Lets the manual `create_role` path give a
    hand-added role the same achievement extraction the import path gives,
    reusing the `career_base_extract` prompt (which separates duties from
    achievements and captures source numbers) and `_persist_extracted_achievements`.

    The role is already committed before this runs, so the parent FK row exists
    (no flush-ordering dance needed) and an LLM failure must never fail the
    create: on LLMError we log and return 0 — the user keeps the saved role and
    can add achievements by hand. We harvest the `achievements[]` from every
    role dict the extractor returns and ignore its role-level fields (company /
    title / dates) — those were supplied structurally by the user already."""
    text = (prose or "").strip()
    if not text:
        return 0
    try:
        raw_roles = enrich_agent.extract_roles_from_md(db, aid, text)
    except LLMError as e:
        log.warning(
            "manual-create achievement extraction failed for role %s: %s",
            role_id, e, exc_info=True,
        )
        return 0

    created = 0
    for entry in raw_roles:
        if not isinstance(entry, dict):
            continue
        created += _persist_extracted_achievements(
            db, aid, role_id, entry.get("achievements")
        )
    if created:
        db.commit()
        sync_achievement_doc(db, aid)
    return created


def _extract_roles_into_db(db: Session, aid: UUID, source_md: str) -> ExtractResult:
    """Run the career_base_extract LLM on `source_md` and persist the resulting
    CareerRole rows (+ their nested achievements). Pure extraction body — the
    caller owns rate-limiting and the roles-empty gate. Raises HTTPException 502
    on LLM failure (caller decides whether that's fatal). Shared by the
    extract-from-markdown endpoint and the auto-extract-on-import path."""
    try:
        payload = enrich_agent.extract_career_base_from_md(db, aid, source_md)
    except BudgetExceeded as e:
        raise HTTPException(status_code=429, detail=e.payload()) from e
    except LLMError as e:
        # P0 #13: don't leak Anthropic error detail to clients; log for
        # ops + return a fixed user-facing string.
        log.warning("LLM call failed: %s", e, exc_info=True)
        raise HTTPException(status_code=502, detail=LLM_USER_FACING_ERROR) from e

    raw_roles = payload.get("roles") or []
    created = 0
    skipped = 0
    achievements_created = 0
    for entry in raw_roles:
        if not isinstance(entry, dict):
            skipped += 1
            continue
        # Capture the nested achievements before RoleIn (extra='ignore') drops
        # the key. These carry the metrics the extractor lifted from the source
        # prose — persisting them is the whole point of the 2026-05-29 fix.
        raw_achievements = entry.get("achievements")
        # The extractor LLM may omit summaries; keep the row instead of
        # dropping it (the user can refine it post-import). RoleIn now
        # requires a non-empty summary, so synthesise a placeholder.
        # Track whether the summary was synthesised — never feed a
        # placeholder to the restructurer or it will fabricate bullets
        # from a string the user never wrote.
        summary_synthesised = not (entry.get("summary") or "").strip()
        if summary_synthesised:
            entry["summary"] = (
                f"{entry.get('title', 'Role')} at {entry.get('company', 'company')}"
            )
        try:
            # Filter to RoleIn's own fields. `entry` is extractor output and
            # carries `achievements`, which is consumed separately above — with
            # RoleIn now `extra="forbid"` (for the HTTP callers' benefit),
            # passing it straight through would raise and silently drop every
            # role into `skipped`. Filtering keeps the strictness where it
            # protects someone (a client typo) without applying it where the
            # extra key is by design.
            parsed = RoleIn(**{k: v for k, v in entry.items() if k in RoleIn.model_fields})
        except ValidationError:
            skipped += 1
            continue
        if parsed.end_date and parsed.start_date and parsed.end_date < parsed.start_date:
            skipped += 1
            continue
        role_id = uuid4()
        db.add(
            CareerRole(
                id=role_id,
                account_id=aid,
                company=parsed.company,
                title=parsed.title,
                start_date=parsed.start_date,
                end_date=parsed.end_date,
                location=parsed.location,
                employment_type=parsed.employment_type,
                summary=parsed.summary,
                summary_bullets=(
                    []
                    if summary_synthesised
                    else restructure_role_summary(parsed.summary, db=db, account_id=aid)
                ),
            )
        )
        # Flush the role INSERT before adding its achievements. The
        # Achievement → CareerRole FK has no ORM relationship(), so the
        # unit-of-work's batched insertmanyvalues can otherwise emit an
        # `achievements` INSERT before its parent `career_roles` row exists →
        # ForeignKeyViolation (achievements_role_id_fkey). Flushing here makes
        # the parent row exist in-transaction before any child references it.
        db.flush()
        created += 1
        achievements_created += _persist_extracted_achievements(
            db, aid, role_id, raw_achievements
        )

    # Seed education + credentials from the same extraction (career_base_extract
    # v3). Seed-only: each helper no-ops if its table already has rows, so manual
    # entries are never overwritten and a re-import never duplicates.
    education_created = _persist_extracted_education(db, aid, payload.get("education"))
    credentials_created = _persist_extracted_credentials(db, aid, payload.get("credentials"))
    contact_updated = _persist_extracted_contact(db, aid, payload.get("contact"))

    db.commit()
    sync_career_base_doc(db, aid)
    if achievements_created:
        sync_achievement_doc(db, aid)
    return ExtractResult(
        created=created,
        skipped=skipped,
        achievements_created=achievements_created,
        education_created=education_created,
        credentials_created=credentials_created,
        contact_updated=contact_updated,
    )


@router.post("/roles/extract-from-markdown", response_model=ExtractResult)
def extract_roles_from_markdown(
    aid: UUID = Depends(current_account_id),
    _sub: UUID = Depends(require_good_standing),
    db: Session = Depends(get_db),
) -> ExtractResult:
    """Convert the user's free-text content_md into structured CareerRole rows
    *and* the achievements nested under each role (the `career_base_extract`
    prompt captures source numbers into those achievements' `metric` field).

    Gated on roles being empty only — that alone prevents an accidental
    double-extract (after the first run, roles exist → 409). We deliberately do
    NOT gate on achievements: deleting a role is `SET NULL` on
    `achievements.role_id`, so achievements survive role deletion (orphaned),
    and can also come from the coach / manual entry. Gating on them would block
    the legitimate "delete roles → re-import CV → reformat" flow for any user
    who has ever captured an achievement. A re-import may create new
    achievements alongside orphaned ones — minor and user-recoverable.
    """
    rate_limit.check(aid)
    existing = _list_roles(db, aid)
    if existing:
        raise HTTPException(
            status_code=409, detail="career_roles is not empty; refusing to extract"
        )

    doc = db.execute(
        select(CareerBaseDoc).where(CareerBaseDoc.account_id == aid)
    ).scalar_one_or_none()
    source_md = (doc.content_md if doc else "").strip()
    if not source_md:
        return ExtractResult(created=0, skipped=0)

    try:
        return _extract_roles_into_db(db, aid, source_md)
    except HTTPException:
        raise  # already a clean 502 from the LLMError path
    except Exception as exc:  # noqa: BLE001
        # P0 #13: never surface a raw 500 / leaked stack to the client. Any
        # unexpected error (DB integrity, etc.) degrades to the fixed
        # user-facing message; the full traceback is logged for ops.
        db.rollback()
        log.warning(
            "extract-from-markdown failed (%s)", type(exc).__name__, exc_info=True
        )
        raise HTTPException(status_code=502, detail=LLM_USER_FACING_ERROR) from exc
