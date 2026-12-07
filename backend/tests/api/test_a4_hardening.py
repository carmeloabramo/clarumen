"""A4 low-severity security batch — unit guards.

- feedback CSV export neutralises spreadsheet formulas;
- user-controlled values are HTML-escaped in notification emails;
- model errors never reach the client verbatim;
- mock-interview start enforces the free cap with a conditional UPDATE and is
  rate limited;
- admin privilege changes and admin deletes leave an auth_events row.
"""
from __future__ import annotations

import ast
from pathlib import Path

from app.api.feedback import _csv_cell
from app.services import mailer

_API = Path(__file__).resolve().parents[2] / "app" / "api"


def _fn(path: Path, name: str) -> ast.FunctionDef:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return node
    raise AssertionError(name)


def test_csv_cells_starting_a_formula_become_text() -> None:
    for bad in ("=HYPERLINK(\"x\")", "+1", "-2", "@SUM(A1)", "\tx", "\rx"):
        assert _csv_cell(bad) == "'" + bad
    assert _csv_cell("plain text") == "plain text"
    assert _csv_cell(None) == ""


def _capture(monkeypatch) -> list[tuple[str, str]]:
    sent: list[tuple[str, str]] = []
    monkeypatch.setattr(
        mailer, "_send",
        lambda to, subject, html, text, *, what: sent.append((html, text)),
    )
    return sent


def test_new_device_email_escapes_the_user_agent(monkeypatch) -> None:
    sent = _capture(monkeypatch)
    mailer.send_new_device_login("a@b.com", device="<a href=x>click</a>", when="now")
    html, _ = sent[0]
    assert "<a href=x>" not in html and "&lt;a href=x&gt;" in html


def test_email_change_notice_escapes_the_new_address(monkeypatch) -> None:
    sent = _capture(monkeypatch)
    mailer.send_email_change_notice("a@b.com", "<img src=x>@evil.com")
    html, _ = sent[0]
    assert "<img" not in html


def test_invite_required_email_is_sent_in_each_language(monkeypatch) -> None:
    sent = _capture(monkeypatch)
    for lang in ("en", "it", "es", "fr", "xx"):
        mailer.send_invite_required("a@b.com", "https://clarumen.com", language=lang)
    assert len(sent) == 5
    assert all("https://clarumen.com/signup" in text for _, text in sent)


def test_model_errors_are_not_echoed() -> None:
    for name in ("mock_interview.py", "accounts.py", "strategy.py"):
        src = (_API / name).read_text(encoding="utf-8")
        assert 'detail=f"LLM error' not in src
        assert 'detail=f"Split failed' not in src
        assert 'detail=f"Extraction schema invalid' not in src


def test_mock_interview_start_caps_atomically_and_is_rate_limited() -> None:
    fn = _fn(_API / "mock_interview.py", "start_mock_interview")
    src = ast.unparse(fn)
    # The conditional UPDATE lives in quotas.reserve_quota (one statement,
    # guarded by `< :limit`); the endpoint must claim through it.
    assert "reserve_quota(db, account.id, 'mock_interviews'" in src
    assert "account.lifetime_mock_interviews = " not in src, "no read-modify-write"
    assert "rate_limit.check(" in src
    assert "rate_limit.check(" in ast.unparse(_fn(_API / "mock_interview.py", "submit_answer"))


def test_admin_privilege_changes_and_deletes_are_audited() -> None:
    upd = ast.unparse(_fn(_API / "admin.py", "update_account"))
    assert "'is_admin_changed'" in upd
    dele = ast.unparse(_fn(_API / "admin.py", "delete_account"))
    assert "'admin_deleted_account'" in dele
    assert dele.index("admin_deleted_account") < dele.index("db.delete(account)")
