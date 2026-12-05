"""Date range rendering for undated roles (migration 0220)."""
from datetime import date

from app.services.career_render import _date_range


def test_full_range() -> None:
    assert _date_range(date(2020, 1, 1), None) == "Jan 2020 – Present"
    assert _date_range(date(2020, 1, 1), date(2022, 6, 1)) == "Jan 2020 – Jun 2022"


def test_undated_role_shows_only_the_end_or_nothing() -> None:
    assert _date_range(None, date(2022, 6, 1)) == "Jun 2022"
    assert _date_range(None, None) == ""
