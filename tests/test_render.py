"""The two cards and their animations."""

import dataclasses
import itertools
from collections.abc import Callable
from datetime import date
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from typing import Any

import pytest
from conftest import Build, make_photo
from make_fixtures import Grid
from PIL import Image, ImageChops, ImageDraw, ImageOps, ImageStat

from year_wrap import encode, paint, render
from year_wrap.errors import UsageError
from year_wrap.github import present as github_present
from year_wrap.github import reader as github_reader
from year_wrap.linkedin import aggregate, reader
from year_wrap.linkedin.aggregate import Options, Report
from year_wrap.linkedin.present import DEMOGRAPHIC_HEADINGS, present
from year_wrap.render import GROWTH, INTRO, PAGES, STATS, Card
from year_wrap.text import LOCALES, MONTHS

EDGE = 20
FOOTER_EDGE = 20
EVERYTHING = Options(
    cpm=Decimal("12.5"),
    demographics=True,
    description=(
        "A description that is far too long to fit on the two lines it is given, so "
        "that the end of it has to be cut off with an ellipsis rather than run over"
    ),
    photo=True,
    name="Wolfeschlegelsteinhausenbergerdorff Wolfeschlegelsteinhausenbergerdorff the Elder",
    topics=(
        "Engineering leadership",
        "Open source maintenance",
        "Developer productivity",
        "Python packaging",
    ),
)
DARK = render.THEMES["dark"]
MAX_GIF_BYTES = 5 * 1024 * 1024

type Save = Callable[[dict[str, Grid]], Path]


def make(report: Report, page: str, photo: Image.Image | None = None) -> Card:
    """Lay a LinkedIn report out as one screen."""
    return Card(present(report), page, photo)


def report_for(path: Path, options: Options = EVERYTHING) -> Report:
    return aggregate.build(reader.read(path), options)


def drawn_box(image: Image.Image) -> tuple[int, int, int, int]:
    """The box around everything that is not the ground of the card."""
    corner = image.getpixel((2, 2))
    assert corner in {theme.ground for theme in render.THEMES.values()}
    assert isinstance(corner, tuple)
    box = ImageChops.difference(image, Image.new("RGB", image.size, corner)).getbbox()
    assert box is not None
    return box


def assert_edges_clear(image: Image.Image) -> None:
    """Nothing may be drawn in the outer strip of the card.

    The strip is narrower at the bottom, where the footer sits low.
    """
    left, top, right, bottom = drawn_box(image)
    assert left >= EDGE and top >= EDGE
    assert right <= render.WIDTH - EDGE and bottom <= render.HEIGHT - FOOTER_EDGE


def gif_extensions(data: bytes) -> list[tuple[int, bytes]]:
    """Walk the GIF block structure and list (label, first sub-block) pairs."""
    assert data[:6] == b"GIF89a"
    flags = data[10]
    position = 13 + (3 * 2 ** ((flags & 7) + 1) if flags & 0x80 else 0)
    found = []

    def skip_sub_blocks(start: int) -> int:
        while data[start]:
            start += data[start] + 1
        return start + 1

    while data[position] != 0x3B:
        if data[position] == 0x21:
            label = data[position + 1]
            size = data[position + 2]
            found.append((label, data[position + 3 : position + 3 + size]))
            position = skip_sub_blocks(position + 2)
        else:
            assert data[position] == 0x2C
            local = data[position + 9]
            position += 10 + (3 * 2 ** ((local & 7) + 1) if local & 0x80 else 0)
            position = skip_sub_blocks(position + 1)
    return found


def cards(report: Report) -> list[Card]:
    photo = make_photo() if "photo" in report.blocks else None
    return [make(report, page, photo) for page in PAGES]


def test_cards_are_1080_by_1350(standard: Path) -> None:
    for card in cards(report_for(standard)):
        frame = card.frame()
        assert frame.size == (1080, 1350)
        assert frame.getpixel((2, 2)) == DARK.ground


def test_rendering_is_deterministic(standard: Path) -> None:
    assert encode.gif(cards(report_for(standard))) == encode.gif(cards(report_for(standard)))


