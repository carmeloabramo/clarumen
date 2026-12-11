"""OAuth 2.1 for the MCP server (migration 0293, Phase 1b PR 8).

Clarumen is its own authorization server for `/mcp`, so claude.ai, ChatGPT and
other MCP clients can connect through a consent screen instead of a pasted
personal token (`mcp_tokens` stays for headless clients).

- `OAuthClient`: one row per client that registered itself through dynamic
  client registration (RFC 7591). Anonymous: not tied to an account. Public
  clients (`token_endpoint_auth_method = 'none'`) are the norm; confidential
  ones keep only the SHA-256 of their secret.
- `OAuthCode`: a one-time authorization code from the consent screen, bound to
  the client, redirect URI, PKCE challenge (S256 only) and resource. Lives 5
  minutes, used once.
- `OAuthGrant`: "this account allowed this client these scopes". One live
  grant per (account, client). Revoking it kills every token under it. Listed
  in Settings -> Connected apps.
- `OAuthToken`: access tokens (`clma_`, 1 hour) and refresh tokens (`clmr_`,
  30 days, rotated on every use). Only the SHA-256 is stored. Presenting a
  refresh token that was already rotated revokes the whole grant (reuse
  detection, OAuth 2.1 section 4.3.1).

Account FKs CASCADE, so erasing an account erases its codes, grants and
tokens. Clients are not personal data and are swept when unused (retention).
"""

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class OAuthClient(Base):
    __tablename__ = "oauth_clients"

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    #: The public client_id handed back at registration (`clmc_...`).
    client_id: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    client_name: Mapped[str] = mapped_column(String(100), nullable=False)
    client_uri: Mapped[str | None] = mapped_column(Text, nullable=True)
    redirect_uris: Mapped[list[str]] = mapped_column(JSONB, nullable=False)
    #: none | client_secret_post | client_secret_basic
    token_endpoint_auth_method: Mapped[str] = mapped_column(String(30), nullable=False)
    client_secret_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        CheckConstraint(
            "token_endpoint_auth_method IN ('none','client_secret_post','client_secret_basic')",
            name="ck_oauth_clients_auth_method",
        ),
    )


class OAuthCode(Base):
    __tablename__ = "oauth_codes"

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    code_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    client_pk: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("oauth_clients.id", ondelete="CASCADE"), nullable=False
    )
    account_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False
    )
    redirect_uri: Mapped[str] = mapped_column(Text, nullable=False)
    scopes: Mapped[str] = mapped_column(String(200), nullable=False)
    code_challenge: Mapped[str] = mapped_column(String(128), nullable=False)
    resource: Mapped[str | None] = mapped_column(Text, nullable=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class OAuthGrant(Base):
    __tablename__ = "oauth_grants"

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    account_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False
    )
    client_pk: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("oauth_clients.id", ondelete="CASCADE"), nullable=False
    )
    #: Space-separated, same vocabulary as mcp_tokens.scopes.
    scopes: Mapped[str] = mapped_column(String(200), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        Index(
            "uq_oauth_grants_live",
            "account_id",
            "client_pk",
            unique=True,
            postgresql_where="revoked_at IS NULL",
        ),
    )

    @property
    def scope_set(self) -> frozenset[str]:
        return frozenset(self.scopes.split())


class OAuthToken(Base):
    __tablename__ = "oauth_tokens"

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    grant_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("oauth_grants.id", ondelete="CASCADE"), nullable=False
    )
    #: access | refresh
    kind: Mapped[str] = mapped_column(String(10), nullable=False)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    #: Set on a refresh token when it was exchanged for a new pair.
    rotated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        CheckConstraint("kind IN ('access','refresh')", name="ck_oauth_tokens_kind"),
        Index("ix_oauth_tokens_grant", "grant_id"),
        Index("ix_oauth_tokens_expires", "expires_at"),
    )
