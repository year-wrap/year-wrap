"""Drawing of the three cards: intro, growth and stats.

``Card.frame(1.0)`` is the finished card. Lower values give the frames of the
animation, in which numbers count up and the chart draws in.
"""

import itertools
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, replace

from PIL import Image, ImageDraw

from year_wrap import icons
from year_wrap.paint import Color, Font
from year_wrap.paint import disc as _disc
from year_wrap.paint import font as _font
from year_wrap.paint import panel as _panel
from year_wrap.paint import text as _text
from year_wrap.review import Chart, Curve, Ranking, Review, Shares, Table, Tile
from year_wrap.text import (
    abbreviate,
    abbreviate_toward,
    format_percent,
)

# Text is set in three weights: 500 for reading, 700 for figures and headings,
# 800 for the headline figure. Lists are set in 24 pixels, headings and the
# labels of charts and tiles in 20.
HEIGHT = 1350
WIDTH = 1080

DEFAULT_THEME = "dark"


@dataclass(frozen=True)
class Theme:
    """The colors of a card."""

    accent: Color
    # The fill under a curve drawn in the accent color.
    accent_deep: Color
    ground: Color
    line: Color
    muted: Color
    # The bars beside the tallest one.
    quiet: Color
    # Panels and tiles, a step away from the ground.
    surface: Color
    text: Color


# The grounds are close to the card colors of LinkedIn's dark and light
# modes, so that a posted animation sits flush in the feed.
THEMES = {
    "dark": Theme(
        accent=(28, 184, 88),
        accent_deep=(24, 72, 46),
        ground=(27, 31, 35),
        line=(62, 68, 74),
        muted=(166, 172, 178),
        quiet=(33, 124, 71),
        surface=(39, 44, 49),
        text=(244, 245, 246),
    ),
    "light": Theme(
        accent=(16, 142, 62),
        accent_deep=(204, 234, 214),
        ground=(255, 255, 255),
        line=(214, 212, 206),
        muted=(96, 98, 100),
        quiet=(118, 187, 141),
        surface=(243, 242, 238),
        text=(25, 25, 25),
    ),
}

# The main colors a card can be drawn in: the accent on the dark ground, then
# on the light one, where it is deeper to stand out as well.
COLORS = {
    "blue": {"dark": (56, 139, 253), "light": (9, 105, 218)},
    "green": {"dark": THEMES["dark"].accent, "light": THEMES["light"].accent},
    "orange": {"dark": (240, 136, 62), "light": (188, 76, 0)},
    "pink": {"dark": (247, 120, 186), "light": (191, 57, 137)},
    "purple": {"dark": (163, 113, 247), "light": (130, 80, 223)},
    "teal": {"dark": (45, 200, 180), "light": (13, 132, 120)},
}
DEFAULT_COLOR = "green"
# The least contrast a main color may have with the ground, as WCAG counts
# it: below this, figures drawn in it are hard to read.
MIN_CONTRAST = 3.0
# How much of the main color is in the fill under a curve and in the bars
# beside the tallest one; the rest is the ground.
_TINTS = {"dark": (0.26, 0.6), "light": (0.2, 0.58)}

DESCRIPTION_LINES = 2
ELLIPSIS = "\N{HORIZONTAL ELLIPSIS}"
GROWTH = "growth"
INTRO = "intro"
STATS = "stats"
# The screens, in the order they are shown.
PAGES = (INTRO, GROWTH, STATS)
# Where the tool is found, written in the footer after the title. It is drawn
# as text and never requested: the one address the source may hold.
SITE = "https://year-wrap.github.io"

# The margin around a curve inside which its line and circles may reach.
_AREA_PAD = 10
# The parts of a bar chart panel other than its bars: padding, heading, labels.
_BAR_PANEL = 92
_BARS_COMFORT = 100
# All the room the bars of a screen may take.
_BARS_ALL = 780
# The bars of a chart on a screen that has a curve.
_BARS_BESIDE = 120
_BARS_MAX = 190
_BARS_MIN = 70
# A chart on its own may grow taller than one of several.
_BARS_SOLO = 300
_BREAKDOWN_GAP = 16
_BREAKDOWN_HEADING = 30
# From this many percent up, a change is written as a multiple.
_CHANGE_AS_MULTIPLE = 1000
_CHART_PEAK = 34
# The room above a curve in its panel, for the heading and the figure.
_CURVE_TOP = 62
_DESCRIPTION_PITCH = 38
# The footer sits closer to the edge than the blocks do.
_FOOTER_MARGIN = 28
# The capitals of the footer.
_FOOTER_HEIGHT = 16
# The gap between blocks on every screen but the intro.
_GAP = 44
# The widest gap on the intro, which has no chart to fill it.
_GAP_INTRO = 130
_GAP_MAX = 72
_GAP_MIN = 20
_GAP_NAME = 28
_GAP_TIGHT = 26
_HEADING_ICON = 24
_LOOSE_MAX = 20
_MARGIN = 24
# Curves are drawn this many times too large and scaled down.
_OVERSAMPLE = 3
_PANEL_PADDING = 26
_PANEL_RADIUS = 22
_PHOTO = 360
_PHOTO_RING = 8
_INNER = WIDTH - 2 * _MARGIN
# The blocks of an intro with a photo, a name and a counter.
_INTRO_BLOCKS = 4
# The most curves that stand side by side in one row.
_CURVES_BESIDE = 3
# The height of the curves that stand side by side.
_SIDE_CURVE = 96
_SIDE_LABEL = 16
_SMALLEST_FIGURE = 24
_SMALLEST_LABEL = 16
# A curve passes through its running total every this many days.
_SMOOTH_DAYS = 7
# Figures are measured at this many steps of their count-up.
# The share of the motion a section waits for the one above it, and the most
# that the last section of a screen waits.
_STAGGER = 0.15
_STAGGER_MOST = 0.4
_STEPS = 80
_TILE_GAP = 20
_TILE_HEIGHT = 104
_TILE_ICON = 30
# More tiles than this are set in two rows.
_TILES_PER_ROW = 5
# From the baseline of the name down to that of the workplace.
_WORKPLACE_PITCH = 48

type Painter = Callable[[ImageDraw.ImageDraw, int, float], None]


