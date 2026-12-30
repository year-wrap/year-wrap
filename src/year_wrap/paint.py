"""Smooth text and shapes, drawn too large and scaled down.

Text drawn at its final size has every letter moved to a whole pixel, which
makes the gaps between letters uneven, and Pillow draws shapes with hard edges.
Here both are drawn several times too large and scaled down.
"""

import functools
import math
from collections.abc import Sequence
from importlib import resources
from io import BytesIO

from PIL import Image, ImageDraw, ImageFont

SCALE = 4

type Color = tuple[int, int, int]


@functools.cache
def _font_bytes() -> bytes:
    return resources.files("year_wrap").joinpath("fonts", "Inter.ttf").read_bytes()


class Font:
    """The bundled typeface at one size and weight, measured in card pixels."""

    def __init__(self, size: int, weight: int) -> None:
        self.size = size
        self.weight = weight
        self._large = ImageFont.truetype(
            BytesIO(_font_bytes()), size * SCALE, layout_engine=ImageFont.Layout.BASIC
        )
        # Axes of the bundled file, in order: optical size (14 to 32), weight.
        # The optical size is that of the text as it is seen, not as drawn.
        self._large.set_variation_by_axes([float(min(32, max(14, size))), float(weight)])

    def getbbox(self, text: str, anchor: str = "ls") -> tuple[float, float, float, float]:
        """The box around the ink of ``text``, relative to its anchor."""
        left, top, right, bottom = self._large.getbbox(text, anchor=anchor)
        return left / SCALE, top / SCALE, right / SCALE, bottom / SCALE

    def getlength(self, text: str) -> float:
        """How far ``text`` advances."""
        return self._large.getlength(text) / SCALE

    def mask(self, text: str, shift: int) -> tuple[Image.Image, int, int]:
        """Draw ``text`` as a mask, ``shift`` fractions of a pixel to the right.

        Returns the mask, and where its corner lies from the start of the
        baseline.
        """
        left, top, right, bottom = self._large.getbbox(text, anchor="ls")
        across = math.floor((left + shift) / SCALE)
        down = math.floor(top / SCALE)
        width = math.ceil((right + shift) / SCALE) - across
        height = math.ceil(bottom / SCALE) - down
        large = Image.new("L", (max(width, 1) * SCALE, max(height, 1) * SCALE), 0)
        ImageDraw.Draw(large).text(
            (shift - across * SCALE, -down * SCALE), text, anchor="ls", fill=255, font=self._large
        )
        return large.reduce(SCALE), across, down


@functools.cache
def font(size: int, weight: int = 500) -> Font:
    """Return the bundled typeface at ``size`` and ``weight``."""
    return Font(size, weight)


@functools.lru_cache(maxsize=4096)
def _text_mask(face: Font, text: str, shift: int) -> tuple[Image.Image, int, int]:
    return face.mask(text, shift)


def text(
    draw: ImageDraw.ImageDraw,
    position: tuple[float, float],
    text: str,
    *,
    anchor: str,
    fill: Color,
    font: Font,
) -> None:
    """Draw one line of ``text`` on a baseline: anchor "ls", "ms" or "rs"."""
    if not text:
        return
    left = position[0] - {"l": 0.0, "m": 0.5, "r": 1.0}[anchor[0]] * font.getlength(text)
    whole, shift = divmod(round(left * SCALE), SCALE)
    mask, across, down = _text_mask(font, text, shift)
    draw.bitmap((whole + across, round(position[1]) + down), mask, fill=fill)


@functools.lru_cache(maxsize=256)
def _disc_mask(radius: int) -> Image.Image:
    side = 2 * radius * SCALE
    large = Image.new("L", (side, side), 0)
    ImageDraw.Draw(large).ellipse([0, 0, side - 1, side - 1], fill=255)
    return large.reduce(SCALE)


def disc(draw: ImageDraw.ImageDraw, left: int, top: int, radius: int, fill: Color) -> None:
    """Draw a filled circle whose box starts at ``left`` and ``top``."""
    draw.bitmap((left, top), _disc_mask(radius), fill=fill)


@functools.lru_cache(maxsize=256)
def _corner_masks(radius: int) -> tuple[Image.Image, ...]:
    whole = _disc_mask(radius)
    ends = (0, radius)
    return tuple(whole.crop((x, y, x + radius, y + radius)) for y in ends for x in ends)


def panel(
    draw: ImageDraw.ImageDraw,
    box: Sequence[float],
    *,
    fill: Color,
    radius: int,
    outline: Color | None = None,
    round_bottom: bool = True,
    width: int = 0,
) -> None:
    """Draw a rectangle with round corners. The last row and column are drawn."""
    left, top, right, bottom = (round(edge) for edge in box)
    if outline is not None and width:
        panel(draw, box, fill=outline, radius=radius)
        inner = (left + width, top + width, right - width, bottom - width)
        panel(draw, inner, fill=fill, radius=radius - width)
        return
    high = bottom - top + 1
    radius = max(0, min(radius, (right - left + 1) // 2, high // 2 if round_bottom else high))
    foot = radius if round_bottom else 0
    for x0, y0, x1, y1 in (
        (left + radius, top, right - radius, bottom),
        (left, top + radius, left + radius - 1, bottom - foot),
        (right - radius + 1, top + radius, right, bottom - foot),
    ):
        if x0 <= x1 and y0 <= y1:
            draw.rectangle([x0, y0, x1, y1], fill=fill)
    if not radius:
        return
    masks = _corner_masks(radius)
    beyond, below = right - radius + 1, bottom - radius + 1
    draw.bitmap((left, top), masks[0], fill=fill)
    draw.bitmap((beyond, top), masks[1], fill=fill)
    if round_bottom:
        draw.bitmap((left, below), masks[2], fill=fill)
        draw.bitmap((beyond, below), masks[3], fill=fill)
