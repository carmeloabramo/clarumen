"""Typed accessor for coach-related platform config values."""
from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.models.platform import PlatformConfig


@dataclass
class CoachConfig:
    max_chars_per_message: int
    max_turns_per_session: int
    auto_synthesis: bool = False


def get_coach_config(db: Session) -> CoachConfig:
    row = db.get(PlatformConfig, 1)
    return CoachConfig(
        max_chars_per_message=(row.coach_max_chars_per_message if row else 0) or 4000,
        max_turns_per_session=(row.coach_max_turns_per_session if row else 0) or 50,
        auto_synthesis=bool(getattr(row, "coach_auto_synthesis", False)) if row else False,
    )
