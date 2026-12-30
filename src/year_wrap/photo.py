"""Loading of the profile photo the user supplies.

The photo is a local file the user names, or bytes downloaded from a URL the
user gave. Only its pixels are used: no metadata from it reaches the output
file.
"""

import os
from io import BytesIO
from pathlib import Path
from typing import IO

from PIL import Image, ImageOps

from year_wrap.errors import InputError

FORMATS = ("JPEG", "PNG", "WEBP")
MAX_FILE_BYTES = 20 * 1024 * 1024
MAX_PIXELS = 40_000_000
SIZE = 560

_UNREADABLE = "photo: not a readable JPEG, PNG or WebP image"


def load(source: Path | bytes, ground: tuple[int, int, int]) -> Image.Image:
    """Return the photo as a square RGB image, ``SIZE`` pixels a side.

    ``source`` is the path of a file, or the bytes of one already downloaded.
    The photo is turned upright, cropped to its center square and scaled.
    Transparent areas take the color ``ground``.
    """
    if isinstance(source, bytes):
        return _prepare(BytesIO(source), ground)
    try:
        size = os.stat(source).st_size
    except OSError:
        raise InputError("photo: file not found or not readable") from None
    if size > MAX_FILE_BYTES:
        raise InputError("photo: file is larger than the 20 MB limit")
    try:
        with open(source, "rb") as stream:
            return _prepare(stream, ground)
    except OSError:
        raise InputError(_UNREADABLE) from None


def _prepare(stream: IO[bytes], ground: tuple[int, int, int]) -> Image.Image:
    try:
        with Image.open(stream, formats=FORMATS) as opened:
            if opened.width * opened.height > MAX_PIXELS:
                raise InputError("photo: image has more than 40 million pixels")
            upright = ImageOps.exif_transpose(opened).convert("RGBA")
    except InputError:
        raise
    except Exception:
        # Whatever the image library raised may quote the file, so it is dropped.
        raise InputError(_UNREADABLE) from None

    side = min(upright.size)
    left, top = (upright.width - side) // 2, (upright.height - side) // 2
    square = upright.crop((left, top, left + side, top + side))
    square = square.resize((SIZE, SIZE), Image.Resampling.LANCZOS)
    flat = Image.new("RGBA", square.size, (*ground, 255))
    flat.alpha_composite(square)
    return flat.convert("RGB")
