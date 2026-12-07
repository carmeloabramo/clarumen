"""Admin -> Prompts model selector data (GET /admin/prompts/models).

Regression: rows pinned to `claude-sonnet-4-6` (migrations 0179 / 0188) were
not in the allowed list, so the selector rendered empty and every save of
those prompts failed with 422.
"""
from app.api import admin
from app.config import settings


def test_every_migration_pin_is_selectable() -> None:
    # The values migrations write into prompt_templates.model today.
    for pinned in ("claude-sonnet-4-6", "claude-haiku-4-5-20251001"):
        assert pinned in admin.ALLOWED_PROMPT_MODELS


def test_models_endpoint_reports_what_bedrock_runs(monkeypatch) -> None:
    monkeypatch.setattr(settings, "llm_provider", "bedrock")
    monkeypatch.delenv("LLM_MODEL", raising=False)
    monkeypatch.delenv("LLM_BEDROCK_MODEL_MAP", raising=False)
    out = admin.prompt_models(None)
    assert out.provider == "bedrock"
    assert out.default.value == "claude-sonnet-5-5"
    assert out.default.runs == "claude-sonnet-4-6"
    by_value = {o.value: o for o in out.options}
    assert by_value["claude-sonnet-4-6"].runs == "claude-sonnet-4-6"
    assert by_value["claude-sonnet-5"].runs == "claude-sonnet-4-6"
    assert by_value["claude-haiku-4-5-20251001"].runs == "claude-haiku-4-5-20251001"
    assert set(by_value) == admin.ALLOWED_PROMPT_MODELS
    # Rollback: the 5.5 names production uses since 0272 run as 4.x on Bedrock.
    assert by_value["claude-sonnet-5-5"].runs == "claude-sonnet-4-6"
    assert by_value["claude-haiku-5-5"].runs == "claude-haiku-4-5-20251001"


def test_models_endpoint_passes_through_without_mapping(monkeypatch) -> None:
    monkeypatch.setattr(settings, "llm_provider", "anthropic")
    monkeypatch.setenv("LLM_MODEL", "claude-sonnet-5")
    out = admin.prompt_models(None)
    assert out.default.value == "claude-sonnet-5"
    assert out.default.runs == "claude-sonnet-5"
