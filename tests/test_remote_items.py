"""Remote items: links.json entries resolved through the raster cache, plus the
video play badge painted over the canvas."""

import io
import json
import threading

import pytest
from PIL import Image

from tui_taste import cache
from tui_taste.app import BADGE_GLYPH, TuiTasteApp


@pytest.fixture(autouse=True)
def _cache_home(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "xdg"))


def _png(size=(64, 48), color=(200, 40, 40)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, "PNG")
    return buf.getvalue()


def _links(folder, entries: dict) -> None:
    (folder / "links.json").write_text(json.dumps(entries))


IMG_ENTRY = {
    "url": "https://archive.org/details/pic",
    "kind": "image",
    "src": "https://archive.org/download/pic/pic.jpg",
    "author": "ada",
    "title": "Analytical",
}
VID_ENTRY = {
    "url": "https://archive.org/details/reel",
    "kind": "video",
    "src": "https://archive.org/download/reel/reel.mp4",
    "poster": "https://archive.org/services/img/reel",
    "author": "lumiere",
    "title": "Arrival",
}


# --- scan ---------------------------------------------------------------------

async def test_cached_remote_image_becomes_a_blob(tmp_path):
    cache.store(IMG_ENTRY["src"], _png())
    _links(tmp_path, {"pic": IMG_ENTRY})
    app = TuiTasteApp(folder=str(tmp_path))
    async with app.run_test(size=(80, 30)) as pilot:
        await pilot.pause()
        assert len(app.layout.blobs) == 1
        b = app.layout.blobs[0]
        assert b.meta == IMG_ENTRY
        assert b.link == IMG_ENTRY["url"]
        assert "analytical" in b.meta_text


async def test_video_item_uses_its_poster_raster(tmp_path):
    cache.store(VID_ENTRY["poster"], _png())
    _links(tmp_path, {"reel": VID_ENTRY})
    app = TuiTasteApp(folder=str(tmp_path))
    async with app.run_test(size=(80, 30)) as pilot:
        await pilot.pause()
        assert [b.kind for b in app.layout.blobs] == ["video"]


async def test_uncached_remote_item_is_fetched_off_the_app_thread(tmp_path, monkeypatch):
    """A miss must never block the app thread; the item appears on a later frame."""
    asked, threads = [], []

    def fake_fetch(url):
        asked.append(url)
        threads.append(threading.current_thread())
        return cache.store(url, _png())

    monkeypatch.setattr(cache, "fetch_and_store", fake_fetch)
    _links(tmp_path, {"pic": IMG_ENTRY})
    app = TuiTasteApp(folder=str(tmp_path))
    async with app.run_test(size=(80, 30)) as pilot:
        await pilot.pause()
        await app.workers.wait_for_complete()
        await pilot.pause()
        assert asked == [IMG_ENTRY["src"]]
        assert threads[0] is not threading.main_thread()  # worker, not the app thread
        assert len(app.layout.blobs) == 1  # appeared once cached


