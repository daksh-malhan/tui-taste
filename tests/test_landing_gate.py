"""The collage-only actions (`/ s m t`) must no-op while the landing deck is up —
same gate `refresh`/`add_link` already use. Guards the integration seam between
the landing screen and the canvas features."""

from tui_taste.app import TuiTasteApp
from tui_taste.stats import StatsScreen


def _landing_app(tmp_path):
    app = TuiTasteApp(str(tmp_path), start_on_landing=True)
    return app


async def test_search_noop_on_landing(tmp_path):
    app = _landing_app(tmp_path)
    async with app.run_test(size=(80, 30)) as pilot:
        app.action_search()  # must not raise, must not show the filter bar
        await pilot.pause()
        assert not app.query("#search.show")


async def test_stats_noop_on_landing(tmp_path):
    app = _landing_app(tmp_path)
    async with app.run_test(size=(80, 30)) as pilot:
        app.action_stats()
        await pilot.pause()
        assert not isinstance(app.screen, StatsScreen)


async def test_cycle_layout_noop_on_landing(tmp_path):
    app = _landing_app(tmp_path)
    async with app.run_test(size=(80, 30)) as pilot:
        app.action_cycle_layout()
        await pilot.pause()
        assert app._mode_idx == 0  # never advanced


async def test_export_noop_on_landing(tmp_path, monkeypatch):
    app = _landing_app(tmp_path)
    monkeypatch.chdir(tmp_path)
    async with app.run_test(size=(80, 30)) as pilot:
        app.action_export()
        await pilot.pause()
        assert not list(tmp_path.glob("tui-taste-*.txt"))  # nothing written
