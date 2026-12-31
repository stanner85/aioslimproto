"""Render optional local LMS bitmap fonts and a CJK fallback for graphic VFDs."""

from __future__ import annotations

from functools import lru_cache
import os
from pathlib import Path
import re

from PIL import Image, ImageDraw, ImageFont, ImageOps


@lru_cache(maxsize=6)
def _atlas(path: Path) -> tuple[Image.Image, ...]:
    with Image.open(path) as source:
        image = source.convert("L")
    # The 33rd row marks each glyph's horizontal extent in character-code order.
    markers = image.crop((0, 32, image.width, 33)).tobytes()
    ink = ImageOps.invert(image).convert("1")
    return tuple(
        ink.crop((m.start(), 0, m.end(), 32)) for m in re.finditer(b"\xff+", markers)
    )


@lru_cache(maxsize=3)
def _fallback(path: Path, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(path), size)


def render_vfd(
    width: int,
    line_one: str,
    line_two: str,
    fullscreen: str,
    *,
    scroll: bool = False,
    viewport: int | None = None,
    font_dir: str | None = None,
    progress: tuple[int, int] | None = None,
) -> tuple[Image.Image, Image.Image | None] | None:
    """Render the static screen and, when supported, a separate scrolling title."""
    if not (directory := font_dir or os.getenv("SLIMPROTO_FONT_DIR")):
        return None
    root = Path(directory)
    suffix = "_n" if width == 160 else ""
    result = Image.new("1", (width, 32))
    visible = viewport or width
    scrolling = None
    rows = (
        [("full", 2, fullscreen, 0, 32)]
        if fullscreen
        else [
            ("standard", 1, line_one, 0, 12),
            ("standard", 2, line_two, 13, 19),
        ]
    )
    for style, row, text, top, height in rows:
        path = root / f"{style}{suffix}.{row}.font.bmp"
        if not path.is_file():
            return None
        glyphs = _atlas(path)
        can_scroll = scroll and row == 2 and not fullscreen
        line = Image.new("1", (width * 9 if can_scroll else visible, 32))
        x = 0
        for char in text:
            if x >= line.width:
                break
            if 32 <= ord(char) < 127:
                glyph = glyphs[ord(char)]
                line.paste(glyph, (x, 0))
                advance = glyph.width
            else:
                fallback = root / "NotoSansCJKjp-Regular.otf"
                if not fallback.is_file():
                    return None
                font = _fallback(fallback, height - 1)
                left, upper, right, lower = font.getbbox(char)
                advance = max(1, right - left)
                y = top + (height - lower + upper) // 2 - upper
                ImageDraw.Draw(line).text((x - left, y), char, font=font, fill=255)
            x += advance + glyphs[0].width
        length = min(x - glyphs[0].width, line.width)
        if can_scroll and length > visible:
            scrolling = line.crop((0, 0, length, 32))
            continue
        offset = max(0, (width - length) // 2) if fullscreen else 0
        result.paste(line, (offset, 0), line)
        if row == 1 and progress and progress[1] > 0:
            _progress(result, glyphs, visible, max(0, length), *progress)
    return result, scrolling


def _progress(
    image: Image.Image,
    glyphs: tuple[Image.Image, ...],
    visible: int,
    artist_end: int,
    elapsed: int,
    duration: int,
) -> None:
    """Fit remaining time and a bar between the artist and the meter."""
    elapsed = min(duration, max(0, elapsed))
    minutes, seconds = divmod(duration - elapsed, 60)
    x = visible
    for char in reversed(f"-{minutes}:{seconds:02d}"):
        glyph = glyphs[ord(char)]
        x -= glyph.width
        image.paste(glyph, (x, 0))
        x -= glyphs[0].width
    draw = ImageDraw.Draw(image)
    draw.rectangle((x - 3, 0, x, 11), fill=0)
    left, right = artist_end + 6, x - 6
    if right - left >= 12:
        draw.rectangle((left, 2, right, 8), outline=255)
        filled = round((right - left - 3) * elapsed / duration)
        if filled:
            draw.rectangle((left + 2, 4, left + 1 + filled, 6), fill=255)
