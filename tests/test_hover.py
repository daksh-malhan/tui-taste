"""Blob hover detail: content selection + floating tag paint over the canvas."""

from pathlib import Path

from tui_taste.app import TuiTasteApp, hover_tip
from tui_taste.fetch import _record_meta
from tui_taste.models import Blob, FileId, Rect

_IMG = next(p for p in Path("images").iterdir()
            if p.suffix.lower() in {".png", ".jpg", ".jpeg"})


def _blob(rect, link="", fid=None):
    b = Blob(fid=fid or FileId("x", 0), src_w=9, src_h=9, rect=rect,
             stacked=False, renderable=None, link=link)
    b.renderable = type("R", (), {"w": rect.w if rect else 0,
                                  "h": rect.h if rect else 0})()
    return b


# --- content selection (pure) -------------------------------------------------

def test_hover_tip_none_for_no_blob():
    assert hover_tip(None) is None


def test_hover_tip_none_for_unplaced_blob():
    assert hover_tip(_blob(None)) is None


def test_hover_tip_author_and_title(tmp_path):
    _record_meta(tmp_path, "pic", {"url": "u", "author": "adrgao", "title": "Sunset"})
    fid = FileId(str(tmp_path / "pic.png"), 0)
    assert hover_tip(_blob(Rect(0, 0, 4, 4), fid=fid)) == "adrgao — Sunset"


def test_hover_tip_author_only(tmp_path):
    _record_meta(tmp_path, "pic", {"url": "u", "author": "adrgao"})
    fid = FileId(str(tmp_path / "pic.png"), 0)
    assert hover_tip(_blob(Rect(0, 0, 4, 4), fid=fid)) == "adrgao"


def test_hover_tip_falls_back_to_filename(tmp_path):
    # no metadata recorded => bare filename stem, never empty
    fid = FileId(str(tmp_path / "lonely.png"), 0)
    assert hover_tip(_blob(Rect(0, 0, 4, 4), fid=fid)) == "lonely"


# --- hit-testing + paint over the canvas -------------------------------------

async def test_mouse_move_over_blob_sets_tip(tmp_path):
    (tmp_path / "img1.png").write_bytes(_IMG.read_bytes())
    _record_meta(tmp_path, "img1", {"url": "u", "author": "neo", "title": "Trinity"})
    app = TuiTasteApp(folder=str(tmp_path))
    async with app.run_test(size=(60, 16)) as pilot:
        await pilot.pause()
        r = app.layout.blobs[0].rect
        await pilot.hover(app.canvas, offset=(r.x, r.y))
        await pilot.pause()
        assert app.canvas.tip is not None
        _, _, text = app.canvas.tip
        assert "neo" in text
        # the tag actually paints onto the composited grid
        grid = app.canvas.grid()
        painted = "".join(ch for row in grid for ch, _ in row)
        assert "neo" in painted


async def test_mouse_move_off_blobs_clears_tip(tmp_path):
    app = TuiTasteApp(folder=str(tmp_path))  # empty folder => no blobs anywhere
    async with app.run_test(size=(60, 16)) as pilot:
        await pilot.pause()
        await pilot.hover(app.canvas, offset=(1, 1))
        await pilot.pause()
        assert app.canvas.tip is None


async def test_mouse_move_over_box_shows_no_tip(tmp_path):
    from tui_taste.box import box_rect

    app = TuiTasteApp(folder=str(tmp_path))
    async with app.run_test(size=(60, 16)) as pilot:
        await pilot.pause()
        w, h = app.canvas.size.width, app.canvas.size.height
        box = box_rect(w, h)
        # a linked blob under the whole box footprint — box overlay must win
        app.canvas.blobs = [_blob(Rect(0, 0, w, h), link="u")]
        await pilot.hover(app.canvas, offset=(box.x, box.y))
        await pilot.pause()
        assert app.canvas.tip is None
