"""Cluster 3 — box composited last (always on top)."""

import pytest

from tui_taste.app import TuiTasteApp, _Grid
from tui_taste.box import TEXT, box_rect
from tui_taste.convert import HALF, AsciiBlob
from tui_taste.models import Blob, Rect


def _fullscreen_blob(w, h):
    cells = tuple(((200, 200, 200), (200, 200, 200)) for _ in range(w * h))
    ab = AsciiBlob(w, h, cells)
    return Blob(fid=None, src_w=w, src_h=h, rect=Rect(0, 0, w, h),
                stacked=False, renderable=ab)


@pytest.mark.asyncio
async def test_box_topmost(tmp_path):
    app = TuiTasteApp(folder=str(tmp_path), seed=0)
    async with app.run_test(size=(40, 12)) as pilot:
        await pilot.pause()
        # single render pass: one Canvas widget, one composited _Grid renderable
        assert len(app.query("Canvas")) == 1
        assert isinstance(app.canvas.render(), _Grid)
        canvas = app.canvas
        w, h = canvas.size.width, canvas.size.height
        canvas.blobs = [_fullscreen_blob(w, h)]
        grid = canvas.grid()
        box = box_rect(w, h)
        ty = box.y + box.h // 2
        # the 6 letter cells show box letters, not the blob's half-block glyph
        for i, ch in enumerate(TEXT):
            tx = box.x + 1 + i * 2  # pad(1), spaced 1 apart
            assert grid[ty][tx][0] == ch
        # box bg cell uses the terminal default (blends in), overwriting the blob
        assert grid[box.y][box.x][0] == " "
        assert grid[box.y][box.x][0] != HALF
        await pilot.press("q")