def test_each_block_is_drawn_on_its_screens(standard: Path) -> None:
    report = report_for(standard)
    screens = dict(zip(PAGES, cards(report), strict=True))
    assert len({card.frame().tobytes() for card in screens.values()}) == 3

    def changes(card: Card, block: str) -> bool:
        blocks = tuple(kept for kept in report.blocks if kept != block)
        without = make(dataclasses.replace(report, blocks=blocks), card._page, make_photo())
        return without.frame().tobytes() != card.frame().tobytes()

    # The first screen has the photo, the name, the title and the counter only.
    where = {
        "description": {INTRO},
        "engagements": {GROWTH},
        "followers": {GROWTH},
        "impressions": {GROWTH, INTRO},
        "monthly-engagements": {GROWTH},
        "monthly-followers": {GROWTH},
        "name": {INTRO},
        "photo": {INTRO},
        "reached": {GROWTH},
        "topics": {GROWTH},
        # The footer is on every screen.
        "period": set(PAGES),
    }
    for block in report.blocks:
        expected = where.get(block, {STATS})
        for page, card in screens.items():
            assert changes(card, block) == (page in expected), (block, page)


def test_every_screen_ends_with_the_same_footer(standard: Path, worst_case: Path) -> None:
    for path in (standard, worst_case):
        footers = set()
        for card in cards(report_for(path)):
            frame = card.frame()
            # Nothing but the footer is drawn below the blocks.
            assert card.content_bottom <= card.bottom
            footer = frame.crop((0, card.bottom, render.WIDTH, render.HEIGHT))
            footers.add(footer.tobytes())
            # It sits low: closer to the bottom edge than the blocks are to the top.
            left, _, right, bottom = drawn_box(footer)
            assert render.HEIGHT - (card.bottom + bottom) < render._MARGIN
            assert abs((left + right) - render.WIDTH) <= 2
        assert len(footers) == 1


def test_no_credit_line(standard: Path) -> None:
    assert "credit" not in aggregate.BLOCKS
    assert not hasattr(render, "CREDIT")
    # Without the period, nothing at all is drawn below the blocks.
    report = aggregate.build(reader.read(standard), Options(hidden=frozenset({"period"})))
    for card in cards(report):
        assert card.bottom == render.HEIGHT - render._MARGIN
        assert drawn_box(card.frame())[3] <= card.bottom


@pytest.mark.parametrize("name", sorted(render.THEMES))
def test_themes(standard: Path, name: str) -> None:
    theme = render.THEMES[name]
    report = report_for(standard, dataclasses.replace(EVERYTHING, theme=name))
    for card in cards(report):
        frame = card.frame()
        assert frame.getpixel((2, 2)) == theme.ground
        assert_edges_clear(frame)
        colors = {color for _, color in frame.getcolors(maxcolors=1 << 24) or []}
        # The text color of the theme is on every screen, and the other
        # theme's ground on none.
        assert theme.text in colors
        other = next(other for key, other in render.THEMES.items() if key != name)
        assert other.ground not in colors


def test_theme_colors_keep_text_readable() -> None:
    def luminance(color: tuple[int, int, int]) -> float:
        parts = [value / 255 for value in color]
        linear = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in parts]
        return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]

    def contrast(first: tuple[int, int, int], second: tuple[int, int, int]) -> float:
        high, low = sorted((luminance(first), luminance(second)), reverse=True)
        return (high + 0.05) / (low + 0.05)

    assert sorted(render.THEMES) == ["dark", "light"]
    for theme in render.THEMES.values():
        for ground in (theme.ground, theme.surface):
            assert contrast(theme.text, ground) >= 7
            assert contrast(theme.muted, ground) >= 4.5
            assert contrast(theme.accent, ground) >= 3
        # The panels can be told from the ground.
        assert theme.surface != theme.ground


def test_worst_case_fits(worst_case: Path) -> None:
    for card in cards(report_for(worst_case)):
        assert card.content_bottom <= card.bottom
        assert_edges_clear(card.frame())


@pytest.mark.parametrize("code", sorted(LOCALES))
def test_worst_case_fits_in_every_locale(worst_case: Path, code: str) -> None:
    report = report_for(worst_case, dataclasses.replace(EVERYTHING, locale=code))
    for card in cards(report):
        assert card.content_bottom <= card.bottom
        for moment in (0.0, 0.5, 1.0):
            assert_edges_clear(card.frame(moment))


def test_figures_that_are_too_wide_are_set_smaller() -> None:
    wide = ["999,9 млрд", "25,2 млрд"]
    assert render._fitting(wide, 176, 800, 936).size < 176
    assert render._fitting(["270.9k"], 176, 800, 936).size == 176
    fitted = render._fitting(wide, 56, 700, 200)
    assert all(fitted.getlength(text) <= 200 for text in wide)


