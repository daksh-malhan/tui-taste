"""Cluster 2.1 — MaxRects free-list invariants."""

from tui_taste.freelist import FULL, FreeList
from tui_taste.models import Rect


def _occupied_cells(occupied):
    cells = set()
    for r in occupied:
        for y in range(r.y, r.y + r.h):
            for x in range(r.x, r.x + r.w):
                cells.add((x, y))
    return cells


def _free_cells(free_rects):
    cells = set()
    for r in free_rects:
        for y in range(r.y, r.y + r.h):
            for x in range(r.x, r.x + r.w):
                cells.add((x, y))
    return cells


def _pick(rng, region: Rect) -> Rect:
    """Pick a random valid top-left from a candidate region, return occupied rect."""
    # region encodes valid top-lefts; its w/h already account for blob size.
    return region


def test_freelist_invariants(rng):
    W, H = 40, 24
    fl = FreeList(W, H)
    occupied = []
    for _ in range(500):
        w = rng.randint(2, 8)
        h = rng.randint(2, 6)
        regions = fl.candidate_regions(w, h)
        if not regions:
            assert not fl.fits(w, h)
            continue
        reg = rng.choice(regions)
        x = rng.randint(reg.x, reg.x + reg.w - 1)
        y = rng.randint(reg.y, reg.y + reg.h - 1)
        rect = Rect(x, y, w, h)
        fl.place(rect)
        fl.check()

        # (a) no free rect intersects any occupied rect
        for fr in fl.free_rects:
            assert not fr.intersects(rect)

        # occupied pairwise non-overlapping
        for prev in occupied:
            assert not prev.intersects(rect)
        occupied.append(rect)

        # (b) every empty viewport cell covered by >=1 free rect
        all_cells = {(x, y) for x in range(W) for y in range(H)}
        empty = all_cells - _occupied_cells(occupied)
        assert empty <= _free_cells(fl.free_rects)


def test_positions_vary():
    """Production placement (Layout.place) is not top-left packing — positions vary."""
    import random

    from tui_taste.layout import Layout
    from tui_taste.models import Blob, FileId

    positions = set()
    for seed in range(20):
        lay = Layout(120, 60, random.Random(seed))
        blob = Blob(fid=FileId("x", 0), src_w=16, src_h=16, rect=None, stacked=False, renderable=None)
        assert lay.place(blob)
        positions.add((blob.rect.x, blob.rect.y))
    assert len(positions) > 1  # first blob lands at varied spots across seeds


def test_full_returned(rng):
    """Saturating the viewport yields FULL (empty candidate list)."""
    fl = FreeList(8, 8)
    placed = 0
    while fl.candidate_regions(4, 4):
        regions = fl.candidate_regions(4, 4)
        reg = regions[0]
        fl.place(Rect(reg.x, reg.y, 4, 4))
        placed += 1
    assert placed == 4  # 8x8 fits exactly four 4x4
    assert fl.candidate_regions(4, 4) == FULL
    assert not fl.fits(4, 4)
