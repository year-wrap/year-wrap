"""Formatting of the numbers and dates drawn on the card.

Only numbers are localized: digit grouping, the decimal mark, the percent sign
and the abbreviations of large numbers. Dates and the words on the card are in
English in every locale. The tables follow the Unicode CLDR conventions for each locale.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from year_wrap.values import Share

DEFAULT_LOCALE = "en"

MONTHS = (
    "Jan",
    "Feb",
    "Mar",
    "Apr",
    "May",
    "Jun",
    "Jul",
    "Aug",
    "Sep",
    "Oct",
    "Nov",
    "Dec",
)
WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
_UNITS = (10**3, 10**6, 10**9, 10**12)


@dataclass(frozen=True)
class Locale:
    """The number conventions of one locale."""

    code: str
    # Suffixes for thousands, millions, billions and trillions, with their
    # leading space where the locale writes one.
    compact: tuple[str, str, str, str]
    decimal: str
    group: str
    # 2 where a four-digit number is written without a separator (1234, 12 345).
    minimum_grouping: int
    percent: str


LOCALES: dict[str, Locale] = {
    locale.code: locale
    for locale in (
        Locale(
            code="de",
            compact=(" Tsd.", " Mio.", " Mrd.", " Bio."),
            decimal=",",
            group=".",
            minimum_grouping=1,
            percent=" %",
        ),
        Locale(
            code="en",
            compact=("k", "M", "B", "T"),
            decimal=".",
            group=",",
            minimum_grouping=1,
            percent="%",
        ),
        Locale(
            code="es",
            compact=(" mil", " M", " mil M", " B"),
            decimal=",",
            group=".",
            minimum_grouping=2,
            percent=" %",
        ),
        Locale(
            code="fr",
            compact=(" k", " M", " Md", " Bn"),
            decimal=",",
            group=" ",
            minimum_grouping=1,
            percent=" %",
        ),
        Locale(
            code="pl",
            compact=(" tys.", " mln", " mld", " bln"),
            decimal=",",
            group=" ",
            minimum_grouping=2,
            percent="%",
        ),
        Locale(
            code="uk",
            compact=(" тис.", " млн", " млрд", " трлн"),
            decimal=",",
            group=" ",
            minimum_grouping=1,
            percent="%",
        ),
    )
}


def detect(environment: Mapping[str, str]) -> str:
    """Pick a locale from the usual environment variables.

    ``LC_ALL``, ``LC_NUMERIC`` and ``LANG`` are read in that order, and the
    first one set decides. A language the tool has no table for, or no setting
    at all, gives the default.
    """
    for variable in ("LC_ALL", "LC_NUMERIC", "LANG"):
        if value := environment.get(variable):
            language = value.replace("-", "_").split(".")[0].split("@")[0].partition("_")[0].lower()
            return language if language in LOCALES else DEFAULT_LOCALE
    return DEFAULT_LOCALE


def format_count(number: int, locale: Locale) -> str:
    """Write a whole number in full, with the digit grouping of the locale."""
    if number < 0:
        return f"-{format_count(-number, locale)}"
    digits = str(number)
    if len(digits) < 3 + locale.minimum_grouping:
        return digits
    groups = []
    while digits:
        groups.append(digits[-3:])
        digits = digits[:-3]
    return locale.group.join(reversed(groups))


def abbreviate(number: int, locale: Locale) -> str:
    """Format a count for the card.

    The one rounding rule, used for every figure on every screen, so that a
    number looks the same wherever it appears: below 1,000 it is written in
    full. From there it is scaled to thousands, millions, billions or trillions
    and rounded half up to one decimal, which is left out when it is zero
    (``4.4k``, ``12k``). A value that rounds up to 1000 moves to the next unit
    (``1M``). The locale supplies the separators and the unit names.
    """
    if number < 0:
        return f"-{abbreviate(-number, locale)}"
    if number < _UNITS[0]:
        return str(number)
    for position, unit in enumerate(_UNITS):
        tenths = (number * 10 + unit // 2) // unit
        if tenths < 10_000 or position == len(_UNITS) - 1:
            whole = format_count(tenths // 10, locale)
            decimal = f"{locale.decimal}{tenths % 10}" if tenths % 10 else ""
            return f"{whole}{decimal}{locale.compact[position]}"
    raise AssertionError


def abbreviate_toward(number: int, final: int, locale: Locale) -> str:
    """Format a count on its way up to ``final``, in the shape ``final`` will have.

    A figure that counts up would change its shape as it goes: ``999`` gives
    way to the shorter ``1k``, and ``12.9k`` to ``13k``. It is written in the
    unit of the final figure all the way, with its decimal even when that is
    zero (``0.9k``, ``13.0k``), so that it only ever grows. The final figure
    itself is written as anywhere else.
    """
    if number == final or abs(final) < _UNITS[0]:
        return abbreviate(number, locale)
    if number < 0:
        return f"-{abbreviate_toward(-number, -final, locale)}"
    position = next(
        position
        for position, unit in enumerate(_UNITS)
        if (abs(final) * 10 + unit // 2) // unit < 10_000 or position == len(_UNITS) - 1
    )
    unit = _UNITS[position]
    tenths = (number * 10 + unit // 2) // unit
    whole = format_count(tenths // 10, locale)
    return f"{whole}{locale.decimal}{tenths % 10}{locale.compact[position]}"


def counted(number: int, singular: str, plural: str) -> str:
    """Pick the word that follows a count: the singular for one, else the plural."""
    return singular if abs(number) == 1 else plural


def format_date(day: date) -> str:
    """Format a date with the month as a word, so the order cannot be misread."""
    return f"{format_day_month(day)}, {day.year}"


def format_day_month(day: date) -> str:
    """Format a day and its month, for the label of a week under a chart."""
    return f"{MONTHS[day.month - 1]} {day.day}"


def format_percent(tenths: int, locale: Locale) -> str:
    """Format tenths of a percent with one decimal."""
    return f"{tenths // 10}{locale.decimal}{tenths % 10}{locale.percent}"


def format_share(share: Share, locale: Locale) -> str:
    """Format a share with at most one decimal. An upper bound keeps its sign."""
    tenths = int((share.percent * 10).quantize(Decimal(1), rounding=ROUND_HALF_UP))
    text = str(tenths // 10)
    if tenths % 10:
        text += f"{locale.decimal}{tenths % 10}"
    text += locale.percent
    return f"< {text}" if share.upper_bound else text
