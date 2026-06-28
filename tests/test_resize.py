"""Cluster 4.1 — resize re-layout: debounced, generation-guarded, rescaled."""

import asyncio

import pytest

from tui_taste.app import TuiTasteApp


@pytest.mark.asyncio
async def test_resize_rescales(make_image):
    folder = make_image(name="a.png", size=(120, 120)).parent
    app = TuiTasteApp(folder=str(folder), seed=0)
    async with app.run_test(size=(100, 30)) as pilot:
        await pilot.pause()
        placed = [b for b in app.canvas.blobs if b.rect is not None]
        assert placed, "expected a placed blob at launch"
        w_before = placed[0].rect.w

        app.resize_debounce = 0.01
        await pilot.resize_terminal(160, 30)
        await pilot.pause()
        await asyncio.sleep(0.05)
        await pilot.pause()

        assert app.layout.term_w == 160
        app.layout.assert_invariant()  # holds, no exception
        placed = [b for b in app.canvas.blobs if b.rect is not None]
        assert placed
        # width is % of terminal width with a persisted fraction => wider term, wider blob
        assert placed[0].rect.w > w_before
        assert all(b.rect.x + b.rect.w <= 160 for b in placed)


@pytest.mark.asyncio
async def test_resize_debounce_single_commit(make_image):
    folder = make_image(name="a.png", size=(80, 80)).parent
    app = TuiTasteApp(folder=str(folder), seed=0)
    async with app.run_test(size=(40, 12)) as pilot:
        await pilot.pause()
        # long debounce: a burst must NOT commit anything until it fires
        app.resize_debounce = 10.0
        app._layouts_committed = 0
        gen0 = app._gen
        for w in (50, 60, 70, 80, 90):
            await pilot.resize_terminal(w, 12)
            await pilot.pause()
        # debounced: nothing committed yet, last size pending
        assert app._layouts_committed == 0
        assert app._pending_size == (90, 12)

        app._commit_resize()  # fire the single pending layout
        assert app._layouts_committed == 1  # exactly one commit
        assert app._gen == gen0 + 1  # one new generation (stale ones never ran)
        assert app.layout.term_w == 90
