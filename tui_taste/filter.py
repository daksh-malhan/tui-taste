"""Search/filter matching: build a per-blob text haystack from scraped metadata
(title/author/tags/desc) plus a coarse dominant-color name, and substring-match a
query against it. Pure functions — no I/O, no mutation (called on the app thread)."""

from __future__ import annotations

Rgb = tuple[int, int, int]

# coarse basic-color palette: dominant blob color -> the nearest name, so a query
# like "blue" filters by color. Small on purpose (ponytail: names people type).
_COLORS: dict[str, Rgb] = {
    "red": (200, 40, 40),
    "orange": (230, 130, 30),
    "yellow": (230, 220, 50),
    "green": (50, 170, 60),
    "blue": (50, 90, 200),
    "purple": (140, 60, 190),
    "pink": (230, 120, 180),
    "brown": (130, 80, 40),
    "black": (20, 20, 20),
    "white": (235, 235, 235),
    "gray": (128, 128, 128),
}


def search_text(meta: dict) -> str:
    """Lowercased haystack from the scraped text fields; "" when nothing recorded."""
    parts = [str(meta.get(k, "")) for k in ("title", "author", "tags", "desc")]
    return " ".join(p for p in parts if p).lower()


def matches(query: str, hay: str) -> bool:
    """Case-insensitive substring match; an empty/blank query matches everything."""
    q = query.strip().lower()
    return not q or q in hay


def dominant_rgb(ab) -> Rgb:
    """Mean color across an AsciiBlob's cells (both packed pixels per cell). No
    decode — reads the already-rendered in-memory cells, so it's app-thread safe."""
    n = len(ab.cells)
    if not n:
        return (128, 128, 128)
    r = g = b = 0
    for top, bot in ab.cells:
        r += top[0] + bot[0]
        g += top[1] + bot[1]
        b += top[2] + bot[2]
    d = 2 * n
    return (r // d, g // d, b // d)


def color_name(rgb: Rgb) -> str:
    """Nearest basic-color name for an RGB triple (squared-Euclidean)."""
    r, g, b = rgb
    return min(_COLORS,
               key=lambda k: (_COLORS[k][0] - r) ** 2
               + (_COLORS[k][1] - g) ** 2 + (_COLORS[k][2] - b) ** 2)
