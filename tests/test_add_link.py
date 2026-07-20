import shutil
from pathlib import Path

import pytest

import tui_taste.app as appmod
from tui_taste.app import TuiTasteApp
from tui_taste.config import SUPPORTED_EXTS

SRC = next(p for p in Path("images").iterdir() if p.suffix.lower() in SUPPORTED_EXTS)


@pytest.mark.asyncio
async def test_w_opens_input_and_esc_closes(tmp_path):
    app = TuiTasteApp(folder=str(tmp_path))
    async with app.run_test(size=(60, 16)) as pilot:
        inp = app.query_one("#link")
        assert not inp.has_class("show")
        await pilot.press("w")
        await pilot.pause()
        assert inp.has_class("show") and inp.has_focus
        await pilot.press("escape")
        await pilot.pause()
        assert not inp.has_class("show")


def _fake_fetch_factory(calls):
    # mock fetch: one file per distinct url, with the real dedup (skip if exists)
    def fake_fetch(url, dest=None):
        calls.append(url)
        out = Path(dest) / f"{abs(hash(url))}.png"
        if out.exists():
            return out, False
        shutil.copy(SRC, out)
        return out, True
    return fake_fetch


@pytest.mark.asyncio
async def test_submit_fetches_and_refreshes(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(appmod, "ingest", _fake_fetch_factory(calls))
    app = TuiTasteApp(folder=str(tmp_path), seed=0)  # deterministic placement (no MIN_CELL skip)
    async with app.run_test(size=(60, 16)) as pilot:
        await pilot.press("w")
        await pilot.pause()
        app.query_one("#link").value = "https://www.cosmos.so/e/1702733615"
        await pilot.press("enter")
        await app.workers.wait_for_complete()
        await pilot.pause()
        assert len(list(tmp_path.glob("*.png"))) == 1
        assert app.layout is not None and len(app.layout.blobs) == 1


@pytest.mark.asyncio
async def test_multi_link_comma_and_dedup(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(appmod, "ingest", _fake_fetch_factory(calls))
    app = TuiTasteApp(folder=str(tmp_path))
    async with app.run_test(size=(80, 20)) as pilot:
        await pilot.press("w")
        await pilot.pause()
        # 3 entries, two identical => dedup to 2 distinct fetches + 2 files
        app.query_one("#link").value = "  a , b ,a "
        await pilot.press("enter")
        await app.workers.wait_for_complete()
        await pilot.pause()
        assert calls == ["a", "b"]  # duplicate "a" dropped before fetch
        assert len(list(tmp_path.glob("*.png"))) == 2
        assert len(app.layout.blobs) == 2


@pytest.mark.asyncio
async def test_dedup_existing_file_reports(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(appmod, "ingest", _fake_fetch_factory(calls))
    app = TuiTasteApp(folder=str(tmp_path))
    async with app.run_test(size=(80, 20)) as pilot:
        for _ in range(2):  # submit same link twice across two opens
            await pilot.press("w")
            await pilot.pause()
            app.query_one("#link").value = "dup-link"
            await pilot.press("enter")
            await app.workers.wait_for_complete()
            await pilot.pause()
        assert calls == ["dup-link", "dup-link"]  # fetch ran both times
        assert len(list(tmp_path.glob("*.png"))) == 1  # but only one file (dedup)


@pytest.mark.asyncio
async def test_upload_arrow_then_cleared_by_refresh(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(appmod, "ingest", _fake_fetch_factory(calls))
    app = TuiTasteApp(folder=str(tmp_path), seed=0)
    async with app.run_test(size=(80, 24)) as pilot:
        await pilot.press("w")
        await pilot.pause()
        app.query_one("#link").value = "link-1"
        await pilot.press("enter")
        await app.workers.wait_for_complete()
        await pilot.pause()
        # one single-glyph angled arrow at the new image
        assert len(app.canvas.arrows) == 1
        assert app.canvas.arrows[0][2] in "↘↙↗↖"
        # blink: toggles visibility, arrow data persists
        app._blink(app._arrow_gen)
        assert app.canvas.arrow_visible is False and app.canvas.arrows
        await pilot.press("r")  # manual refresh clears it
        await pilot.pause()
        assert app.canvas.arrows == []


@pytest.mark.asyncio
async def test_w_accepts_an_archive_url(tmp_path, monkeypatch):
    """An archive.org link is registered in links.json and lands NO file in the
    images folder (the raster lives in the render cache, not the collage)."""
    import json

    from tui_taste import fetch as F
    payload = {"metadata": {"identifier": "an-item", "mediatype": "movies",
                            "title": "Reel", "creator": "Studio"},
               "files": [{"name": "reel.mp4", "format": "h.264", "size": "1"}]}
    monkeypatch.setattr(F, "http_get", lambda url, timeout=None: json.dumps(payload).encode())
    app = TuiTasteApp(folder=str(tmp_path))
    async with app.run_test(size=(80, 20)) as pilot:
        await pilot.press("w")
        await pilot.pause()
        app.query_one("#link").value = "https://archive.org/details/an-item"
        await pilot.press("enter")
        await app.workers.wait_for_complete()
        await pilot.pause()
        assert not list(tmp_path.glob("*.png"))
        entry = json.loads((tmp_path / "links.json").read_text())["an-item"]
        assert entry["kind"] == "video"
        assert entry["src"].endswith("/reel.mp4")
