"""Landing functional visuals: fleet stats pass + pure line builders."""

import json
import os
import time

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
