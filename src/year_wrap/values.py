"""Parsing of single cell values: counts, shares and dates."""

import math
import re
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from enum import Enum

MAX_COUNT = 10**12

_COUNT_GROUPED = re.compile(r"\d{1,3}(?:[,\u00a0\u202f ']\d{3})+")
_COUNT_PLAIN = re.compile(r"\d+(?:\.0+)?")
_DATE_ISO = re.compile(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})")
_DATE_NAMED_DAY_FIRST = re.compile(r"(\d{1,2})\s+([A-Za-z]{3,9})\.?,?\s+(\d{4})")
_DATE_NAMED_MONTH_FIRST = re.compile(r"([A-Za-z]{3,9})\.?\s+(\d{1,2}),?\s+(\d{4})")
_DATE_NUMERIC = re.compile(r"(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})")
_SHARE = re.compile(r"(<)?\s*(\d+(?:[.,]\d+)?)\s*(%)?")
_TIME_SUFFIX = re.compile(r"[ T]0?0:00(?::00)?$")

_MONTHS = (
    "january",
    "february",
    "march",
    "april",
    "may",
    "june",
    "july",
    "august",
    "september",
    "october",
    "november",
    "december",
)


class DateOrder(Enum):
    """Field order of a numeric text date."""

    DAY_FIRST = "day-first"
    MONTH_FIRST = "month-first"


@dataclass(frozen=True)
class NumericDate:
    """A text date such as ``3/4/2026`` whose field order is not yet known."""

    first: int
    second: int
    year: int

    def resolve(self, order: DateOrder) -> date | None:
        """Return the date under ``order``, or None when that is not a date."""
        day, month = (
            (self.first, self.second) if order is DateOrder.DAY_FIRST else (self.second, self.first)
        )
        return _make_date(self.year, month, day)


@dataclass(frozen=True)
class Share:
    """A share of the audience, in percent.

    ``upper_bound`` marks a value written as ``< 1%``: the share is known only
    to be below ``percent``.
    """

    percent: Decimal
    upper_bound: bool = False


def parse_count(cell: object, *, signed: bool = False) -> int | None:
    """Parse a whole number, which may be stored as text.

    A negative number is accepted only with ``signed``. LinkedIn reports one
    for a day on which more reactions were withdrawn than given.
    """
    number: int
    if isinstance(cell, bool):
        return None
    if isinstance(cell, int):
        number = cell
    elif isinstance(cell, float):
        if not math.isfinite(cell) or cell != int(cell):
            return None
        number = int(cell)
    elif isinstance(cell, str):
        text = cell.strip()
        negative = text[:1] in ("-", "\N{MINUS SIGN}")
        if negative:
            text = text[1:].lstrip()
        if _COUNT_GROUPED.fullmatch(text):
            number = int(re.sub(r"\D", "", text))
        elif _COUNT_PLAIN.fullmatch(text):
            number = int(text.split(".")[0])
        else:
            return None
        if negative:
            number = -number
    else:
        return None
    lowest = -MAX_COUNT if signed else 0
    return number if lowest <= number <= MAX_COUNT else None


def parse_share(cell: object) -> Share | None:
    """Parse a share: ``2%``, ``< 1%``, or a fraction such as ``0.02``."""
    if isinstance(cell, bool):
        return None
    if isinstance(cell, int | float):
        if not math.isfinite(cell):
            return None
        return _share_from_number(Decimal(str(cell)), has_sign=False, upper_bound=False)
    if isinstance(cell, str):
        match = _SHARE.fullmatch(cell.strip())
        if not match:
            return None
        try:
            number = Decimal(match.group(2).replace(",", "."))
        except InvalidOperation:
            return None
        return _share_from_number(
            number, has_sign=match.group(3) is not None, upper_bound=match.group(1) is not None
        )
    return None


def _share_from_number(number: Decimal, *, has_sign: bool, upper_bound: bool) -> Share | None:
    # Without a percent sign, a value up to 1 is a fraction of the whole.
    percent = number if has_sign or number > 1 else number * 100
    if not 0 <= percent <= 100:
        return None
    return Share(percent=percent, upper_bound=upper_bound)


def parse_date(cell: object) -> date | NumericDate | None:
    """Parse a date cell or a text date.

    A numeric text date with a four-digit year last comes back as a
    ``NumericDate``, to be resolved once the field order of the file is known.
    """
    if isinstance(cell, datetime):
        return cell.date()
    if isinstance(cell, date):
        return cell
    if not isinstance(cell, str):
        return None
    text = _TIME_SUFFIX.sub("", cell.strip())

    if match := _DATE_ISO.fullmatch(text):
        return _make_date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
    if match := _DATE_NUMERIC.fullmatch(text):
        return NumericDate(int(match.group(1)), int(match.group(2)), int(match.group(3)))
    if match := _DATE_NAMED_MONTH_FIRST.fullmatch(text):
        month = _month_number(match.group(1))
        return _make_date(int(match.group(3)), month, int(match.group(2))) if month else None
    if match := _DATE_NAMED_DAY_FIRST.fullmatch(text):
        month = _month_number(match.group(2))
        return _make_date(int(match.group(3)), month, int(match.group(1))) if month else None
    return None


def _make_date(year: int, month: int, day: int) -> date | None:
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _month_number(name: str) -> int | None:
    wanted = name.casefold()
    for number, month in enumerate(_MONTHS, start=1):
        if wanted == month or wanted == month[:3] or (wanted == "sept" and number == 9):
            return number
    return None
