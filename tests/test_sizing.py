"""Cluster 2.2 — blob sizing + dual clamp + MIN_CELL skip."""

from tui_taste.config import MIN_CELL
from tui_taste.layout import Layout


def test_size_within_viewport(rng):
    term_w, term_h = 80, 40
    lay = Layout(term_w, term_h, rng)
    # all of these aspects produce a valid blob at 80x40 (none degenerate to <MIN_CELL)
    aspects = [(100, 100), (50, 200), (640, 480), (16, 9), (9, 16)]
    for sw, sh in aspects:
        size = lay.size_for(sw, sh)
        assert size is not None, f"aspect {(sw, sh)} unexpectedly skipped"
        w, h = size
        assert MIN_CELL[0] <= w <= term_w
        assert MIN_CELL[1] <= h <= term_h


def test_size_skip_impossible(rng):
    """Tiny terminal can't meet MIN_CELL width => skip (None), not crash."""
    lay = Layout(6, 4, rng)  # 12-25% of 6 cols => 1px wide < MIN_CELL[0]=4
    assert lay.size_for(100, 100) is None


def test_size_respects_max_blob_cells(rng):
    from tui_taste.config import MAX_BLOB_CELLS

    lay = Layout(100000, 100000, rng)  # huge term so % would blow past cap
    size = lay.size_for(100, 100)
    assert size is not None
    w, h = size
    assert w * h <= MAX_BLOB_CELLS
