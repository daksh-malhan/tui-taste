"""Cluster 2 — layout engine: sizing, placement, stacking. (box wiring in C3)."""

from __future__ import annotations

import colorsys
import logging
import random

from .config import BLOB_W_PCT, CELL_ASPECT, MIN_CELL
from .convert import clamp_cells, decoded_size, dominant_color
from .fetch import meta_for
from .filter import search_text
from .freelist import FreeList
from .models import Blob, FileId, Rect

log = logging.getLogger("tui_taste")

_SAMPLE_TRIES = 30  # random samples before exhaustive fallback

# Arrangement modes cycled by the app's `m` key. scatter = free-list spread
# (default), grid = tidy shelf pack, color = shelf pack ordered by dominant hue.
LAYOUT_MODES = ("scatter", "grid", "color")


class Layout:
    def __init__(self, term_w: int, term_h: int, rng: random.Random, *, box: Rect | None = None):
        self.term_w = term_w
        self.term_h = term_h
        self.rng = rng
        self.box = box
        self.blobs: list[Blob] = []
        self.freelist = FreeList(term_w, term_h)
        self.mode = "scatter"  # arrangement; arrange() switches, relayout() preserves

    def _size_from_frac(self, src_w: int, src_h: int, frac: float) -> tuple[int, int] | None:
        """Compute clamped (w, h) for a fixed width fraction. None => below MIN_CELL."""
        if src_w <= 0 or src_h <= 0:
            return None
        w = round(frac * self.term_w)
        h = round(src_h / src_w * w / CELL_ASPECT)
        w = min(w, self.term_w)
        h = min(h, self.term_h)
        w, h = clamp_cells(w, h)
        if w < MIN_CELL[0] or h < MIN_CELL[1]:
            return None
        return w, h

    def _draw_frac(self) -> float:
        """Width fraction biased small: triangular with the mode at the low end."""
        lo, hi = BLOB_W_PCT
        return self.rng.triangular(lo, hi, lo)

    def size_for(self, src_w: int, src_h: int) -> tuple[int, int] | None:
        """% width + aspect + dual clamp + clamp_cells. None => below MIN_CELL."""
        if src_w <= 0 or src_h <= 0:
            return None
        return self._size_from_frac(src_w, src_h, self._draw_frac())

    def coverage(self, rect: Rect) -> float:
        """box∩rect / rect.area, or 0.0 when no box (C2 stub)."""
        if self.box is None:
            return 0.0
        inter = self.box.intersection(rect)
        return inter.area() / rect.area() if inter else 0.0

    def place(self, blob: Blob, size: tuple[int, int] | None = None) -> bool:
        """Seeded random valid position via free-list, else stacking. False => deferred.

        Default size comes from the blob's persisted `w_frac` (set when first made),
        so re-placing on resize rescales proportionally to the new terminal width.
        Pass an explicit `size` to override (bypasses the fraction + MIN_CELL gate).
        """
        if size is None:
            if not blob.w_frac:  # defensive: blobs are normally made via _make_blob
                blob.w_frac = self._draw_frac()
            size = self._size_from_frac(blob.src_w, blob.src_h, blob.w_frac)
        if size is None:
            blob.rect = None
            return False
        w, h = size

        pos = self._pick(self.freelist.candidate_regions(w, h), w, h)
        if pos is not None:
            rect = Rect(pos[0], pos[1], w, h)
            self.freelist.place(rect)
            blob.rect, blob.stacked = rect, False
            return True

        pos = self._stack_pick(w, h)  # FULL => stacking search
        if pos is not None:
            blob.rect, blob.stacked = Rect(pos[0], pos[1], w, h), True
            return True

        blob.rect = None  # deferred
        return False

    def _ok(self, x: int, y: int, w: int, h: int) -> bool:
        return self.coverage(Rect(x, y, w, h)) <= 0.25

    def _spread(self, cands: list[tuple[int, int]], w: int, h: int) -> tuple[int, int]:
        """Of the valid candidates, the one farthest from already-placed blobs
        (max of the min center-distance) — disperses blobs instead of clumping."""
        placed = [b.rect for b in self.blobs if b.rect is not None]
        if not placed:
            return self.rng.choice(cands)

        def min_dist2(p: tuple[int, int]) -> int:
            cx, cy = 2 * p[0] + w, 2 * p[1] + h  # 2× center (avoids float)
            return min((cx - (2 * r.x + r.w)) ** 2 + (cy - (2 * r.y + r.h)) ** 2
                       for r in placed)

        return max(cands, key=min_dist2)

    def _pick(self, regions: list[Rect], w: int, h: int) -> tuple[int, int] | None:
        """Pick a coverage-compliant, well-spread top-left from candidate regions."""
        cands: list[tuple[int, int]] = []
        for _ in range(_SAMPLE_TRIES):
            if not regions:
                break
            reg = self.rng.choice(regions)
            x = self.rng.randint(reg.x, reg.x + reg.w - 1)
            y = self.rng.randint(reg.y, reg.y + reg.h - 1)
            if self._ok(x, y, w, h):
                cands.append((x, y))
        if cands:
            return self._spread(cands, w, h)
        if self.box is not None:  # exhaustive only matters once a box can reject
            for reg in regions:
                for y in range(reg.y, reg.y + reg.h):
                    for x in range(reg.x, reg.x + reg.w):
                        if self._ok(x, y, w, h):
                            return x, y
        return None

    def _stack_pick(self, w: int, h: int) -> tuple[int, int] | None:
        if w > self.term_w or h > self.term_h:
            return None
        cands: list[tuple[int, int]] = []
        for _ in range(_SAMPLE_TRIES):
            x = self.rng.randint(0, self.term_w - w)
            y = self.rng.randint(0, self.term_h - h)
            if self._ok(x, y, w, h):
                cands.append((x, y))
        if cands:
            return self._spread(cands, w, h)
        if self.box is not None:
            for y in range(self.term_h - h + 1):
                for x in range(self.term_w - w + 1):
                    if self._ok(x, y, w, h):
                        return x, y
        return None

    def _make_blob(self, fid: FileId) -> Blob | None:
        """Decode size, draw the width fraction, skip (logged) if unreadable / < MIN_CELL."""
        sw, sh = decoded_size(fid)
        if sw == 0 or sh == 0:
            log.warning("skip unreadable %s", fid.realpath)
            return None
        frac = self._draw_frac()
        if self._size_from_frac(sw, sh, frac) is None:
            log.info("skip below MIN_CELL: %s", fid.realpath)
            return None
        b = Blob(fid=fid, src_w=sw, src_h=sh, rect=None, stacked=False, renderable=None)
        b.w_frac = frac
        meta = meta_for(fid.realpath)  # one read: url (link) + text (search haystack)
        b.link = meta.get("url", "")
        b.meta_text = search_text(meta)
        return b

    def _rebuild_freelist(self) -> None:
        """Reconstruct free space from currently-placed (non-stacked) rects."""
        self.freelist = FreeList(self.term_w, self.term_h)
        for b in self.blobs:
            if b.rect is not None and not b.stacked:
                self.freelist.place(b.rect)

    def populate(self, fids: list[FileId]) -> None:
        """Place each readable file once (sorted by realpath for reproducibility)."""
        for fid in sorted(fids, key=lambda f: f.realpath):
            blob = self._make_blob(fid)
            if blob is None:
                continue
            self.blobs.append(blob)
            self.place(blob)
        self.assert_invariant()  # launch is a layout-affecting event

    def add(self, fid: FileId) -> Blob | None:
        """Place a newly-seen file into current free space; existing blobs untouched."""
        blob = self._make_blob(fid)
        if blob is None:
            return None
        self.blobs.append(blob)
        self.place(blob)
        self.assert_invariant()
        return blob

    def modify(self, blob: Blob, fid: FileId) -> None:
        """Re-identify a changed file: re-read size/aspect, free old rect, re-place."""
        sw, sh = decoded_size(fid)
        blob.fid = fid
        blob.src_w, blob.src_h = sw, sh
        meta = meta_for(fid.realpath)
        blob.link = meta.get("url", "")
        blob.meta_text = search_text(meta)
        blob.rect, blob.stacked, blob.renderable = None, False, None
        self._rebuild_freelist()  # the old rect is now free
        if sw and sh:
            self.place(blob)
        self.assert_invariant()

    def remove(self, blob: Blob) -> None:
        """Drop a deleted file's blob and free its rect."""
        self.blobs.remove(blob)
        self._rebuild_freelist()
        self.assert_invariant()

    def relayout(self, term_w: int, term_h: int, box_w: int | None = None) -> None:
        """Rebuild free-list + re-place all blobs (box re-centered on new size).

        `box_w` is the *logical* box width (box_width(text)); the app passes it so
        a per-page text of a different length keeps the right width across resize.
        None => keep the current width (box_rect clamps, so self.box.w is only the
        right fallback when the caller has no live text — existing direct callers).
        """
        self.term_w, self.term_h = term_w, term_h
        if self.box is not None:  # box follows the viewport, else coverage uses a stale rect
            from .box import box_rect

            self.box = box_rect(term_w, term_h, box_w if box_w is not None else self.box.w)
        self.freelist = FreeList(term_w, term_h)
        for b in self.blobs:
            b.rect, b.stacked = None, False
        self._place_all()  # honors self.mode, so resize keeps the arrangement
        self.assert_invariant()

    # --- arrangement modes (scatter / grid / color) -----------------------------
    def arrange(self, mode: str) -> None:
        """Switch to `mode` and re-place every blob. Mode persists (relayout reads
        it), so a later resize keeps the arrangement. Sizes still come from each
        blob's `w_frac` — only positions change between modes."""
        self.mode = mode
        self.freelist = FreeList(self.term_w, self.term_h)
        for b in self.blobs:
            b.rect, b.stacked = None, False
        self._place_all()
        self.assert_invariant()

    def _place_all(self) -> None:
        """(Re)place all blobs into the current empty viewport per self.mode."""
        if self.mode == "scatter":
            for b in self.blobs:
                self.place(b)
        else:  # grid / color share shelf packing; color just reorders first
            order = sorted(self.blobs, key=self._hue) if self.mode == "color" else self.blobs
            self._shelf_pack(order)

    def _hue(self, blob: Blob) -> float:
        """Dominant-color hue in [0, 1) for the rainbow sort; grey / unreadable
        blobs have no hue so they park at the end (1.0). Reuses the card-theming
        dominant_color so no new color analysis is introduced."""
        if blob.fid is None:
            return 1.0
        r, g, b = dominant_color(blob.fid)
        if max(r, g, b) == min(r, g, b):  # grey => hueless
            return 1.0
        return colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)[0]

    def _shelf_pack(self, order: list[Blob]) -> None:
        """Tidy left-to-right, top-to-bottom shelf packing (next-fit). Each blob
        keeps its `w_frac` size (same sizing pipeline as scatter). A slot whose
        box coverage would exceed 25%, or that overflows the viewport, defers the
        blob (rect=None). ponytail: the box floats in that gap rather than us
        reflowing rows around it."""
        x = y = row_h = 0
        for b in order:
            size = self._size_from_frac(b.src_w, b.src_h, b.w_frac)
            if size is None or size[0] > self.term_w or size[1] > self.term_h:
                b.rect = None
                continue
            w, h = size
            if x + w > self.term_w:  # wrap to the next shelf
                x, y, row_h = 0, y + row_h, 0
            if y + h > self.term_h:  # no vertical room left => defer
                b.rect = None
                continue
            rect = Rect(x, y, w, h)
            if self.coverage(rect) > 0.25:
                b.rect = None  # box's slot — leave a hole, but still reserve it
            else:
                b.rect, b.stacked = rect, False
            x, row_h = x + w, max(row_h, h)

    def assert_invariant(self) -> None:
        """No-op when box=None; else every placed blob must be ≤25% covered."""
        if self.box is None:
            return
        for b in self.blobs:
            if b.rect is not None:
                assert self.coverage(b.rect) <= 0.25, f"blob {b.rect} exceeds 25% coverage"
