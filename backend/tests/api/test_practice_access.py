"""Wiring guards for the human-coach surface (api/practice.py, deps.py).

The behaviour of the access rules lives in tests/services/test_practice.py.
These tests pin the *wiring* that makes those rules apply — the mistakes
that would not fail any behaviour test because the code that should have
called the check simply did not.
"""
from __future__ import annotations

import ast
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.api import deps
from app.api import practice as practice_api
from app.models.account import Account
from app.models.practitioner_link import PractitionerLink
from app.services import mailer, practice

_BACKEND = Path(__file__).resolve().parents[2]
_API = _BACKEND / "app" / "api"
_TREE = ast.parse((_API / "practice.py").read_text(encoding="utf-8"))


def _routes(router_name: str) -> list[ast.FunctionDef]:
    """Functions decorated with `@<router_name>.<verb>(...)`."""
    out = []
    for node in ast.walk(_TREE):
        if not isinstance(node, ast.FunctionDef):
            continue
        for dec in node.decorator_list:
            if (
                isinstance(dec, ast.Call)
                and isinstance(dec.func, ast.Attribute)
                and isinstance(dec.func.value, ast.Name)
                and dec.func.value.id == router_name
            ):
                out.append(node)
    return out


def _depends_on(fn: ast.FunctionDef) -> set[str]:
    """Names passed to Depends(...) in the signature — `Depends(x)` gives
    "x", `Depends(client_access("strategy"))` gives "client_access"."""
    names = set()
    for default in [*fn.args.defaults, *fn.args.kw_defaults]:
        if not (
            isinstance(default, ast.Call)
            and isinstance(default.func, ast.Name)
            and default.func.id == "Depends"
            and default.args
        ):
            continue
        arg = default.args[0]
        if isinstance(arg, ast.Name):
            names.add(arg.id)
        elif isinstance(arg, ast.Call) and isinstance(arg.func, ast.Name):
            names.add(arg.func.id)
    return names


def _params(fn: ast.FunctionDef) -> set[str]:
    return {a.arg for a in fn.args.args}


# ── the coach router ─────────────────────────────────────────────────────────


def test_every_coach_route_requires_a_practitioner() -> None:
    routes = _routes("router")
    assert routes, "no coach-side routes found — did the router get renamed?"
    for fn in routes:
        deps_used = _depends_on(fn)
        assert deps_used & {"require_practitioner", "client_access"}, (
            f"{fn.name} is on the /practice router without require_practitioner "
            "or client_access — any signed-in account could call it."
        )


#: Coach routes that take a link id but read NO client content: they act on
#: the link row itself. Anything not listed here must go through
#: `client_access`, which is what checks active + scope.
_LINK_ROW_ONLY = {"remove_client"}


def test_coach_routes_that_take_a_link_use_the_access_gate() -> None:
    for fn in _routes("router"):
        if "link_id" not in _params(fn) or fn.name in _LINK_ROW_ONLY:
            continue
        assert "client_access" in _depends_on(fn), (
            f"{fn.name} takes a link_id on the coach router but does not depend on "
            "client_access(scope). Every coach-side read of client data must take its "
            "client from that dependency."
        )


def test_no_coach_route_accepts_a_raw_client_account_id() -> None:
    """The client is named by the link, never by an account id from the URL
    or body — that is what stops a coach reading an account they have no
    link to."""
    for fn in _routes("router"):
        assert not ({"client_account_id", "account_id", "client_id"} & _params(fn)), fn.name


# ── the client router ────────────────────────────────────────────────────────


def test_client_routes_are_open_to_any_account_and_scoped_to_it() -> None:
    routes = _routes("client_router")
    assert {f.name for f in routes} >= {
        "my_coaches", "accept_invitation", "decline_invitation", "update_sharing", "stop_sharing",
    }
    for fn in routes:
        deps_used = _depends_on(fn)
        assert "current_account" in deps_used, fn.name
        assert "require_practitioner" not in deps_used, (
            f"{fn.name}: a client does not need to be a coach to control their own sharing"
        )


def test_every_sharing_change_is_recorded() -> None:
    """Grant, change, decline and stop each leave an auth_events row — the
    consent record. A route that mutates without one is a silent change to
    who can read someone's data."""
    for name in (
        "invite_client", "remove_client",
        "accept_invitation", "decline_invitation", "update_sharing", "stop_sharing",
    ):
        fn = next(f for f in [*_routes("router"), *_routes("client_router")] if f.name == name)
        calls = {
            n.func.id for n in ast.walk(fn)
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
        }
        assert "_emit_auth_event" in calls, f"{name} changes sharing without an audit row"


# ── dependencies ─────────────────────────────────────────────────────────────


