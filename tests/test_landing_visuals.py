"""Landing functional visuals: fleet stats pass + pure line builders."""

import json
import os
import time
from collections import Counter

from tui_taste import landing as L
from tui_taste.collage import Collage


def make_fleet(tmp_path):
    """Two collectives: alpha has 3 images (2 with links.json meta, one 400 days
    old — outside every window), beta has 1 unlinked recent image."""
    a = tmp_path / "alpha"
    b = tmp_path / "beta"
    a.mkdir()
    b.mkdir()
    now = time.time()
    for i, (stem, age_days) in enumerate([("u1", 1), ("u2", 40), ("u3", 400)]):
        p = a / f"{stem}.png"
        p.write_bytes(b"x" * (1000 * (i + 1)))
        os.utime(p, (now - age_days * 86400,) * 2)
    (a / "links.json").write_text(json.dumps({
        "u1": {"author": "zed", "tags": "mono, grid", "w": 10, "h": 20},
        "u2": {"author": "zed", "tags": "mono"},
    }))
    p = b / "u9.png"
    p.write_bytes(b"x" * 500)
    os.utime(p, (now - 2 * 86400,) * 2)
    return [Collage("alpha", str(a)), Collage("beta", str(b))]


def test_fleet_stats_aggregates(tmp_path):
    stats = L._fleet_stats(make_fleet(tmp_path))
    assert len(stats["files"]) == 4
    assert stats["files"][0][3] == "u1"            # newest first (1 day old)
    assert stats["coverage"] == 0.5                 # 2 of 4 linked
    assert stats["recent30"] == 2                   # 1d + 2d
    assert stats["authors"]["zed"] == 2
    assert stats["tags"]["mono"] == 2 and stats["tags"]["grid"] == 1
    assert stats["sizes"]["alpha"] == 6000 and stats["sizes"]["beta"] == 500
    assert stats["latest"]["meta"]["author"] == "zed"
    assert stats["recent"][0][0] == "zed"           # author over stem when linked
    assert stats["recent"][1][0] == "u9"            # unlinked falls back to stem
    assert sum(stats["monthly"]) == 3               # 400-day file outside 12 mo
    assert stats["weekly"][15] == 2                 # 1d + 2d land in current week
    assert sum(stats["weekly"]) == 3                # 40d in window (wk 5), 400d out


def test_fleet_stats_survives_bad_folder_and_json(tmp_path):
    a = tmp_path / "a"
    a.mkdir()
    (a / "u.png").write_bytes(b"x")
    (a / "links.json").write_text("{nope")           # malformed
    cols = [Collage("a", str(a)), Collage("gone", str(tmp_path / "missing"))]
    stats = L._fleet_stats(cols)
    assert len(stats["files"]) == 1
    assert stats["coverage"] == 0.0 and stats["meta"] == {}
    assert stats["sizes"] == {"a": 1} and "gone" not in stats["sizes"]


def test_fleet_stats_empty():
    stats = L._fleet_stats([])
    assert stats["files"] == [] and stats["latest"] is None
    assert stats["coverage"] == 0.0 and stats["recent"] == []
    assert stats["monthly"] == [0] * 12 and stats["weekly"] == [0] * 16


def test_timeline_lines():
    lines = L._timeline_lines([0] * 11 + [4], month=7)
    assert len(lines) == 5 and "ACQ TIMELINE" in lines[0]
    assert lines[1].count("█") == 1 and lines[2].count("█") == 1  # max = full 2-row bar
    assert lines[3].rstrip().endswith("J[/]")       # July initial under current bucket
    assert "4 acq" in lines[4]
    ones = L._timeline_lines([1] * 12, month=1)
    assert "█" in ones[2] and " " not in ones[2].split("]")[1][:1]  # nonzero visible


def test_spark_and_fmt_size():
    assert L._spark([0] * 16) == "▁" * 16            # zeros render, never blank
    s = L._spark([0] * 15 + [5])
    assert len(s) == 16 and s[-1] == "█"
    assert L._fmt_size(2 * 1048576) == "2.0M"
    assert L._fmt_size(2048) == "2K"
    assert L._fmt_size(17) == "17B"


