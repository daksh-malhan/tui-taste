"""Battery: the wave tick must not repaint a frame that would look identical."""

import pytest

from tui_taste.app import TuiTasteApp
from tui_taste.config import STYLE_INTERVAL


@pytest.mark.asyncio
async def test_tick_skips_repaint_when_wave_unchanged(tmp_path):
    app = TuiTasteApp(folder=str(tmp_path), seed=0)
    async with app.run_test(size=(40, 12)) as pilot:
        await pilot.pause()
        painted = []
        app.canvas.refresh = lambda *a, **k: painted.append(1)

        now = 3 * STYLE_INTERVAL
        app.canvas.time_fn = lambda: now
        app._tick()  # first tick at this time: styles differ from the last painted
        app._tick()  # same time, same styles => no second paint
        app._tick()
        assert len(painted) == 1

        now += STYLE_INTERVAL  # clock moved a full cycle: the wave changed
        app._tick()
        assert len(painted) == 2
        await pilot.press("q")
