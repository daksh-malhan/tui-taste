"""Multi-page collage system: manifest loader, show_collage, CLI -p,
relayout box-width regression, fetch/enrich folder guards.

Spec: docs/superpowers/specs/2026-06-27-multi-page-collage-design.md
"""

import json
import os

import pytest

from tui_taste.__main__ import build_app
from tui_taste.app import TuiTasteApp
from tui_taste.box import box_rect, box_width
from tui_taste.collage import Collage, add_collage, load_collages
from tui_taste.layout import Layout


# --- load_collages ----------------------------------------------------------

def _write(tmp_path, data, name="collages.json"):
    p = tmp_path / name
    p.write_text(data if isinstance(data, str) else json.dumps(data))
    return str(p)


def test_load_missing(tmp_path):
    assert load_collages(str(tmp_path / "nope.json")) == []


def test_load_malformed_json(tmp_path):
    assert load_collages(_write(tmp_path, "{not json")) == []


def test_load_not_a_list(tmp_path):
    assert load_collages(_write(tmp_path, {"name": "x", "folder": "y"})) == []


def test_load_entry_missing_key(tmp_path):
    assert load_collages(_write(tmp_path, [{"name": "x"}])) == []


def test_load_non_string_folder(tmp_path):
    # would reach _scan's os.listdir (catches OSError, not TypeError) -> reject
    assert load_collages(_write(tmp_path, [{"name": "x", "folder": 3}])) == []


def test_load_empty_string(tmp_path):
    assert load_collages(_write(tmp_path, [{"name": "", "folder": "y"}])) == []


def test_load_valid_resolves_relative_to_manifest_dir(tmp_path):
    path = _write(tmp_path, [{"name": "uncdax", "folder": "imgs"},
                             {"name": "xyz", "folder": "../shared"}])
    out = load_collages(path)
    assert out == [
        Collage("uncdax", os.path.join(str(tmp_path), "imgs")),
        Collage("xyz", os.path.join(str(tmp_path), "../shared")),
    ]


def test_load_duplicate_names_first_kept(tmp_path):
    path = _write(tmp_path, [{"name": "a", "folder": "1"},
                             {"name": "a", "folder": "2"}])
    out = load_collages(path)
    assert [c.folder for c in out] == [os.path.join(str(tmp_path), "1")]


def test_add_collage_creates_missing_manifest(tmp_path):
    path = tmp_path / "collages.json"
    assert add_collage(str(path), "new", "collages_data/new") is True
    assert json.loads(path.read_text()) == [{"name": "new", "folder": "collages_data/new"}]


def test_add_collage_appends_to_existing_manifest(tmp_path):
    path = _write(tmp_path, [{"name": "a", "folder": "one"}])
    assert add_collage(path, "b", "two") is True
    assert json.loads(open(path, encoding="utf-8").read()) == [
        {"name": "a", "folder": "one"},
        {"name": "b", "folder": "two"},
    ]


def test_add_collage_rejects_blank_and_duplicate(tmp_path):
    path = _write(tmp_path, [{"name": "a", "folder": "one"}])
    before = open(path, encoding="utf-8").read()
    assert add_collage(path, "", "two") is False
    assert add_collage(path, "b", "") is False
    assert add_collage(path, "a", "two") is False
    assert add_collage(path, "../x", "two") is False
    assert add_collage(path, "a/b", "two") is False
    assert add_collage(path, "a\\b", "two") is False
    assert open(path, encoding="utf-8").read() == before


def test_add_collage_malformed_leaves_file_unchanged(tmp_path):
    path = _write(tmp_path, "{not json")
    before = open(path, encoding="utf-8").read()
    assert add_collage(path, "a", "one") == "malformed"
    assert open(path, encoding="utf-8").read() == before


def test_add_collage_dry_run_does_not_write(tmp_path):
    path = tmp_path / "collages.json"
    assert add_collage(str(path), "a", "one", dry_run=True) is True
    assert not path.exists()


# --- build_app (-p) ---------------------------------------------------------

