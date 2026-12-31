"""Encoding of the cards as one animated GIF."""

from collections.abc import Sequence
from io import BytesIO

from PIL import Image, ImageDraw

from year_wrap.paint import Color
from year_wrap.render import GROWTH, HEIGHT, INTRO, STATS, WIDTH, Card, Theme

type Box = tuple[int, int, int, int]

FRAME_MS = 30
# How long each finished card stays on screen: longer the more there is to read.
HOLD_MS = {GROWTH: 4000, INTRO: 2500, STATS: 5000}
MOTION_FRAMES = 80
# Shades kept between a color and what it is drawn on, for smooth edges.
_SHADES = 6


def gif(cards: Sequence[Card]) -> bytes:
    """Encode the cards as steps of one looping animation.

    Each step counts its numbers up and then holds its finished card. The loop
    is cut at the first finished card: the file opens on it, so a preview that
    shows one frame shows a card and not zeros, and ends with its numbers
    counting up. The file carries image data, frame timing and the loop marker
    only.
    """
    finished = [card.frame(1.0) for card in cards]
    # One palette serves every frame. It is taken from the finished cards side
    # by side, so that it covers the colors of each.
    sheet = Image.new("RGB", (WIDTH * len(finished), HEIGHT))
    for index, image in enumerate(finished):
        sheet.paste(image, (WIDTH * index, 0))
    palette = _palette(sheet, cards[0].theme)

    indexed = []
    durations = []

    def hold(card: Card, last: Image.Image) -> None:
        indexed.append(_indexed(last, palette, card.photo_box))
        durations.append(HOLD_MS[card.page])

    def move(card: Card) -> None:
        for index in range(MOTION_FRAMES):
            frame = card.frame(index / MOTION_FRAMES)
            indexed.append(_indexed(frame, palette, card.photo_box))
            durations.append(FRAME_MS)

    hold(cards[0], finished[0])
    for card, last in zip(cards[1:], finished[1:], strict=True):
        move(card)
        hold(card, last)
    move(cards[0])

    buffer = BytesIO()
    indexed[0].save(
        buffer,
        append_images=indexed[1:],
        duration=durations,
        format="GIF",
        loop=0,
        optimize=False,
        save_all=True,
    )
    return buffer.getvalue()


def _palette(sheet: Image.Image, theme: Theme) -> Image.Image:
    """Choose the 256 colors of the file.

    The colors of the theme come first and are kept exactly, then the shades
    that smooth the edges of text and shapes. A photo gets what is left: were
    all chosen by how often they occur, it would crowd the others out.
    """
    exact = [theme.ground, theme.surface, theme.text, theme.muted, theme.accent]
    exact += [theme.accent_deep, theme.line, theme.quiet]
    chosen = list(exact)

    def add(color: Color, apart: int) -> None:
        # Pillow matches colors in steps of four, so a near neighbor of a
        # theme color would be drawn in its place.
        clear = all(_distance(color, other) >= 8 for other in exact)
        if len(chosen) < 256 and clear and all(_distance(color, c) >= apart for c in chosen):
            chosen.append(color)

    for behind in (theme.ground, theme.surface):
        for front in (theme.text, theme.muted, theme.accent, theme.line, theme.surface):
            for step in range(1, _SHADES):
                red, green, blue = (
                    round(low + (high - low) * step / _SHADES)
                    for low, high in zip(behind, front, strict=True)
                )
                add((red, green, blue), 4)
    common = sheet.quantize(colors=256, dither=Image.Dither.NONE, method=Image.Quantize.MEDIANCUT)
    values = common.getpalette() or []
    # Most common first, so that what is left out matters least.
    counts = common.histogram()
    order = sorted(range(len(values) // 3), key=lambda index: (-counts[index], index))
    # Colors well apart first, then any that still find room.
    for apart in (4, 1):
        for index in order:
            add((values[3 * index], values[3 * index + 1], values[3 * index + 2]), apart)

    palette = Image.new("P", (1, 1))
    palette.putpalette([value for color in chosen for value in color])
    return palette


def _indexed(frame: Image.Image, palette: Image.Image, photo: Box | None) -> Image.Image:
    """Reduce a frame to the colors of the palette.

    Only the photo is dithered: that hides the steps between its colors, and
    would put specks around text. It does not move, so its dots do not either.
    """
    image = frame.quantize(dither=Image.Dither.NONE, palette=palette)
    if photo is not None:
        dithered = frame.crop(photo).quantize(dither=Image.Dither.FLOYDSTEINBERG, palette=palette)
        mask = Image.new("1", dithered.size, 0)
        ImageDraw.Draw(mask).ellipse([0, 0, mask.width - 1, mask.height - 1], fill=1)
        image.paste(dithered, photo[:2], mask)
    return image


def _distance(one: Color, other: Color) -> int:
    return max(abs(a - b) for a, b in zip(one, other, strict=True))