@dataclass(frozen=True)
class _Block:
    height: int
    paint: Painter
    # A block with a chart takes the room the other blocks leave, on top of
    # ``height``. In order: the least it can do with, what it keeps before the
    # gaps between blocks are tightened, what it takes before the rows of lists
    # are spread, and the most it takes.
    flex: tuple[int, int, int, int] | None = None
    # Rows of a list, which are spread to fill a screen.
    rows: int = 0
    # The room for a chart is a multiple of this.
    unit: int = 1


def _ease(progress: float) -> float:
    return 1 - (1 - progress) ** 3


def _local(moment: float, start: float, end: float) -> float:
    return min(1.0, max(0.0, (moment - start) / (end - start)))


def _staggered(moment: float, index: int, count: int) -> float:
    """The moment of one section of a screen whose sections start in turn.

    The sections move from the top down, each a little after the one above, so
    that the eye can follow them. They overlap: one that waited for the last
    to finish would have to hurry. All of them are finished at the end.
    """
    if count < 2:
        return moment
    wait = min(_STAGGER, _STAGGER_MOST / (count - 1))
    return _local(moment, wait * index, 1 - wait * (count - 1 - index))


def _counted(final: int, moment: float, start: float, end: float) -> int:
    if moment >= end:
        return final
    return int(final * _ease(_local(moment, start, end)))


def _steady_layout(text: str, font: Font) -> tuple[list[tuple[str, float, str]], float]:
    """Place ``text`` with every digit in a cell as wide as the widest digit.

    Returns each letter with its position and anchor, and the whole width.
    """
    cell = max(font.getlength(digit) for digit in "0123456789")
    placed = []
    left = 0.0
    for letter in text:
        if letter.isdigit():
            placed.append((letter, left + cell / 2, "ms"))
            left += cell
        else:
            placed.append((letter, left, "ls"))
            left += font.getlength(letter)
    return placed, left


def _steady_width(text: str, font: Font) -> float:
    return _steady_layout(text, font)[1]


def _steady_shift(text: str, font: Font) -> float:
    """How far to move ``text`` so that what is drawn of it is centered.

    A narrow digit leaves its cell partly empty, so the ink of a figure can sit
    off the middle of its cells.
    """
    placed, width = _steady_layout(text, font)
    boxes = [font.getbbox(letter, anchor=anchor) for letter, _, anchor in placed]
    first = min(x + box[0] for (_, x, _), box in zip(placed, boxes, strict=True))
    last = max(x + box[2] for (_, x, _), box in zip(placed, boxes, strict=True))
    return width / 2 - (first + last) / 2


def _steady(
    draw: ImageDraw.ImageDraw,
    center: float,
    baseline: int,
    text: str,
    font: Font,
    fill: Color,
) -> None:
    """Draw a counting figure about ``center``, every digit equally wide.

    Digits differ in width, so a figure drawn as one string shifts sideways
    each time a digit changes. In equal cells it moves only when it gains a
    character.
    """
    placed, width = _steady_layout(text, font)
    for letter, x, anchor in placed:
        _text(draw, (center - width / 2 + x, baseline), letter, anchor=anchor, fill=fill, font=font)


def fit(text: str, font: Font, width: float) -> str:
    """Shorten ``text`` with an ellipsis until it is at most ``width`` wide."""
    if font.getlength(text) <= width:
        return text
    kept = text
    while kept and font.getlength(kept.rstrip() + ELLIPSIS) > width:
        kept = kept[:-1]
    return kept.rstrip() + ELLIPSIS


def _run(
    draw: ImageDraw.ImageDraw,
    right: float,
    baseline: int,
    parts: list[tuple[str, Font, Color]],
) -> None:
    """Draw ``parts`` on one baseline, ending at ``right``."""
    position = right - sum(font.getlength(text) for text, font, _ in parts)
    for text, font, color in parts:
        _text(draw, (position, baseline), text, anchor="ls", fill=color, font=font)
        position += font.getlength(text)


def wrap(text: str, font: Font, width: float, lines: int) -> list[str]:
    """Break ``text`` at spaces into at most ``lines`` lines of ``width``.

    What does not fit in the last line is cut off with an ellipsis.
    """
    wrapped: list[str] = []
    words = text.split()
    while words and len(wrapped) < lines:
        if len(wrapped) == lines - 1:
            wrapped.append(fit(" ".join(words), font, width))
            break
        taken = 1
        while taken < len(words) and font.getlength(" ".join(words[: taken + 1])) <= width:
            taken += 1
        wrapped.append(fit(" ".join(words[:taken]), font, width))
        words = words[taken:]
    return wrapped


def _round_photo(photo: Image.Image) -> Image.Image:
    """Scale the photo to the card and cut it to a circle with a smooth edge."""
    scaled = photo.convert("RGB").resize((_PHOTO, _PHOTO), Image.Resampling.LANCZOS)
    # The mask is drawn four times too large, then scaled down, to smooth it.
    mask = Image.new("L", (_PHOTO * 4, _PHOTO * 4), 0)
    ImageDraw.Draw(mask).ellipse([0, 0, _PHOTO * 4 - 1, _PHOTO * 4 - 1], fill=255)
    scaled.putalpha(mask.resize((_PHOTO, _PHOTO), Image.Resampling.LANCZOS))
    return scaled


def _smooth(knots: Sequence[tuple[float, float]], at: Sequence[float]) -> list[float]:
    """Interpolate smoothly through ``knots`` and return the values at ``at``.

    A monotone cubic is used (Fritsch and Carlson), so the curve passes through
    every knot and never rises where the knots fall, nor overshoots them.
    """
    xs = [x for x, _ in knots]
    ys = [y for _, y in knots]
    if len(knots) == 1:
        return [ys[0] for _ in at]
    widths = [later - earlier for earlier, later in itertools.pairwise(xs)]
    slopes = [
        (later - earlier) / width
        for (earlier, later), width in zip(itertools.pairwise(ys), widths, strict=True)
    ]
    tangents = [slopes[0]]
    for index in range(1, len(slopes)):
        before, after = slopes[index - 1], slopes[index]
        if before * after <= 0:
            tangents.append(0.0)
        else:
            first = 2 * widths[index] + widths[index - 1]
            second = widths[index] + 2 * widths[index - 1]
            tangents.append((first + second) / (first / before + second / after))
    tangents.append(slopes[-1])

    values = []
    segment = 0
    for x in at:
        while segment < len(widths) - 1 and x > xs[segment + 1]:
            segment += 1
        width = widths[segment]
        t = min(max((x - xs[segment]) / width, 0.0), 1.0)
        values.append(
            (2 * t**3 - 3 * t**2 + 1) * ys[segment]
            + (t**3 - 2 * t**2 + t) * width * tangents[segment]
            + (-2 * t**3 + 3 * t**2) * ys[segment + 1]
            + (t**3 - t**2) * width * tangents[segment + 1]
        )
    return values


