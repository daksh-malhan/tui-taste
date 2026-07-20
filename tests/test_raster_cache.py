"""URL-keyed raster cache: pathing, atomic write, self-heal, never-upscale."""

import io
import os

import pytest
from PIL import Image

from tui_taste import cache
from tui_taste.config import MAX_BLOB_CELLS


@pytest.fixture(autouse=True)
def _cache_home(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "xdg"))
    return tmp_path


def _png(size=(40, 30), color=(200, 40, 40), mode="RGB") -> bytes:
    buf = io.BytesIO()
    Image.new(mode, size, color).save(buf, "PNG")
    return buf.getvalue()


# --- pathing -----------------------------------------------------------------

def test_path_is_under_xdg_cache_home(tmp_path):
    p = cache.path_for("https://example.com/a.png")
    assert p.parent == tmp_path / "xdg" / "tui-taste"


def test_path_is_deterministic_and_url_keyed():
    a1 = cache.path_for("https://example.com/a.png")
    a2 = cache.path_for("https://example.com/a.png")
    b = cache.path_for("https://example.com/b.png")
    assert a1 == a2 != b


def test_cached_is_none_when_absent():
    assert cache.cached("https://example.com/missing.png") is None


# --- store: normalize + never upscale ----------------------------------------

def test_store_writes_cache_entry_and_normalizes_to_rgb():
    p = cache.store("u", _png(mode="RGBA", color=(10, 20, 30, 255)))
    assert p is not None and p.exists()
    with Image.open(p) as img:
        assert img.mode == "RGB"


def test_store_caps_raster_at_the_blob_cell_budget():
    p = cache.store("big", _png(size=(4000, 3000)))
    with Image.open(p) as img:
        w, h = img.size
    # one cell = two vertical pixels, so the pixel budget is 2 * the cell cap
    assert w * h <= 2 * MAX_BLOB_CELLS
    assert abs((w / h) - (4000 / 3000)) / (4000 / 3000) < 0.05  # aspect preserved


def test_store_never_upscales_a_small_source():
    p = cache.store("small", _png(size=(12, 9)))
    with Image.open(p) as img:
        assert img.size == (12, 9)


def test_cached_raster_always_downscales_to_a_render():
    """The cap is the contract: any legal blob size samples <= the cached pixels."""
    from tui_taste.convert import clamp_cells

    p = cache.store("big", _png(size=(4000, 3000)))
    with Image.open(p) as img:
        rw, rh = img.size
    aw, ah = clamp_cells(4000, 1500)  # widest legal request at this aspect
    assert aw <= rw and 2 * ah <= rh


def test_store_rejects_garbage_without_writing():
    assert cache.store("junk", b"not an image at all") is None
    assert not cache.path_for("junk").exists()


# --- atomicity + self-heal ---------------------------------------------------

def test_store_leaves_no_temp_files():
    cache.store("u", _png())
    leftovers = [n for n in os.listdir(cache.cache_dir()) if n.endswith(".tmp")]
    assert leftovers == []


def test_cached_discards_a_truncated_entry():
    p = cache.store("u", _png())
    p.write_bytes(p.read_bytes()[: -20])  # crashed mid-download
    assert cache.cached("u") is None
    assert not p.exists()  # discarded, so the next scan refetches


def test_cached_discards_a_non_png_entry():
    p = cache.store("u", _png())
    p.write_bytes(b"<html>404</html>")
    assert cache.cached("u") is None
    assert not p.exists()


def test_cached_returns_intact_entry():
    p = cache.store("u", _png())
    assert cache.cached("u") == p


def test_fetch_and_store_reports_failure_without_poisoning(monkeypatch):
    def boom(*a, **k):
        raise OSError("offline")

    monkeypatch.setattr(cache.urllib.request, "urlopen", boom)
    assert cache.fetch_and_store("https://example.com/x.png") is None
    assert cache.cached("https://example.com/x.png") is None
