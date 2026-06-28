"""Cluster 3 — 25% coverage filter + defer + invariant."""

from tui_taste.box import box_rect
from tui_taste.layout import Layout
from tui_taste.models import Blob, Rect


def _blob(sw=100, sh=100):
    return Blob(fid=None, src_w=sw, src_h=sh, rect=None, stacked=False, renderable=None)


def test_coverage_formula(rng):
    lay = Layout(40, 40, rng, box=Rect(0, 0, 10, 10))
    # blob (5,5,10,10) ∩ box (0,0,10,10) = (5,5,5,5)=25 cells; rect area=100 -> 0.25
    assert lay.coverage(Rect(5, 5, 10, 10)) == 0.25
    assert lay.coverage(Rect(20, 20, 10, 10)) == 0.0  # disjoint


def test_filter_predicate(rng):
    """The acceptance predicate itself: a known >25% position rejected, ≤25% accepted."""
    lay = Layout(40, 40, rng, box=Rect(0, 0, 10, 10))
    # (8,8,4,4): ∩ box = (8,8,2,2)=4 / 16 = 0.25 -> exactly at threshold, accepted
    assert lay.coverage(Rect(8, 8, 4, 4)) == 0.25
    assert lay._ok(8, 8, 4, 4) is True
    # (7,7,4,4): ∩ box = (7,7,3,3)=9 / 16 = 0.5625 -> rejected
    assert lay.coverage(Rect(7, 7, 4, 4)) > 0.25
    assert lay._ok(7, 7, 4, 4) is False


def test_reject_over_25(rng):
    """Coverage rejection (not a MIN_CELL skip): viewport == box, valid-sized blob,
    every in-bounds position is fully covered -> deferred."""
    lay = Layout(12, 6, rng, box=Rect(0, 0, 12, 6))
    b = _blob()
    assert lay.place(b, size=(6, 4)) is False  # explicit size clears MIN_CELL
    assert b.rect is None


def test_accept_under_25(rng):
    # big term, tiny box in corner -> free-list finds a 0-coverage spot
    lay = Layout(100, 100, rng, box=box_rect(100, 100))
    b = _blob()
    assert lay.place(b) is True
    assert lay.coverage(b.rect) <= 0.25


def test_defer_when_no_valid(rng):
    lay = Layout(12, 6, rng, box=Rect(0, 0, 12, 6))
    b = _blob()
    lay.blobs.append(b)
    lay.place(b, size=(6, 4))
    assert b.rect is None  # deferred, still tracked
    assert b in lay.blobs


def test_invariant_after_events(rng):
    box = box_rect(60, 30)
    lay = Layout(60, 30, rng, box=box)
    for _ in range(8):
        b = _blob()
        lay.blobs.append(b)
        lay.place(b)
    lay.assert_invariant()  # launch
    # resize: box must re-center, and the invariant must still hold against the NEW box
    lay.relayout(24, 16)  # calls assert_invariant internally; would raise on stale box
    assert lay.box == box_rect(24, 16)
    lay.assert_invariant()
