"""Project locations and the rolling planning horizon.

Paths resolve from the package location, so commands work from any folder.
"""

from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
CONFIG = ROOT / "config"
WORKBOOK = ROOT / "Event_Tracker.xlsx"
HORIZON_YEARS = 3


def planning_years(today: date | None = None) -> tuple[int, ...]:
    """The current year and the next two: events are announced up to two years ahead."""
    year = (today or date.today()).year
    return tuple(range(year, year + HORIZON_YEARS))


def year_pattern(today: date | None = None) -> str:
    """Regex alternation matching any planning year, e.g. ``(?:2026|2027|2028)``."""
    return "(?:" + "|".join(str(year) for year in planning_years(today)) + ")"