def test_build_app_plain_loads_manifest_for_landing(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _write(tmp_path, [{"name": "x", "folder": "y"}])
    app = build_app([])
    assert app.start_on_landing is True
    assert app.collages == [Collage("x", os.path.join(str(tmp_path), "y"))]


def test_build_app_p_opens_named(tmp_path):
    path = _write(tmp_path, [{"name": "uncdax", "folder": "a"},
                             {"name": "xyz", "folder": "b"}])
    app = build_app(["-p", "xyz", "--collages", path])
    assert app.start_on_landing is False
    assert app.canvas.text == "xyz"
    assert app.folder == os.path.join(str(tmp_path), "b")


def test_build_app_p_unknown_name_exits(tmp_path):
    path = _write(tmp_path, [{"name": "uncdax", "folder": "a"}])
    with pytest.raises(SystemExit):
        build_app(["-p", "nope", "--collages", path])


def test_build_app_p_missing_manifest_exits(tmp_path):
    with pytest.raises(SystemExit):
        build_app(["-p", "x", "--collages", str(tmp_path / "nope.json")])


# --- relayout box width (codex #1 regression) -------------------------------

def test_relayout_keeps_logical_box_width(rng):
    logical = box_width("uncdax")  # 13
    lay = Layout(20, 20, rng, box=box_rect(20, 20, logical))
    lay.relayout(10, 20, logical)   # narrow term clamps the rect to 10 wide
    lay.relayout(80, 20, logical)   # wide again: must recover the logical width
    assert lay.box.w == logical     # not stuck at the clamped 10


# --- show_collage + folder guards (need a running app) ----------------------

@pytest.mark.asyncio
async def test_show_collage_switches(make_image, tmp_path):
    a = tmp_path / "ca"
    b = tmp_path / "cb"
    a.mkdir()
    b.mkdir()
    make_image(name=str(a / "i.png"), size=(64, 64))
    make_image(name=str(b / "j.png"), size=(64, 64))
    collages = [Collage("uncdax", str(a)), Collage("xyz", str(b))]
    app = TuiTasteApp(collages=collages, start="uncdax", seed=0)
    async with app.run_test(size=(60, 20)) as pilot:
        await pilot.pause()
        assert app.folder == str(a) and app.canvas.text == "uncdax"

        assert app.show_collage("nope") is False           # unknown: no mutation
        assert app.folder == str(a) and app.canvas.text == "uncdax"

        assert app.show_collage("xyz") is True
        await pilot.pause()
        assert app.folder == str(b) and app.canvas.text == "xyz"


def test_register_collage_is_idempotent(tmp_path):
    app = TuiTasteApp(collages=[Collage("a", str(tmp_path / "a"))])
    app.register_collage(Collage("b", str(tmp_path / "b")))
    app.register_collage(Collage("b", str(tmp_path / "other")))
    assert [c.name for c in app.collages] == ["a", "b"]


@pytest.mark.asyncio
async def test_after_fetch_skips_refresh_on_stale_folder(make_image, tmp_path, monkeypatch):
    a = make_image(name="a.png", size=(64, 64))
    app = TuiTasteApp(folder=str(a.parent), seed=0)
    async with app.run_test(size=(60, 20)) as pilot:
        await pilot.pause()
        calls = []
        monkeypatch.setattr(app, "action_refresh", lambda: calls.append(1))

        app._after_fetch([], 0, 0, "/some/other/collage")  # captured != current
        assert calls == []                                  # stale: no refresh

        app._after_fetch([], 0, 0, app.folder)              # current: refresh
        assert calls == [1]


@pytest.mark.asyncio
async def test_enrich_done_skips_refresh_on_stale_folder(make_image, tmp_path, monkeypatch):
    a = make_image(name="a.png", size=(64, 64))
    app = TuiTasteApp(folder=str(a.parent), seed=0)
    async with app.run_test(size=(60, 20)) as pilot:
        await pilot.pause()
        calls = []
        monkeypatch.setattr(app, "action_refresh", lambda: calls.append(1))

        app._enrich_done("/gone")
        assert calls == []
        app._enrich_done(app.folder)
        assert calls == [1]
