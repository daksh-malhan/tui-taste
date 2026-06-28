"""Cluster 2.1 — spatial free-list (MaxRects subtraction + containment prune).

State = list of free rects covering the empty viewport. Free rects MAY overlap
each other by design; the invariants are:
  (a) no free rect intersects any occupied rect,
  (b) every empty viewport cell is covered by >=1 free rect.
"""

from __future__ import annotations

from .models import Rect

FULL: list[Rect] = []  # candidate_regions returns this (empty) when nothing fits


class FreeList:
    def __init__(self, w: int, h: int):
        self.W = w
        self.H = h
        self._free: list[Rect] = [Rect(0, 0, w, h)] if w > 0 and h > 0 else []
        self._occupied: list[Rect] = []  # for check() only

    @property
    def free_rects(self) -> list[Rect]:
        return list(self._free)

    def fits(self, w: int, h: int) -> bool:
        return any(f.w >= w and f.h >= h for f in self._free)

    def candidate_regions(self, w: int, h: int) -> list[Rect]:
        """Valid top-left coords for a w×h blob, as half-open Rects (+1 sizing)."""
        out = []
        for f in self._free:
            if f.w >= w and f.h >= h:
                out.append(Rect(f.x, f.y, f.w - w + 1, f.h - h + 1))
        return out

    def place(self, rect: Rect) -> None:
        """Subtract `rect` from the free-list (MaxRects) then prune contained."""
        self._occupied.append(rect)
        new_free: list[Rect] = []
        for f in self._free:
            if not f.intersects(rect):
                new_free.append(f)
                continue
            new_free.extend(_slabs(f, rect))
        self._free = _prune(new_free)

    def check(self) -> None:
        """Raise AssertionError on invariant violation (test use)."""
        for f in self._free:
            for o in self._occupied:
                assert not f.intersects(o), f"free {f} intersects occupied {o}"
        occ = _cells(self._occupied)
        free = _cells(self._free)
        for y in range(self.H):
            for x in range(self.W):
                if (x, y) not in occ:
                    assert (x, y) in free, f"empty cell {(x, y)} uncovered"


def _slabs(f: Rect, o: Rect) -> list[Rect]:
    """Up to four axis-aligned remainder slabs of free rect f minus occupied o."""
    out = []
    if o.x > f.x:  # left
        out.append(Rect(f.x, f.y, o.x - f.x, f.h))
    if o.x + o.w < f.x + f.w:  # right
        out.append(Rect(o.x + o.w, f.y, f.x + f.w - (o.x + o.w), f.h))
    if o.y > f.y:  # top
        out.append(Rect(f.x, f.y, f.w, o.y - f.y))
    if o.y + o.h < f.y + f.h:  # bottom
        out.append(Rect(f.x, o.y + o.h, f.w, f.y + f.h - (o.y + o.h)))
    return [r for r in out if r.w > 0 and r.h > 0]


def _prune(rects: list[Rect]) -> list[Rect]:
    """Drop rects fully contained in another (and exact dups)."""
    kept: list[Rect] = []
    for i, r in enumerate(rects):
        if any(j != i and o.contains(r) and (o != r or j < i) for j, o in enumerate(rects)):
            continue
        kept.append(r)
    return kept


def _cells(rects: list[Rect]) -> set[tuple[int, int]]:
    cells: set[tuple[int, int]] = set()
    for r in rects:
        for y in range(r.y, r.y + r.h):
            for x in range(r.x, r.x + r.w):
                cells.add((x, y))
    return cells
