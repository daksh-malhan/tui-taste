"""Stats overlay end-to-end: `t` opens it over the canvas, a key closes it."""

from pathlib import Path

from tui_taste.app import TuiTasteApp
from tui_taste.config import SUPPORTED_EXTS
from tui_taste.fetch import _record_meta
from tui_taste.stats import StatsScreen


def _seed(tmp_path):
    src = next(p for p in Path("images").iterdir() if p.suffix.lower() in SUPPORTED_EXTS)
    data = src.read_bytes()
    for stem, author, tags in (("a", "alice", "cat, plant"), ("b", "bob", "cat")):
        (tmp_path / f"{stem}.png").write_bytes(data)
        _record_meta(tmp_path, stem, {"url": f"https://c/{stem}",
                                      "author": author, "tags": tags})


async def test_t_opens_stats_overlay(tmp_path):
    _seed(tmp_path)
    app = TuiTasteApp(str(tmp_path))
    async with app.run_test(size=(80, 30)) as pilot:
        await pilot.press("t")
        await pilot.pause()
        assert isinstance(app.screen, StatsScreen)


async def test_stats_overlay_counts_authors_and_tags(tmp_path):
    _seed(tmp_path)
    app = TuiTasteApp(str(tmp_path))
    async with app.run_test(size=(80, 30)) as pilot:
        await pilot.pause()
        for _ in range(300):  # let the convert workers deliver (colors need renderables)
            await pilot.pause()
            if all(b.renderable is not None for b in app.canvas.blobs):
                break
        await pilot.press("t")
        await pilot.pause()
        st = app.screen.st
        assert st["total"] == 2
        assert ("alice", 1) in st["authors"] and ("bob", 1) in st["authors"]
        assert st["tags"][0] == ("cat", 2)  # shared tag leads
        assert st["colors"]  # dominant colors counted off the rendered blobs


async def test_stats_overlay_is_a_card_not_a_full_width_bar(tmp_path):
    _seed(tmp_path)
    app = TuiTasteApp(str(tmp_path))
    async with app.run_test(size=(100, 30)) as pilot:
        await pilot.press("t")
        await pilot.pause()
        card = app.screen.query_one("#stats")
        assert card.size.width < 100  # sized to content, canvas still visible beside it
        assert card.size.height < 30


async def test_esc_closes_stats_overlay(tmp_path):
    _seed(tmp_path)
    app = TuiTasteApp(str(tmp_path))
    async with app.run_test(size=(80, 30)) as pilot:
        await pilot.press("t")
        await pilot.pause()
        await pilot.press("escape")
        await pilot.pause()
        assert not isinstance(app.screen, StatsScreen)
