"""Search/filter bar: `/` opens a prompt, live-typing dims non-matching blobs,
esc / empty query restores all."""

from pathlib import Path

from textual.widgets import Input

from tui_taste.app import TuiTasteApp
from tui_taste.config import SUPPORTED_EXTS
from tui_taste.fetch import _record_meta


def _seed_two_images(tmp_path):
    """Two real images with distinct scraped metadata (cat/alice, dog/bob)."""
    src = next(p for p in Path("images").iterdir() if p.suffix.lower() in SUPPORTED_EXTS)
    data = src.read_bytes()
    (tmp_path / "cat.png").write_bytes(data)
    (tmp_path / "dog.png").write_bytes(data)
    _record_meta(tmp_path, "cat", {"url": "https://c/1", "author": "alice", "tags": "cat"})
    _record_meta(tmp_path, "dog", {"url": "https://c/2", "author": "bob", "tags": "dog"})


def _by_stem(app):
    return {Path(b.fid.realpath).stem: b for b in app.canvas.blobs}


async def test_slash_opens_search_prompt(tmp_path):
    app = TuiTasteApp(folder=str(tmp_path), seed=1)
    async with app.run_test(size=(60, 16)) as pilot:
        await pilot.pause()
        assert not app.query_one("#search", Input).has_class("show")
        await pilot.press("/")
        await pilot.pause()
        assert app.query_one("#search", Input).has_class("show")


async def test_typing_dims_nonmatching_blobs(tmp_path):
    _seed_two_images(tmp_path)
    app = TuiTasteApp(folder=str(tmp_path), seed=1)
    async with app.run_test(size=(60, 16)) as pilot:
        await pilot.pause()
        blobs = _by_stem(app)
        await pilot.press("/")
        app.query_one("#search", Input).value = "cat"
        await pilot.pause()
        assert id(blobs["dog"]) in app.canvas.dimmed       # non-match dimmed
        assert id(blobs["cat"]) not in app.canvas.dimmed   # match stays full-color


async def test_esc_clears_filter_and_closes(tmp_path):
    _seed_two_images(tmp_path)
    app = TuiTasteApp(folder=str(tmp_path), seed=1)
    async with app.run_test(size=(60, 16)) as pilot:
        await pilot.pause()
        await pilot.press("/")
        app.query_one("#search", Input).value = "cat"
        await pilot.pause()
        assert app.canvas.dimmed  # something is dimmed
        await pilot.press("escape")
        await pilot.pause()
        assert not app.canvas.dimmed                       # filter cleared
        assert not app.query_one("#search", Input).has_class("show")  # prompt closed


async def test_empty_query_restores_all(tmp_path):
    _seed_two_images(tmp_path)
    app = TuiTasteApp(folder=str(tmp_path), seed=1)
    async with app.run_test(size=(60, 16)) as pilot:
        await pilot.pause()
        await pilot.press("/")
        inp = app.query_one("#search", Input)
        inp.value = "cat"
        await pilot.pause()
        assert app.canvas.dimmed
        inp.value = ""
        await pilot.pause()
        assert not app.canvas.dimmed  # empty query restores all, prompt still open


async def test_dimmed_cells_render_darker(tmp_path):
    _seed_two_images(tmp_path)
    app = TuiTasteApp(folder=str(tmp_path), seed=1)
    async with app.run_test(size=(60, 16)) as pilot:
        await pilot.pause()
        # brightness of the dog blob's cells before/after filtering it out
        dog = _by_stem(app)["dog"]
        r = dog.rect

        def cell_brightness():
            grid = app.canvas._blob_layer(app.canvas.size.width, app.canvas.size.height)
            _, st = grid[r.y][r.x]
            c = st.color
            return (c.triplet.red + c.triplet.green + c.triplet.blue) if c and c.triplet else 0

        before = cell_brightness()
        await pilot.press("/")
        app.query_one("#search", Input).value = "cat"  # dog no longer matches
        await pilot.pause()
        after = cell_brightness()
        assert after < before  # dimmed blob renders darker
