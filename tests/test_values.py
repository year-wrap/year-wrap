"""Parsing of single cells and formatting of numbers."""

from datetime import date, datetime
from decimal import Decimal

import pytest

from year_wrap.values import DateOrder, NumericDate, Share, parse_count, parse_date, parse_share


@pytest.mark.parametrize(
    ("cell", "expected"),
    [
        (" 12 ", 12),
        ("1 234", 1234),
        ("1,234", 1234),
        ("1,234,567", 1234567),
        ("12", 12),
        ("12.0", 12),
        ("1\u00a0234", 1234),
        (0, 0),
        (12, 12),
        (12.0, 12),
    ],
)
def test_count_accepts(cell: object, expected: int) -> None:
    assert parse_count(cell) == expected


@pytest.mark.parametrize("cell", ["", "-3", "1,23", "12.5", "abc", -1, 1.5, None, True])
def test_count_rejects(cell: object) -> None:
    assert parse_count(cell) is None


@pytest.mark.parametrize(
    ("cell", "expected"),
    [
        ("2%", Share(Decimal(2))),
        ("2,5 %", Share(Decimal("2.5"))),
        ("< 1%", Share(Decimal(1), upper_bound=True)),
        ("<1%", Share(Decimal(1), upper_bound=True)),
        (0.25, Share(Decimal("25.00"))),
        (1, Share(Decimal(100))),
        (12, Share(Decimal(12))),
    ],
)
def test_share_accepts(cell: object, expected: Share) -> None:
    assert parse_share(cell) == expected


@pytest.mark.parametrize("cell", ["", "150%", "abc", -0.1, None, True])
def test_share_rejects(cell: object) -> None:
    assert parse_share(cell) is None


@pytest.mark.parametrize(
    ("cell", "expected"),
    [
        ("2026-03-04", date(2026, 3, 4)),
        ("3/4/2026", NumericDate(3, 4, 2026)),
        ("4 Mar 2026", date(2026, 3, 4)),
        ("March 4, 2026", date(2026, 3, 4)),
        (date(2026, 3, 4), date(2026, 3, 4)),
        (datetime(2026, 3, 4, 0, 0), date(2026, 3, 4)),
    ],
)
def test_date_accepts(cell: object, expected: object) -> None:
    assert parse_date(cell) == expected


@pytest.mark.parametrize("cell", ["", "2026-13-01", "3/4/26", "Smarch 4, 2026", 45000, None])
def test_date_rejects(cell: object) -> None:
    assert parse_date(cell) is None


def test_numeric_date_resolves_by_order() -> None:
    raw = NumericDate(3, 4, 2026)
    assert raw.resolve(DateOrder.DAY_FIRST) == date(2026, 4, 3)
    assert raw.resolve(DateOrder.MONTH_FIRST) == date(2026, 3, 4)
    assert NumericDate(13, 4, 2026).resolve(DateOrder.MONTH_FIRST) is None


@pytest.mark.parametrize(
    ("cell", "expected"), [("-3", -3), ("\N{MINUS SIGN}1,234", -1234), (-7, -7), ("5", 5)]
)
def test_signed_count(cell: object, expected: int) -> None:
    assert parse_count(cell, signed=True) == expected
    if expected < 0:
        assert parse_count(cell) is None
