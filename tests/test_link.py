"""Clickable images: source-url sidecar + blob/cell link wiring."""

from pathlib import Path

from tui_taste.fetch import _record_link, _record_meta, _scrape, enrich, link_for, meta_for

_PAGE = """
<meta property="og:image" content="https://cdn.cosmos.so/0bc9adcf-31a3-4d06-8d5b-e03ccc6a6c6f?format=webp&amp;w=400"/>
<meta property="og:description" content="An image added by adrgao on Feb 07, 2025. May present: serge gainsbourg, movie quote."/>
<script type="application/ld+json">{"@type":"ImageObject","name":"Element #602488839",
"url":"https://www.cosmos.so/e/602488839","width":500,"height":354,
"datePublished":"2025-02-07T00:07:49.864657Z","sameAs":"https://clubsprout.tumblr.com/tagged/quotes",
"author":{"@type":"Person","name":"adrgao","url":"https://www.cosmos.so/adrgao"}}</script>
"""


def test_scrape_extracts_fields():
    uuid, meta = _scrape(_PAGE, "https://www.cosmos.so/e/602488839")
    assert uuid == "0bc9adcf-31a3-4d06-8d5b-e03ccc6a6c6f"
    assert meta["author"] == "adrgao"
    assert meta["date"] == "2025-02-07"
    assert meta["source"] == "https://clubsprout.tumblr.com/tagged/quotes"
    assert meta["w"] == 500 and meta["h"] == 354
    assert meta["tags"] == "serge gainsbourg, movie quote"


def test_enrich_backfills_legacy_entry(tmp_path, monkeypatch):
    # a legacy url-only entry gets re-scraped and upgraded in place
    _record_link(tmp_path, "0bc", "https://www.cosmos.so/e/602488839")
    monkeypatch.setattr("tui_taste.fetch.http_get", lambda url: _PAGE.encode())
    n = enrich(tmp_path)
    assert n == 1
    assert meta_for(str(tmp_path / "0bc.png"))["author"] == "adrgao"
    # already-enriched entries are skipped (no second scrape)
    assert enrich(tmp_path) == 0


def test_enrich_dataless_page_marked_not_retried(tmp_path, monkeypatch):
    _record_link(tmp_path, "dead", "https://www.cosmos.so/e/0")
    calls = []
    def fake_get(url):
        calls.append(url)
        return b"<html>no json-ld here</html>"  # scrapes clean, yields no author
    monkeypatch.setattr("tui_taste.fetch.http_get", fake_get)
    assert enrich(tmp_path) == 0
    assert meta_for(str(tmp_path / "dead.png")).get("enrich_failed") is True
    enrich(tmp_path)  # second launch must not re-scrape it
    assert calls == ["https://www.cosmos.so/e/0"]


def test_meta_for_roundtrip_and_legacy(tmp_path):
    from tui_taste.fetch import _record_meta
    _record_meta(tmp_path, "u1", {"url": "https://www.cosmos.so/e/1", "author": "x"})
    assert meta_for(str(tmp_path / "u1.png"))["author"] == "x"
    # legacy bare-string entry still yields a url
    _record_link(tmp_path, "u2", "https://www.cosmos.so/e/2")
    assert link_for(str(tmp_path / "u2.png")) == "https://www.cosmos.so/e/2"


def test_scraped_entry_locks_but_legacy_upgrades(tmp_path):
    from tui_taste.fetch import _record_meta
    # url-only (legacy / failed scrape) entries get upgraded on re-ingest
    _record_link(tmp_path, "abc", "https://www.cosmos.so/e/42")
    assert meta_for(str(tmp_path / "abc.png")).get("author") is None
    _record_meta(tmp_path, "abc", {"url": "https://www.cosmos.so/e/42", "author": "adrgao"})
    assert meta_for(str(tmp_path / "abc.png"))["author"] == "adrgao"
    # once enriched, a later re-ingest does not clobber the first real scrape
    _record_meta(tmp_path, "abc", {"url": "https://www.cosmos.so/e/99", "author": "other"})
    assert link_for(str(tmp_path / "abc.png")) == "https://www.cosmos.so/e/42"


def test_unrecorded_has_no_link(tmp_path):
    assert link_for(str(tmp_path / "deadbeef.png")) == ""  # no cdn fallback


