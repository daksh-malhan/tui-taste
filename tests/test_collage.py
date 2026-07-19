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
from tui_taste.collage import Collage, add_collage, load_collages, remove_collage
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


# --- add_collage writer -----------------------------------------------------

def test_add_creates_missing_file(tmp_path):
    p = str(tmp_path / "collages.json")
    assert add_collage(p, "a", "collages_data/a") is True
    assert json.loads(open(p).read()) == [{"name": "a", "folder": "collages_data/a"}]


def test_add_appends(tmp_path):
    p = _write(tmp_path, [{"name": "a", "folder": "x"}])
    assert add_collage(p, "b", "y") is True
    assert [e["name"] for e in json.loads(open(p).read())] == ["a", "b"]


def test_add_duplicate_no_write(tmp_path):
    p = _write(tmp_path, [{"name": "a", "folder": "x"}])
    before = open(p).read()
    assert add_collage(p, "a", "y") is False
    assert open(p).read() == before  # untouched


def test_add_blank_no_write(tmp_path):
    p = str(tmp_path / "c.json")
    assert add_collage(p, "", "y") is False
    assert not os.path.exists(p)  # nothing created


def test_add_malformed_unchanged(tmp_path):
    p = _write(tmp_path, "{not a list")
    before = open(p).read()
    assert add_collage(p, "a", "y") == "malformed"
    assert open(p).read() == before  # byte-for-byte unchanged


# --- remove_collage writer --------------------------------------------------

def test_remove_drops_entry(tmp_path):
    p = _write(tmp_path, [{"name": "a", "folder": "x"}, {"name": "b", "folder": "y"}])
    assert remove_collage(p, "a") is True
    assert [e["name"] for e in json.loads(open(p).read())] == ["b"]


def test_remove_absent_no_write(tmp_path):
    p = _write(tmp_path, [{"name": "a", "folder": "x"}])
    before = open(p).read()
    assert remove_collage(p, "z") is False
    assert open(p).read() == before


def test_remove_missing_file(tmp_path):
    assert remove_collage(str(tmp_path / "nope.json"), "a") is False


def test_remove_malformed_unchanged(tmp_path):
    p = _write(tmp_path, "{not a list")
    before = open(p).read()
    assert remove_collage(p, "a") == "malformed"
    assert open(p).read() == before


# --- build_app (-p) ---------------------------------------------------------

def test_build_app_plain_opens_landing(tmp_path, monkeypatch):
    # plain command now opens the landing page: manifest loaded for the LOAD list,
    # start_on_landing set, manifest_path stored so NEW writes back to it.
    monkeypatch.chdir(tmp_path)
    _write(tmp_path, [{"name": "x", "folder": "y"}])
    app = build_app([])
    assert app.start_on_landing is True
    assert [c.name for c in app.collages] == ["x"]
    assert app.manifest_path == str(tmp_path / "collages.json")


def test_build_app_p_opens_named(tmp_path):
    path = _write(tmp_path, [{"name": "uncdax", "folder": "a"},
                             {"name": "xyz", "folder": "b"}])
    app = build_app(["-p", "xyz", "--collages", path])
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


@pytest.mark.asyncio
async def test_f2_open_and_unknown(make_image, tmp_path):
    from tui_taste.landing import LandingScreen
    a = tmp_path / "ca"
    a.mkdir()
    make_image(name=str(a / "i.png"), size=(64, 64))
    app = TuiTasteApp(collages=[Collage("uncdax", str(a))], start_on_landing=True,
                      manifest_path=str(tmp_path / "collages.json"), seed=0)
    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.pause()
        ls = app.screen
        ls._run("bogus")               # unknown command: stays on landing
        await pilot.pause()
        assert isinstance(app.screen, LandingScreen)
        ls._run("open uncdax")         # open existing: leaves landing
        await pilot.pause()
        assert app.start_on_landing is False
        assert not isinstance(app.screen, LandingScreen)


@pytest.mark.asyncio
async def test_f2_new_creates(tmp_path):
    mp = str(tmp_path / "collages.json")
    app = TuiTasteApp(collages=[], start_on_landing=True, manifest_path=mp, seed=0)
    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.pause()
        app.screen._run("new trip")
        for _ in range(4):
            await pilot.pause(0.1)
        assert any(c.name == "trip" for c in app.collages)
        assert os.path.isdir(os.path.join(str(tmp_path), "collectives_data", "trip"))


