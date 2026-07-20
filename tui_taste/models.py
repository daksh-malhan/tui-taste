"""Rect, Blob, FileId dataclasses + geometry helpers (half-open rects)."""

from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class FileId:
    realpath: str
    mtime_ns: int

    @staticmethod
    def of(path: str) -> FileId | None:
        try:
            rp = os.path.realpath(path)
            st = os.stat(rp)
        except OSError:
            return None
        return FileId(realpath=rp, mtime_ns=st.st_mtime_ns)


@dataclass(frozen=True)
class Rect:
    x: int
    y: int
    w: int
    h: int

    def area(self) -> int:
        return self.w * self.h

    def intersection(self, o: Rect) -> Rect | None:
        x0 = max(self.x, o.x)
        y0 = max(self.y, o.y)
        x1 = min(self.x + self.w, o.x + o.w)
        y1 = min(self.y + self.h, o.y + o.h)
        if x1 <= x0 or y1 <= y0:
            return None
        return Rect(x0, y0, x1 - x0, y1 - y0)

    def intersects(self, o: Rect) -> bool:
        return self.intersection(o) is not None

    def contains(self, o: Rect) -> bool:
        return (
            o.x >= self.x
            and o.y >= self.y
            and o.x + o.w <= self.x + self.w
            and o.y + o.h <= self.y + self.h
        )


@dataclass
class Blob:
    fid: FileId
    src_w: int
    src_h: int
    rect: Rect | None  # None => deferred
    stacked: bool
    renderable: object | None
    w_frac: float = 0.0  # persisted % of term width => rescales proportionally on resize
    link: str = ""  # clickable target (cosmos source / cdn url); "" => not clickable
    meta_text: str = ""  # lowercased scraped text (title/author/tags/desc) for search
    # Remote items live in the raster cache, not beside a links.json, so their
    # registry entry rides on the blob. None => local file (meta via meta_for).
    meta: dict | None = None

    @property
    def kind(self) -> str:
        """"image" or "video" — video blobs paint a play badge and animate in the card."""
        return (self.meta or {}).get("kind", "image")
