"""Number formats by locale, and the one date format."""

from datetime import date
from decimal import Decimal

import pytest

from year_wrap import cli
from year_wrap.text import (
    DEFAULT_LOCALE,
    LOCALES,
    MONTHS,
    abbreviate,
    abbreviate_toward,
    counted,
    detect,
    format_count,
    format_date,
    format_day_month,
    format_percent,
    format_share,
)
from year_wrap.values import Share

EN = LOCALES["en"]
DAY = date(2026, 5, 14)


@pytest.mark.parametrize(
    ("number", "expected"),
    [
        (0, "0"),
        (999, "999"),
        (1_000, "1k"),
        (4_416, "4.4k"),
        (9_949, "9.9k"),
        (10_000, "10k"),
        (103_849, "103.8k"),
        (103_850, "103.9k"),
        (999_949, "999.9k"),
        (999_950, "1M"),
        (25_200_000_000, "25.2B"),
        (1_234_500_000_000_000, "1,234.5T"),
    ],
)
def test_abbreviate_rounds_half_up_to_one_decimal(number: int, expected: str) -> None:
    assert abbreviate(number, EN) == expected


@pytest.mark.parametrize(
    ("code", "small", "thousands", "large", "huge"),
    [
        ("de", "999", "1,7 Tsd.", "270,9 Tsd.", "25,2 Mrd."),
        ("en", "999", "1.7k", "270.9k", "25.2B"),
        ("es", "999", "1,7 mil", "270,9 mil", "25,2 mil M"),
        ("fr", "999", "1,7 k", "270,9 k", "25,2 Md"),
        ("pl", "999", "1,7 tys.", "270,9 tys.", "25,2 mld"),
        ("uk", "999", "1,7 тис.", "270,9 тис.", "25,2 млрд"),
    ],
)
def test_numbers_by_locale(code: str, small: str, thousands: str, large: str, huge: str) -> None:
    locale = LOCALES[code]
    assert abbreviate(999, locale) == small
    assert abbreviate(1_678, locale) == thousands
    assert abbreviate(270_949, locale) == large
    assert abbreviate(25_200_000_000, locale) == huge


def test_grouping_starts_at_five_digits_where_the_locale_says_so() -> None:
    assert format_count(1234, LOCALES["es"]) == "1234"
    assert format_count(12345, LOCALES["es"]) == "12.345"
    assert format_count(12345, LOCALES["pl"]) == "12 345"
    assert format_count(1234567, LOCALES["uk"]) == "1 234 567"


def test_dates_have_one_format() -> None:
    assert format_date(DAY) == "May 14, 2026"
    assert format_day_month(DAY) == "May 14"
    assert len(set(MONTHS)) == 12


def test_every_locale_is_complete() -> None:
    assert list(LOCALES) == sorted(LOCALES)
    assert tuple(LOCALES) == cli.LOCALES
    assert DEFAULT_LOCALE in LOCALES
    for code, locale in LOCALES.items():
        assert locale.code == code
        assert locale.decimal != locale.group


def test_percent_and_share() -> None:
    assert format_percent(29, EN) == "2.9%"
    assert format_percent(30, LOCALES["uk"]) == "3,0%"
    assert format_percent(29, LOCALES["de"]) == "2,9 %"
    assert format_share(Share(Decimal(1), upper_bound=True), EN) == "< 1%"
    assert format_share(Share(Decimal("24.56")), EN) == "24.6%"
    assert format_share(Share(Decimal("24.56")), LOCALES["uk"]) == "24,6%"
    assert format_share(Share(Decimal("8.00")), LOCALES["fr"]) == "8 %"


@pytest.mark.parametrize(
    ("environment", "expected"),
    [
        ({}, "en"),
        ({"LANG": "C"}, "en"),
        ({"LANG": "POSIX"}, "en"),
        ({"LANG": "de_AT.UTF-8"}, "de"),
        ({"LANG": "en_AU.UTF-8"}, "en"),
        ({"LANG": "en_GB.UTF-8"}, "en"),
        ({"LANG": "en_US.UTF-8"}, "en"),
        ({"LANG": "ja_JP.UTF-8"}, "en"),
        ({"LANG": "uk_UA.UTF-8"}, "uk"),
        ({"LANG": "uk_UA.UTF-8", "LC_ALL": "fr_FR.UTF-8"}, "fr"),
        ({"LANG": "uk_UA.UTF-8", "LC_NUMERIC": "pl_PL"}, "pl"),
        # Dates do not follow the locale, so its time setting has no say.
        ({"LANG": "uk_UA.UTF-8", "LC_TIME": "pl_PL"}, "uk"),
        ({"LANG": "sr_RS@latin"}, "en"),
    ],
)
def test_detect(environment: dict[str, str], expected: str) -> None:
    assert detect(environment) == expected


def test_negative_numbers_keep_their_sign() -> None:
    assert abbreviate(-3, EN) == "-3"
    assert abbreviate(-3_456, EN) == "-3.5k"
    assert abbreviate(-12_345, EN) == "-12.3k"
    assert format_count(-1234567, LOCALES["uk"]) == "-1 234 567"


@pytest.mark.parametrize(
    ("number", "expected"),
    [(-2, "repos"), (-1, "repo"), (0, "repos"), (1, "repo"), (2, "repos"), (1_000, "repos")],
)
def test_a_count_of_one_takes_the_singular(number: int, expected: str) -> None:
    assert counted(number, "repo", "repos") == expected


def test_a_count_on_its_way_up_keeps_the_shape_of_the_final() -> None:
    # The unit of the final figure all the way, and always a decimal.
    assert abbreviate_toward(0, 174_600, EN) == "0.0k"
    assert abbreviate_toward(999, 174_600, EN) == "1.0k"
    assert abbreviate_toward(100_000, 174_600, EN) == "100.0k"
    assert abbreviate_toward(999_949, 1_200_000, EN) == "1.0M"
    german = LOCALES["de"]
    assert abbreviate_toward(4_500, 25_200_000, german) == f"0,0{german.compact[1]}"
    assert abbreviate_toward(-500, -3_456, EN) == "-0.5k"
    # The final figure is written as anywhere else, and small ones in full.
    assert abbreviate_toward(12_000, 12_000, EN) == abbreviate(12_000, EN) == "12k"
    assert abbreviate_toward(57, 902, EN) == "57"
    # It never gets shorter on the way.
    shapes = [len(abbreviate_toward(value, 174_600, EN)) for value in range(0, 174_600, 37)]
    assert shapes == sorted(shapes)