def _area(
    image: Image.Image,
    box: tuple[int, int, int, int],
    totals: Sequence[int],
    shown: int,
    color: Color,
    fill: Color,
    rule: Color,
    ground: Color,
    *,
    marks: Sequence[int] = (),
    weight: int = 4,
) -> None:
    """Draw the first ``shown`` days of a cumulative curve, filled underneath.

    The curve runs from the left edge of ``box`` to the right, and reaches the
    top of it on the last day. It is smoothed: it passes through the running
    total of every seventh day, of every marked day and of the last day, and
    runs evenly between them. ``marks`` are the days, counted from zero, that
    get a circle once they are shown. ``rule`` is the color of the line the
    curve stands on, and ``ground`` the color behind it, which also fills the
    circles. ``weight`` is the width of the line.

    The chart is drawn several times too large and scaled down, so that its
    line has no steps.
    """
    left, top, right, bottom = box
    last = totals[-1]
    days = len(totals)
    span = max(days - 1, 1)
    scale = _OVERSAMPLE
    layer = Image.new(
        "RGB",
        ((right - left + 2 * _AREA_PAD) * scale, (bottom - top + 2 * _AREA_PAD) * scale),
        ground,
    )
    draw = ImageDraw.Draw(layer)

    def across(day: float) -> float:
        return (_AREA_PAD + (right - left) * day / span) * scale

    def up(total: float) -> float:
        # A running total can dip below zero or rise above its last value when
        # a day is negative. The curve stays in its box.
        share = min(max(total, 0), last) / last if last > 0 else 0
        return (_AREA_PAD + (bottom - top) * (1 - share)) * scale

    floor = up(0)
    draw.line([(across(0), floor), (across(span), floor)], fill=rule, width=2 * scale)

    chosen = sorted({*range(0, days, _SMOOTH_DAYS), *marks, days - 1})
    knots = [(float(day), float(totals[day])) for day in chosen if 0 <= day < days]
    # Two points a day keep the curve round at any size it is drawn at.
    steps = [step / 2 for step in range(2 * (shown - 1) + 1)]
    points = [
        (across(day), up(total)) for day, total in zip(steps, _smooth(knots, steps), strict=True)
    ]
    if len(points) == 1:
        # A period of one day has no curve, only its point.
        points.append((points[0][0] + scale, points[0][1]))
    draw.polygon([(points[0][0], floor), *points, (points[-1][0], floor)], fill=fill)
    draw.line(points, fill=color, joint="curve", width=weight * scale)

    def circle(day: float, total: float, radius: float, paint: Color) -> None:
        x, y, reach = across(day), up(total), radius * scale
        draw.ellipse([x - reach, y - reach, x + reach, y + reach], fill=paint)

    for mark in marks:
        if mark < shown:
            circle(mark, totals[mark], weight + 5, color)
            circle(mark, totals[mark], weight + 1, ground)
    circle(shown - 1, _smooth(knots, [shown - 1.0])[0], weight + 3, color)

    smaller = layer.resize((layer.width // scale, layer.height // scale), Image.Resampling.LANCZOS)
    image.paste(smaller, (left - _AREA_PAD, top - _AREA_PAD))


def _icon(
    draw: ImageDraw.ImageDraw, name: str, left: float, top: float, size: int, color: Color
) -> None:
    draw.bitmap((round(left), round(top)), icons.mask(name, size), fill=color)


def _heading(
    draw: ImageDraw.ImageDraw, left: int, top: int, icon: str, title: str, theme: Theme
) -> None:
    """Draw the heading of a section: its icon, then its title."""
    _icon(draw, icon, left, top + 1, _HEADING_ICON, theme.accent)
    _text(
        draw,
        (left + _HEADING_ICON + 10, top + 20),
        title,
        anchor="ls",
        fill=theme.muted,
        font=_font(20, 700),
    )


def _fitting(texts: Iterable[str], size: int, weight: int, width: float) -> Font:
    """Return the largest font, from ``size`` down, in which every text fits.

    A figure that counts up is measured at every step, so its size is the same
    in every frame.
    """
    candidates = set(texts)
    while size > _SMALLEST_FIGURE and any(
        _font(size, weight).getlength(text) > width for text in candidates
    ):
        size -= 4
    return _font(size, weight)


def colored(theme: str, color: str) -> Theme:
    """The colors of ``theme`` with ``color`` as the main one.

    ``color`` is the name of one of ``COLORS`` or a hex code such as
    ``#8250df``. A ``ValueError`` says why a color cannot be used.
    """
    base = THEMES[theme]
    if color == DEFAULT_COLOR:
        return base
    if color in COLORS:
        accent = COLORS[color][theme]
    else:
        digits = color.removeprefix("#")
        if len(digits) != 6 or any(digit not in "0123456789abcdefABCDEF" for digit in digits):
            raise ValueError("the color is not a known name or a hex code such as #8250df")
        accent = (int(digits[0:2], 16), int(digits[2:4], 16), int(digits[4:6], 16))
        if _contrast(accent, base.ground) < MIN_CONTRAST:
            raise ValueError(f"the color is too close to the background of the {theme} theme")
    deep, quiet = _TINTS[theme]
    return replace(
        base,
        accent=accent,
        accent_deep=_mixed(base.ground, accent, deep),
        quiet=_mixed(base.ground, accent, quiet),
    )


def _mixed(ground: Color, color: Color, share: float) -> Color:
    red, green, blue = (
        round(low + (high - low) * share) for low, high in zip(ground, color, strict=True)
    )
    return red, green, blue


def _contrast(one: Color, other: Color) -> float:
    """The contrast ratio of two colors, from 1 (the same) to 21."""

    def luminance(color: Color) -> float:
        parts = [
            part / 12.92 if part <= 0.04045 else ((part + 0.055) / 1.055) ** 2.4
            for part in (value / 255 for value in color)
        ]
        return 0.2126 * parts[0] + 0.7152 * parts[1] + 0.0722 * parts[2]

    lighter, darker = sorted((luminance(one), luminance(other)), reverse=True)
    return (lighter + 0.05) / (darker + 0.05)


def change(value: int, previous: int | None) -> str | None:
    """How ``value`` compares with ``previous``: a change in percent with its sign.

    A rise of ten times or more is written as a multiple. Nothing is said
    without an earlier figure, or when it was zero.
    """
    if not previous or previous < 0:
        return None
    percent = round((value - previous) * 100 / previous)
    if percent >= _CHANGE_AS_MULTIPLE:
        return f"{round(value / previous)}\N{MULTIPLICATION SIGN}"
    return f"\N{MINUS SIGN}{-percent}%" if percent < 0 else f"+{percent}%"


def _moments() -> list[float]:
    """The moments at which a figure can be drawn: every frame, and the end."""
    return [index / _STEPS for index in range(_STEPS + 1)]


class Card:
    """The layout of one screen of a review, ready to be drawn at any moment.

    A review is drawn as three screens, shown one after the other. The intro
    screen carries the photo, the name, the description and the figure that
    counts up. The growth screen carries the course of the period: the
    cumulative curve, the totals and bars per month. The stats screen carries everything
    else. Every screen ends with the same footer: the title of the review.
    """

    def __init__(self, review: Review, page: str, photo: Image.Image | None = None) -> None:
        if page not in PAGES:
            raise ValueError(page)
        self._theme = colored(review.theme, review.color)
        self._page = page
        self._photo = _round_photo(photo) if photo is not None else None
        self._review = review
        # The room given to the chart of the block that has one.
        self._flex = 0
        # What is added to the height of every row of a list.
        self._loose = 0
        self._blocks = self._build()
        self._positions = self._place()

    @property
    def page(self) -> str:
        """Which screen this is."""
        return self._page

    @property
    def theme(self) -> Theme:
        """The colors the card is drawn in."""
        return self._theme

    @property
    def photo_box(self) -> tuple[int, int, int, int] | None:
        """Where the photo is on this screen, if it is on it."""
        if self._page != INTRO or self._photo is None or not self._review.photo:
            return None
        # The photo is the first block of the intro screen.
        left, top = (WIDTH - _PHOTO) // 2, self._positions[0] + _PHOTO_RING
        return left, top, left + _PHOTO, top + _PHOTO

    @property
    def bottom(self) -> int:
        """The lowest pixel row the blocks above the footer may use."""
        return HEIGHT - _FOOTER_MARGIN - _FOOTER_HEIGHT - _GAP

    @property
    def content_bottom(self) -> int:
        """The pixel row just below the last block."""
        if not self._blocks:
            return _MARGIN
        last = self._blocks[-1]
        return self._positions[-1] + self._height(last)

    def frame(self, moment: float = 1.0) -> Image.Image:
        """Draw the card at ``moment``, from 0 (start) to 1 (finished)."""
        image = Image.new("RGB", (WIDTH, HEIGHT), self._theme.ground)
        # The photo is pasted onto the image, which a drawing context cannot do.
        self._canvas = image
        draw = ImageDraw.Draw(image)
        count = len(self._blocks)
        for index, (block, top) in enumerate(zip(self._blocks, self._positions, strict=True)):
            # The intro has one figure that moves. The other screens have
            # several sections, which start one after the other.
            local = moment if self._page == INTRO else _staggered(moment, index, count)
            block.paint(draw, top, local)
        self._paint_footer(draw)
        return image

    def _paint_footer(self, draw: ImageDraw.ImageDraw) -> None:
        """Draw the footer every screen carries: the title, then the site."""
        # Written in mixed case: a name such as "LinkedIn" keeps its spelling.
        _text(
            draw,
            (WIDTH / 2, HEIGHT - _FOOTER_MARGIN),
            f"{self._review.title} \N{BULLET} {SITE}",
            anchor="ms",
            fill=self._theme.muted,
            font=_font(22, 700),
        )

    def _build(self) -> list[_Block]:
        review = self._review
        blocks = []
        if self._page == INTRO:
            if review.photo and self._photo is not None:
                blocks.append(self._photo_block(self._photo))
            if review.name or review.workplace:
                blocks.append(self._name(review.name or "", review.workplace))
            if review.name or review.workplace or review.description or review.counter is not None:
                # Kept even when empty, so the screen is laid out alike
                # whatever the source and the length of the text.
                blocks.append(self._description(review.description or ""))
            if review.counter is not None:
                blocks.append(self._counter(review.counter))
            return blocks

        if self._page == GROWTH:
            if review.curve is not None:
                blocks.append(self._main_curve(review.curve))
            if review.totals:
                blocks.append(self._tiles(list(review.totals)))
            if review.curves and not review.side_last:
                blocks.append(self._side_curves(list(review.curves)))
            if review.overview:
                # One block of a screen takes the room left over: the curve, if
                # there is one.
                bars = _BARS_BESIDE if review.curve is not None else None
                blocks.append(self._breakdown(list(review.overview), bars))
            if review.shares is not None and review.shares.rows and not review.side_last:
                blocks.append(self._shares(review.shares))
            return blocks

        if review.tiles:
            blocks.append(self._tiles(list(review.tiles)))
        if review.curves and review.side_last:
            blocks.append(self._side_curves(list(review.curves)))
        if review.charts:
            blocks.append(self._breakdown(list(review.charts)))
        lists = []
        if review.shares is not None and review.shares.rows and review.side_last:
            lists.append(self._shares(review.shares))
        if review.ranking is not None and review.ranking.rows:
            lists.append(self._ranking(review.ranking))
        blocks.extend(reversed(lists) if review.ranking_first else lists)
        if review.table is not None and review.table.rows:
            blocks.append(self._table(review.table))
        return blocks

    def _height(self, block: _Block) -> int:
        """The height of ``block`` with its share of the room left over."""
        spread = block.rows * self._loose - (self._loose + 1) // 2 if block.rows else 0
        return block.height + spread + (self._flex if block.flex else 0)

    def _place(self) -> list[int]:
        """Stack the blocks from the top margin down to the footer.

        Every screen starts and ends on the same rows of pixels. The gaps
        between blocks are the same too: the charts and the lists take what
        room is left. Only a screen with neither has wider gaps, and one that
        still cannot be filled is left short: the intro in the middle, the
        others at the top.
        """
        blocks = self._blocks
        gaps = max(len(blocks) - 1, 1)
        whole = self.bottom - _MARGIN

        def room(gap: int) -> int:
            return whole - gap * (len(blocks) - 1) - sum(map(self._height, blocks))

        chart = next((block for block in blocks if block.flex), None)
        rows = sum(block.rows for block in blocks)

        def grow(most: int, gap: int) -> None:
            if chart is not None:
                wanted = min(most, self._flex + room(gap))
                self._flex = max(self._flex, wanted - wanted % chart.unit)

        if chart is not None and chart.flex:
            least, comfort, enough, most = chart.flex
            self._flex = least
            # On a crowded card the gaps give way before the chart does.
            grow(comfort, _GAP_TIGHT)
            grow(enough, _GAP)
        if rows:
            self._loose = min(_LOOSE_MAX, max(0, room(_GAP) // rows))
        if chart is not None and chart.flex:
            grow(most, _GAP)

        # What is left is a few pixels, or all there is without a chart.
        spare = max(room(0), _GAP_MIN * (len(blocks) - 1))
        between = min(spare, gaps * (_GAP_INTRO if self._page == INTRO else _GAP_MAX))
        top = _MARGIN
        if self._page == INTRO:
            top += (spare - between) // 2
        positions = []
        if self._page == INTRO and len(blocks) == _INTRO_BLOCKS:
            # Under a photo the name and the description keep close to it, and
            # the counter stands a quarter down the room that is left.
            top = _MARGIN
            for index, block in enumerate(blocks):
                if index == len(blocks) - 1:
                    top += (self.bottom - top - self._height(block)) // 4
                positions.append(top)
                top += self._height(block) + (_GAP_NAME if index == 0 else 0)
            return positions
        for index, block in enumerate(blocks):
            positions.append(top + between * index // gaps)
            top += self._height(block)
        return positions

    def _photo_block(self, photo: Image.Image) -> _Block:
        ring = _PHOTO + 2 * _PHOTO_RING

        def paint(draw: ImageDraw.ImageDraw, top: int, _moment: float) -> None:
            left = (WIDTH - ring) // 2
            inset = _PHOTO_RING // 2
            _disc(draw, left, top, ring // 2, self._theme.accent)
            _disc(draw, left + inset, top + inset, ring // 2 - inset, self._theme.ground)
            self._canvas.paste(
                photo, (left + _PHOTO_RING, top + _PHOTO_RING), photo.getchannel("A")
            )

        return _Block(height=ring, paint=paint)

    def _description(self, description: str) -> _Block:
        font = _font(28)
        lines = wrap(description, font, _INNER, DESCRIPTION_LINES) if description else []

        def paint(draw: ImageDraw.ImageDraw, top: int, _moment: float) -> None:
            for index, line in enumerate(lines):
                _text(
                    draw,
                    (WIDTH / 2, top + 28 + index * _DESCRIPTION_PITCH),
                    line,
                    anchor="ms",
                    fill=self._theme.muted,
                    font=font,
                )

        return _Block(height=36 + (DESCRIPTION_LINES - 1) * _DESCRIPTION_PITCH, paint=paint)

    def _name(self, name: str, workplace: str | None = None) -> _Block:
        """The name, with the workplace on a line of its own under it."""
        font = _font(52, 700)
        workplace_font = _font(30, 700)

        def paint(draw: ImageDraw.ImageDraw, top: int, _moment: float) -> None:
            if name:
                _text(
                    draw,
                    (WIDTH / 2, top + 46),
                    fit(name, font, _INNER),
                    anchor="ms",
                    fill=self._theme.text,
                    font=font,
                )
            if workplace:
                _text(
                    draw,
                    (WIDTH / 2, top + 46 + _WORKPLACE_PITCH),
                    fit(workplace, workplace_font, _INNER),
                    anchor="ms",
                    fill=self._theme.muted,
                    font=workplace_font,
                )

        # The room under the name keeps the description clear of it.
        return _Block(height=72 + (_WORKPLACE_PITCH if workplace else 0), paint=paint)

    def _counter(self, counter: Tile) -> _Block:
        """The headline figure, counting up, on the intro screen."""
        locale = self._review.locale

        def figure(moment: float) -> str:
            counted = _counted(counter.value, moment, 0.0, 0.8)
            return abbreviate_toward(counted, counter.value, locale)

        figures = {figure(moment) for moment in _moments()}
        size = 280
        while size > _SMALLEST_FIGURE and any(
            _steady_width(text, _font(size, 800)) > _INNER for text in figures
        ):
            size -= 4
        font = _font(size, 800)
        # One shift for every frame, taken from the final figure.
        center = WIDTH / 2 + _steady_shift(figure(1.0), font)
        label_font = _font(38)
        label = f"{counter.label} in {self._review.years}"

        def paint(draw: ImageDraw.ImageDraw, top: int, moment: float) -> None:
            _steady(draw, center, top + 210, figure(moment), font, self._theme.accent)
            _text(
                draw,
                (WIDTH / 2, top + 274),
                label,
                anchor="ms",
                fill=self._theme.muted,
                font=label_font,
            )

        return _Block(height=286, paint=paint)

    def _revealed(self, moment: float) -> int:
        """How many days of the period the cumulative curve shows at ``moment``."""
        days = len(self._review.dates)
        return max(1, round(days * _ease(_local(moment, 0.0, 0.8))))

    def _curve_panel(
        self, panel: Curve, width: float, *, figure_size: int, label_size: int, weight: int
    ) -> Callable[[ImageDraw.ImageDraw, int, int, int, float], None]:
        """Return the painter of one cumulative curve in its panel.

        Every such panel is laid out alike: the icon and the title at the top
        left, the running total at the top right, the curve, and its scale.
        The painter takes the drawing, the left and top of the panel, the
        height of the curve, and the moment.
        """
        theme = self._theme
        locale = self._review.locale
        marks = self._marks()
        heading_width = _HEADING_ICON + 10 + _font(20, 700).getlength(panel.label)

        def figure(moment: float) -> str:
            # The figure counts along with the curve below it.
            reached = panel.totals[self._revealed(moment) - 1]
            return abbreviate_toward(reached, panel.totals[-1], locale)

        font = _fitting(
            (figure(moment) for moment in _moments()),
            figure_size,
            700,
            width - 2 * _PANEL_PADDING - heading_width - 20,
        )

        def paint(
            draw: ImageDraw.ImageDraw, left: int, top: int, curve: int, moment: float
        ) -> None:
            right = left + round(width)
            floor = top + _CURVE_TOP + curve
            _panel(
                draw,
                [left, top, right, floor + label_size + 30],
                fill=theme.surface,
                radius=_PANEL_RADIUS,
            )
            _heading(draw, left + _PANEL_PADDING, top + 22, panel.icon, panel.label, theme)
            _text(
                draw,
                (right - _PANEL_PADDING, top + 46),
                figure(moment),
                anchor="rs",
                fill=theme.text,
                font=font,
            )
            _area(
                self._canvas,
                (left + _PANEL_PADDING, top + _CURVE_TOP + 12, right - _PANEL_PADDING, floor),
                panel.totals,
                self._revealed(moment),
                theme.accent,
                theme.accent_deep,
                theme.line,
                theme.surface,
                marks=marks,
                weight=weight,
            )
            self._paint_labels(
                draw, floor, left + _PANEL_PADDING, right - _PANEL_PADDING, label_size
            )

        return paint

    def _main_curve(self, curve: Curve) -> _Block:
        """The cumulative curve of the headline figure, in the large panel."""
        painter = self._curve_panel(curve, _INNER, figure_size=42, label_size=20, weight=4)

        def paint(draw: ImageDraw.ImageDraw, top: int, moment: float) -> None:
            painter(draw, _MARGIN, top, self._flex, moment)

        return _Block(flex=(160, 240, 420, 780), height=_CURVE_TOP + 50, paint=paint)

    def _side_curves(self, curves: list[Curve]) -> _Block:
        """Smaller cumulative curves side by side, sharing the width.

        More than three stand two in a row.
        """
        beside = len(curves) if len(curves) <= _CURVES_BESIDE else 2
        width = (_INNER - _TILE_GAP * (beside - 1)) / beside
        row = _CURVE_TOP + _SIDE_CURVE + _SIDE_LABEL + 30
        rows = -(-len(curves) // beside)
        painters = [
            self._curve_panel(curve, width, figure_size=34, label_size=_SIDE_LABEL, weight=3)
            for curve in curves
        ]

        def paint(draw: ImageDraw.ImageDraw, top: int, moment: float) -> None:
            for index, painter in enumerate(painters):
                left = _MARGIN + round(index % beside * (width + _TILE_GAP))
                painter(draw, left, top + index // beside * (row + _TILE_GAP), _SIDE_CURVE, moment)

        return _Block(height=rows * row + (rows - 1) * _TILE_GAP, paint=paint)

    def _scale(self) -> list[tuple[int, int, str]]:
        """The scale under the cumulative curves: first day, last day, label.

        The divisions are those of the bars: months, or weeks for a short
        period. One cut short by an end of the period, to under a third of the
        longest, is left out: its label and its circle would crowd its
        neighbor's.
        """
        first = self._review.dates[0]
        divisions = [
            ((division.start - first).days, (division.end - first).days, division.label)
            for division in self._review.divisions
        ]
        longest = max(end - start + 1 for start, end, _ in divisions)
        return [
            division for division in divisions if 3 * (division[1] - division[0] + 1) >= longest
        ]

    def _marks(self) -> list[int]:
        """The days that get a circle on a curve: the end of each division."""
        return [end for _, end, _ in self._scale()]

    def _paint_labels(
        self, draw: ImageDraw.ImageDraw, floor: int, left: int, right: int, size: int = 20
    ) -> None:
        """Label the months or weeks under a chart that runs day by day."""
        days = len(self._review.dates)
        font = _font(size)
        free_from = float(left)
        scale = self._scale()
        # In a narrow chart every second or third label is drawn, evenly.
        widest = max(font.getlength(label) for _, _, label in scale)
        every = max(1, -(-int(widest + 10) * len(scale) // (right - left)))
        for start, end, label in scale[::every]:
            # Each label sits under the middle of its days.
            middle = (start + end + 1) / 2
            half = font.getlength(label) / 2
            center = left + (right - left) * middle / days
            center = min(max(center, left + half), right - half)
            # A label that would run into the one before it is left out.
            if center - half < free_from:
                continue
            _text(
                draw,
                (center, floor + size + 6),
                label,
                anchor="ms",
                fill=self._theme.muted,
                font=font,
            )
            free_from = center + half + 10

    def _breakdown(self, charts: list[Chart], fixed: int | None = None) -> _Block:
        """Bar charts one under another, each in a panel of its own.

        The bars are ``fixed`` pixels high, or take the room left over.
        """
        count = len(charts)
        theme = self._theme
        left, right = _MARGIN + _PANEL_PADDING, WIDTH - _MARGIN - _PANEL_PADDING
        enough = _BARS_SOLO if count == 1 else count * _BARS_MAX

        def paint(draw: ImageDraw.ImageDraw, top: int, moment: float) -> None:
            # The room the layout gives is shared equally between the charts.
            bars = self._flex // count if fixed is None else fixed
            for index, chart in enumerate(charts):
                panel_top = top + index * (_BAR_PANEL + bars + _BREAKDOWN_GAP)
                _panel(
                    draw,
                    [_MARGIN, panel_top, WIDTH - _MARGIN, panel_top + _BAR_PANEL + bars - 1],
                    fill=theme.surface,
                    radius=_PANEL_RADIUS,
                )
                _heading(draw, left, panel_top + 16, chart.icon, chart.title, theme)
                self._paint_chart(
                    draw,
                    panel_top + 16 + _BREAKDOWN_HEADING,
                    bars,
                    list(chart.values),
                    chart.labels or tuple(part.label for part in self._review.divisions),
                    moment,
                    left=left,
                    right=right,
                    starts=0.05 + 0.08 * index,
                )

        return _Block(
            flex=(
                (count * _BARS_MIN, count * _BARS_COMFORT, enough, _BARS_ALL)
                if fixed is None
                else None
            ),
            height=count * (_BAR_PANEL + (fixed or 0)) + (count - 1) * _BREAKDOWN_GAP,
            unit=count,
            paint=paint,
        )

    def _paint_chart(
        self,
        draw: ImageDraw.ImageDraw,
        top: int,
        height: int,
        values: list[int],
        labels: Sequence[str],
        moment: float,
        *,
        left: int,
        right: int,
        starts: float,
    ) -> None:
        """Draw one bar per label between ``left`` and ``right``.

        The bars and the value above the tallest take ``height``. The labels
        are drawn below that. The tallest bar has the full accent color and
        the others a quieter shade of it.
        """
        theme = self._theme
        count = len(labels)
        floor = top + height
        tallest = height - _CHART_PEAK
        peak = max(values)
        peak_index = values.index(peak)
        gap = 12 if count <= 16 else 6
        slot = (right - left + gap) / count
        label_font = _font(20)
        widest = max(label_font.getlength(label) for label in labels)
        # Labels are thinned out when they would run into each other.
        every = max(1, -(-int(widest + 10) // max(int(slot), 1)))

        draw.line([(left, floor), (right, floor)], fill=theme.line, width=2)
        for index, (label, value) in enumerate(zip(labels, values, strict=True)):
            bar_left = left + round(index * slot)
            bar_right = left + round((index + 1) * slot) - gap
            begins = starts + 0.4 * index / max(count - 1, 1)
            grown = _ease(_local(moment, begins, begins + 0.35))
            full = max(4, round(tallest * value / peak)) if value > 0 else 0
            bar = round(full * grown)
            if bar >= 2:
                _panel(
                    draw,
                    [bar_left, floor - bar, bar_right, floor],
                    round_bottom=False,
                    fill=theme.accent if index == peak_index else theme.quiet,
                    radius=min(8, bar // 2, (bar_right - bar_left) // 2),
                )
            center = (bar_left + bar_right) / 2
            if index == peak_index and peak > 0 and grown >= 1:
                _text(
                    draw,
                    (min(max(center, left + 40), right - 40), floor - full - 10),
                    abbreviate(peak, self._review.locale),
                    anchor="ms",
                    fill=theme.text,
                    font=_font(22, 700),
                )
            if index % every == 0:
                half = label_font.getlength(label) / 2
                _text(
                    draw,
                    (min(max(center, left + half), right - half), floor + 26),
                    label,
                    anchor="ms",
                    fill=theme.muted,
                    font=label_font,
                )

    def _tiles(self, tiles: list[Tile]) -> _Block:
        """Figures side by side, in one row or, if they are many, in two."""
        gap = _TILE_GAP
        rows = 1 if len(tiles) <= _TILES_PER_ROW else 2
        columns = (len(tiles) + rows - 1) // rows
        width = (_INNER - gap * (columns - 1)) / columns
        locale = self._review.locale

        def figure(tile: Tile, moment: float) -> str:
            counted = _counted(tile.value, moment, 0.0, 0.8)
            if tile.percent:
                return format_percent(counted, locale)
            return abbreviate_toward(counted, tile.value, locale)

        # A tile with an earlier figure shows the change where its icon would be.
        change_font = _font(20, 700)
        changes = [None if tile.percent else change(tile.value, tile.previous) for tile in tiles]
        corner = max(
            [_TILE_ICON, *(round(change_font.getlength(text)) for text in changes if text)]
        )
        # One size for all the figures: the largest at which each fits
        # beside its icon.
        figure_font = _fitting(
            (figure(tile, moment) for tile in tiles for moment in _moments()),
            42,
            700,
            width - 48 - corner - 8,
        )
        # One size for all the labels: the largest at which each fits.
        label_size = 20
        while label_size > _SMALLEST_LABEL and any(
            _font(label_size).getlength(tile.label) > width - 44 for tile in tiles
        ):
            label_size -= 1
        label_font = _font(label_size)

        def paint(draw: ImageDraw.ImageDraw, first: int, moment: float) -> None:
            for index, tile in enumerate(tiles):
                row, column = divmod(index, columns)
                left = _MARGIN + round(column * (width + gap))
                right = _MARGIN + round(column * (width + gap) + width)
                top = first + row * (_TILE_HEIGHT + gap)
                _panel(
                    draw,
                    [left, top, right, top + _TILE_HEIGHT - 1],
                    fill=self._theme.surface,
                    radius=22,
                )
                changed = changes[index]
                if changed is None:
                    _icon(
                        draw,
                        tile.icon,
                        right - 20 - _TILE_ICON,
                        top + 24,
                        _TILE_ICON,
                        self._theme.accent,
                    )
                elif moment >= 0.6:
                    # Shown once the figure has counted up. A fall is quieter.
                    fell = changed.startswith("\N{MINUS SIGN}")
                    _text(
                        draw,
                        (right - 20, top + 48),
                        changed,
                        anchor="rs",
                        fill=self._theme.muted if fell else self._theme.accent,
                        font=change_font,
                    )
                _text(
                    draw,
                    (left + 22, top + 54),
                    figure(tile, moment),
                    anchor="ls",
                    fill=self._theme.text,
                    font=figure_font,
                )
                _text(
                    draw,
                    (left + 22, top + 84),
                    fit(tile.label, label_font, right - left - 44),
                    anchor="ls",
                    fill=self._theme.muted,
                    font=label_font,
                )

        return _Block(height=rows * _TILE_HEIGHT + (rows - 1) * gap, paint=paint)

    def _ranking(self, ranking: Ranking) -> _Block:
        rows = ranking.rows
        locale = self._review.locale
        theme = self._theme
        row_height = 56
        lead_font = _font(24)

        gap = "  \N{MIDDLE DOT}  "

        def figures(index: int, moment: float, size: int) -> list[list[tuple[str, Font, Color]]]:
            starts, ends = 0.25 + 0.08 * index, 0.85 + 0.03 * index
            bold, plain = _font(size, 700), _font(size)
            return [
                [
                    (
                        abbreviate_toward(_counted(value, moment, starts, ends), value, locale),
                        bold,
                        theme.text,
                    ),
                    (unit, plain, theme.muted),
                ]
                for value, unit in rows[index].figures
            ]

        def width(parts: list[tuple[str, Font, Color]]) -> float:
            return sum(font.getlength(text) for text, font, _ in parts)

        # The figures stand in columns, with room for the widest final value of
        # a column and for its widest unit. In the first column each value ends
        # at its unit, and the units start in line. In a later one each value
        # starts in line, after the dot, and its unit follows it. A value that
        # is wider while it counts up is not allowed for: the room would stay
        # empty on the finished card and push the separator off the middle.
        def columns(size: int) -> list[tuple[float, float]]:
            count = max(len(row.figures) for row in rows)
            values, units = [0.0] * count, [0.0] * count
            for index in range(len(rows)):
                for column, (value, unit) in enumerate(figures(index, 1.0, size)):
                    values[column] = max(values[column], width([value]))
                    units[column] = max(units[column], width([unit]))
            return list(zip(values, units, strict=True))

        def span(widths: list[tuple[float, float]], size: int) -> float:
            gaps = _font(size).getlength(gap) * (len(widths) - 1)
            return sum(value + unit for value, unit in widths) + gaps

        # One size for every row: the largest at which the columns stay clear
        # of each lead, or leave a long lead at least a third of the line.
        room = _INNER - 44
        needed = max(min(lead_font.getlength(row.lead), room / 3) + 24 for row in rows)
        size = 24
        while size > 16 and span(columns(size), size) > room - needed:
            size -= 2
        widths = columns(size)
        taken = span(widths, size)
        # A lead too long for the room the figures leave is cut short.
        leads = [fit(row.lead, lead_font, room - taken - 24) for row in rows]
        between = _font(size).getlength(gap)
        # How wide each value of a row is on the finished card.
        final = [
            [width([value]) for value, _ in figures(index, 1.0, size)] for index in range(len(rows))
        ]

        def paint(draw: ImageDraw.ImageDraw, top: int, moment: float) -> None:
            _heading(draw, _MARGIN, top, ranking.icon, ranking.title, theme)
            for index in range(len(rows)):
                row_top = top + 34 + index * (row_height + self._loose)
                baseline = row_top + 37 + self._loose // 2
                draw.line(
                    [(_MARGIN, row_top), (WIDTH - _MARGIN, row_top)], fill=theme.line, width=2
                )
                _text(
                    draw,
                    (_MARGIN, baseline),
                    str(index + 1),
                    anchor="ls",
                    fill=theme.accent,
                    font=_font(24, 700),
                )
                _text(
                    draw,
                    (_MARGIN + 44, baseline),
                    leads[index],
                    anchor="ls",
                    fill=theme.text,
                    font=lead_font,
                )
                left = WIDTH - _MARGIN - taken
                for column, (value, unit) in enumerate(figures(index, moment, size)):
                    if column:
                        # A dot in the very middle of the gap, drawn by the
                        # tool: the glyph of the font does not sit in the
                        # middle of its own width.
                        radius = max(2, size // 9)
                        _disc(
                            draw,
                            round(left - between / 2) - radius,
                            round(baseline - size * 0.36) - radius,
                            radius,
                            theme.muted,
                        )
                        # After a dot the value starts where its column does,
                        # so the dot is as far from it as from the unit before.
                        end = left + final[index][column]
                    else:
                        end = left + widths[column][0]
                    _run(draw, end, baseline, [value])
                    _run(draw, end + width([unit]), baseline, [unit])
                    left += sum(widths[column]) + between

        return _Block(height=34 + len(rows) * row_height - 13, paint=paint, rows=len(rows))

    def _shares(self, shares: Shares) -> _Block:
        """Parts of a whole: a name, a bar to scale and a percentage each."""
        theme = self._theme
        locale = self._review.locale
        row_height = 42
        name_font, share_font = _font(24), _font(24, 700)
        names = [fit(name, name_font, _INNER / 3) for name, _ in shares.rows]
        largest = max(share for _, share in shares.rows)
        bar_left = _MARGIN + round(max(name_font.getlength(name) for name in names)) + 24
        bar_right = (
            WIDTH
            - _MARGIN
            - round(max(share_font.getlength(format_percent(s, locale)) for _, s in shares.rows))
            - 24
        )

        def paint(draw: ImageDraw.ImageDraw, top: int, moment: float) -> None:
            _heading(draw, _MARGIN, top, shares.icon, shares.title, theme)
            for index, (name, (_, share)) in enumerate(zip(names, shares.rows, strict=True)):
                baseline = top + 66 + index * (row_height + self._loose) + self._loose // 2
                _text(draw, (_MARGIN, baseline), name, anchor="ls", fill=theme.text, font=name_font)
                grown = _ease(_local(moment, 0.1 + 0.06 * index, 0.6 + 0.06 * index))
                bar = round((bar_right - bar_left) * share / largest * grown)
                if bar >= 2:
                    _panel(
                        draw,
                        [bar_left, baseline - 16, bar_left + bar, baseline],
                        fill=theme.accent,
                        radius=min(8, bar // 2),
                    )
                _text(
                    draw,
                    (WIDTH - _MARGIN, baseline),
                    format_percent(round(share * grown), locale),
                    anchor="rs",
                    fill=theme.text,
                    font=share_font,
                )

        return _Block(
            height=38 + len(shares.rows) * row_height - 8, paint=paint, rows=len(shares.rows)
        )

    def _table(self, table: Table) -> _Block:
        theme = self._theme
        row_height = 46

        def paint(draw: ImageDraw.ImageDraw, top: int, _moment: float) -> None:
            _heading(draw, _MARGIN, top, table.icon, table.title, theme)
            for index, (label, value, share) in enumerate(table.rows):
                row_top = top + 34 + index * (row_height + self._loose)
                baseline = row_top + 32 + self._loose // 2
                draw.line(
                    [(_MARGIN, row_top), (WIDTH - _MARGIN, row_top)], fill=theme.line, width=2
                )
                _text(
                    draw, (_MARGIN, baseline), label, anchor="ls", fill=theme.muted, font=_font(24)
                )
                share_font = _font(24, 700)
                _text(
                    draw,
                    (WIDTH - _MARGIN, baseline),
                    share,
                    anchor="rs",
                    fill=theme.text,
                    font=share_font,
                )
                value_font = _font(24)
                room = _INNER - 250 - share_font.getlength(share) - 24
                _text(
                    draw,
                    (_MARGIN + 250, baseline),
                    fit(value, value_font, room),
                    anchor="ls",
                    fill=theme.text,
                    font=value_font,
                )

        return _Block(
            height=34 + len(table.rows) * row_height - 8, paint=paint, rows=len(table.rows)
        )
