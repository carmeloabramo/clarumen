"""Guards for the vendored IBM Plex faces that back the plex_ledger template.

Debian bookworm (the image base) has no fonts-ibm-plex package, so the five
weights plex_ledger's CSS uses are committed under backend/fonts/ibm-plex/
and registered by the Dockerfile. If those files or the Dockerfile wiring go
missing, plex_ledger silently degrades to the fallback faces with no test
failure — these pins make that loud. All checks are file/text level, no
WeasyPrint or fontTools needed.
"""

from __future__ import annotations

from pathlib import Path

_BACKEND = Path(__file__).resolve().parents[2]
_FONT_DIR = _BACKEND / "fonts" / "ibm-plex"
_DOCKERFILE = _BACKEND / "Dockerfile"

# The weights plex_ledger.css actually references (Sans 400/600/700, Mono
# 400/500). Adding a weight to the CSS means adding the file here.
_EXPECTED = {
    "IBMPlexSans-Regular.ttf",
    "IBMPlexSans-SemiBold.ttf",
    "IBMPlexSans-Bold.ttf",
    "IBMPlexMono-Regular.ttf",
    "IBMPlexMono-Medium.ttf",
}


def test_expected_ttfs_present_and_valid() -> None:
    present = {p.name for p in _FONT_DIR.glob("*.ttf")}
    assert _EXPECTED <= present, f"missing vendored faces: {_EXPECTED - present}"
    # sfnt magic: TrueType outlines are 0x00010000 (a stray text/HTML error
    # page saved as .ttf would fail here).
    for name in _EXPECTED:
        head = (_FONT_DIR / name).read_bytes()[:4]
        assert head == b"\x00\x01\x00\x00", f"{name} is not a TrueType file (got {head!r})"


def test_ofl_license_vendored() -> None:
    """OFL-1.1 requires the licence travel with the fonts."""
    text = (_FONT_DIR / "LICENSE.txt").read_text(encoding="utf-8")
    assert "SIL Open Font License" in text


def test_dockerfile_registers_the_fonts() -> None:
    df = _DOCKERFILE.read_text(encoding="utf-8")
    assert "fonts/ibm-plex" in df, "Dockerfile no longer COPYs the vendored IBM Plex faces"
    assert "fc-cache" in df, "Dockerfile no longer rebuilds the font cache"
    assert "fontconfig" in df, "fontconfig (provides fc-cache) dropped from apt install"
