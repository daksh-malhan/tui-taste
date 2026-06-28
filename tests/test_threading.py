"""Cluster 4 — worker threads return generation-tagged immutable results."""

import os
import threading

import pytest

from tui_taste.app import TuiTasteApp
from tui_taste.convert import AsciiBlob
from tui_taste.models import Blob, Rect


def _result(w=2, h=2):
    cells = tuple(((10, 20, 30), (10, 20, 30)) for _ in range(w * h))
    return (AsciiBlob(w, h, cells), w, h)


@pytest.mark.asyncio
async def test_worker_result_stale_discarded(tmp_path):
    app = TuiTasteApp(folder=str(tmp_path), seed=0)
    async with app.run_test(size=(40, 12)) as pilot:
        await pilot.pause()
        blob = Blob(fid=None, src_w=2, src_h=2, rect=Rect(0, 0, 2, 2),
                    stacked=False, renderable=None)
        app.canvas.blobs = [blob]
        app._gen = 99

        app._apply_conversion(blob, _result(), gen=1)   # stale generation
        assert blob.renderable is None                  # dropped

        outsider = Blob(fid=None, src_w=2, src_h=2, rect=Rect(0, 0, 2, 2),
                        stacked=False, renderable=None)
        app._apply_conversion(outsider, _result(), gen=99)  # not in canvas.blobs
        assert outsider.renderable is None              # dropped (identity)

        app._apply_conversion(blob, _result(), gen=99)  # current generation
        assert blob.renderable is not None              # applied


@pytest.mark.asyncio
async def test_perf_huge_image(make_image):
    # 6000x6000 must convert in a worker thread (off the event-loop thread)
    folder = make_image(name="huge.png", size=(6000, 6000)).parent
    app = TuiTasteApp(folder=str(folder), seed=0)
    main = threading.current_thread()
    async with app.run_test(size=(80, 24)) as pilot:
        await pilot.pause()
        placed = [b for b in app.canvas.blobs if b.rect is not None]
        assert placed, "huge image should still place a blob"
        # let the worker finish + deliver its result
        for _ in range(300):
            await pilot.pause()
            if placed[0].renderable is not None:
                break
        assert placed[0].renderable is not None
        # the conversion ran off the main/event-loop thread => UI never blocked
        assert app._worker_thread_names
        assert all(n != main.name for n in app._worker_thread_names)


@pytest.mark.asyncio
async def test_apply_results_drops_stale_and_unconvertible(make_image):
    folder = make_image(name="a.png", size=(64, 64)).parent
    make_image(name="b.png", size=(64, 64))
    app = TuiTasteApp(folder=str(folder), seed=0)
    async with app.run_test(size=(60, 20)) as pilot:
        await pilot.pause()
        await app.workers.wait_for_complete()
        await pilot.pause()
        placed = [b for b in app.canvas.blobs if b.rect is not None]
        assert placed
        blob, keep = placed[0], placed[0].renderable

        # stale generation: the whole delivered batch is discarded
        app._apply_results([(blob, _result())], app._gen - 1, "w")
        assert blob.renderable is keep  # untouched

        # current generation, None result (unconvertible) => blob dropped + rect freed
        n = len(app.canvas.blobs)
        app._apply_results([(blob, None)], app._gen, "sentinel-thread")
        assert not any(b is blob for b in app.canvas.blobs)
        assert len(app.canvas.blobs) == n - 1
        # the worker thread name is recorded on the app thread (inside _apply_results)
        assert "sentinel-thread" in app._worker_thread_names


@pytest.mark.asyncio
async def test_worker_gets_immutable_snapshot(make_image, monkeypatch):
    """The worker is handed value snapshots; mutating the live Blob after dispatch
    must not change what the worker converts (no shared mutable state crosses)."""
    folder = make_image(name="a.png", size=(64, 64)).parent
    app = TuiTasteApp(folder=str(folder), seed=0)
    captured = {}
    async with app.run_test(size=(60, 20)) as pilot:
        await pilot.pause()
        await app.workers.wait_for_complete()
        await pilot.pause()
        blob = next(b for b in app.canvas.blobs if b.rect is not None)
        blob.renderable = None  # mark stale so _convert_blobs includes it
        orig_size, orig_fid = (blob.rect.w, blob.rect.h), blob.fid

        monkeypatch.setattr(app, "_convert_worker",
                            lambda jobs, cs, gen: captured.update(jobs=jobs))
        app._convert_blobs([blob], app._gen + 1)
        # mutate the live blob AFTER the snapshot was taken
        blob.rect = Rect(0, 0, 999, 999)
        blob.fid = None

        token, fid, w, h = captured["jobs"][0]
        assert (w, h) == orig_size   # snapshot, not the post-dispatch mutation
        assert fid is orig_fid       # fid snapshotted too
        assert token is blob         # identity handle for app-thread resolution


@pytest.mark.asyncio
async def test_truncated_image_dropped(make_image, caplog):
    """Header-valid but truncated body: convert fails => skipped + logged, no blank blob."""
    good = make_image(name="g.png", size=(64, 64))
    folder = good.parent
    data = (folder / "g.png").read_bytes()
    (folder / "bad.png").write_bytes(data[: len(data) // 2])  # chop the body
    badrp = os.path.realpath(str(folder / "bad.png"))
    app = TuiTasteApp(folder=str(folder), seed=0)
    with caplog.at_level("WARNING", logger="tui_taste"):
        async with app.run_test(size=(80, 24)) as pilot:
            await pilot.pause()
            await app.workers.wait_for_complete()
            await pilot.pause()
            assert badrp not in [b.fid.realpath for b in app.canvas.blobs]
    # skip + log (caught at sizing as unreadable, or at conversion as unconvertible)
    assert any("bad.png" in r.message for r in caplog.records)


@pytest.mark.asyncio
async def test_ui_responsive_during_conversion(make_image, monkeypatch):
    """The event loop keeps ticking while a worker is blocked converting."""
    import time as _t

    import tui_taste.app as appmod

    folder = make_image(name="h.png", size=(64, 64)).parent
    app = TuiTasteApp(folder=str(folder), seed=0)
    real = appmod.convert
    saw = {"tick": False}

    def slow(fid, w, h, cs):
        t0 = app._ticks  # block the worker until the app thread advances a tick
        deadline = _t.monotonic() + 1.0
        while app._ticks == t0 and _t.monotonic() < deadline:
            _t.sleep(0.005)
        saw["tick"] = app._ticks > t0
        return real(fid, w, h, cs)

    monkeypatch.setattr(appmod, "convert", slow)
    async with app.run_test(size=(80, 24)) as pilot:
        await pilot.pause()
        await app.workers.wait_for_complete()
    assert saw["tick"]  # UI never blocked on the worker
