"""Deterministic CV contact header from the structured profile.

The candidate's name + contact line on a generated CV must come from the
editable Account profile, not from whatever an imported CV left in the raw
markdown. Generation agents call `apply_profile_header` on their output so the
stored markdown (which PDF, DOCX, and the editor all render) carries the
authoritative header — the platform profile supersedes the document.

Pure / string-level (duck-typed on the account's attributes) so it is unit-
testable without WeasyPrint or a DB.
"""
from __future__ import annotations

# Substring markers that make a non-heading line look like a contact line we
# may safely strip (so we never delete a real first paragraph of content).
# Deliberately NARROW: these never occur in normal summary prose. We do NOT
# match on bare digits or "+" — a profile summary routinely opens with
# "10+ years…" / "Led 3 launches in 2023", and eating that line is far worse
# than leaving a rare legacy phone-only header line in place. Our own
# build_contact_header always emits an email ("@") or a "·"-joined line, so the
# canonical header is always caught by these markers.
_CONTACT_MARKERS = ("@", "·", "|", "http")


def build_contact_header(account: object) -> str | None:
    """Markdown contact header from the profile: ``# Name`` + a contact line of
    the non-empty fields. Returns None when there is no name (we cannot build a
    header without one — caller leaves the markdown untouched in that case)."""
    name = (getattr(account, "name", "") or "").strip()
    if not name:
        return None
    bits: list[str] = []
    for attr in ("location", "email", "phone", "linkedin_url", "website"):
        val = getattr(account, attr, None)
        if val and str(val).strip():
            bits.append(str(val).strip())
    header = f"# {name}\n"
    if bits:
        header += "\n" + " · ".join(bits) + "\n"
    return header


def _strip_leading_header(markdown: str) -> str:
    """Drop a leading H1 (the old name) and an immediately-following contact-ish
    line if present, so we can replace them with the canonical header. Only ever
    touches the top of the document and only removes a contact line that looks
    like contact info — never a real content paragraph or a section heading."""
    lines = markdown.lstrip("\n").split("\n")
    if not lines or not lines[0].lstrip().startswith("# "):
        return markdown  # no leading H1 → nothing to replace
    i = 1
    while i < len(lines) and not lines[i].strip():
        i += 1
    if i < len(lines):
        line = lines[i].lstrip()
        looks_contact = not line.startswith("#") and any(
            m in line.lower() for m in _CONTACT_MARKERS
        )
        if looks_contact:
            i += 1
    return "\n".join(lines[i:]).lstrip("\n")


def apply_profile_header(markdown: str, account: object) -> str:
    """Replace any leading name/contact header in `markdown` with the canonical
    one built from the profile. No-op when the profile has no name (graceful
    degradation — never produce a CV with no name by stripping the LLM's)."""
    header = build_contact_header(account)
    if header is None:
        return markdown
    body = _strip_leading_header(markdown)
    return f"{header}\n{body}".rstrip() + "\n"
