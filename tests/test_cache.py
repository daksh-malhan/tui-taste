from PIL import Image

from tui_taste import convert as C
from tui_taste.models import FileId


def _reset():
    C.render_cache.cache_clear()
    C.decode_cache.cache_clear()


def test_decode_cache_hit(make_image):
    _reset()
    fid = FileId.of(str(make_image(size=(16, 16))))
    C.convert(fid, 6, 4, "truecolor")
    before = C.render_cache.cache_info()
    C.convert(fid, 6, 4, "truecolor")
    after = C.render_cache.cache_info()
    assert after.hits == before.hits + 1


def test_decode_once_multi_size(make_image, monkeypatch):
    _reset()
    p = make_image(size=(16, 16))
    fid = FileId.of(str(p))
    calls = {"n": 0}
    real_open = Image.open

    def counting_open(*a, **k):
        calls["n"] += 1
        return real_open(*a, **k)

    monkeypatch.setattr(Image, "open", counting_open)
    for size in [(6, 4), (8, 8), (10, 5)]:
        C.convert(fid, *size, "truecolor")
    assert calls["n"] == 1


def test_clamp_cells_caps():
    from tui_taste.config import MAX_BLOB_CELLS

    aw, ah = C.clamp_cells(400, 400)
    assert aw * ah <= MAX_BLOB_CELLS
    # under-cap requests pass through unchanged
    assert C.clamp_cells(6, 4) == (6, 4)


def test_clamp_cells_preserves_aspect():
    from tui_taste.config import MAX_BLOB_CELLS

    # non-square oversize: 800x200 (=160000) -> capped, aspect ~4:1 preserved
    aw, ah = C.clamp_cells(800, 200)
    assert aw * ah <= MAX_BLOB_CELLS
    src_ratio = 400 / 100
    out_ratio = aw / ah
    assert abs(out_ratio - src_ratio) / src_ratio < 0.05  # within 5%
