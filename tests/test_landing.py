import json
import os

import pytest

import tui_taste.landing as landingmod
from tui_taste.app import TuiTasteApp
from tui_taste.collage import Collage
from tui_taste.landing import LandingScreen


@pytest.fixture(autouse=True)
def no_landing_screenshot(monkeypatch, request):
    if request.node.name == "test_landing_screenshot_worker_applies_result":
        return
    monkeypatch.setattr(LandingScreen, "_request_screenshot", lambda self: None)


@pytest.mark.asyncio
async def test_start_on_landing_defers_scene_and_enrich(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(TuiTasteApp, "_enrich_links", lambda self, folder: calls.append(folder))
    app = TuiTasteApp(folder=str(tmp_path), start_on_landing=True,
                      manifest_path=str(tmp_path / "collages.json"))
    async with app.run_test(size=(60, 18)) as pilot:
        await pilot.pause()
        assert app.layout is None
        assert calls == []
        app.on_resize(type("Resize", (), {"size": type("Size", (), {"width": 80, "height": 20})()})())
        assert app.layout is None


@pytest.mark.asyncio
async def test_show_collage_from_landing_clears_flag_and_builds(make_image, tmp_path, monkeypatch):
    folder = tmp_path / "imgs"
    folder.mkdir()
    make_image(name=str(folder / "a.png"), size=(32, 32))
    calls = []
    monkeypatch.setattr(TuiTasteApp, "_enrich_links", lambda self, folder: calls.append(folder))
    app = TuiTasteApp(collages=[Collage("first", str(folder))], start_on_landing=True,
                      manifest_path=str(tmp_path / "collages.json"), seed=0)
    async with app.run_test(size=(60, 18)) as pilot:
        await pilot.pause()
        assert app.show_collage("first") is True
        await pilot.pause()
        assert app.start_on_landing is False
        assert app.layout is not None
        assert calls == [str(folder)]


@pytest.mark.asyncio
async def test_landing_action_guards_do_not_touch_scene_or_link_input(tmp_path):
    app = TuiTasteApp(start_on_landing=True, manifest_path=str(tmp_path / "collages.json"))
    async with app.run_test(size=(60, 18)) as pilot:
        await pilot.pause()
        app.action_refresh()
        app.action_add_link()
        await pilot.pause()
        assert app.layout is None
        assert not app.query_one("#link").has_class("show")


@pytest.mark.asyncio
async def test_landing_screenshot_worker_applies_result(tmp_path):
    app = TuiTasteApp(start_on_landing=True, manifest_path=str(tmp_path / "collages.json"))
    async with app.run_test(size=(80, 24)) as pilot:
        await pilot.pause()
        await app.workers.wait_for_complete()
        await pilot.pause()
        panel = app.screen.query_one("#shot").content
        assert "AsciiBlob" in repr(panel.renderable.renderables)


@pytest.mark.asyncio
async def test_new_happy_path_writes_registers_and_shows(tmp_path):
    manifest = tmp_path / "collages.json"
    app = TuiTasteApp(start_on_landing=True, manifest_path=str(manifest), seed=0)
    async with app.run_test(size=(60, 18)) as pilot:
        await pilot.pause()
        screen = app.screen
        assert isinstance(screen, LandingScreen)
        screen._create_new("alpha")
        await pilot.pause()

        assert json.loads(manifest.read_text()) == [
            {"name": "alpha", "folder": "collages_data/alpha"}
        ]
        assert (tmp_path / "collages_data" / "alpha").is_dir()
        assert [c.name for c in app.collages] == ["alpha"]
        assert app.start_on_landing is False
        assert app.folder == os.path.join(str(tmp_path), "collages_data", "alpha")


@pytest.mark.asyncio
async def test_new_duplicate_writes_nothing(tmp_path):
    manifest = tmp_path / "collages.json"
    manifest.write_text(json.dumps([{"name": "alpha", "folder": "one"}]))
    app = TuiTasteApp(collages=[Collage("alpha", str(tmp_path / "one"))],
                      start_on_landing=True, manifest_path=str(manifest))
    before = manifest.read_text()
    async with app.run_test(size=(60, 18)) as pilot:
        await pilot.pause()
        screen = app.screen
        assert isinstance(screen, LandingScreen)
        screen._create_new("alpha")
        await pilot.pause()
        assert manifest.read_text() == before


@pytest.mark.asyncio
async def test_new_rejects_path_like_name(tmp_path):
    manifest = tmp_path / "collages.json"
    app = TuiTasteApp(start_on_landing=True, manifest_path=str(manifest))
    async with app.run_test(size=(60, 18)) as pilot:
        await pilot.pause()
        screen = app.screen
        assert isinstance(screen, LandingScreen)
        screen._create_new("../alpha")
        screen._create_new("nested/alpha")
        await pilot.pause()
        assert not manifest.exists()
        assert not (tmp_path / "collages_data").exists()


@pytest.mark.asyncio
async def test_new_malformed_manifest_creates_no_folder(tmp_path):
    manifest = tmp_path / "collages.json"
    manifest.write_text("{not json")
    app = TuiTasteApp(start_on_landing=True, manifest_path=str(manifest))
    async with app.run_test(size=(60, 18)) as pilot:
        await pilot.pause()
        screen = app.screen
        assert isinstance(screen, LandingScreen)
        screen._create_new("alpha")
        await pilot.pause()
        assert manifest.read_text() == "{not json"
        assert not (tmp_path / "collages_data").exists()


@pytest.mark.asyncio
async def test_new_folder_failure_leaves_manifest_unwritten(tmp_path, monkeypatch):
    manifest = tmp_path / "collages.json"

    def fail_makedirs(*args, **kwargs):
        raise OSError("nope")

    monkeypatch.setattr(landingmod.os, "makedirs", fail_makedirs)
    app = TuiTasteApp(start_on_landing=True, manifest_path=str(manifest))
    async with app.run_test(size=(60, 18)) as pilot:
        await pilot.pause()
        screen = app.screen
        assert isinstance(screen, LandingScreen)
        screen._create_new("alpha")
        await pilot.pause()
        assert not manifest.exists()


@pytest.mark.asyncio
async def test_new_read_only_writes_nothing(tmp_path):
    manifest = tmp_path / "collages.json"
    app = TuiTasteApp(start_on_landing=True, manifest_path=str(manifest), read_only=True)
    async with app.run_test(size=(60, 18)) as pilot:
        await pilot.pause()
        screen = app.screen
        assert isinstance(screen, LandingScreen)
        screen.action_new()
        screen._create_new("alpha")
        await pilot.pause()
        assert not manifest.exists()
        assert not (tmp_path / "collages_data").exists()