def test_blob_cells_carry_osc8_link(tmp_path, monkeypatch):
    from tui_taste.config import SUPPORTED_EXTS

    src = next(p for p in Path("images").iterdir() if p.suffix.lower() in SUPPORTED_EXTS)
    img = tmp_path / "img1.png"
    img.write_bytes(src.read_bytes())
    _record_meta(tmp_path, "img1", {"url": "https://www.cosmos.so/e/7", "author": "a"})

    from tui_taste.app import TuiTasteApp

    async def run():
        app = TuiTasteApp(folder=str(tmp_path))
        async with app.run_test(size=(60, 16)) as pilot:
            await pilot.pause()
            grid = app.canvas.grid()
            links = {st.link for row in grid for _, st in row if st and st.link}
            assert "https://www.cosmos.so/e/7" in links

    import asyncio
    asyncio.run(run())


def test_click_blob_opens_card(tmp_path):
    from tui_taste.card import ImageCard
    from tui_taste.config import SUPPORTED_EXTS

    src = next(p for p in Path("images").iterdir() if p.suffix.lower() in SUPPORTED_EXTS)
    (tmp_path / "img1.png").write_bytes(src.read_bytes())
    _record_meta(tmp_path, "img1", {"url": "https://www.cosmos.so/e/7", "author": "a"})

    from tui_taste.app import TuiTasteApp

    async def run():
        app = TuiTasteApp(folder=str(tmp_path))
        async with app.run_test(size=(60, 16)) as pilot:
            await pilot.pause()
            r = app.layout.blobs[0].rect
            await pilot.click(app.canvas, offset=(r.x, r.y))
            await pilot.pause()
            assert isinstance(app.screen, ImageCard)
            assert app.screen.link == "https://www.cosmos.so/e/7"

    import asyncio
    asyncio.run(run())


def test_click_on_box_does_not_open(tmp_path):
    from tui_taste.box import box_rect
    from tui_taste.card import ImageCard
    from tui_taste.app import TuiTasteApp
    from tui_taste.models import Blob, FileId, Rect

    async def run():
        app = TuiTasteApp(folder=str(tmp_path))
        async with app.run_test(size=(60, 16)) as pilot:
            await pilot.pause()
            w, h = app.canvas.size.width, app.canvas.size.height
            box = box_rect(w, h)
            # a linked blob fully covering the box footprint
            b = Blob(fid=FileId("x", 0), src_w=99, src_h=99,
                     rect=Rect(0, 0, w, h), stacked=False, renderable=None,
                     link="https://www.cosmos.so/e/under")
            b.renderable = type("R", (), {"w": w, "h": h})()
            app.canvas.blobs = [b]
            await pilot.click(app.canvas, offset=(box.x, box.y))  # click the box cell
            await pilot.pause()
            assert not isinstance(app.screen, ImageCard)  # box overlay swallowed the click

    import asyncio
    asyncio.run(run())


def test_rapid_clicks_on_card_dont_crash(tmp_path):
    """Regression: clicking a card faster than it repaints fired on_click again
    after the pop, double-popping and raising ScreenStackError. The is_current
    guard must swallow the extra clicks."""
    from rich.style import Style
    from textual import events
    from tui_taste.card import ImageCard
    from tui_taste.config import SUPPORTED_EXTS
    from tui_taste.app import TuiTasteApp

    src = next(p for p in Path("images").iterdir() if p.suffix.lower() in SUPPORTED_EXTS)
    (tmp_path / "img1.png").write_bytes(src.read_bytes())
    _record_meta(tmp_path, "img1", {"url": "https://www.cosmos.so/e/7", "author": "a"})

    async def run():
        app = TuiTasteApp(folder=str(tmp_path))
        async with app.run_test(size=(60, 16)) as pilot:
            await pilot.pause()
            r = app.layout.blobs[0].rect
            await pilot.click(app.canvas, offset=(r.x, r.y))
            await pilot.pause()
            card = app.screen
            assert isinstance(card, ImageCard)
            for _ in range(3):  # extra clicks arriving after the first dismiss
                card.on_click(events.Click(
                    card, x=1, y=1, delta_x=0, delta_y=0, button=1,
                    shift=False, meta=False, ctrl=False,
                    screen_x=1, screen_y=1, style=Style()))
            await pilot.pause()
            assert not isinstance(app.screen, ImageCard)  # dismissed once, no crash

    import asyncio
    asyncio.run(run())
