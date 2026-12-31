"""What a year in review shows, whatever it was made from.

A source (LinkedIn, GitHub) reads its own data and fills in a ``Review``. The
renderer draws a ``Review`` and knows nothing of the source. Whatever a review
leaves out is not drawn, and the rest closes up.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date

from year_wrap.text import Locale

# A period of at least this many days is a year in review.
YEAR_DAYS = 360
# Days of an earlier year a review may start with and still be named after the
# year it ends in. An export of the past 365 days rarely starts on 1 January.
STRAY_DAYS = 31


@dataclass(frozen=True)
class Tile:
    """One figure with its label and icon."""

    icon: str
    label: str
    # A count, or tenths of a percent when ``percent`` is set.
    value: int
    percent: bool = False
    # The same figure a period earlier. Its change is drawn in place of the icon.
    previous: int | None = None


@dataclass(frozen=True)
class Curve:
    """A figure that adds up over the period, drawn as a cumulative curve."""

    icon: str
    label: str
    # The running total after each day of the period.
    totals: tuple[int, ...]


@dataclass(frozen=True)
class Division:
    """One month or week of the period. ``start`` and ``end`` are inclusive."""

    end: date
    label: str
    start: date


@dataclass(frozen=True)
class Chart:
    """A figure per division of the period, drawn as bars."""

    icon: str
    title: str
    # One value for each division, in order, or for each of ``labels``.
    values: tuple[int, ...]
    # What the bars stand for, when that is not the divisions of the period.
    labels: tuple[str, ...] = ()


@dataclass(frozen=True)
class Estimate:
    """A derived amount with the note that says how it was worked out."""

    amount: int
    caption: str
    icon: str
    note: str
    # Written before the amount, such as a currency code.
    unit: str


@dataclass(frozen=True)
class Ranked:
    """One row of a ranking: what it is, then its figures."""

    # Each figure with the word that follows it, such as " impressions".
    figures: tuple[tuple[int, str], ...]
    lead: str


@dataclass(frozen=True)
class Ranking:
    """A short numbered list, best first."""

    icon: str
    rows: tuple[Ranked, ...]
    title: str


@dataclass(frozen=True)
class Shares:
    """Parts of a whole, largest first, drawn as a bar each."""

    icon: str
    # Each part with its share, in tenths of a percent.
    rows: tuple[tuple[str, int], ...]
    title: str


@dataclass(frozen=True)
class Table:
    """A short table of label, value and share, already formatted."""

    icon: str
    rows: tuple[tuple[str, str, str], ...]
    title: str


@dataclass(frozen=True)
class Review:
    """Everything the three screens are drawn from."""

    # The name in the footer: "LinkedIn 2026 Year In Review".
    brand: str
    bucket_kind: str
    # Bars, on the third screen.
    charts: tuple[Chart, ...]
    # The figure that counts up on the first screen.
    counter: Tile | None
    # The running total of the headline figure, on the second screen.
    curve: Curve | None
    # Running totals of other figures, side by side on the second screen, or
    # on the third.
    curves: tuple[Curve, ...]
    # Every day of the period, in order.
    dates: tuple[date, ...]
    description: str | None
    divisions: tuple[Division, ...]
    estimate: Estimate | None
    footer: bool
    locale: Locale
    name: str | None
    # Bars, on the second screen.
    overview: tuple[Chart, ...]
    # Whether a photo was supplied. The pixels travel separately.
    photo: bool
    ranking: Ranking | None
    # Drawn under the figures of the second screen, or on the third.
    shares: Shares | None
    # Whether ``curves`` and ``shares`` are drawn on the third screen.
    side_last: bool
    # What was asked for and could not be drawn: block and reason.
    skipped: tuple[tuple[str, str], ...]
    # The machine-readable record of the review.
    summary: Mapping[str, object]
    table: Table | None
    theme: str
    # Figures in a row, on the third screen.
    tiles: tuple[Tile, ...]
    # Figures in a row, on the second screen.
    totals: tuple[Tile, ...]
    topics: tuple[str, ...]
    warnings: tuple[str, ...]
    # Where the person works, under the name on the first screen.
    workplace: str | None

    @property
    def period(self) -> tuple[date, date]:
        """First and last day of the review."""
        return self.dates[0], self.dates[-1]

    @property
    def title(self) -> str:
        """The title in the footer of every screen."""
        kind = "Year In Review" if len(self.dates) >= YEAR_DAYS else "In Review"
        return f"{self.brand} {self.years} {kind}"

    @property
    def years(self) -> str:
        """The year the review is named after, or the two it spans."""
        last = self.dates[-1].year
        stray = sum(day.year != last for day in self.dates)
        return f"{self.dates[0].year}\N{EN DASH}{last}" if stray > STRAY_DAYS else str(last)
