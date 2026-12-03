"""Hard cap on how many accounts may ever sign up (invite-only beta, migration 0209).

`platform_config.signup_cap` bounds cost during the beta: once that many
accounts have completed a first sign-in, nobody new gets in, even holding an
invite code with uses left. 0 means no cap.

Two checkpoints, same as invite codes:

* `/auth/request` calls `is_full` to refuse early and explain by email. Cheap,
  but racy: many links can be requested while one seat is left.
* `/auth/verify` calls `reserve_seat` before the first sign-in is stamped. It
  takes a transaction-scoped advisory lock, so two first sign-ins racing for
  the last seat are serialised and only one gets it. The lock releases when
  the verify transaction commits or rolls back.

Counted: accounts with `first_verified_at` set, excluding demo accounts (which
are created by the demo feature, not by people signing up).
"""
from __future__ import annotations

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.models.account import Account
from app.models.platform import PlatformConfig

# Arbitrary constant key for pg_advisory_xact_lock; only this module uses it.
_LOCK_KEY = 0x5167_CA9


def cap(db: Session) -> int:
    cfg = db.get(PlatformConfig, 1)
    return int(cfg.signup_cap or 0) if cfg is not None else 0


def signed_up(db: Session) -> int:
    """Accounts that count against the cap."""
    return db.execute(
        select(func.count())
        .select_from(Account)
        .where(Account.first_verified_at.is_not(None), Account.is_demo.is_(False))
    ).scalar_one()


def is_full(db: Session) -> bool:
    limit = cap(db)
    return limit > 0 and signed_up(db) >= limit


def reserve_seat(db: Session) -> bool:
    """True when a new account may complete its first sign-in now.

    Call inside the verify transaction, before setting `first_verified_at`.
    On Postgres this serialises concurrent first sign-ins; other dialects
    (the SQLite unit-test DB) skip the lock."""
    limit = cap(db)
    if limit <= 0:
        return True
    if db.get_bind().dialect.name == "postgresql":
        db.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": _LOCK_KEY})
    return signed_up(db) < limit
