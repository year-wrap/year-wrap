"""Line icons, drawn by the tool from path data.

The shapes are those of Lucide 1.97.0 (lucide.dev), under the ISC
license in ``icons-LICENSE.txt``. They are kept here as SVG path data on a 24 by
24 grid; nothing is loaded when the tool runs.
"""

import functools
import itertools
import math
import re
from collections.abc import Iterator

from PIL import Image, ImageDraw

GRID = 24
# Icons are drawn this many times too large and scaled down, to smooth them.
OVERSAMPLE = 8
STROKE = 2.0

# Straight pieces a curve is drawn with.
_PIECES = 24
_TOKEN = re.compile(r"[A-Za-z]|-?(?:\d+\.?\d*|\.\d+)")

type Point = tuple[float, float]

_ICONS: dict[str, tuple[str, ...]] = {
    "banknote": (
        ("M4 6h16a2 2 0 0 1 2 2v8a2 2 0 0 1 -2 2h-16a2 2 0 0 1 -2 -2v-8a2 2 0 0 1 2 -2z"),
        "M10 12a2 2 0 1 0 4 0a2 2 0 1 0 -4 0",
        "M6 12h.01M18 12h.01",
    ),
    "book": (
        ("M4 19.5v-15A2.5 2.5 0 0 1 6.5 2H19a1 1 0 0 1 1 1v18a1 1 0 0 1-1 1H6.5a1 1 0 0 1 0-5H20"),
    ),
    "book-plus": (
        "M12 7v6",
        ("M4 19.5v-15A2.5 2.5 0 0 1 6.5 2H19a1 1 0 0 1 1 1v18a1 1 0 0 1-1 1H6.5a1 1 0 0 1 0-5H20"),
        "M9 10h6",
    ),
    "braces": (
        "M8 3H7a2 2 0 0 0-2 2v5a2 2 0 0 1-2 2 2 2 0 0 1 2 2v5c0 1.1.9 2 2 2h1",
        "M16 21h1a2 2 0 0 0 2-2v-5c0-1.1.9-2 2-2a2 2 0 0 1-2-2V5a2 2 0 0 0-2-2h-1",
    ),
    "calendar": (
        "M8 2v3",
        "M16 2v3",
        ("M5 3h14a2 2 0 0 1 2 2v14a2 2 0 0 1 -2 2h-14a2 2 0 0 1 -2 -2v-14a2 2 0 0 1 2 -2z"),
        "M3 9h18",
    ),
    "calendar-check": (
        "M8 2v3",
        "M16 2v3",
        ("M5 3h14a2 2 0 0 1 2 2v14a2 2 0 0 1 -2 2h-14a2 2 0 0 1 -2 -2v-14a2 2 0 0 1 2 -2z"),
        "M3 9h18",
        "m9 15 2 2 4-4",
    ),
    "calendar-days": (
        "M8 2v3",
        "M16 2v3",
        ("M5 3h14a2 2 0 0 1 2 2v14a2 2 0 0 1 -2 2h-14a2 2 0 0 1 -2 -2v-14a2 2 0 0 1 2 -2z"),
        "M3 9h18",
        "M8 13h.01",
        "M12 13h.01",
        "M16 13h.01",
        "M8 17h.01",
        "M12 17h.01",
        "M16 17h.01",
    ),
    "circle-dot": (
        "M11 12a1 1 0 1 0 2 0a1 1 0 1 0 -2 0",
        "M2 12a10 10 0 1 0 20 0a10 10 0 1 0 -20 0",
    ),
    "code-xml": (
        "m18 16 4-4-4-4",
        "m6 8-4 4 4 4",
        "m14.5 4-5 16",
    ),
    "eye": (
        (
            "M2.062 12.348"
            "a1 1 0 0 1 0-.696 10.75 10.75 0 0 1 19.876 0"
            " 1 1 0 0 1 0 .696 10.75 10.75 0 0 1-19.876 0"
        ),
        "M9 12a3 3 0 1 0 6 0a3 3 0 1 0 -6 0",
    ),
    "file-text": (
        (
            "M6 22a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h8a2.4 2.4 0 0 1 1.704.706"
            "l3.588 3.588A2.4 2.4 0 0 1 20 8v12a2 2 0 0 1-2 2z"
        ),
        "M14 2v5a1 1 0 0 0 1 1h5",
        "M10 9H8",
        "M16 13H8",
        "M16 17H8",
    ),
    "flame": (
        (
            "M12 3q1 4 4 6.5t3 5.5a1 1 0 0 1-14 0 5 5 0 0 1 1-3 1 1 0 0 0 5 0"
            "c0-2-1.5-3-1.5-5q0-2 2.5-4"
        ),
    ),
    "git-commit-horizontal": (
        "M9 12a3 3 0 1 0 6 0a3 3 0 1 0 -6 0",
        "M3 12L9 12",
        "M15 12L21 12",
    ),
    "git-fork": (
        "M9 18a3 3 0 1 0 6 0a3 3 0 1 0 -6 0",
        "M3 6a3 3 0 1 0 6 0a3 3 0 1 0 -6 0",
        "M15 6a3 3 0 1 0 6 0a3 3 0 1 0 -6 0",
        "M18 9v2c0 .6-.4 1-1 1H7c-.6 0-1-.4-1-1V9",
        "M12 12v3",
    ),
    "git-merge": (
        "M15 18a3 3 0 1 0 6 0a3 3 0 1 0 -6 0",
        "M3 6a3 3 0 1 0 6 0a3 3 0 1 0 -6 0",
        "M6 21V9a9 9 0 0 0 9 9",
    ),
    "git-pull-request": (
        "M15 18a3 3 0 1 0 6 0a3 3 0 1 0 -6 0",
        "M3 6a3 3 0 1 0 6 0a3 3 0 1 0 -6 0",
        "M13 6h3a2 2 0 0 1 2 2v7",
        "M6 9L6 21",
    ),
    "heart": (
        (
            "M2 9.5a5.5 5.5 0 0 1 9.591-3.676.56.56 0 0 0 .818 0A5.49 5.49 0 0 1 22 9.5"
            "c0 2.29-1.5 4-3 5.5l-5.492 5.313a2 2 0 0 1-3 .019L5 15c-1.5-1.5-3-3.2-3-5.5"
        ),
    ),
    "lock": (
        ("M5 11h14a2 2 0 0 1 2 2v7a2 2 0 0 1 -2 2h-14a2 2 0 0 1 -2 -2v-7a2 2 0 0 1 2 -2z"),
        "M7 11V7a5 5 0 0 1 10 0v4",
    ),
    "message-circle": ("M7.9 20A9 9 0 1 0 4 16.1L2 22Z",),
    "message-square-code": (
        (
            "M22 17a2 2 0 0 1-2 2H6.828a2 2 0 0 0-1.414.586l-2.202 2.202"
            "A.71.71 0 0 1 2 21.286V5a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2z"
        ),
        "m10 8-3 3 3 3",
        "m14 14 3-3-3-3",
    ),
    "mouse-pointer-click": (
        "M14 4.1 12 6",
        "m5.1 8-2.9-.8",
        "m6 12-1.9 2",
        "M7.2 2.2 8 5.1",
        (
            "M9.037 9.69a.498.498 0 0 1 .653-.653l11 4.5a.5.5 0 0 1-.074.949l-4.349 1.041"
            "a1 1 0 0 0-.74.739l-1.04 4.35a.5.5 0 0 1-.95.074z"
        ),
    ),
    "repeat-2": (
        "m2 9 3-3 3 3",
        "M13 18H7a2 2 0 0 1-2-2V6",
        "m22 15-3 3-3-3",
        "M11 6h6a2 2 0 0 1 2 2v10",
    ),
    "star": (
        (
            "M11.525 2.295a.53.53 0 0 1 .95 0l2.31 4.679a2.12 2.12 0 0 0 1.595 1.16"
            "l5.166.756a.53.53 0 0 1 .294.904l-3.736 3.638a2.12 2.12 0 0 0-.611 1.878"
            "l.882 5.14a.53.53 0 0 1-.771.56l-4.618-2.428a2.12 2.12 0 0 0-1.973 0"
            "L6.396 21.01a.53.53 0 0 1-.77-.56l.881-5.139a2.12 2.12 0 0 0-.611-1.879"
            "L2.16 9.795a.53.53 0 0 1 .294-.906l5.165-.755a2.12 2.12 0 0 0 1.597-1.16z"
        ),
    ),
    "tag": (
        (
            "M12.586 2.586A2 2 0 0 0 11.172 2H4a2 2 0 0 0-2 2v7.172a2 2 0 0 0 .586 1.414"
            "l8.704 8.704a2.426 2.426 0 0 0 3.42 0l6.58-6.58a2.426 2.426 0 0 0 0-3.42z"
        ),
        "M7.5 7.5h.01",
    ),
    "target": (
        "M2 12a10 10 0 1 0 20 0a10 10 0 1 0 -20 0",
        "M6 12a6 6 0 1 0 12 0a6 6 0 1 0 -12 0",
        "M10 12a2 2 0 1 0 4 0a2 2 0 1 0 -4 0",
    ),
    "trending-up": (
        "M16 7h6v6",
        "m22 7-8.5 8.5-5-5L2 17",
    ),
    "trophy": (
        "M10 14.66V17a1 1 0 0 1-1 1 2 2 0 0 0-2 2v2",
        "M14 14.66V17a1 1 0 0 0 1 1 2 2 0 0 1 2 2v2",
        "M17.916 10H19.5A2.5 2.5 0 0 0 22 7.5V5a1 1 0 0 0-1-1h-3",
        "M4 22h16",
        "M6 9a6 6 0 0 0 12 0V3a1 1 0 0 0-1-1H7a1 1 0 0 0-1 1z",
        "M6.084 10H4.5A2.5 2.5 0 0 1 2 7.5V5a1 1 0 0 1 1-1h3",
    ),
    "user-plus": (
        "M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2",
        "M5 7a4 4 0 1 0 8 0a4 4 0 1 0 -8 0",
        "M19 8L19 14",
        "M22 11L16 11",
    ),
    "users": (
        "M14 22v-1a3 3 0 0 0-3-3H5a3 3 0 0 0-3 3v1",
        "M22 16v-1a3 3 0 0 0-3-3h-4",
        "M13 5a3 3 0 1 0 6 0a3 3 0 1 0 -6 0",
        "M5 11a3 3 0 1 0 6 0a3 3 0 1 0 -6 0",
    ),
}
NAMES = tuple(_ICONS)


