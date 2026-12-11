"""Every table holding a user's data is either in GET /accounts/me/export or
excluded here with a reason (GDPR Art. 15/20).

The Dec 2026 bug hunt found the export silently missing coach transcripts,
mood logs, reflections and mock interviews: tables added after the export was
written. This guard makes a new account-owned table fail CI until someone
decides whether it belongs in the export.
"""
from __future__ import annotations

from pathlib import Path

import app.models  # noqa: F401  (registers every model)
from app.db import Base

_SRC = (Path(__file__).resolve().parents[2] / "app" / "api" / "accounts.py").read_text(
    encoding="utf-8"
)

# table -> why it is not in the export
EXCLUDED = {
    "auth_events": "security log; added manually to DSAR replies (docs/25-dsar-procedure.md)",
    "auth_sessions": "listed live on the Settings sessions screen",
    "magic_tokens": "short-lived credential hashes",
    "email_change_tokens": "short-lived credential hashes",
    "mcp_tokens": "credential hashes; listed live on Settings -> Connected apps",
    "mcp_tool_calls": "internal audit log (tool name and outcome only, no content)",
    "oauth_grants": "connected-app grants; listed live on Settings -> Connected apps",
    "oauth_codes": "credential hashes that live 5 minutes",
    "llm_usage": "internal cost accounting",
    "events": "internal product analytics",
    "agent_refusals": "safety-moderation record",
    "api_write_flags": "safety-moderation record",
    "moderation_labels": "safety-moderation record",
    "assessment_queue": "transient job queue",
    "invite_codes": "admin-created codes, not user data",
    "model_lab_batches": "admin tooling",
    "model_lab_runs": "admin tooling",
    "prompt_template_versions": "admin tooling",
    "practitioner_links": "exported as coach_sharing via practice.links_for_client",
}


def _account_tables() -> dict[str, type]:
    out: dict[str, type] = {}
    for mapper in Base.registry.mappers:
        table = mapper.local_table
        if any(
            fk.column.table.name == "accounts" for c in table.columns for fk in c.foreign_keys
        ):
            out[table.name] = mapper.class_
    return out


def test_every_account_table_is_exported_or_excluded() -> None:
    missing = [
        name
        for name, cls in _account_tables().items()
        if name not in EXCLUDED and cls.__name__ not in _SRC
    ]
    assert not missing, (
        f"Account-owned tables not in /accounts/me/export: {missing}. "
        "Add them to the export or to EXCLUDED with a reason."
    )


def test_exclusions_are_not_stale() -> None:
    assert set(EXCLUDED) <= set(_account_tables())