# The blocks of one screen do not affect another (see
# test_each_block_is_drawn_on_its_screens), so each screen is tried on its own.
@pytest.mark.parametrize(
    ("page", "optional"),
    [
        (INTRO, ("description", "impressions", "name", "photo")),
        (
            GROWTH,
            (
                "engagements",
                "followers",
                "monthly-engagements",
                "impressions",
                "monthly-followers",
                "reached",
                "topics",
            ),
        ),
        (
            STATS,
            (
                "ad-value",
                "best-day",
                "daily-average",
                "demographics",
                "engagement-rate",
                "monthly-impressions",
                "top-posts",
                "weekday-impressions",
            ),
        ),
    ],
)
def test_every_combination_of_optional_blocks_fits(
    worst_case: Path, page: str, optional: tuple[str, ...]
) -> None:
    export = reader.read(worst_case)
    for size in range(len(optional) + 1):
        for hidden in itertools.combinations(optional, size):
            options = dataclasses.replace(EVERYTHING, hidden=frozenset(hidden))
            card = make(aggregate.build(export, options), page, make_photo())
            assert card.content_bottom <= card.bottom, hidden


def test_hidden_blocks_leave_no_placeholder(standard: Path) -> None:
    export = reader.read(standard)
    hidden = frozenset({"best-day", "daily-average", "engagement-rate"})
    full = make(aggregate.build(export, Options()), STATS)
    reduced = make(aggregate.build(export, Options(hidden=hidden)), STATS)
    assert len(reduced._blocks) == len(full._blocks) - 1
    tops = reduced._positions
    heights = [block.height + (reduced._flex if block.flex else 0) for block in reduced._blocks]
    gaps = [
        later - (top + height) for top, height, later in zip(tops, heights, tops[1:], strict=False)
    ]
    assert all(0 < gap <= render._GAP_MAX for gap in gaps)


def test_tiles_and_panels_reflow(standard: Path) -> None:
    export = reader.read(standard)

    def counts(hidden: set[str]) -> tuple[int, int, int, int]:
        report = aggregate.build(export, Options(hidden=frozenset(hidden)))
        for card in cards(report):
            assert_edges_clear(card.frame())
        review = present(report)
        return len(review.totals), len(review.overview), len(review.tiles), len(review.charts)

    assert counts(set()) == (3, 2, 3, 2)
    assert counts({"followers", "best-day"}) == (2, 2, 2, 2)
    assert counts({"engagements", "followers", "monthly-impressions"}) == (1, 2, 3, 1)
    monthly = {"monthly-engagements", "monthly-followers", "monthly-impressions"}
    figures = {"best-day", "daily-average", "engagement-rate"}
    assert counts(monthly | figures | {"weekday-impressions"}) == (3, 0, 0, 0)


def area(totals: list[int], shown: int, marks: tuple[int, ...] = ()) -> Image.Image:
    """Draw a curve on its own, in a box from (100, 200) to (500, 400)."""
    image = Image.new("RGB", (600, 600), DARK.ground)
    render._area(
        image,
        (100, 200, 500, 400),
        totals,
        shown,
        DARK.accent,
        DARK.accent_deep,
        DARK.line,
        DARK.ground,
        marks=marks,
    )
    return image


def test_curve_gets_its_circles_once_they_are_shown() -> None:
    totals = [index * index for index in range(1, 41)]
    plain = area(totals, 40)
    marked = area(totals, 40, (9, 19, 29, 39))
    assert plain.tobytes() != marked.tobytes()
    # A month that the curve has not reached yet has no circle.
    assert area(totals, 15, (9, 19, 29, 39)).tobytes() == area(totals, 15, (9,)).tobytes()
    # A circle is hollow: the ground shows in the middle of it, on the curve.
    x = 100 + round(400 * 19 / 39)
    y = 400 - round(200 * totals[19] / totals[-1])
    assert marked.getpixel((x, y)) == DARK.ground
    assert plain.getpixel((x, y)) != DARK.ground
    left, top, right, bottom = drawn_box(marked)
    assert left >= 90 and top >= 190 and right <= 510 and bottom <= 410


def test_curve_is_smooth_and_passes_through_its_knots() -> None:
    knots = [(0.0, 0.0), (7.0, 10.0), (14.0, 12.0), (21.0, 40.0)]
    days = [step / 4 for step in range(85)]
    values = render._smooth(knots, days)
    # Through every knot, never falling, and with no step between two points
    # larger than the steepest stretch between knots allows.
    for day, value in knots:
        assert values[int(day * 4)] == pytest.approx(value)
    assert values == sorted(values)
    steepest = max(later - earlier for earlier, later in itertools.pairwise(values))
    assert steepest < 2 * (40.0 - 12.0) / 7 / 4 * 1.6
    assert render._smooth([(0.0, 5.0)], [0.0, 1.0]) == [5.0, 5.0]
    # A flat stretch stays flat: the curve does not overshoot its knots.
    flat = render._smooth([(0.0, 0.0), (1.0, 5.0), (2.0, 5.0), (3.0, 9.0)], [1.0, 1.5, 2.0])
    assert flat == pytest.approx([5.0, 5.0, 5.0])


