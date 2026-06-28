"""Cluster 4.2 — `r` refresh: add / modify (re-aspect) / delete by file identity."""

import os

import pytest

from tui_taste.app import TuiTasteApp
from tui_taste.models import FileId


def _by_path(blobs, path):
    rp = os.path.realpath(str(path))
    return next((b for b in blobs if b.fid.realpath == rp), None)


@pytest.mark.asyncio
async def test_refresh_add(make_image):
    a = make_image(name="a.png", size=(64, 64))
    folder = a.parent
    app = TuiTasteApp(folder=str(folder), seed=0)
    async with app.run_test(size=(60, 20)) as pilot:
        await pilot.pause()
        n0 = len(app.canvas.blobs)
        paths = {b.fid.realpath for b in app.canvas.blobs}

        make_image(name="b.png", size=(64, 64))  # appears in the same folder
        await pilot.press("r")
        await pilot.pause()

        # `r` is a full reload: fresh layout, every file present (old + new)
        assert len(app.canvas.blobs) == n0 + 1
        new_paths = {b.fid.realpath for b in app.canvas.blobs}
        assert paths < new_paths  # all old files still here, plus the new one


@pytest.mark.asyncio
async def test_refresh_modify_reaspect(make_image):
    a = make_image(name="a.png", size=(100, 100))  # square
    folder = a.parent
    app = TuiTasteApp(folder=str(folder), seed=0)
    async with app.run_test(size=(60, 20)) as pilot:
        await pilot.pause()
        blob = _by_path(app.canvas.blobs, a)
        assert blob is not None
        old_mtime = blob.fid.mtime_ns

        # rewrite to a different (taller) aspect; force a newer mtime
        make_image(name="a.png", size=(100, 200))
        os.utime(str(a), ns=(old_mtime + 1_000_000_000, old_mtime + 1_000_000_000))
        await pilot.press("r")
        await app.workers.wait_for_complete()
        await pilot.pause()

        blob = _by_path(app.canvas.blobs, a)
        assert blob is not None
        assert blob.fid.mtime_ns != old_mtime          # re-identified
        assert (blob.src_w, blob.src_h) == (100, 200)   # re-read new aspect
        assert blob.rect is not None                    # re-placed
        assert blob.renderable is not None              # re-converted
        assert (blob.renderable.w, blob.renderable.h) == (blob.rect.w, blob.rect.h)
        app.layout.assert_invariant()


@pytest.mark.asyncio
async def test_refresh_delete(make_image):
    a = make_image(name="a.png", size=(64, 64))
    make_image(name="b.png", size=(64, 64))
    folder = a.parent
    app = TuiTasteApp(folder=str(folder), seed=0)
    async with app.run_test(size=(60, 20)) as pilot:
        await pilot.pause()
        assert _by_path(app.canvas.blobs, a) is not None

        os.remove(str(a))
        await pilot.press("r")
        await pilot.pause()

        assert _by_path(app.canvas.blobs, a) is None  # its blob is gone


def test_remove_frees_rect(rng, make_image):
    from tui_taste.layout import Layout

    fids = [FileId.of(str(make_image(name=f"r{i}.png", size=(16, 16)))) for i in range(3)]
    lay = Layout(80, 40, rng)
    lay.populate(fids)
    b = next(x for x in lay.blobs if x.rect is not None and not x.stacked)
    rect = b.rect
    lay.remove(b)
    assert b not in lay.blobs
    # the freed region is covered by the rebuilt free-list (reusable space)
    assert any(fr.contains(rect) for fr in lay.freelist.free_rects)


def test_modify_frees_old_rect(rng, make_image):
    from tui_taste.layout import Layout

    a = make_image(name="m.png", size=(100, 100))  # square
    fid = FileId.of(str(a))
    lay = Layout(160, 90, rng)
    lay.populate([fid])
    b = lay.blobs[0]
    old = b.rect
    make_image(name="m.png", size=(100, 200))  # taller aspect
    os.utime(str(a), ns=(fid.mtime_ns + 1_000_000_000,) * 2)
    lay.modify(b, FileId.of(str(a)))
    assert (b.src_w, b.src_h) == (100, 200)            # re-read aspect
    assert b.rect is not None                          # re-placed via the normal path
    assert b.rect.h * old.w > old.h * b.rect.w          # taller aspect after re-read
    # old rect freed: free-list rebuilt to match only current occupancy (no stale rect)
    lay.freelist.check()
    for fr in lay.freelist.free_rects:
        assert not fr.intersects(b.rect)               # no free rect overlaps the live blob
