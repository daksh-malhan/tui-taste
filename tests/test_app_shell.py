import pytest

from tui_taste.app import TuiTasteApp


@pytest.mark.asyncio
async def test_app_starts_and_quits(tmp_path):
    app = TuiTasteApp(folder=str(tmp_path))
    async with app.run_test(size=(40, 12)) as pilot:
        canvas = app.query_one("Canvas")
        # single full-screen canvas: covers the whole viewport
        assert canvas.size.width == 40
        assert canvas.size.height == 12
        # empty canvas renders without error (no blobs/box yet)
        await pilot.pause()
        assert canvas.render() is not None
        await pilot.press("ctrl+c")  # q now backs to landing; ctrl+c is the hard quit
    assert app.return_code == 0
