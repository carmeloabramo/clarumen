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

#: Which scope each content route must demand. A route reading strategy
#: material behind `client_access("profile")` would pass the generic check
#: above and still leak — so the pairing is pinned by name.
_ROUTE_SCOPE = {
    "client_overview": None,          # the brief filters per scope itself
    "mark_client_reviewed": None,     # touches only the coach's own marker
    "client_profile": "profile",
    "client_strategy": "strategy",
    "client_search": "search",
    "client_job_documents": "search",
    # The coach's own actions for this client: not client content, so no
    # share scope — but still only on an active link.
    "list_client_actions": None,
    "add_client_action": None,
    "withdraw_client_action": None,
}

#: Routes where the coach writes — and what they write is their own: the
#: "reviewed" marker and the actions they set. Nothing here touches a row
#: the client owns.
_COACH_OWN_WRITES = {"mark_client_reviewed", "add_client_action", "withdraw_client_action"}


def _client_access_scope(fn: ast.FunctionDef) -> object:
    """The literal passed to client_access(...) in fn's signature, None for
    client_access(), or the string "<missing>"."""
    for default in [*fn.args.defaults, *fn.args.kw_defaults]:
        if not (isinstance(default, ast.Call) and getattr(default.func, "id", "") == "Depends"):
            continue
        arg = default.args[0] if default.args else None
        if isinstance(arg, ast.Call) and getattr(arg.func, "id", "") == "client_access":
            if not arg.args:
                return None
            return arg.args[0].value if isinstance(arg.args[0], ast.Constant) else "<dynamic>"
    return "<missing>"


def test_coach_routes_that_take_a_link_use_the_access_gate() -> None:
    for fn in _routes("router"):
        if "link_id" not in _params(fn) or fn.name in _LINK_ROW_ONLY:
            continue
        assert "client_access" in _depends_on(fn), (
            f"{fn.name} takes a link_id on the coach router but does not depend on "
            "client_access(scope). Every coach-side read of client data must take its "
            "client from that dependency."
        )


def test_each_content_route_demands_its_own_scope() -> None:
    by_name = {fn.name: fn for fn in _routes("router")}
    for name, scope in _ROUTE_SCOPE.items():
        assert name in by_name, f"{name} vanished — update _ROUTE_SCOPE deliberately"
        assert _client_access_scope(by_name[name]) == scope, (
            f"{name} must depend on client_access({scope!r})"
        )
    gated = {
        fn.name for fn in _routes("router") if _client_access_scope(fn) != "<missing>"
    }
    assert gated == set(_ROUTE_SCOPE), (
        "a coach route uses client_access but is not listed in _ROUTE_SCOPE — "
        "add it with the scope it is meant to require"
    )


def test_content_routes_are_read_only() -> None:
    """A coach never writes to a client's workspace. The one POST on a
    client is the coach's own "reviewed" marker."""
    for fn in _routes("router"):
        if fn.name not in _ROUTE_SCOPE or fn.name in _COACH_OWN_WRITES:
            continue
        verbs = {
            dec.func.attr for dec in fn.decorator_list
            if isinstance(dec, ast.Call) and isinstance(dec.func, ast.Attribute)
        }
        assert verbs == {"get"}, f"{fn.name} must be GET-only, found {verbs}"


def test_coach_write_routes_never_touch_client_owned_models() -> None:
    """The coach's writes are limited to their own rows. None of those
    routes may reference a model the client owns."""
    client_owned = {
        "Job", "CareerRole", "Achievement", "CareerBaseDoc", "PositioningDoc",
        "MasterCV", "CareerBrief",
    }
    for fn in _routes("router"):
        if fn.name not in _COACH_OWN_WRITES:
            continue
        names = {n.id for n in ast.walk(fn) if isinstance(n, ast.Name)}
        assert not (names & client_owned), f"{fn.name} references {names & client_owned}"


def test_client_action_routes_are_scoped_to_the_caller() -> None:
    routes = {f.name: f for f in _routes("actions_router")}
    assert set(routes) == {"my_coach_actions", "resolve_coach_action"}
    for fn in routes.values():
        assert "current_account" in _depends_on(fn)
        assert "require_practitioner" not in _depends_on(fn)


def test_job_documents_route_checks_the_job_belongs_to_the_linked_client() -> None:
    fn = next(f for f in _routes("router") if f.name == "client_job_documents")
    src = ast.unparse(fn)
    assert "job.account_id != link.client_account_id" in src, (
        "without this check a coach with one client could read any job by id"
    )


def test_shared_job_model_excludes_private_fields() -> None:
    fields = set(practice_api.SharedJob.model_fields)
    for private in (
        "notes", "outcome_note", "assessment_md", "assessment_json", "interview_prep_md",
        "raw_text", "normalized_json", "cv_provenance", "source_url",
        # The score is the assessment in one number; the client was told the
        # coach sees the pipeline and the documents, not how well they fit.
        "fit_score", "tier", "energy_rating",
    ):
        assert private not in fields, f"SharedJob must not expose {private}"
    assert set(practice_api.SharedJobDocumentsOut.model_fields) == {
        "job", "tailored_cv_md", "cover_letter_md",
    }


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