def _arc(start: Point, radius: float, large: bool, sweep: bool, end: Point) -> Iterator[Point]:
    """Points along a circular arc, by the rules of the SVG standard."""
    across, down = (end[0] - start[0]) / 2, (end[1] - start[1]) / 2
    half = math.hypot(across, down)
    if not half:
        return
    # A radius too small to reach the end is enlarged until it does.
    radius = max(radius, half)
    offset = math.sqrt(max(0.0, radius**2 - half**2)) / half
    if large == sweep:
        offset = -offset
    center = (start[0] + across - offset * down, start[1] + down + offset * across)
    first = math.atan2(start[1] - center[1], start[0] - center[0])
    turn = math.atan2(end[1] - center[1], end[0] - center[0]) - first
    if sweep and turn < 0:
        turn += 2 * math.pi
    elif not sweep and turn > 0:
        turn -= 2 * math.pi
    for piece in range(1, _PIECES + 1):
        angle = first + turn * piece / _PIECES
        yield center[0] + radius * math.cos(angle), center[1] + radius * math.sin(angle)


def _bezier(points: list[Point]) -> Iterator[Point]:
    """Points along a Bezier curve with any number of control points."""
    for piece in range(1, _PIECES + 1):
        share = piece / _PIECES
        level = points
        while len(level) > 1:
            level = [
                (a[0] + (b[0] - a[0]) * share, a[1] + (b[1] - a[1]) * share)
                for a, b in itertools.pairwise(level)
            ]
        yield level[0]


