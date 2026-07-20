"""Image -> colored-ASCII converter with two-tier LRU cache + color fallback."""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass
from functools import lru_cache

from PIL import Image, ImageEnhance, ImageOps
from rich.color import Color
from rich.segment import Segment
from rich.style import Style

from .config import DECODE_CACHE_SIZE, MAX_BLOB_CELLS, RENDER_CACHE_SIZE
from .models import FileId

log = logging.getLogger("tui_taste")

HALF = "▀"  # upper half block: fg color = top pixel, bg color = bottom pixel


def load_image(src) -> Image.Image | None:
    """Open + normalize: exif_transpose, animated->first frame, alpha->black RGB.

    `src` is a path or any file-like object (the raster cache hands it downloaded
    bytes, so remote items normalize through exactly this path).
    Returns None (logged) on corrupt/unsupported/permission/missing.
    """
    try:
        img = Image.open(src)
        img.load()  # force decode of first frame; catches truncation
        img = ImageOps.exif_transpose(img)
        if img.mode in ("RGBA", "LA", "P"):
            img = img.convert("RGBA")
            bg = Image.new("RGBA", img.size, (0, 0, 0, 255))
            img = Image.alpha_composite(bg, img).convert("RGB")
        else:
            img = img.convert("RGB")
        return img
    except (OSError, ValueError, Image.DecompressionBombError) as e:
        log.warning("skip %s: %s", src, e)
        return None


@lru_cache(maxsize=DECODE_CACHE_SIZE)
def decode_cache(fid: FileId) -> Image.Image | None:
    """Decoded RGB image cached per (realpath, mtime)."""
    return load_image(fid.realpath)


def dominant_color(fid: FileId) -> tuple[int, int, int]:
    """A prominent, saturated color of the image for card theming (averaging
    washes everything to grey, so quantize + score on frequency × saturation ×
    mid-brightness instead). Grey fallback if unreadable."""
    img = decode_cache(fid)
    if img is None:
        return (170, 170, 170)
    q = img.resize((96, 96)).quantize(colors=8).convert("RGB")
    counts = q.getcolors(96 * 96) or []
    if not counts:
        return (170, 170, 170)

    def score(item: tuple) -> float:
        cnt, (r, g, b) = item
        sat = max(r, g, b) - min(r, g, b)  # 0 for grey
        lum = (r + g + b) / 3
        bright = 1.0 if 30 < lum < 235 else 0.3  # avoid near-black/white themes
        return cnt * (sat + 25) * bright

    return max(counts, key=score)[1]


def decoded_size(fid: FileId) -> tuple[int, int]:
    """Source pixel size from the header only (no full decode => huge images
    don't block the app thread; the worker's convert does the heavy decode)."""
    try:
        with Image.open(fid.realpath) as img:
            w, h = img.size
            orient = img.getexif().get(0x0112, 1)  # EXIF Orientation
    except (OSError, ValueError, Image.DecompressionBombError) as e:
        log.warning("skip %s: %s", fid.realpath, e)
        return (0, 0)
    if orient in (5, 6, 7, 8):  # 90/270° rotations swap w/h (matches exif_transpose)
        w, h = h, w
    return w, h


def clamp_cells(w: int, h: int) -> tuple[int, int]:
    """Apply MAX_BLOB_CELLS cap, preserving aspect ratio."""
    if w * h <= MAX_BLOB_CELLS:
        return w, h
    scale = math.sqrt(MAX_BLOB_CELLS / (w * h))
    return max(1, int(w * scale)), max(1, int(h * scale))


Rgb = tuple[int, int, int]


@dataclass(frozen=True)
class AsciiBlob:
    """Rich renderable: one half-block Segment per cell (count == w*h).

    Each cell packs TWO vertical pixels — `fg` (top) + `bg` (bottom) — via the
    `▀` glyph, so vertical resolution is doubled at the same cell footprint.
    """

    w: int
    h: int
    cells: tuple[tuple[Rgb, Rgb], ...]  # row-major (fg_top, bg_bottom), len == w*h

    def __rich_console__(self, console, options):
        for y in range(self.h):
            for x in range(self.w):
                fg, bg = self.cells[y * self.w + x]
                yield Segment(HALF, Style(color=Color.from_rgb(*fg),
                                          bgcolor=Color.from_rgb(*bg)))
            yield Segment("\n")


def _enhance(img: Image.Image) -> Image.Image:
    """Make blobs legible: per-image autocontrast (stretches the real tonal
    range), then punchier color + a brightness lift so dark areas still read on
    the black canvas. Identity on uniform / already-full-range images, so it
    never distorts a flat test fixture."""
    img = ImageOps.autocontrast(img, cutoff=1, preserve_tone=True)
    img = ImageEnhance.Color(img).enhance(1.3)
    img = ImageEnhance.Brightness(img).enhance(1.15)
    return img


def blob_from_image(img: Image.Image, aw: int, ah: int) -> AsciiBlob:
    """Sample an RGB image into aw × ah half-block cells (2 pixel-rows per cell).

    Split out of `render_cache` so video frames — which arrive as raw pixels, not
    a file — reach the canvas through the exact same sampling + enhancement.
    """
    small = _enhance(img.resize((aw, ah * 2), Image.LANCZOS))  # 2 pixel-rows per cell
    px = small.load()
    cells = []
    for y in range(ah):
        for x in range(aw):
            cells.append((px[x, 2 * y][:3], px[x, 2 * y + 1][:3]))
    return AsciiBlob(aw, ah, tuple(cells))


@lru_cache(maxsize=RENDER_CACHE_SIZE)
def render_cache(fid: FileId, aw: int, ah: int) -> AsciiBlob | None:
    """Rendered half-block blob cached per (fid, actual_w, actual_h).

    Color system is NOT part of the key: cells hold raw 24-bit RGB; Rich
    downgrades truecolor->256/standard at render time.
    """
    img = decode_cache(fid)
    if img is None:
        return None
    return blob_from_image(img, aw, ah)


def convert(
    fid: FileId, w: int, h: int, color_system: str
) -> tuple[AsciiBlob, int, int] | None:
    """Convert fid to an AsciiBlob of clamped size; returns (renderable, actual_w, actual_h).

    Returns None if the source image is unreadable. (color_system kept in the
    signature per contract; Rich applies it at render time, not in the cache.)
    """
    aw, ah = clamp_cells(w, h)
    blob = render_cache(fid, aw, ah)
    if blob is None:
        return None
    return blob, aw, ah
