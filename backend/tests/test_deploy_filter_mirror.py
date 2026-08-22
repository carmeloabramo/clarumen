"""`render.yaml`'s buildFilter and verify-deploy.yml's paths-ignore must match.

`.github/workflows/verify-deploy.yml` asserts that every commit pushed to `main`
becomes live at `/api/version`. That assertion is only valid for commits Render
actually deploys — so the workflow skips exactly the paths Render's `buildFilter`
skips.

If the two drift apart the failure is asymmetric, and both directions are bad:

- **Render ignores a path the workflow doesn't** → the job fails on a commit that
  was never meant to deploy. A check that cries wolf gets muted, and then the
  real silent-deploy failure it exists to catch goes unnoticed too.
- **The workflow ignores a path Render doesn't** → a genuine deploy goes
  unverified, which is the whole gap this was built to close.

The lockstep is currently maintained by a comment in each file. Comments do not
fail CI. This does.

Same yaml-reading approach as `tests/api/test_health_ready.py`, which pins
`healthCheckPath` against the same file.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

_REPO_ROOT = Path(__file__).resolve().parents[2]
_RENDER_YAML = _REPO_ROOT / "render.yaml"
_WORKFLOW = _REPO_ROOT / ".github" / "workflows" / "verify-deploy.yml"


def _workflow_triggers() -> dict:
    wf = yaml.safe_load(_WORKFLOW.read_text())
    # PyYAML parses a bare `on:` key as the boolean True (the Norway problem's
    # cousin). Accept either so this test does not depend on that quirk.
    return wf[True] if True in wf else wf["on"]


def _services() -> list[dict]:
    return yaml.safe_load(_RENDER_YAML.read_text()).get("services", [])


@pytest.mark.skipif(not _WORKFLOW.exists(), reason="verify-deploy workflow not present")
def test_every_service_filter_matches_the_workflow() -> None:
    expected = set(_workflow_triggers()["push"]["paths-ignore"])
    assert expected, "workflow must declare paths-ignore or it will fail on docs merges"

    for svc in _services():
        ignored = set((svc.get("buildFilter") or {}).get("ignoredPaths") or [])
        assert ignored == expected, (
            f"{svc['name']}'s buildFilter {sorted(ignored)} has drifted from the "
            f"workflow's paths-ignore {sorted(expected)} — see the comment in both files"
        )


@pytest.mark.skipif(not _WORKFLOW.exists(), reason="verify-deploy workflow not present")
def test_render_yaml_itself_is_never_ignored() -> None:
    """A blueprint change — an env var, a plan, the filter itself — must always
    be able to deploy. Ignoring `render.yaml` would make configuration changes
    silently inert, which is precisely the 2026-08-20 Blueprint incident
    (`docs/07-deployment.md`) in a new form.
    """
    for svc in _services():
        ignored = (svc.get("buildFilter") or {}).get("ignoredPaths") or []
        for pattern in ignored:
            assert not pattern.startswith("render.yaml"), (
                f"{svc['name']} ignores render.yaml — blueprint changes would not deploy"
            )
            assert pattern != "**", f"{svc['name']} ignores everything"


@pytest.mark.skipif(not _WORKFLOW.exists(), reason="verify-deploy workflow not present")
def test_workflow_can_be_run_on_demand() -> None:
    """`workflow_dispatch` is the only way to exercise this job without pushing
    a deployable commit — and since `.github/**` is ignored, editing the
    workflow no longer triggers it at all. Losing the manual trigger would leave
    it unverifiable."""
    assert "workflow_dispatch" in _workflow_triggers()