@pytest.mark.asyncio
async def test_f2_del_removes(tmp_path):
    mp = _write(tmp_path, [{"name": "gone", "folder": "collectives_data/gone"}])
    os.makedirs(os.path.join(str(tmp_path), "collectives_data", "gone"))
    app = TuiTasteApp(collages=[Collage("gone", "x")], start_on_landing=True,
                      manifest_path=mp, seed=0)
    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.pause()
        app.screen._run("del gone")
        await pilot.pause()
        assert app.collages == []                        # forgotten in-app
        assert load_collages(mp) == []                   # dropped from manifest
        assert os.path.isdir(os.path.join(str(tmp_path),  # folder kept on disk
                                          "collectives_data", "gone"))


@pytest.mark.asyncio
async def test_f2_new_rejects_path_traversal(tmp_path):
    # `new ../evil` must not escape collectives_data/ or write a manifest entry
    mp = str(tmp_path / "sub" / "collages.json")
    os.makedirs(os.path.dirname(mp))
    app = TuiTasteApp(collages=[], start_on_landing=True, manifest_path=mp, seed=0)
    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.pause()
        for bad in ("../evil", "..", "a/b", "x\\y", ".hidden"):
            app.screen._run(f"new {bad}")
        for _ in range(4):
            await pilot.pause(0.1)
        assert app.collages == []                       # nothing registered
        assert not os.path.exists(tmp_path / "evil")    # no dir escaped upward
        assert not os.path.exists(mp)                    # no manifest written


@pytest.mark.asyncio
async def test_q_backs_to_landing_then_quits(make_image, tmp_path, monkeypatch):
    from tui_taste.landing import LandingScreen
    a = tmp_path / "ca"
    a.mkdir()
    make_image(name=str(a / "i.png"), size=(64, 64))
    app = TuiTasteApp(collages=[Collage("uncdax", str(a))], start_on_landing=True,
                      manifest_path=str(tmp_path / "collages.json"), seed=0)
    async with app.run_test(size=(60, 20)) as pilot:
        await pilot.pause()
        assert isinstance(app.screen, LandingScreen)

        app.show_collage("uncdax")   # enter a collective (mirrors _pick)
        app.pop_screen()
        await pilot.pause()
        assert app.start_on_landing is False and app.layout is not None
        assert not isinstance(app.screen, LandingScreen)

        app.action_to_landing()      # q in a collective -> back to landing
        await pilot.pause()
        assert app.start_on_landing is True
        assert isinstance(app.screen, LandingScreen)

        calls = []                   # q on landing -> quit
        monkeypatch.setattr(app, "exit", lambda *a, **k: calls.append(1))
        app.action_to_landing()
        assert calls == [1]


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


@pytest.mark.asyncio
async def test_landing_scatters_names_and_click_opens(make_image, tmp_path):
    """Every collective is scattered into the starfield as a clickable planet,
    and clicking one's hit-box opens that collective (leaves the landing)."""
    from rich.style import Style
    from textual import events
    from tui_taste.landing import LandingScreen

    a, b = tmp_path / "ca", tmp_path / "cb"
    a.mkdir()
    b.mkdir()
    make_image(name=str(a / "i.png"), size=(64, 64))
    make_image(name=str(b / "j.png"), size=(64, 64))
    app = TuiTasteApp(collages=[Collage("uncdax", str(a)), Collage("trip", str(b))],
                      start_on_landing=True, manifest_path=str(tmp_path / "m.json"),
                      seed=0)
    async with app.run_test(size=(100, 30)) as pilot:
        await pilot.pause()
        await pilot.pause()  # let the after-refresh scatter settle
        assert isinstance(app.screen, LandingScreen)
        flair = app.screen.query_one("#flair")
        assert {n for _, _, n, _ in flair._hits} == {"uncdax", "trip"}  # all placed

        y, x, name, _ = next(h for h in flair._hits if h[2] == "trip")
        flair.on_click(events.Click(
            flair, x=x, y=y, delta_x=0, delta_y=0, button=1,
            shift=False, meta=False, ctrl=False,
            screen_x=x, screen_y=y, style=Style()))
        await pilot.pause()
        assert app.start_on_landing is False           # click opened the collective
        assert app.folder == str(b)
