"""`arch QUERY [-n N]` on the landing deck: makes a collage named for the query and
imports archive.org hits into its links.json. Network is monkeypatched away."""

import json
import os
import pathlib

import pytest

from tui_taste import fetch as F
from tui_taste.app import TuiTasteApp
from tui_taste.collage import load_collages
from tui_taste.landing import LandingScreen


@pytest.fixture
def no_net(monkeypatch):
    """import_search stub: records its args, writes one fake entry."""
    calls = []

    def _fake(query, rows, folder, should_stop=None):
        calls.append((query, rows, str(folder)))
        folder = pathlib.Path(folder)
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "links.json").write_text(json.dumps(
            {"an-item": {"url": "https://archive.org/details/an-item", "kind": "video",
                         "src": "s", "poster": "p", "source": "archive.org"}}))
        return 1

    monkeypatch.setattr(F, "import_search", _fake)
    import tui_taste.landing as L
    monkeypatch.setattr(L, "import_search", _fake)
    return calls


def _app(tmp_path):
    return TuiTasteApp(collages=[], start_on_landing=True,
                       manifest_path=str(tmp_path / "collages.json"), seed=0)


async def _drive(app, cmd, pilot):
    app.screen._run(cmd)
    for _ in range(20):
        await pilot.pause(0.05)


@pytest.mark.asyncio
async def test_arch_creates_collage_and_imports(tmp_path, no_net):
    app = _app(tmp_path)
    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.pause()
        await _drive(app, "arch desert plates", pilot)
        assert any(c.name == "desert plates" for c in app.collages)
        # persisted in the manifest, not just in memory
        assert [c.name for c in load_collages(str(tmp_path / "collages.json"))] \
            == ["desert plates"]
        assert isinstance(app.screen, LandingScreen)  # survey does not auto-open
        folder = os.path.join(str(tmp_path), "collectives_data", "desert plates")
        assert os.path.isdir(folder)
        links = json.loads(open(os.path.join(folder, "links.json")).read())
        assert links["an-item"]["kind"] == "video"
        assert no_net[0][0] == "desert plates"
        assert no_net[0][1] == 20  # default rows


@pytest.mark.asyncio
async def test_arch_explicit_n_sets_rows(tmp_path, no_net):
    app = _app(tmp_path)
    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.pause()
        await _drive(app, "arch moon -n 5", pilot)
        assert no_net[0][0] == "moon"
        assert no_net[0][1] == 5
        assert any(c.name == "moon" for c in app.collages)


@pytest.mark.asyncio
async def test_arch_trailing_digit_stays_in_the_query(tmp_path, no_net):
    """`apollo 11` is a query, not 'apollo' with 11 rows — numeric tails are the
    norm on archive.org, so the count needs the explicit -n marker."""
    app = _app(tmp_path)
    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.pause()
        await _drive(app, "arch apollo 11", pilot)
        assert no_net[0][0] == "apollo 11"
        assert no_net[0][1] == 20  # default rows
        assert any(c.name == "apollo 11" for c in app.collages)


@pytest.mark.asyncio
async def test_arch_empty_survey_discards_the_collective(tmp_path, monkeypatch):
    """A survey that finds nothing must not leave an empty body in the registry."""
    import tui_taste.landing as L
    monkeypatch.setattr(L, "import_search", lambda q, n, f, should_stop=None: 0)
    app = _app(tmp_path)
    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.pause()
        await _drive(app, "arch nothingatall", pilot)
        assert app.collages == []
        assert load_collages(str(tmp_path / "collages.json")) == []


@pytest.mark.asyncio
async def test_arch_blank_query_is_rejected(tmp_path, no_net):
    app = _app(tmp_path)
    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.pause()
        await _drive(app, "arch", pilot)
        assert app.collages == []
        assert no_net == []


@pytest.mark.asyncio
async def test_arch_duplicate_name_is_rejected(tmp_path, no_net):
    app = _app(tmp_path)
    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.pause()
        await _drive(app, "arch moon", pilot)
        await _drive(app, "arch moon", pilot)
        assert len(no_net) == 1  # second one never dispatched
        assert sum(c.name == "moon" for c in app.collages) == 1


@pytest.mark.asyncio
async def test_arch_sanitizes_query_into_a_folder_name(tmp_path, no_net):
    app = _app(tmp_path)
    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.pause()
        await _drive(app, "arch nasa/apollo:11", pilot)
        assert any(c.name == "nasa apollo 11" for c in app.collages)
        # the RAW query is what gets searched; only the folder name is sanitized
        assert no_net[0][0] == "nasa/apollo:11"
        assert os.path.isdir(os.path.join(str(tmp_path), "collectives_data",
                                          "nasa apollo 11"))


@pytest.mark.asyncio
async def test_arch_read_only_refuses(tmp_path, no_net):
    app = TuiTasteApp(collages=[], start_on_landing=True, read_only=True,
                      manifest_path=str(tmp_path / "collages.json"), seed=0)
    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.pause()
        await _drive(app, "arch moon", pilot)
        assert app.collages == []
        assert no_net == []


@pytest.mark.asyncio
async def test_arch_is_in_the_manual(tmp_path):
    from tui_taste.landing import HELP_KEYS
    assert "arch" in HELP_KEYS


@pytest.mark.asyncio
async def test_arch_alias(tmp_path, no_net):
    app = _app(tmp_path)
    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.pause()
        await _drive(app, "a mars", pilot)
        assert any(c.name == "mars" for c in app.collages)


@pytest.mark.asyncio
async def test_arch_import_failure_keeps_the_collage(tmp_path, monkeypatch):
    import tui_taste.landing as L
    monkeypatch.setattr(L, "import_search",
                        lambda q, n, f, should_stop=None:
                        (_ for _ in ()).throw(OSError("offline")))
    app = _app(tmp_path)
    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.pause()
        await _drive(app, "arch venus", pilot)
        assert any(c.name == "venus" for c in app.collages)  # no crash
        assert isinstance(app.screen, LandingScreen)
