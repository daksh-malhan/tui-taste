"""Cluster 4 — perf budgets + MAX_RENDERED_FILES cap/order."""

import random
import time

import pytest

from tui_taste.app import TuiTasteApp
from tui_taste.box import box_rect
from tui_taste.config import MAX_RENDERED_FILES
from tui_taste.layout import Layout
from tui_taste.models import FileId


@pytest.mark.asyncio
async def test_perf_launch(make_image):
    folder = None
    for i in range(200):
        p = make_image(name=f"s{i:03d}.png", size=(8, 8), color=(i % 256, 80, 160))
        folder = p.parent
    app = TuiTasteApp(folder=str(folder), seed=0)

    t0 = time.monotonic()
    async with app.run_test(size=(200, 60)) as pilot:
        await pilot.pause()
        await app.workers.wait_for_complete()  # all conversions delivered
        await pilot.pause()
        elapsed = time.monotonic() - t0
        assert app.canvas.blobs, "should have placed blobs"
        assert not [b for b in app.canvas.blobs
                    if b.rect is not None and b.renderable is None]
    assert elapsed <= 2.0, f"launch took {elapsed:.2f}s"


def test_perf_resize(make_image):
    fids = [FileId.of(str(make_image(name=f"p{i}.png", size=(32, 32))))
            for i in range(40)]
    lay = Layout(120, 40, random.Random(0), box=box_rect(120, 40))
    lay.populate(fids)
    t0 = time.monotonic()
    lay.relayout(100, 38)
    dt = time.monotonic() - t0
    lay.assert_invariant()
    assert dt <= 0.5, f"resize re-layout took {dt:.3f}s"


@pytest.mark.asyncio
async def test_cap_and_order(make_image, caplog):
    folder = None
    for i in range(MAX_RENDERED_FILES + 5):  # 205 files
        p = make_image(name=f"f{i:03d}.png", size=(8, 8))
        folder = p.parent
    app = TuiTasteApp(folder=str(folder), seed=0)
    async with app.run_test(size=(80, 24)) as pilot:
        await pilot.pause()
        with caplog.at_level("WARNING", logger="tui_taste"):
            scanned = app._scan()
    assert len(scanned) == MAX_RENDERED_FILES               # truncated to the cap
    paths = [f.realpath for f in scanned]
    assert paths == sorted(paths)                           # sorted by realpath
    names = {p.rsplit("/", 1)[-1] for p in paths}
    assert "f199.png" in names and "f200.png" not in names  # keeps the lowest 200
    assert any("trunc" in r.message.lower() for r in caplog.records)  # logged