async def test_a_dead_remote_item_is_not_refetched_forever(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(cache, "fetch_and_store", lambda url: calls.append(url))
    _links(tmp_path, {"pic": IMG_ENTRY})
    app = TuiTasteApp(folder=str(tmp_path))
    async with app.run_test(size=(80, 30)) as pilot:
        await pilot.pause()
        await app.workers.wait_for_complete()
        app.action_refresh()
        await pilot.pause()
        await app.workers.wait_for_complete()
        assert calls == [IMG_ENTRY["src"]]  # failure remembered, tried once


async def test_local_files_still_scan_alongside_remote(tmp_path, make_image):
    make_image(name="local.png", size=(20, 20))
    cache.store(IMG_ENTRY["src"], _png())
    _links(tmp_path, {"pic": IMG_ENTRY})
    app = TuiTasteApp(folder=str(tmp_path))
    async with app.run_test(size=(80, 30)) as pilot:
        await pilot.pause()
        assert len(app.layout.blobs) == 2


async def test_remote_scan_is_gated_on_the_landing_deck(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(cache, "fetch_and_store", lambda url: calls.append(url))
    _links(tmp_path, {"pic": IMG_ENTRY})
    app = TuiTasteApp(str(tmp_path), start_on_landing=True)
    async with app.run_test(size=(80, 30)) as pilot:
        await pilot.pause()
        assert calls == []  # no scene behind the deck => no remote work


# --- video badge --------------------------------------------------------------

def _badges(app) -> set:
    grid = app.canvas.grid()
    return {(x, y) for y, row in enumerate(grid)
            for x, (ch, _) in enumerate(row) if ch == BADGE_GLYPH}


async def _video_app(tmp_path):
    cache.store(VID_ENTRY["poster"], _png())
    _links(tmp_path, {"reel": VID_ENTRY})
    return TuiTasteApp(folder=str(tmp_path))


async def test_video_blob_paints_a_badge_at_its_top_right(tmp_path):
    app = await _video_app(tmp_path)
    async with app.run_test(size=(80, 30)) as pilot:
        await pilot.pause()
        app.canvas.reveal_rows = None  # skip the boot reveal sweep
        r = app.layout.blobs[0].rect
        assert _badges(app) == {(r.x + r.w - 1, r.y)}


async def test_image_blob_has_no_badge(tmp_path):
    cache.store(IMG_ENTRY["src"], _png())
    _links(tmp_path, {"pic": IMG_ENTRY})
    app = TuiTasteApp(folder=str(tmp_path))
    async with app.run_test(size=(80, 30)) as pilot:
        await pilot.pause()
        app.canvas.reveal_rows = None
        assert _badges(app) == set()


async def test_badge_survives_the_search_dim_path(tmp_path):
    app = await _video_app(tmp_path)
    async with app.run_test(size=(80, 30)) as pilot:
        await pilot.pause()
        app.canvas.reveal_rows = None
        app._apply_filter("nothing-matches-this")
        assert app.canvas.dimmed  # the blob really is dimmed
        assert len(_badges(app)) == 1


async def test_badge_follows_a_layout_mode_change(tmp_path):
    app = await _video_app(tmp_path)
    async with app.run_test(size=(80, 30)) as pilot:
        await pilot.pause()
        app.action_cycle_layout()
        await pilot.pause()
        app.canvas.reveal_rows = None
        r = app.layout.blobs[0].rect
        assert _badges(app) == {(r.x + r.w - 1, r.y)}


async def test_badge_is_hidden_by_the_retro_reveal_mask(tmp_path):
    app = await _video_app(tmp_path)
    async with app.run_test(size=(80, 30)) as pilot:
        await pilot.pause()
        app.canvas.reveal_rows = 0  # nothing swept in yet
        assert _badges(app) == set()


# --- integration seams the two-lane merge exposed ------------------------------

async def test_remote_meta_reaches_the_stats_overlay(tmp_path):
    """`t` must count a remote item's author/tags. Its raster lives in the cache
    dir with no links.json beside it, so the sidecar read returns nothing."""
    from tui_taste.stats import StatsScreen

    cache.store(IMG_ENTRY["src"], _png())
    _links(tmp_path, {"pic": dict(IMG_ENTRY, tags="engine,history")})
    app = TuiTasteApp(folder=str(tmp_path))
    async with app.run_test(size=(80, 30)) as pilot:
        await pilot.pause()
        app.action_stats()
        await pilot.pause()
        assert isinstance(app.screen, StatsScreen)
        st = app.screen.st
        assert "ada" in dict(st["authors"])
        assert "engine" in dict(st["tags"])


async def test_a_refresh_mid_fetch_does_not_refetch_the_same_url(tmp_path, monkeypatch):
    """Two scans while one download is in flight must not race two workers onto
    the same cache path."""
    fetched, release = [], threading.Event()

    def slow(url):
        fetched.append(url)
        release.wait(2)
        return cache.store(url, _png())

    monkeypatch.setattr(cache, "fetch_and_store", slow)
    _links(tmp_path, {"pic": IMG_ENTRY})
    app = TuiTasteApp(folder=str(tmp_path))
    async with app.run_test(size=(80, 30)) as pilot:
        await pilot.pause()
        app.action_refresh()  # second scan while the first fetch is still blocked
        await pilot.pause()
        release.set()
        await app.workers.wait_for_complete()
        await pilot.pause()
        assert fetched == [IMG_ENTRY["src"]]


async def test_video_without_a_poster_is_skipped_not_poisoned(tmp_path, monkeypatch):
    """An mp4 can't be decoded as a still, so it must never be handed to the
    raster cache — ingestion always records a poster."""
    calls = []
    monkeypatch.setattr(cache, "fetch_and_store", lambda url: calls.append(url))
    _links(tmp_path, {"reel": {k: v for k, v in VID_ENTRY.items() if k != "poster"}})
    app = TuiTasteApp(folder=str(tmp_path))
    async with app.run_test(size=(80, 30)) as pilot:
        await pilot.pause()
        assert calls == []
        assert app.layout.blobs == []
