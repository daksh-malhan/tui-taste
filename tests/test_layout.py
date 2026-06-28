"""Cluster 2.3 — launch population + stacking search (box=None stub)."""

from tui_taste.layout import Layout
from tui_taste.models import FileId


def _fids(make_image, n, size=(16, 16)):
    fids = []
    for i in range(n):
        p = make_image(name=f"i{i}.png", size=size, color=(i * 7 % 256, 100, 150))
        fids.append(FileId.of(str(p)))
    return fids


def test_launch_one_per_file(rng, make_image):
    fids = _fids(make_image, 5)
    lay = Layout(120, 60, rng)
    lay.populate(fids)
    assert len(lay.blobs) == 5
    # non-stacked blobs: zero pairwise overlap
    rects = [b.rect for b in lay.blobs if b.rect is not None and not b.stacked]
    for i, a in enumerate(rects):
        for b in rects[i + 1 :]:
            assert not a.intersects(b)


def test_coverage_stub_zero(rng, make_image):
    """box=None => coverage 0.0, filter accepts every position."""
    lay = Layout(80, 40, rng)
    from tui_taste.models import Rect

    assert lay.coverage(Rect(0, 0, 10, 10)) == 0.0


def test_stack_on_full(rng, make_image):
    # many files in a modest viewport => the free-list saturates and some stack
    fids = _fids(make_image, 200, size=(16, 16))
    lay = Layout(60, 28, rng)
    lay.populate(fids)
    placed = [b for b in lay.blobs if b.rect is not None]
    assert any(b.stacked for b in placed)
    for b in placed:
        assert 0 <= b.rect.x and b.rect.x + b.rect.w <= 60
        assert 0 <= b.rect.y and b.rect.y + b.rect.h <= 28
    # non-stacked still pairwise non-overlapping
    ns = [b.rect for b in placed if not b.stacked]
    for i, a in enumerate(ns):
        for c in ns[i + 1 :]:
            assert not a.intersects(c)


def test_populate_sorted_reproducible(rng, make_image):
    """Population order follows realpath sort (reproducible)."""
    fids = _fids(make_image, 6)
    lay = Layout(120, 60, rng)
    lay.populate(fids)
    paths = [b.fid.realpath for b in lay.blobs]
    assert paths == sorted(paths)


def test_relayout_keeps_non_overlap(rng, make_image):
    fids = _fids(make_image, 6)
    lay = Layout(120, 60, rng)
    lay.populate(fids)
    lay.relayout(100, 50)
    ns = [b.rect for b in lay.blobs if b.rect is not None and not b.stacked]
    for i, a in enumerate(ns):
        for c in ns[i + 1 :]:
            assert not a.intersects(c)
    lay.assert_invariant()  # no-op when box=None


def test_assert_invariant_noop_box_none(rng):
    lay = Layout(80, 40, rng)
    lay.assert_invariant()  # must not raise