def test_require_practitioner_refuses_an_ordinary_account() -> None:
    with pytest.raises(HTTPException) as exc:
        deps.require_practitioner(Account(email="a@example.test", is_practitioner=False))
    assert exc.value.status_code == 403
    assert exc.value.detail["code"] == "practitioner_required"
    coach = Account(email="c@example.test", is_practitioner=True)
    assert deps.require_practitioner(coach) is coach


def test_client_access_turns_every_refusal_into_the_same_404(monkeypatch) -> None:
    def refuse(db, practitioner_id, link_id, scope):
        raise practice.PracticeError("not_found", "x")

    monkeypatch.setattr(practice, "resolve_client_access", refuse)
    dep = deps.client_access("strategy")
    with pytest.raises(HTTPException) as exc:
        dep(link_id=uuid4(), me=Account(email="c@example.test"), db=None)
    assert exc.value.status_code == 404


def test_client_access_passes_the_scope_through(monkeypatch) -> None:
    seen = {}

    def allow(db, practitioner_id, link_id, scope):
        seen["scope"] = scope
        return "the-link"

    monkeypatch.setattr(practice, "resolve_client_access", allow)
    assert deps.client_access("search")(
        link_id=uuid4(), me=Account(email="c@example.test"), db=None
    ) == "the-link"
    assert seen["scope"] == "search"


def test_client_access_rejects_an_unknown_scope_at_import_time() -> None:
    with pytest.raises(ValueError):
        deps.client_access("transcripts")


# ── what the roster reveals ──────────────────────────────────────────────────


def _link(status: str) -> PractitionerLink:
    return PractitionerLink(
        id=uuid4(), practitioner_account_id=uuid4(), client_email="typed@example.test",
        status=status, share_profile=False, share_strategy=False, share_search=False,
        invited_at=datetime.now(UTC),
    )


@pytest.mark.parametrize("status", ["invited", "declined", "revoked"])
def test_roster_shows_only_the_typed_address_until_accepted(status: str) -> None:
    """Before acceptance — and after a decline or a stop — the coach sees the
    address they typed and nothing from the account behind it."""
    client = Account(email="real@example.test", first_name="Real", last_name="Name")
    out = practice_api.ClientLinkOut.build(_link(status), client)
    assert out.client_email == "typed@example.test"
    assert out.client_name is None


def test_roster_shows_name_and_current_email_once_active() -> None:
    client = Account(email="real@example.test", first_name="Real", last_name="Name")
    out = practice_api.ClientLinkOut.build(_link("active"), client)
    assert (out.client_email, out.client_name) == ("real@example.test", "Real Name")


# ── the two places outside this module that must call in ────────────────────


def test_signup_gate_consults_pending_invitations() -> None:
    src = (_API / "auth.py").read_text(encoding="utf-8")
    assert "practice.has_pending_invite(db, email)" in src


@pytest.mark.parametrize("filename", ["accounts.py", "admin.py"])
def test_both_delete_paths_purge_email_only_invitations(filename: str) -> None:
    src = (_API / filename).read_text(encoding="utf-8")
    assert "practice.purge_for_email(db, " in src, (
        f"{filename}: an invitation addressed only by email has no FK, so the "
        "account cascade cannot reach it"
    )


# ── the invitation email ─────────────────────────────────────────────────────


def test_invitation_email_escapes_coach_supplied_text(monkeypatch) -> None:
    sent = SimpleNamespace()
    monkeypatch.setattr(
        mailer, "_send",
        lambda to, subject, html, text, *, what: sent.__dict__.update(
            to=to, subject=subject, html=html, text=text
        ),
    )
    mailer.send_practice_invite(
        to="client@example.test",
        coach_name='Eve <img src=x onerror=alert(1)>\r\nBcc: victim@example.test',
        note='<a href="https://evil.example">Verify your account</a>',
        base_url="https://clarumen.com",
        language="en",
    )
    assert "<img" not in sent.html and "<a href=\"https://evil.example\"" not in sent.html
    assert "&lt;img" in sent.html and "&lt;a href" in sent.html
    # A display name cannot inject a header through the subject.
    assert "\n" not in sent.subject and "\r" not in sent.subject
    # The link is ours and carries no token.
    assert 'href="https://clarumen.com/coach-invite"' in sent.html
    assert "token" not in sent.html


@pytest.mark.parametrize("lang", ["en", "it", "es", "fr", "de"])
def test_invitation_email_renders_in_every_language(monkeypatch, lang: str) -> None:
    out = {}
    monkeypatch.setattr(
        mailer, "_send", lambda to, subject, html, text, *, what: out.update(s=subject, t=text)
    )
    mailer.send_practice_invite(
        to="c@example.test", coach_name="Cora", note=None,
        base_url="https://clarumen.com", language=lang,
    )
    assert "Cora" in out["s"] and "{coach}" not in out["s"] + out["t"]