def test_log_entries():
    recent = [("zed", "alpha", 1e9), ("stem1234", "beta", 1e9 - 86400)]
    out = L._log_entries(recent, ["ls"], rows=10)
    assert len(out) == 3
    assert "ls" in out[-1]                           # commands always last
    assert "zed" in out[-2] and "alpha" in out[-2]   # newest acq just above
    assert "stem1234"[:8] in out[0]
    assert L._log_entries([], [], rows=5) == [f"[{L.DIM}]— nothing logged —[/]"]
    out3 = L._log_entries(recent, ["a", "b", "c"], rows=2)
    assert len(out3) == 2 and "c" in out3[-1]        # commands survive the trim


def test_downlink_storage_leaders():
    assert "no downlink data" in L._downlink_lines(None)[1]
    assert "no downlink data" in L._downlink_lines(
        {"mtime": 0, "size": 1, "collective": "a", "stem": "s", "meta": None})[1]
    d = L._downlink_lines({"mtime": 0, "size": 2048, "collective": "alpha",
                           "stem": "u1", "meta": {"author": "zed", "w": 5, "h": 6,
                                                  "tags": "mono"}})
    assert any("zed" in ln for ln in d) and any("5×6" in ln for ln in d)
    assert any("mono" in ln for ln in d) and any("alpha" in ln for ln in d)

    s = L._storage_lines({"alpha": 2 * 1048576, "beta": 500})
    assert "STORAGE" in s[0] and "alpha" in s[1] and "2.0M" in s[1]  # sorted desc
    assert "beta" in s[2] and "500B" in s[2]
    assert "empty manifest" in L._storage_lines({})[1]

    aa = L._leader_lines("TOP AUTHORS", Counter(zed=3, kay=1))
    assert "TOP AUTHORS" in aa[0] and "zed" in aa[1] and "3" in aa[1]
    assert "no downlink data" in L._leader_lines("TAG SCAN", Counter())[1]


def test_builders_escape_markup(tmp_path):
    # a '[' in user data must not leak as live Rich markup
    hostile = Counter({"[red]x": 1})
    line = L._leader_lines("TAG SCAN", hostile)[1]
    assert "[red]" not in line.replace("\\[red]", "")


async def test_nav_seeded_log_and_timeline(tmp_path):
    from tui_taste.app import TuiTasteApp
    cols = make_fleet(tmp_path)
    app = TuiTasteApp(collages=cols, start_on_landing=True,
                      manifest_path=str(tmp_path / "m.json"), seed=0)
    async with app.run_test(size=(120, 50)):
        ls = app.screen
        nav = ls._nav_markup()
        assert "FLIGHT LOG" in nav
        assert "nothing logged" not in nav          # seeded from real acquisitions
        assert "zed" in nav                          # author from links.json
        assert "→ alpha" in nav
        deco = ls._deco_markup()
        assert "ACQ TIMELINE" in deco and "acq" in deco
        assert "SECTOR SCAN" not in deco
        ls._run("ls")                                # command appends after seeds
        nav = ls._nav_markup()
        assert "ls" in nav.rstrip().splitlines()[-1]


async def test_systems_real_gauges_and_block_budget(tmp_path):
    from tui_taste.app import TuiTasteApp
    cols = make_fleet(tmp_path)

    app = TuiTasteApp(collages=cols, start_on_landing=True,
                      manifest_path=str(tmp_path / "m.json"), seed=0)
    async with app.run_test(size=(120, 60)):
        text = app.screen._systems_markup()
        assert "50%" in text                          # SIG = coverage 2/4
        assert "2/30d" in text                        # THM value
        for block in ("LAST DOWNLINK", "STORAGE", "TOP AUTHORS", "TAG SCAN"):
            assert block in text                      # tall screen: all blocks fit
        assert "zed" in text and "alpha" in text

    app2 = TuiTasteApp(collages=cols, start_on_landing=True,
                       manifest_path=str(tmp_path / "m.json"), seed=0)
    async with app2.run_test(size=(120, 45)):
        text = app2.screen._systems_markup()
        assert "LAST DOWNLINK" in text                # highest priority survives
        assert "TAG SCAN" not in text                 # lowest priority dropped