def test_curve_has_no_steps() -> None:
    # A daily series that jumps every tenth day would draw as a staircase.
    totals = list(itertools.accumulate(50 if day % 10 == 0 else 0 for day in range(120)))
    image = area(totals, 120)
    line = [
        min(y for y in range(190, 411) if image.getpixel((x, y)) != DARK.ground)
        for x in range(110, 491)
    ]
    # The top of the drawing never drops, and never jumps by more than a few
    # pixels from one column to the next.
    rises = [earlier - later for earlier, later in itertools.pairwise(line)]
    assert min(rises) >= -1
    assert max(rises) <= 4
    # The line is anti-aliased: there are blends of its color and the ground.
    colors = {color for _, color in image.getcolors(maxcolors=1 << 24) or []}
    assert len(colors) > 20


def test_long_period_is_scaled_by_month(standard: Path, worst_case: Path) -> None:
    # A calendar year: twelve months, a circle at the end of each.
    year = make(report_for(standard), GROWTH)
    assert [label for _, _, label in year._scale()] == list(MONTHS)
    assert year._scale()[:2] == [(0, 30, "Jan"), (31, 58, "Feb")]
    assert year._marks() == [30, 58, 89, 119, 150, 180, 211, 242, 272, 303, 333, 364]

    # A window that starts two days before the year: the stub of December of
    # the year before is left out, the cut-short last December kept.
    offset = make(report_for(worst_case), GROWTH)
    assert [label for _, _, label in offset._scale()] == list(MONTHS)
    assert offset._scale()[0][0] == 2
    assert offset._marks()[-1] == 364

    ukrainian = report_for(worst_case, dataclasses.replace(EVERYTHING, locale="uk"))
    assert make(ukrainian, GROWTH)._scale() == offset._scale()


