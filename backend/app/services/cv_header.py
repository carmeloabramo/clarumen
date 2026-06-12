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


def contact_bits(account: object) -> list[str]:
    """Ordered non-empty profile contact fields. Field order is the single
    source of truth for both the CV contact line and the cover-letter
    letterhead (services/pdf.py letter chrome)."""
    bits: list[str] = []
    for attr in ("location", "email", "phone", "linkedin_url", "website"):
        val = getattr(account, attr, None)
        if val and str(val).strip():
            bits.append(str(val).strip())
    return bits


def _contact_line(account: object) -> str | None:
    """The ``·``-joined line of non-empty profile contact fields."""
    bits = contact_bits(account)
    return " · ".join(bits) if bits else None


def build_contact_header(account: object, target_title: str | None = None) -> str | None:
    """Markdown contact header from the profile: ``# Name`` [+ ``**Title**``
    subtitle] + a contact line of the non-empty fields. Used by the master-CV
    composer path (and pre-v14 shapes); tailored CVs use the
    ``contact_after_summary`` mode of ``apply_profile_header`` instead.
    Returns None when there is no name (we cannot build a header without one
    — caller leaves the markdown untouched in that case)."""
    name = (getattr(account, "name", "") or "").strip()
    if not name:
        return None
    header = f"# {name}\n"
    title = _clean_title(target_title)
    if title:
        header += f"\n**{title}**\n"
    contact = _contact_line(account)
    if contact:
        header += "\n" + contact + "\n"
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
        # Bold-only lines are never contact lines — the v14 keyword tagline
        # ("**Strategy | Transformation | …**") contains "|", which is a
        # contact marker; without this exclusion a re-applied header would
        # eat the tagline.
        looks_contact = (
            not line.startswith("#")
            and not line.startswith("**")
            and any(m in line.lower() for m in _CONTACT_MARKERS)
        )
        if looks_contact or _is_duplicate_title_line(line, target_title):
            i += 1
        else:
            break
    return "\n".join(lines[i:]).lstrip("\n")


def apply_profile_header(
    markdown: str,
    account: object,
    target_title: str | None = None,
    *,
    contact_after_summary: bool = False,
) -> str:
    """Replace any leading name/contact header in `markdown` with the
    canonical one built from the profile. No-op when the profile has no name
    (graceful degradation — never produce a CV with no name by stripping the
    LLM's).

    ``contact_after_summary=False`` (master-CV composer path): `# Name`
    [+ title subtitle] + contact line at the top — today's shape, unchanged.

    ``contact_after_summary=True`` (tailored CVs, v14 hand-made header
    shape): `# Name` is prepended above the model's keyword tagline +
    headingless summary, and the contact renders as a hairline band
    (`---` / contact / `---`) inserted just before the first `##` section
    heading. Every fence is blank-line-guarded — `---` directly under a
    text line would parse as a setext H2 and turn the summary's last line
    into a heading."""
    name = (getattr(account, "name", "") or "").strip()
    if not name:
        return markdown
    body = _strip_leading_header(markdown, target_title)
    if not contact_after_summary:
        header = build_contact_header(account, target_title)
        return f"{header}\n{body}".rstrip() + "\n"
    out = f"# {name}\n\n{body}".rstrip() + "\n"
    contact = _contact_line(account)
    if not contact:
        return out
    band = f"\n---\n\n{contact}\n\n---\n"
    idx = out.find("\n## ")
    if idx == -1:
        # Degenerate body with no section headings: band goes at the end.
        return out.rstrip() + "\n" + band
    return out[:idx].rstrip() + "\n" + band + "\n" + out[idx + 1:]
