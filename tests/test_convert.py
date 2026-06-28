from rich.console import Console

from tui_taste import convert as C
from tui_taste.config import MAX_BLOB_CELLS
from tui_taste.models import FileId


def _styled_cells(renderable, color_system="truecolor"):
    console = Console(color_system=color_system, force_terminal=True)
    segs = list(renderable.__rich_console__(console, console.options))
    return [s for s in segs if s.text != "\n"]


def test_convert_dims(make_image):
    fid = FileId.of(str(make_image(size=(16, 16))))
    renderable, aw, ah = C.convert(fid, 6, 4, "truecolor")
    assert (aw, ah) == (6, 4)
    cells = _styled_cells(renderable)
    assert len(cells) == 6 * 4
    assert all(c.text == C.HALF for c in cells)  # every cell is a half-block glyph


def test_halfblock_two_pixels_per_cell(make_image):
    """A single cell packs two vertical pixels: fg=top, bg=bottom (sub-cell res)."""
    p = make_image(size=(1, 2), color=lambda x, y: (255, 0, 0) if y == 0 else (0, 0, 255))
    fid = FileId.of(str(p))
    renderable, _, _ = C.convert(fid, 1, 1, "truecolor")
    seg = _styled_cells(renderable)[0]
    fg = seg.style.color.get_truecolor()
    bg = seg.style.bgcolor.get_truecolor()
    assert (fg.red, fg.green, fg.blue) != (bg.red, bg.green, bg.blue)  # two distinct pixels
    assert fg.red > fg.blue       # top stays reddish
    assert bg.blue > bg.red       # bottom stays bluish


def test_vertical_resolution_doubled(make_image):
    """An h-cell-tall blob resolves 2*h vertical bands (not h)."""
    # 8 horizontal stripes alternating black/white down a 1x8 image
    p = make_image(size=(1, 8), color=lambda x, y: (255, 255, 255) if y % 2 else (0, 0, 0))
    fid = FileId.of(str(p))
    renderable, _, _ = C.convert(fid, 1, 4, "truecolor")  # 4 cells tall
    cells = _styled_cells(renderable)
    # each of the 4 cells sees a black row and a white row => fg != bg in every cell
    for seg in cells:
        fg = seg.style.color.get_truecolor()
        bg = seg.style.bgcolor.get_truecolor()
        assert (fg.red, fg.green, fg.blue) != (bg.red, bg.green, bg.blue)


def test_truecolor_cell(make_image):
    from PIL import Image

    p = make_image(size=(4, 4), color=(10, 20, 30))
    fid = FileId.of(str(p))
    renderable, _, _ = C.convert(fid, 2, 2, "truecolor")
    seg = _styled_cells(renderable)[0]
    fg = seg.style.color.get_truecolor()
    # color carried faithfully through the (deterministic) enhancement pipeline
    expected = C._enhance(Image.new("RGB", (2, 4), (10, 20, 30))).load()[0, 0]
    assert (fg.red, fg.green, fg.blue) == expected
    assert fg.red + fg.green + fg.blue > 10 + 20 + 30  # brightness lift applied


def test_max_blob_cells_clamp(make_image):
    fid = FileId.of(str(make_image(size=(64, 64))))
    renderable, aw, ah = C.convert(fid, 200, 200, "truecolor")
    assert aw * ah <= MAX_BLOB_CELLS
    assert len(_styled_cells(renderable)) == aw * ah
