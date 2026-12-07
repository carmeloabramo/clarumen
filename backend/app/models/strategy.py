from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class MasterCV(Base):
    __tablename__ = "master_cvs"
    __table_args__ = (
        UniqueConstraint("account_id", "variant", name="uq_master_cv_variant"),
        Index(
            "uq_master_cv_linkedin_primary_per_account",
            "account_id",
            unique=True,
            postgresql_where=text("is_linkedin_primary = true"),
        ),
    )

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    account_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False
    )
    variant: Mapped[str] = mapped_column(String(40), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    # Phase 1.7 Phase E: structured inputs that drive cv_composer.
    # `content_md` stays as the source of truth for the agents (tailoring,
    # cover_letter, _strategy_context all read it). The compose endpoint
    # writes the LLM output here; the user can also hand-tune the markdown
    # directly via the legacy PUT path.
    role_ids: Mapped[list[UUID]] = mapped_column(
        ARRAY(PG_UUID(as_uuid=True)), nullable=False, default=list, server_default="{}"
    )
    # {role_uuid_str: [achievement_uuid_str, ...]} — JSONB so the keys can
    # be UUIDs without a separate join table. Validated at the API layer:
    # every key must be in role_ids, every value UUID must belong to the
    # account and (for achievements) have role_id matching the key.
    achievement_ids_by_role: Mapped[dict] = mapped_column(
        JSONB, nullable=False, default=dict, server_default="{}"
    )
    target_audience: Mapped[str | None] = mapped_column(String(500), nullable=True)
    positioning_override: Mapped[str | None] = mapped_column(Text, nullable=True)
    content_md: Mapped[str] = mapped_column(Text, nullable=False, default="")
    # Set by cv_composer.compose_master_cv when writing back content_md.
    # NULL means never composed. Drives the staleness banner — see
    # api/strategy.py::_master_cv_is_stale.
    composed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Provenance of the slot's recompose configuration (migration 0138).
    # 'coach' = save-to-library resolved the synthesis role_ids;
    # 'coach_fallback' = save-to-library fell back to all account roles;
    # NULL = manual config. Cleared by the PUT handler whenever the user
    # submits role_ids / achievement_ids_by_role. Drives the coach-built
    # banner + fallback badge on the Strategy Library.
    config_source: Mapped[str | None] = mapped_column(String(20), nullable=True)
    # At most one row per account_id can have is_linkedin_primary = TRUE
    # (enforced via partial unique index `uq_master_cv_linkedin_primary_per_account`
    # in migration 0051). The LinkedIn generator reads this row's content_md
    # as a distinguished framing block — see backend/app/agents/linkedin.py.
    # When no slot is primary, generation falls back to the all-slots context.
    is_linkedin_primary: Mapped[bool] = mapped_column(
        nullable=False, default=False, server_default="false"
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class CareerBrief(Base):
    """The Career Direction Brief — a 2-page positioning artefact
    synthesising Career Base + personality + latest coach synthesis.
    One row per account (DB-enforced via the unique index on
    `account_id` from migration 0065). Lazy-created on first compose;
    no row exists until the user clicks Compose for the first time.

    `composed_at` powers the same is_stale pattern as MasterCV — see
    `api/strategy.py::_career_brief_is_stale`. The brief is regenerated
    by an explicit user action (no auto-recompose on upstream edits).

    `pdf_path` is the filesystem path to the WeasyPrint-rendered PDF,
    written by the same compose endpoint that writes `content_md`."""

    __tablename__ = "career_briefs"
    __table_args__ = (Index("ix_career_briefs_account_id", "account_id", unique=True),)

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    account_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("accounts.id", ondelete="CASCADE"),
        nullable=False,
    )
    content_md: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    pdf_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    composed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class AchievementDoc(Base):
    __tablename__ = "achievement_docs"

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    account_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("accounts.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
    )
    content_md: Mapped[str] = mapped_column(Text, nullable=False, default="")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class PositioningDoc(Base):
    __tablename__ = "positioning_docs"

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    account_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("accounts.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
    )
    content_md: Mapped[str] = mapped_column(Text, nullable=False, default="")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
    # Bumped explicitly by the positioning PUT handler when the user
    # manually edits the doc. Read by the coach_extractor to demote
    # Refine/Remove proposals on recently-edited positioning to soft
    # suggestions (1h cooldown). Distinct from `updated_at`, which fires
    # on any write — including extractor-applied proposals — and would
    # defeat the cooldown purpose.
    user_edited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class LinkedInDoc(Base):
    __tablename__ = "linkedin_docs"

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    account_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("accounts.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
    )
    content_md: Mapped[str] = mapped_column(Text, nullable=False, default="")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class CareerBaseDoc(Base):
    __tablename__ = "career_base_docs"

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    account_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("accounts.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
    )
    content_md: Mapped[str] = mapped_column(Text, nullable=False, default="")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class PersonalityResult(Base):
    __tablename__ = "personality_results"
    __table_args__ = (UniqueConstraint("account_id", "test_kind", name="uq_personality_result"),)

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    account_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False
    )
    test_kind: Mapped[str] = mapped_column(String(20), nullable=False)
    scores: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    taken_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class PromptTemplate(Base):
    __tablename__ = "prompt_templates"
    __table_args__ = (UniqueConstraint("kind", name="uq_prompt_kind_global"),)

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    kind: Mapped[str] = mapped_column(String(40), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False, default="")
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    # Per-prompt model override. NULL = use the system default
    # (LLM_MODEL env var, else claude-sonnet-5-5). Admin-editable via
    # /admin/prompts. Allowed values are whitelisted at the API layer.
    model: Mapped[str | None] = mapped_column(String(100), nullable=True)
    # Per-prompt adaptive-thinking effort knob. NULL = no
    # output_config.effort sent (model uses its own default). Allowed
    # values: "low" | "medium" | "high".
    thinking_effort: Mapped[str | None] = mapped_column(String(20), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class PromptTemplateVersion(Base):
    __tablename__ = "prompt_template_versions"
    __table_args__ = (
        UniqueConstraint("template_id", "version", name="uq_prompt_version"),
        Index(
            "ix_prompt_template_versions_template_created",
            "template_id",
            text("created_at DESC"),
        ),
    )

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    template_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("prompt_templates.id", ondelete="CASCADE"),
        nullable=False,
    )
    kind: Mapped[str] = mapped_column(String(40), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    created_by_account_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("accounts.id", ondelete="SET NULL"),
        nullable=True,
    )
