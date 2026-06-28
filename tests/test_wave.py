"""Cluster 3 — per-letter wave: independence + strict left→right ordering."""

import random

import pytest

from tui_taste.app import TuiTasteApp
from tui_taste.box import TEXT, StyleWave, build_style_pool
from tui_taste.config import STYLE_INTERVAL


def _wave(seed=0):
    return StyleWave(random.Random(seed), build_style_pool())


def test_wave_ordering():
    """Within a cycle, column i updates strictly before column i+1 and the
    new style appears left→right (deterministic under the seed)."""
    w = _wave(0)
    c = 2
    _, new = w._cycle(c)
    prev = w._cycle(c - 1)[1]  # what each column holds before its cycle-c tick
    # schedule is strictly increasing across columns (the ripple)
    times = [w.update_time(c, i) for i in range(len(TEXT))]
    assert all(b > a for a, b in zip(times, times[1:]))
    # at each column i's tick: cols 0..i hold the NEW style, cols i+1..5 STILL hold
    # the previous cycle's style (no column updates before its own tick).
    for i in range(len(TEXT)):
        styles = w.letter_styles(times[i] + 1e-6)
        for j in range(i + 1):
            assert styles[j] == new[j], f"col {j} not yet new at tick {i}"
        for j in range(i + 1, len(TEXT)):
            assert styles[j] == prev[j], f"col {j} updated early at tick {i}"


@pytest.mark.asyncio
async def test_letters_independent(tmp_path):
    app = TuiTasteApp(folder=str(tmp_path), seed=0)
    async with app.run_test(size=(40, 12)) as pilot:
        await pilot.pause()
        # sample a frame after a full cycle has rippled through all letters
        app.canvas.time_fn = lambda: 3 * STYLE_INTERVAL
        styles = app.canvas.wave.letter_styles(3 * STYLE_INTERVAL)
        assert len({str(s) for s in styles}) > 1  # not all identical
        await pilot.press("q")
