"""Admin commands for self-hosted installs.

    python -m app.cli create-admin you@example.com [--name "Your Name"]
    python -m app.cli set-password you@example.com
    python -m app.cli single-user

In Docker: `docker compose run --rm api python -m app.cli create-admin ...`.
Passwords are read with a hidden prompt, or from stdin with --password-stdin
(for scripts). See docs/32-self-hosting.md.
"""
from __future__ import annotations

import argparse
import getpass
import sys

from sqlalchemy import func

from app.db import SessionLocal
from app.models.account import Account
from app.models.platform import PlatformConfig
from app.services import passwords
from app.services.seed import seed_account_defaults


def _read_password(from_stdin: bool) -> str:
    if from_stdin:
        pw = sys.stdin.readline().rstrip("\n")
    else:
        pw = getpass.getpass("New password: ")
        if getpass.getpass("Repeat it: ") != pw:
            sys.exit("The two passwords differ.")
    problem = passwords.validate(pw)
    if problem:
        sys.exit(problem)
    return pw


def _find(db, email: str) -> Account | None:
    wanted = email.strip().lower()
    return db.query(Account).filter(func.lower(Account.email) == wanted).one_or_none()


def create_admin(email: str, name: str, set_password: bool, from_stdin: bool) -> None:
    db = SessionLocal()
    try:
        account = _find(db, email)
        if account is None:
            account = Account(email=email.strip().lower(), name=name)
            db.add(account)
            print(f"Created account {account.email}.")
        else:
            print(f"Account {account.email} exists; making it an admin.")
        # Full features, never billed, MCP allowed: the owner of the install.
        account.is_admin = True
        account.billing_exempt = True
        account.mcp_access = True
        if set_password:
            account.password_hash = passwords.hash_password(_read_password(from_stdin))
        db.commit()
        seed_account_defaults(db, account.id)
        print("Done. Sign in with this email.")
    finally:
        db.close()


def set_password_cmd(email: str, from_stdin: bool) -> None:
    db = SessionLocal()
    try:
        account = _find(db, email)
        if account is None:
            sys.exit(f"No account for {email}.")
        account.password_hash = passwords.hash_password(_read_password(from_stdin))
        db.commit()
        print("Password set.")
    finally:
        db.close()


def single_user() -> None:
    """Close sign-ups: invites required and the cap at the accounts that have
    already signed in (at least 1), and MCP on for the install."""
    db = SessionLocal()
    try:
        cfg = db.get(PlatformConfig, 1)
        if cfg is None:
            sys.exit("platform_config is missing; run `alembic upgrade head` first.")
        signed_in = (
            db.query(func.count(Account.id))
            .filter(Account.first_verified_at.isnot(None))
            .scalar()
            or 0
        )
        cfg.invites_required = True
        cfg.signup_cap = max(1, int(signed_in))
        cfg.mcp_enabled = True
        db.commit()
        print(f"Sign-ups closed (cap {cfg.signup_cap}, invites required); MCP enabled.")
    finally:
        db.close()


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("create-admin", help="Create (or promote) the admin account")
    p.add_argument("email")
    p.add_argument("--name", default="")
    p.add_argument("--no-password", action="store_true", help="Skip setting a password")
    p.add_argument("--password-stdin", action="store_true")

    p = sub.add_parser("set-password", help="Set an account's password")
    p.add_argument("email")
    p.add_argument("--password-stdin", action="store_true")

    sub.add_parser("single-user", help="Close sign-ups and enable MCP")

    args = parser.parse_args(argv)
    if args.cmd == "create-admin":
        create_admin(args.email, args.name, not args.no_password, args.password_stdin)
    elif args.cmd == "set-password":
        set_password_cmd(args.email, args.password_stdin)
    elif args.cmd == "single-user":
        single_user()


if __name__ == "__main__":
    main()
