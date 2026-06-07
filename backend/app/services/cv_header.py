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


def _clean_title(target_title: str | None) -> str | None:
    """Sanitize a job title for embedding in the ``**Title**`` subtitle line:
    strip markdown emphasis markers and newlines so a hostile/odd title can't
    break the header markup. Returns None when nothing usable remains."""
    if not target_title:
        return None
    cleaned = target_title.replace("*", "").replace("#", "")
    cleaned = " ".join(cleaned.split())  # collapse newlines + runs of spaces
    return cleaned or None


def build_contact_header(account: object, target_title: str | None = None) -> str | None:
    """Markdown contact header from the profile: ``# Name`` [+ ``**Title**``
    subtitle] + a contact line of the non-empty fields. The subtitle is the
    job's target title — renderer-owned since tailoring v11 (the model no
    longer emits it; CSS styles ``h1 + p strong`` as a subtitle). Returns None
    when there is no name (we cannot build a header without one — caller
    leaves the markdown untouched in that case)."""
    name = (getattr(account, "name", "") or "").strip()
    if not name:
        return None
    bits: list[str] = []
    for attr in ("location", "email", "phone", "linkedin_url", "website"):
        val = getattr(account, attr, None)
        if val and str(val).strip():
            bits.append(str(val).strip())
    header = f"# {name}\n"
    title = _clean_title(target_title)
    if title:
        header += f"\n**{title}**\n"
    if bits:
        header += "\n" + " · ".join(bits) + "\n"
    return header


def _is_duplicate_title_line(line: str, target_title: str | None) -> bool:
    """True when `line` is the model re-emitting the target title — either a
    ``##``/``###`` heading or a bold-only line whose text case-insensitively
    equals the title. Narrow on purpose: an inexact match is content, not a
    duplicate, and must survive."""
    title = _clean_title(target_title)
    if not title:
        return False
    text = line.strip()
    if text.startswith("##"):
        text = text.lstrip("#").strip()
    elif text.startswith("**") and text.endswith("**"):
        text = text[2:-2].strip()
    else:
        return False
    return text.casefold() == title.casefold()


def _strip_leading_header(markdown: str, target_title: str | None = None) -> str:
    """Drop a leading H1 (the old name), an immediately-following contact-ish
    line if present, and a duplicate target-title line (heading or bold-only —
    pre-v11 drafts and disobedient outputs still carry one), so we can replace
    them with the canonical header. Only ever touches the top of the document
    and only removes lines it positively identifies — never a real content
    paragraph or an unrelated section heading."""
    lines = markdown.lstrip("\n").split("\n")
    if not lines or not lines[0].lstrip().startswith("# "):
        return markdown  # no leading H1 → nothing to replace
    i = 1
    # Up to two strippable lines may follow the H1 in either order:
    # a contact-ish line and/or a duplicate title line.
    for _ in range(2):
        while i < len(lines) and not lines[i].strip():
            i += 1
        if i >= len(lines):
            break
        line = lines[i].lstrip()
        looks_contact = not line.startswith("#") and any(
            m in line.lower() for m in _CONTACT_MARKERS
        )
        if looks_contact or _is_duplicate_title_line(line, target_title):
            i += 1
        else:
            break
    return "\n".join(lines[i:]).lstrip("\n")


def apply_profile_header(
    markdown: str, account: object, target_title: str | None = None
) -> str:
    """Replace any leading name/contact header in `markdown` with the canonical
    one built from the profile (including the renderer-owned target-title
    subtitle when given). No-op when the profile has no name (graceful
    degradation — never produce a CV with no name by stripping the LLM's)."""
    header = build_contact_header(account, target_title)
    if header is None:
        return markdown
    body = _strip_leading_header(markdown, target_title)
    return f"{header}\n{body}".rstrip() + "\n"
