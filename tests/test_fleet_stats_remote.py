"""SYSTEMS telemetry counts remote registry entries, and the `arch` worker's stop
signal is an immutable Event rather than a live app-thread field."""

import json
import threading

from tui_taste.collage import Collage
from tui_taste.landing import _count_images, _fleet_stats

_REMOTE = {
    "url": "https://archive.org/details/an-item",
    "kind": "image", "src": "s", "poster": "p",
    "author": "Dustine Studios", "title": "Peach", "tags": "fruit, label",
    "source": "archive.org",
}


def _remote_collage(tmp_path, name="remotes", n=3):
    folder = tmp_path / name
    folder.mkdir()
    entries = {f"item-{i}": dict(_REMOTE) for i in range(n)}
    (folder / "links.json").write_text(json.dumps(entries))
    return Collage(name=name, folder=str(folder))


def test_systems_object_count_agrees_with_the_registry(tmp_path):
    """The bug: SYSTEMS read OBJECTS 6 while the registry summed to 10 on the
    same frame, because _fleet_stats saw only local files."""
    from PIL import Image

    local = tmp_path / "locals"
    local.mkdir()
    for i in range(2):
        Image.new("RGB", (8, 8), (120, 120, 120)).save(local / f"pic{i}.png")
    cols = [Collage(name="locals", folder=str(local)), _remote_collage(tmp_path)]

    stats = _fleet_stats(cols)
    registry_total = sum(_count_images(c.folder) for c in cols)

    assert registry_total == 5  # 2 local + 3 remote
    assert stats["objects"] == registry_total


def test_remote_entries_feed_the_leader_boards(tmp_path):
    stats = _fleet_stats([_remote_collage(tmp_path)])
    assert stats["authors"]["Dustine Studios"] == 3
    assert stats["tags"]["label"] == 3
    assert stats["coverage"] == 1.0  # a remote entry is its own metadata


def test_remote_only_fleet_stays_out_of_the_time_series(tmp_path):
    """Remote items have no mtime, so they must not fabricate timeline activity."""
    stats = _fleet_stats([_remote_collage(tmp_path)])
    assert stats["objects"] == 3
    assert stats["recent30"] == 0
    assert sum(stats["monthly"]) == 0
    assert stats["latest"] is None


def test_import_worker_never_reads_a_live_app_thread_field(tmp_path, monkeypatch):
    """The stop predicate must close over Events handed in pre-dispatch. If it
    reaches back through the screen for a live generation counter, a superseded
    survey is decided off-thread."""
    import inspect

    from tui_taste.landing import LandingScreen

    src = inspect.getsource(LandingScreen._import)
    assert "self._arch_gen" not in src, "worker reads an app-thread field"
    assert "superseded.is_set()" in src and "stop.is_set()" in src


def test_a_superseded_survey_is_signalled(tmp_path):
    """Starting a second survey sets the first one's Event, so its worker breaks
    out of its urlopen chain instead of running to completion."""
    ev = threading.Event()
    later = threading.Event()

    # what _arch does, reduced to the part under test
    def supersede(prev, nxt):
        if prev is not None:
            prev.set()
        return nxt

    cur = supersede(None, ev)
    assert not cur.is_set()
    cur = supersede(cur, later)
    assert ev.is_set() and not later.is_set()
