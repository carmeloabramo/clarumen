"""Guards on the Anthropic SDK timeout class (2026-08-21 production outage).

The SDK vendors its own httpx and moved across a major line (`httpx` →
`httpx2`). A `Timeout` built from the `httpx` *we* import is a different class
from the one the SDK's transport expects; httpcore hands it straight to
`socket.create_connection`, and Python raises

    TypeError: 'Timeout' object cannot be interpreted as an integer

which the SDK wraps as `APIConnectionError("Connection error.")`. That reads
like a network fault and is not one — every LLM call failed instantly while
ordinary outbound HTTPS kept working.

Nothing in the suite caught it: `tests/agents/test_call.py` patches
`app.agents.Anthropic`, so a real client is never constructed and the timeout
object never reaches a transport. These two tests close that specific gap
without needing the network.
"""

from __future__ import annotations

import ast
from pathlib import Path

import anthropic
import httpx

from app import agents

_AGENTS_DIR = Path(agents.__file__).resolve().parent


def test_sdk_timeout_returns_the_installed_sdk_httpx_class():
    """`sdk_timeout` must produce the Timeout class the *installed* SDK uses.

    Asserting against the re-export `anthropic.Timeout` — never against a named
    internal module — is the point: it keeps passing when the SDK swaps its
    httpx again, and fails the moment our object stops matching the transport's.
    """
    timeout = agents.sdk_timeout(connect=1.0, read=2.0, write=3.0, pool=4.0)

    # Assert against `anthropic.Timeout`, NOT against a named internal module.
    # The first version of this test reached for `anthropic._base_client.httpx`
    # and broke on anthropic 1.0.0, where that attribute is `httpx2` — the drift
    # guard failed to survive the exact drift it was written for. `anthropic`
    # re-exports Timeout from whichever httpx it vendors, so this tracks the swap
    # instead of hardcoding one side of it.
    assert type(timeout) is anthropic.Timeout, (
        f"sdk_timeout produced {type(timeout)!r}, but the installed SDK's transport "
        f"expects {anthropic.Timeout!r}. A foreign Timeout reaches "
        f"socket.create_connection and surfaces as APIConnectionError."
    )

    # And when the SDK has moved off the httpx we import, prove they really are
    # different classes — otherwise the assertion above passes vacuously on a
    # version where both happen to be the same object.
    if anthropic.Timeout is not httpx.Timeout:
        assert type(timeout) is not httpx.Timeout, (
            "sdk_timeout returned the plain httpx.Timeout while the SDK expects "
            "its own — this is precisely the 2026-08-21 outage."
        )
    assert timeout.connect == 1.0
    assert timeout.read == 2.0


def test_no_agent_module_builds_a_raw_httpx_timeout():
    """Drift guard: `httpx.Timeout(...)` must not reappear under `app/agents/`.

    Source-level rather than behavioural, matching the house AST-guard style
    (`tests/api/test_cors_config.py`). Every LLM client in `app/agents/` goes
    through `sdk_timeout`; a new agent copy-pasting `httpx.Timeout` from an old
    revision would reintroduce the outage silently, since it only fails against
    a real transport and every unit test mocks the client.

    `services/url_fetch.py` is intentionally out of scope — it drives httpx
    directly rather than through the SDK, so a plain `httpx.Timeout` is correct
    there.
    """
    offenders: list[str] = []

    for path in sorted(_AGENTS_DIR.glob("*.py")):
        tree = ast.parse(path.read_text(), filename=str(path))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            if (
                isinstance(func, ast.Attribute)
                and func.attr == "Timeout"
                and isinstance(func.value, ast.Name)
                and func.value.id == "httpx"
            ):
                offenders.append(f"{path.name}:{node.lineno}")

    assert not offenders, (
        "httpx.Timeout(...) found in app/agents/ at "
        + ", ".join(offenders)
        + " — use agents.sdk_timeout(...) so the object matches the SDK's own httpx."
    )