def test_every_month_is_named_under_the_curve(
    standard: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    hidden = frozenset({"monthly-engagements", "monthly-followers"})
    card = make(report_for(standard, Options(hidden=hidden)), GROWTH)
    drawn: list[str] = []

    def record(_draw: object, _position: object, text: str, **_style: object) -> None:
        drawn.append(text)

    monkeypatch.setattr(render, "_text", record)
    card.frame()
    assert [text for text in drawn if text in MONTHS] == list(MONTHS)


def test_short_period_is_scaled_by_week(standard: Path) -> None:
    options = Options(period_from=date(2026, 3, 1), period_to=date(2026, 5, 20))
    report = aggregate.build(reader.read(standard), options)
    assert report.bucket_kind == "week"
    card = make(report, GROWTH)
    labels = [label for _, _, label in card._scale()]
    # 1 March 2026 is a Sunday: that one-day week is left out.
    assert labels[0] == "Mar 2"
    assert set(labels) <= {bucket.label for bucket in report.buckets}
    assert_edges_clear(card.frame())


def test_only_the_tallest_bar_has_the_full_accent(standard: Path) -> None:
    hidden = frozenset({"monthly-impressions"})
    review = present(report_for(standard, Options(hidden=hidden)))
    card = Card(review, STATS)
    top = card._positions[1] + 60
    bars = card.frame().crop((0, top, render.WIDTH, top + card._flex))
    row = [bars.getpixel((x, bars.height - 30)) for x in range(render.WIDTH)]
    runs = [color for color, _ in itertools.groupby(row)]
    assert runs.count(DARK.accent) == 1
    assert runs.count(DARK.quiet) == 6
    values = review.charts[0].values
    fills = [color for color in runs if color in (DARK.accent, DARK.quiet)]
    assert fills.index(DARK.accent) == values.index(max(values))


def test_every_chart_is_drawn_in_the_one_chart_color(standard: Path) -> None:
    for name, theme in render.THEMES.items():
        report = report_for(standard, dataclasses.replace(EVERYTHING, theme=name))
        allowed = {theme.accent, theme.accent_deep, theme.ground, theme.surface, theme.line}
        allowed |= {theme.text, theme.muted, theme.quiet}
        for page in (GROWTH, STATS):
            frame = make(report, page).frame()
            counts = frame.getcolors(maxcolors=1 << 24) or []
            # Every large area of flat color is one of the theme's colors:
            # no chart has a color of its own.
            large = {color for count, color in counts if count > 4000}
            assert large <= allowed, (name, page, large - allowed)
            assert theme.accent in large


def test_area_chart_stays_in_its_box() -> None:
    for totals, shown in (([1, 3, 6, 10], 4), ([1, 3, 6, 10], 2), ([5], 1), ([0, 0, 0], 3)):
        left, top, right, bottom = drawn_box(area(totals, shown))
        # The line and its end point reach a few pixels past the box, no more.
        assert left >= 90 and top >= 190 and right <= 510 and bottom <= 410


def test_cumulative_curve_ends_on_the_total(standard: Path) -> None:
    report = report_for(standard)
    curve = present(report).curve
    assert curve is not None and curve.totals[-1] == report.impressions
    assert list(curve.totals) == sorted(curve.totals)
    # It is drawn day by day: one day at the start, every day at the end.
    card = make(report, GROWTH)
    shown = [card._revealed(index / 48) for index in range(49)]
    assert (shown[0], shown[-1]) == (1, len(report.daily))
    assert shown == sorted(shown)


def test_weekday_impressions_add_up(standard: Path) -> None:
    report = report_for(standard)
    assert sum(report.weekday_impressions) == report.impressions
    mondays = sum(day[1] for day in report.daily if day[0].weekday() == 0)
    assert report.weekday_impressions[0] == mondays


@pytest.mark.parametrize("theme", sorted(render.THEMES))
def test_margins_are_the_same_on_every_screen(standard: Path, theme: str) -> None:
    export = reader.read(standard)
    contributions = github_reader.read(standard.with_name("github.json"))
    photo = make_photo()
    screens = []
    for topics in ((), ("Python", "Security")):
        for demographics in (False, True):
            options = Options(
                demographics=demographics,
                description="One line",
                name="Jane",
                photo=True,
                theme=theme,
                topics=topics,
            )
            screens += [make(aggregate.build(export, options), page, photo) for page in PAGES]
        github = github_present.Options(photo=True, theme=theme, topics=topics)
        screens += [
            Card(github_present.build(contributions, github), page, photo) for page in PAGES
        ]
    for card in screens:
        blocks = card.frame().crop((0, 0, render.WIDTH, card.bottom + 20))
        left, top, right, bottom = drawn_box(blocks)
        assert top == render._MARGIN
        # A list ends on a line of text, whose letters may stop a little higher.
        if card.page == INTRO:
            # The counter stands a quarter down the room under the description.
            counter = card._positions[-1]
            above = counter - (card._positions[-2] + card._height(card._blocks[-2]))
            assert abs(3 * above - (card.bottom - card.content_bottom)) <= 3
        else:
            assert card.content_bottom == card.bottom
            assert card.bottom - 10 <= bottom <= card.bottom
        # The large figure of the intro is centered by its advance, not its ink.
        assert abs((left + right) - render.WIDTH) <= 12
        if card.page != INTRO:
            assert abs(left - render._MARGIN) <= 3
            ends = [
                top + card._height(block)
                for top, block in zip(card._positions, card._blocks, strict=True)
            ]
            gaps = [later - end for end, later in zip(ends[:-1], card._positions[1:], strict=True)]
            # A few pixels more, where the room does not divide evenly.
            assert all(render._GAP <= gap <= render._GAP + 8 for gap in gaps)


def test_intro_without_a_photo_is_in_the_middle(standard: Path) -> None:
    card = make(report_for(standard, Options(name="Jane Example")), INTRO)
    above = card._positions[0] - render._MARGIN
    assert above > 0
    assert abs(above - (card.bottom - card.content_bottom)) <= 1


def test_photo_is_drawn_as_a_circle(standard: Path) -> None:
    report = aggregate.build(reader.read(standard), Options(photo=True))
    with_photo = make(report, INTRO, make_photo()).frame()
    # Another photo changes the pixels of the photo and nothing else.
    other = make(report, INTRO, ImageChops.invert(make_photo())).frame()
    drawn = ImageChops.difference(with_photo, other).getbbox()
    assert drawn is not None
    left, top, right, bottom = drawn
    # Centered, and as wide as it is tall.
    assert abs((left + right) - render.WIDTH) <= 2
    assert abs((right - left) - (bottom - top)) <= 2
    # The corners of its bounding box are outside the circle, so they stay ground.
    assert with_photo.getpixel((left + 4, top + 4)) == DARK.ground
    # Without a photo file there is no photo block, whatever the report says.
    assert len(make(report, INTRO)._blocks) == len(make(report, INTRO, make_photo())._blocks) - 1


def test_description_wraps_to_two_lines_and_is_cut_after_that() -> None:
    font = paint.font(28, 500)
    assert render.wrap("Short line", font, 936, 2) == ["Short line"]
    lines = render.wrap("Many words that go on and on " * 12, font, 936, 2)
    assert len(lines) == 2
    assert lines[1].endswith(render.ELLIPSIS)
    assert all(font.getlength(line) <= 936 for line in lines)
    # A single word wider than the line is cut too, not left to overflow.
    assert font.getlength(render.wrap("W" * 200, font, 936, 2)[0]) <= 936


def test_topics_wrap_to_two_lines_and_no_further(standard: Path) -> None:
    assert render.topic_rows(("Python", "Open source")) == [["Python", "Open source"]]
    assert len(render.topic_rows(EVERYTHING.topics)) == 2
    too_many = tuple(f"A FAIRLY WIDE TOPIC NO {number}" for number in range(6))
    with pytest.raises(UsageError, match="two lines"):
        render.topic_rows(too_many)
    report = aggregate.build(reader.read(standard), Options(topics=too_many))
    with pytest.raises(UsageError):
        make(report, GROWTH)
    # The topics are on the second screen only, so the others still lay out.
    make(report, INTRO)
    make(report, STATS)


def test_topics_appear_one_after_another(standard: Path) -> None:
    options = Options(topics=("Security", "GRC", "Mentoring"))
    report = aggregate.build(reader.read(standard), options)
    card = make(report, GROWTH)
    blocks = tuple(block for block in report.blocks if block != "topics")
    without = make(dataclasses.replace(report, blocks=blocks), GROWTH)
    assert len(card._blocks) == len(without._blocks) + 1
    top = card._positions[-1] + 38
    chips = [
        drawn_box(card.frame(moment).crop((0, top, render.WIDTH, card.content_bottom)))[2]
        for moment in (0.25, 0.35, 0.45)
    ]
    assert chips == sorted(chips) and len(set(chips)) == 3
    assert_edges_clear(card.frame())


def test_only_the_footer(standard: Path) -> None:
    hidden = frozenset(aggregate.BLOCKS) - {"period"}
    for card in cards(aggregate.build(reader.read(standard), Options(hidden=hidden))):
        assert_edges_clear(card.frame())


def test_week_buckets_and_single_day(build: Build) -> None:
    export = reader.read(build(days=92))
    one_day = Options(period_from=date(2026, 1, 5), period_to=date(2026, 1, 5))
    for options in (EVERYTHING, one_day):
        for card in cards(aggregate.build(export, options)):
            assert_edges_clear(card.frame())


def test_days_without_impressions(save_grids: Save) -> None:
    rows: Grid = [[date(2026, 1, day), 0, 0] for day in range(1, 11)]
    path = save_grids({"ENGAGEMENT": [["Date", "Impressions", "Engagements"], *rows]})
    for card in cards(aggregate.build(reader.read(path), Options())):
        assert_edges_clear(card.frame())
        assert_edges_clear(card.frame(0.5))


def test_negative_days_draw_inside_the_card(save_grids: Save) -> None:
    header: list[object] = ["Date", "Impressions", "Engagements"]
    rows: Grid = [[date(2026, 1, day), 100, -50 if day < 6 else 20] for day in range(1, 11)]
    report = aggregate.build(reader.read(save_grids({"ENGAGEMENT": [header, *rows]})), Options())
    assert report.engagements < 0
    for card in cards(report):
        for moment in (0.0, 0.3, 0.6, 1.0):
            assert_edges_clear(card.frame(moment))


def test_demographics_heading_says_what_the_sheet_describes(standard: Path) -> None:
    report = report_for(standard)
    assert report.demographics_kind == "content"
    frames = {
        kind: make(dataclasses.replace(report, demographics_kind=kind), STATS).frame().tobytes()
        for kind in (None, "audience", "content")
    }
    assert len(set(frames.values())) == 3
    assert set(DEMOGRAPHIC_HEADINGS) == set(frames)


def test_fit_truncates_with_an_ellipsis() -> None:
    font = paint.font(24)
    long = "A very long value that cannot possibly fit in the room it is given"
    fitted = render.fit(long, font, 200)
    assert fitted.endswith(render.ELLIPSIS)
    assert font.getlength(fitted) <= 200
    assert render.fit("Short", font, 200) == "Short"


@pytest.mark.parametrize("fixture", ["standard", "worst_case"])
def test_gif_plays_every_screen(fixture: str, request: pytest.FixtureRequest) -> None:
    screens = cards(report_for(request.getfixturevalue(fixture)))
    data = encode.gif(screens)
    assert len(data) <= MAX_GIF_BYTES

    image = Image.open(BytesIO(data))
    assert image.size == (1080, 1350)
    assert image.info["loop"] == 0
    frames = []
    for index in range(getattr(image, "n_frames", 1)):
        image.seek(index)
        frames.append((image.info["duration"], image.convert("RGB")))

    def shows(frame: Image.Image, card: Card) -> bool:
        """Whether the frame is the finished card, within palette rounding."""
        difference = ImageChops.difference(frame, card.frame())
        # The photo, the chart colors and their blends share one palette
        # of 256, so the frames are compared on average, not pixel by pixel.
        return max(ImageStat.Stat(difference).mean) <= 1.5

    # One frame is held for each screen, in order. The file opens on the first,
    # finished, and its numbers count up at the end of the loop.
    held = [index for index, (duration, _) in enumerate(frames) if duration >= 2000]
    assert len(held) == len(screens) == 3
    assert held[0] == 0
    assert held[-1] < len(frames) - 1
    for position, index in enumerate(held):
        for other, card in enumerate(screens):
            assert shows(frames[index][1], card) == (other == position), (position, other)

    # Each screen moves for about two seconds. Frames that repeat the held
    # one are merged into it by the encoder, so the bounds are on the total.
    step = encode.MOTION_FRAMES * encode.FRAME_MS
    assert 1500 <= step <= 2500
    assert sum(duration for duration, _ in frames) == len(screens) * step + sum(
        encode.HOLD_MS.values()
    )

    # Only frame timing and the loop marker: no comment, no other application data.
    extensions = gif_extensions(data)
    assert {label for label, _ in extensions} <= {0xF9, 0xFF}
    assert [body for label, body in extensions if label == 0xFF] == [b"NETSCAPE2.0"]


@pytest.mark.parametrize("page", PAGES)
def test_animation_starts_from_zero_and_ends_on_the_card(standard: Path, page: str) -> None:
    card = make(report_for(standard), page)
    assert card.frame(0.0).tobytes() != card.frame(1.0).tobytes()
    assert card.frame(1.0).tobytes() == card.frame().tobytes()
    for moment in (0.0, 0.3, 0.7):
        assert_edges_clear(card.frame(moment))


def test_a_counting_figure_keeps_its_width_as_digits_change() -> None:
    font = paint.font(208, 800)
    widths = {render._steady_width(f"{tenths // 10}.{tenths % 10}k", font) for tenths in range(100)}
    assert len(widths) == 1
    # The final figure is drawn about the middle, narrow digits or not.
    for text in ("1.1k", "111", "103.8k", "7"):
        placed, width = render._steady_layout(text, font)
        boxes = [font.getbbox(letter, anchor=anchor) for letter, _, anchor in placed]
        first = min(x + box[0] for (_, x, _), box in zip(placed, boxes, strict=True))
        last = max(x + box[2] for (_, x, _), box in zip(placed, boxes, strict=True))
        assert abs((first + last) / 2 + render._steady_shift(text, font) - width / 2) < 0.01


def test_intro_is_laid_out_alike_whatever_the_text_and_the_source(standard: Path) -> None:
    linkedin = report_for(standard, dataclasses.replace(EVERYTHING, description="One line"))
    github = github_present.build(
        github_reader.read(standard.with_name("github.json")),
        github_present.Options(
            description="Two lines of text " * 8, hidden=frozenset({"workplace"}), photo=True
        ),
    )
    without = report_for(standard, dataclasses.replace(EVERYTHING, description=None))
    photo = make_photo()
    layouts = {
        (tuple(card._positions), tuple(block.height for block in card._blocks))
        for card in (
            make(linkedin, INTRO, photo),
            make(without, INTRO, photo),
            Card(github, INTRO, photo),
        )
    }
    assert len(layouts) == 1


def test_a_workplace_adds_one_line_under_the_name(standard: Path) -> None:
    contributions = github_reader.read(standard.with_name("github.json"))
    photo = make_photo()
    plain, placed = (
        Card(
            github_present.build(
                contributions, github_present.Options(hidden=frozenset(hidden), photo=True)
            ),
            INTRO,
            photo,
        )
        for hidden in ({"workplace"}, set())
    )
    assert plain.frame().tobytes() != placed.frame().tobytes()
    grown = [
        after.height - before.height
        for before, after in zip(plain._blocks, placed._blocks, strict=True)
    ]
    assert grown == [0, render._WORKPLACE_PITCH, 0, 0]
    assert_edges_clear(placed.frame())


@pytest.mark.parametrize("theme", sorted(render.THEMES))
def test_gif_keeps_the_colors_of_the_theme(standard: Path, theme: str) -> None:
    report = report_for(standard, dataclasses.replace(EVERYTHING, theme=theme))
    screens = cards(report)
    image = Image.open(BytesIO(encode.gif(screens)))
    colors = render.THEMES[theme]
    # The file opens on the intro at rest, whose photo competes for its colors.
    shown, drawn = image.convert("RGB"), screens[0].frame()
    assert shown.getpixel((2, 2)) == colors.ground
    # Below the photo, every pixel of the text is close to what was drawn.
    box = screens[0].photo_box
    assert box is not None
    below = (0, box[3] + 20, render.WIDTH, render.HEIGHT)
    difference = ImageChops.difference(shown.crop(below), drawn.crop(below))
    assert max(high for _, high in difference.getextrema()) <= 32  # type: ignore[misc]


def test_letters_are_spaced_evenly() -> None:
    # Set letter by letter to whole pixels, the same pair would drift apart.
    for size in (20, 24, 28):
        font = paint.font(size)
        assert abs(font.getlength("n" * 40) - 40 * font.getlength("n")) < 0.01
        assert abs(font.getlength("n") * 208 / size - paint.font(208).getlength("n")) < 12


def test_shapes_have_smooth_corners() -> None:
    image = Image.new("RGB", (80, 60), (0, 0, 0))
    draw = ImageDraw.Draw(image)
    paint.panel(draw, (10, 10, 69, 49), fill=(255, 255, 255), radius=12)
    levels = {red for _, (red, _, _) in image.getcolors() or []}  # type: ignore[misc]
    assert len(levels) > 6
    assert image.getbbox() == (10, 10, 70, 50)
    # The same from every side.
    assert image.tobytes() == ImageOps.mirror(image).tobytes() == ImageOps.flip(image).tobytes()


def test_top_posts_separators_are_centered_and_in_one_line(
    standard: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    texts: list[tuple[float, float, str, float]] = []
    discs: list[tuple[int, int, int]] = []
    draw_text, draw_disc = paint.text, paint.disc

    def text(
        draw: ImageDraw.ImageDraw, position: tuple[float, float], text: str, **style: Any
    ) -> None:
        if style.get("anchor") == "ls":
            texts.append((position[1], position[0], text, style["font"].getlength(text)))
        draw_text(draw, position, text, **style)

    def disc(draw: ImageDraw.ImageDraw, left: int, top: int, radius: int, fill: Any) -> None:
        discs.append((top + radius, left + radius, radius))
        draw_disc(draw, left, top, radius, fill)

    monkeypatch.setattr(render, "_text", text)
    monkeypatch.setattr(render, "_disc", disc)
    card = make(report_for(standard), STATS)

    def dots(moment: float) -> list[tuple[int, float, float]]:
        """Each dot of the top posts: where it is, and the texts on either side."""
        texts.clear()
        discs.clear()
        card.frame(moment)
        found = []
        for baseline in sorted({line for line, _, text, _ in texts if text == " engagements"}):
            row = sorted(entry[1:] for entry in texts if entry[0] == baseline)
            units = [index for index, (_, text, _) in enumerate(row) if text == " impressions"]
            assert len(units) == 1
            before, value = row[units[0]], row[units[0] + 1]
            (center,) = [x for y, x, _ in discs if 0 < baseline - y < 24]
            found.append((center, before[0] + before[2], value[0]))
        return found

    final = dots(1.0)
    assert len(final) == aggregate.MAX_POSTS
    for center, before, after in final:
        assert abs(center - (before + after) / 2) <= 0.5
    # The dots stand in one line down the rows, and so do the texts beside them.
    assert len({center for center, _, _ in final}) == 1
    assert len({round(before, 3) for _, before, _ in final}) == 1
    assert len({round(after, 3) for _, _, after in final}) == 1
    # The values differ in width, which is what could push a dot off the middle.
    widths = {width for _, _, text, width in texts if text.strip().isdigit()}
    assert len(widths) > 1
    # A dot stays where it is while the figures count up.
    for moment in (0.0, 0.4, 0.8):
        assert [center for center, _, _ in dots(moment)] == [center for center, _, _ in final]
