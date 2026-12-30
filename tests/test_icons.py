"""The icons the tool draws itself."""

import re
from pathlib import Path

import pytest
from PIL import ImageChops

from year_wrap import icons


@pytest.mark.parametrize("name", icons.NAMES)
def test_icon_is_drawn_inside_its_box(name: str) -> None:
    mask = icons.mask(name, 32)
    assert mask.mode == "L"
    assert mask.size == (32, 32)
    drawn = mask.point(lambda level: 255 if level > 40 else 0).getbbox()
    assert drawn is not None
    left, top, right, bottom = drawn
    # Large enough to read, and clear of the edge so no stroke is cut off.
    assert right - left >= 16 and bottom - top >= 12
    assert left >= 1 and top >= 1 and right <= 31 and bottom <= 31
    edge = [*mask.crop((0, 0, 32, 1)).tobytes(), *mask.crop((0, 31, 32, 32)).tobytes()]
    assert max(edge) < 40


def test_icons_differ_and_are_listed_in_order() -> None:
    assert list(icons.NAMES) == sorted(icons.NAMES)
    masks = [icons.mask(name, 32) for name in icons.NAMES]
    for index, first in enumerate(masks):
        for second in masks[index + 1 :]:
            assert ImageChops.difference(first, second).getbbox() is not None


def test_paths_are_traced_by_the_svg_rules() -> None:
    # A square in absolute and relative commands, closed.
    square = [(2.0, 2.0), (6.0, 2.0), (6.0, 6.0), (2.0, 6.0), (2.0, 2.0)]
    assert icons.trace("M2 2H6V6L2 6Z") == [square]
    assert icons.trace("m2 2h4v4l-4 0z") == [square]
    # Half a circle ends where it says, and bulges to the side of its sweep.
    (up,), (down,) = icons.trace("M2 5a3 3 0 0 1 6 0"), icons.trace("M2 5a3 3 0 0 0 6 0")
    assert up[-1] == pytest.approx((8, 5)) and down[-1] == pytest.approx((8, 5))
    assert min(y for _, y in up) == pytest.approx(2)
    assert max(y for _, y in down) == pytest.approx(8)
    # The larger of the two arcs of one circle.
    (line,) = icons.trace("M5 2a3 3 0 1 1-3 3")
    assert line[-1] == pytest.approx((2, 5))
    assert max(x for x, _ in line) == pytest.approx(8, abs=0.05)
    # A curve passes through the middle its control points give.
    (curve,) = icons.trace("M0 0Q4 8 8 0")
    assert curve[len(curve) // 2] == pytest.approx((4, 4))
    # Two moves are two strokes.
    assert len(icons.trace("M1 1h2M5 5h2")) == 2


def test_every_icon_on_a_card_exists() -> None:
    source = Path(icons.__file__).parent
    for module in ("github/present.py", "linkedin/present.py"):
        text = (source / module).read_text(encoding="utf-8")
        used = set(re.findall(r'(?:Tile|Chart|Curve|Shares)\(\s*"([a-z-]+)"', text))
        used |= set(re.findall(r'icon="([a-z-]+)"', text))
        assert used and used <= set(icons.NAMES)
