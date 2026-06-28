"""Cluster 3 — center `uncdax` box: geometry, 50-style pool, per-letter wave."""

from __future__ import annotations

import colorsys
import random

from rich.color import Color
from rich.style import Style

from .config import (
    BOX_H,
    BOX_W,
    STYLE_INTERVAL,
    STYLE_JITTER_MAX,
    STYLE_STAGGER,
    TEXT,
)
from .models import Rect

BOX_BG = (0, 0, 0)  # = terminal/canvas bg: box blends in, only the letters show; contrast ref

_ATTRS = (  # 5 attribute sets -> x10 colors = 50 unique styles
    {},
    {"bold": True},
    {"italic": True},
    {"underline": True},
    {"bold": True, "italic": True},
)


def box_width(text: str) -> int:
    """Box cols for `text`: n letters spaced 1 apart (2n-1) + pad(1) each side."""
    return 2 * len(text) + 1


def box_rect(term_w: int, term_h: int, box_w: int = BOX_W) -> Rect:
    """box_w×BOX_H centered at viewport midpoint, clamped to tiny viewports."""
    w = min(box_w, max(0, term_w))
    h = min(BOX_H, max(0, term_h))
    x = max(0, (term_w - w) // 2)
    y = max(0, (term_h - h) // 2)
    return Rect(x, y, w, h)


# --- WCAG relative-luminance contrast (vs BOX_BG) ---


def _lin(c: float) -> float:
    return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4


def _luminance(rgb: tuple[int, int, int]) -> float:
    r, g, b = (_lin(v / 255) for v in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(fg: tuple[int, int, int], bg: tuple[int, int, int] = BOX_BG) -> float:
    lo, hi = sorted((_luminance(fg), _luminance(bg)))
    return (hi + 0.05) / (lo + 0.05)


def _palette() -> list[tuple[int, int, int]]:
    """Deterministic pastel hue sweep; keep first 10 colors that clear 4.5:1."""
    out: list[tuple[int, int, int]] = []
    for i in range(16):
        h = i / 16
        r, g, b = colorsys.hsv_to_rgb(h, 0.45, 1.0)
        rgb = (round(r * 255), round(g * 255), round(b * 255))
        if contrast(rgb) >= 4.6 and rgb not in out:  # small margin over 4.5
            out.append(rgb)
        if len(out) == 10:
            break
    if len(out) < 10:  # pragma: no cover - palette is fixed, this never trips
        raise RuntimeError(f"only {len(out)} contrast-passing colors")
    return out


def build_style_pool() -> list[Style]:
    """Exactly 50 unique Rich styles, each ≥4.5:1 contrast vs BOX_BG."""
    pool = [
        Style(color=Color.from_rgb(*rgb), **attrs)
        for rgb in _palette()
        for attrs in _ATTRS
    ]
    assert len(pool) == 50
    return pool


class StyleWave:
    """Per-letter wave: shared per-cycle jitter + i*STYLE_STAGGER left→right ripple."""

    def __init__(self, rng: random.Random, pool: list[Style], n: int = len(TEXT)):
        self.pool = pool
        self.n = n  # letter count — per-page text sets its own length
        self._base = rng.getrandbits(32)

    def _cycle(self, c: int) -> tuple[float, list[Style]]:
        """(shared_jitter, [style per letter]) for cycle c — deterministic in c."""
        r = random.Random(self._base * 1_000_003 + c)
        jitter = r.uniform(0, STYLE_JITTER_MAX)
        styles = [r.choice(self.pool) for _ in range(self.n)]
        return jitter, styles

    def update_time(self, c: int, i: int) -> float:
        """Absolute time column i updates within cycle c (shared jitter + stagger)."""
        jitter, _ = self._cycle(c)
        return c * STYLE_INTERVAL + jitter + i * STYLE_STAGGER

    def letter_styles(self, now: float) -> list[Style]:
        """Current style of each of the 6 letters at time `now`."""
        c0 = int(now // STYLE_INTERVAL)
        out: list[Style] = []
        for i in range(self.n):
            style = self.pool[0]  # before the first tick ever fires
            for c in (c0, c0 - 1, c0 - 2):  # latest cycle whose tick has passed
                if c < 0:
                    continue
                if self.update_time(c, i) <= now:
                    style = self._cycle(c)[1][i]
                    break
            out.append(style)
        return out