def trace(path: str) -> list[list[Point]]:
    """Turn SVG path data into lines of points, one for each stroke."""
    tokens = _TOKEN.findall(path)
    lines: list[list[Point]] = []
    here: Point = (0.0, 0.0)
    # The last control point of the curve before, for the smooth commands.
    handle: Point | None = None
    command = ""
    at = 0

    def numbers(count: int) -> list[float]:
        nonlocal at
        at += count
        return [float(token) for token in tokens[at - count : at]]

    def points(count: int) -> list[Point]:
        origin = here if command.islower() else (0.0, 0.0)
        values = numbers(2 * count)
        return [
            (origin[0] + x, origin[1] + y) for x, y in zip(values[::2], values[1::2], strict=True)
        ]

    while at < len(tokens):
        if tokens[at].isalpha():
            command = tokens[at]
            at += 1
        kind = command.upper()
        new_handle: Point | None = None
        if kind == "M":
            here = points(1)[0]
            lines.append([here])
            # More pairs after a move are lines.
            command = "l" if command == "m" else "L"
            handle = None
            continue
        if kind == "Z":
            drawn = [lines[-1][0]]
        elif kind == "L":
            drawn = points(1)
        elif kind == "H":
            drawn = [(numbers(1)[0] + (here[0] if command == "h" else 0), here[1])]
        elif kind == "V":
            drawn = [(here[0], numbers(1)[0] + (here[1] if command == "v" else 0))]
        elif kind == "A":
            radius, _, _, large, sweep = numbers(5)
            drawn = list(_arc(here, radius, bool(large), bool(sweep), points(1)[0]))
        elif kind in "CSQT":
            controls = points({"C": 3, "S": 2, "Q": 2, "T": 1}[kind])
            if kind in "ST":
                before = handle or here
                controls.insert(0, (2 * here[0] - before[0], 2 * here[1] - before[1]))
            new_handle = controls[-2]
            drawn = list(_bezier([here, *controls]))
        else:
            raise ValueError(command)
        lines[-1].extend(drawn)
        here = lines[-1][-1]
        handle = new_handle
    return lines


@functools.cache
def mask(name: str, size: int) -> Image.Image:
    """Return the icon as a ``size`` by ``size`` mask: 255 where it is drawn."""
    large = Image.new("L", (size * OVERSAMPLE, size * OVERSAMPLE), 0)
    draw = ImageDraw.Draw(large)
    scale = size * OVERSAMPLE / GRID
    reach = STROKE / 2 * scale
    for path in _ICONS[name]:
        for line in trace(path):
            scaled = [(x * scale, y * scale) for x, y in line]
            draw.line(scaled, fill=255, width=round(2 * reach))
            # Round the ends and the corners.
            for x, y in scaled:
                draw.ellipse([x - reach, y - reach, x + reach, y + reach], fill=255)
    return large.reduce(OVERSAMPLE)
