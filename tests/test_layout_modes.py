"""Layout modes (`m` cycle): scatter / grid / color-sorted arrangements."""

from tui_taste.box import box_rect
from tui_taste.layout import LAYOUT_MODES, Layout
from tui_taste.models import FileId


def _fids(make_image, colors, size=(16, 16)):
    fids = []
    for i, c in enumerate(colors):
        p = make_image(name=f"m{i}.png", size=size, color=c)
        fids.append(FileId.of(str(p)))
    return fids


def _placed_ns(lay):
    return [b.rect for b in lay.blobs if b.rect is not None and not b.stacked]


def test_modes_are_three(rng):
    assert LAYOUT_MODES == ("scatter", "grid", "color")


def test_grid_no_overlap(rng, make_image):
    fids = _fids(make_image, [(i * 30 % 256, 100, 150) for i in range(12)])
    lay = Layout(120, 60, rng, box=box_rect(120, 60))
    lay.populate(fids)
    lay.arrange("grid")
    rects = _placed_ns(lay)
    assert rects  # something got placed
    for i, a in enumerate(rects):
        for b in rects[i + 1:]:
            assert not a.intersects(b)


def test_grid_respects_coverage_invariant(rng, make_image):
    fids = _fids(make_image, [(i * 20 % 256, 200, 120) for i in range(20)])
    lay = Layout(80, 40, rng, box=box_rect(80, 40))
    lay.populate(fids)
    lay.arrange("grid")  # asserts the invariant internally; would raise if broken
    for b in lay.blobs:
        if b.rect is not None:
            assert lay.coverage(b.rect) <= 0.25


def test_grid_within_viewport(rng, make_image):
    fids = _fids(make_image, [(i * 15 % 256, 180, 90) for i in range(15)])
    lay = Layout(100, 50, rng, box=box_rect(100, 50))
    lay.populate(fids)
    lay.arrange("grid")
    for b in lay.blobs:
        if b.rect is not None:
            assert 0 <= b.rect.x and b.rect.x + b.rect.w <= 100
            assert 0 <= b.rect.y and b.rect.y + b.rect.h <= 50


def test_color_hue_monotonic(rng, make_image):
    # distinct, unambiguous dominant hues: red(0) < green(1/3) < blue(2/3)
    fids = _fids(make_image, [(0, 0, 255), (255, 0, 0), (0, 255, 0)])
    lay = Layout(120, 60, rng, box=box_rect(120, 60))
    lay.populate(fids)
    lay.arrange("color")
    placed = [b for b in lay.blobs if b.rect is not None]
    placed.sort(key=lambda b: (b.rect.y, b.rect.x))  # reading order == placement order
    hues = [lay._hue(b) for b in placed]
    assert hues == sorted(hues)


def test_hue_grey_parks_last(rng, make_image):
    fids = _fids(make_image, [(128, 128, 128)])
    lay = Layout(120, 60, rng)
    lay.populate(fids)
    assert lay._hue(lay.blobs[0]) == 1.0


def test_scatter_after_grid_restores_spread(rng, make_image):
    fids = _fids(make_image, [(i * 30 % 256, 100, 150) for i in range(8)])
    lay = Layout(120, 60, rng, box=box_rect(120, 60))
    lay.populate(fids)
    lay.arrange("grid")
    lay.arrange("scatter")
    rects = _placed_ns(lay)
    for i, a in enumerate(rects):
        for b in rects[i + 1:]:
            assert not a.intersects(b)
    lay.assert_invariant()


def test_mode_persists_through_relayout(rng, make_image):
    fids = _fids(make_image, [(i * 30 % 256, 100, 150) for i in range(10)])
    lay = Layout(120, 60, rng, box=box_rect(120, 60))
    lay.populate(fids)
    lay.arrange("grid")
    assert lay.mode == "grid"
    lay.relayout(100, 50, None)  # resize keeps the arrangement
    assert lay.mode == "grid"
    rects = _placed_ns(lay)
    for i, a in enumerate(rects):
        for b in rects[i + 1:]:
            assert not a.intersects(b)
    lay.assert_invariant()
