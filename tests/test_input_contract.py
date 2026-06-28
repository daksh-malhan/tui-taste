from rich.console import Console
from PIL import Image

from tui_taste import convert as C
from tui_taste.models import FileId


def test_color_fallback(make_image):
    fid = FileId.of(str(make_image(size=(8, 8), color=lambda x, y: (x * 30, y * 30, 100))))
    for cs in ("truecolor", "256", "standard"):
        C.render_cache.cache_clear()
        renderable, _, _ = C.convert(fid, 4, 4, cs)
        console = Console(color_system=cs, force_terminal=True)
        out = console.render_lines(renderable)
        assert any(seg.text.strip() for line in out for seg in line)


def test_alpha_composited_onto_black(tmp_path):
    # fully transparent RGBA -> black after composite
    img = Image.new("RGBA", (4, 4), (255, 0, 0, 0))
    p = tmp_path / "alpha.png"
    img.save(p)
    loaded = C.load_image(str(p))
    assert loaded.mode == "RGB"
    assert loaded.getpixel((0, 0)) == (0, 0, 0)


def test_animated_uses_first_frame(tmp_path):
    frames = [Image.new("RGB", (4, 4), (255, 0, 0)), Image.new("RGB", (4, 4), (0, 255, 0))]
    p = tmp_path / "anim.gif"
    frames[0].save(p, save_all=True, append_images=frames[1:], duration=100, loop=0)
    loaded = C.load_image(str(p))
    assert loaded.getpixel((0, 0)) == (255, 0, 0)  # first frame red


def test_corrupt_file_skipped_and_logged(tmp_path, caplog):
    p = tmp_path / "bad.png"
    p.write_bytes(b"not an image")
    with caplog.at_level("WARNING", logger="tui_taste"):
        assert C.load_image(str(p)) is None
    assert any("bad.png" in r.message for r in caplog.records)


def test_unsupported_format_skipped(tmp_path):
    p = tmp_path / "doc.txt"
    p.write_text("hello, not an image")
    assert C.load_image(str(p)) is None


def test_missing_file_skipped():
    assert C.load_image("/no/such.png") is None


def test_permission_denied_skipped(tmp_path):
    import os
    import stat

    p = tmp_path / "noperm.png"
    from PIL import Image as _I

    _I.new("RGB", (4, 4), (10, 10, 10)).save(p)
    os.chmod(p, 0)
    try:
        if os.access(p, os.R_OK):  # root or platform ignores chmod -> skip assertion
            return
        assert C.load_image(str(p)) is None
    finally:
        os.chmod(p, stat.S_IRUSR | stat.S_IWUSR)


def test_exif_transpose_applied(tmp_path):
    # 4x8 image with orientation=6 (rotate 90 CW) -> should become 8x4 after transpose
    img = Image.new("RGB", (4, 8), (100, 100, 100))
    exif = img.getexif()
    exif[0x0112] = 6
    p = tmp_path / "exif.jpg"
    img.save(p, exif=exif)
    loaded = C.load_image(str(p))
    assert loaded.size == (8, 4)


def test_decoded_size_exif_swaps(tmp_path):
    """decoded_size honors EXIF orientation (w/h swap) like load_image's transpose."""
    img = Image.new("RGB", (40, 10), (100, 100, 100))
    exif = img.getexif()
    exif[0x0112] = 6  # rotate 90° => dimensions swap
    p = tmp_path / "rot.jpg"
    img.save(p, exif=exif)
    fid = FileId.of(str(p))
    assert C.decoded_size(fid) == C.load_image(str(p)).size  # matches post-transpose
    assert C.decoded_size(fid) == (10, 40)                   # swapped


def test_decoded_size_unreadable():
    """A missing/unreadable file reports size (0,0) so layout skips it."""
    assert C.decoded_size(FileId(realpath="/no/such/file.png", mtime_ns=0)) == (0, 0)
