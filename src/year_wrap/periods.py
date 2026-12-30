"""Division of a period into months or weeks, for any source."""

from collections.abc import Sequence
from datetime import date

from year_wrap.review import Division
from year_wrap.text import MONTHS, format_day_month

# A period longer than this is divided into calendar months, else into weeks.
MONTHLY_ABOVE_DAYS = 92


def divide(dates: Sequence[date]) -> tuple[str, list[tuple[Division, list[int]]]]:
    """Divide consecutive ``dates`` into calendar months or weeks.

    Returns the kind of division ("month" or "week") and, for each division,
    the positions in ``dates`` of its days. A division cut short by either end
    of the period is kept, so the divisions add up to the whole.
    """
    monthly = len(dates) > MONTHLY_ABOVE_DAYS
    grouped: dict[tuple[int, int], list[int]] = {}
    for position, day in enumerate(dates):
        key = (day.year, day.month) if monthly else day.isocalendar()[:2]
        grouped.setdefault(key, []).append(position)
    divisions = []
    for positions in grouped.values():
        first, last = dates[positions[0]], dates[positions[-1]]
        label = MONTHS[first.month - 1] if monthly else format_day_month(first)
        divisions.append((Division(end=last, label=label, start=first), positions))
    return ("month" if monthly else "week"), divisions
