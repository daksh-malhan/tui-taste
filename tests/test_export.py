"""Export the composited canvas grid to ANSI-colored + plain .txt dumps."""

from __future__ import annotations

import datetime as dt

from rich.color import Color
from rich.style import Style

from tui_taste.export import grid_to_ansi, grid_to_plain, write_export


def _cell(ch, fg=None, bg=None):
    st = Style(color=Color.from_rgb(*fg) if fg else None,
               bgcolor=Color.from_rgb(*bg) if bg else None)
    return (ch, st)


def test_grid_to_plain_is_just_the_chars():
    grid = [[_cell("a"), _cell("b")], [_cell("c"), _cell("d")]]
    assert grid_to_plain(grid) == "ab\ncd\n"


def test_grid_to_plain_drops_all_styling():
    grid = [[_cell("x", fg=(255, 0, 0), bg=(0, 0, 255))]]
    out = grid_to_plain(grid)
    assert "\x1b" not in out  # no escape codes at all
    assert out == "x\n"


def test_grid_to_ansi_emits_truecolor_escapes_for_styled_cells():
    grid = [[_cell("A", fg=(255, 0, 0), bg=(0, 0, 255))]]
    out = grid_to_ansi(grid)
    assert "\x1b[38;2;255;0;0;48;2;0;0;255mA\x1b[0m" in out
    assert out.endswith("\n")


def test_grid_to_ansi_unstyled_cell_is_bare_char():
    grid = [[_cell(" ")]]
    assert grid_to_ansi(grid) == " \n"


def test_grid_to_ansi_preserves_visible_glyphs_row_order():
    import re

    grid = [[_cell("1"), _cell("2")], [_cell("3"), _cell("4")]]
    # stripping every escape sequence must recover the plain layout
    stripped = re.sub(r"\x1b\[[0-9;]*m", "", grid_to_ansi(grid))
    assert stripped == "12\n34\n"


def test_empty_grid_serializes_to_empty_string():
    assert grid_to_ansi([]) == ""
    assert grid_to_plain([]) == ""


def test_write_export_writes_both_files_with_timestamp(tmp_path):
    grid = [[_cell("Z", fg=(10, 20, 30), bg=(40, 50, 60))]]
    now = dt.datetime(2026, 7, 19, 13, 45, 7)
    ansi_path, plain_path = write_export(grid, tmp_path, now)

    assert ansi_path.name == "tui-taste-20260719-134507.txt"
    assert plain_path.name == "tui-taste-20260719-134507.plain.txt"
    assert ansi_path.parent == tmp_path

    assert "\x1b[38;2;10;20;30" in ansi_path.read_text()
    assert plain_path.read_text() == "Z\n"


def test_write_export_returns_paths_that_exist(tmp_path):
    grid = [[_cell("q")]]
    now = dt.datetime(2026, 1, 2, 3, 4, 5)
    ansi_path, plain_path = write_export(grid, tmp_path, now)
    assert ansi_path.exists() and plain_path.exists()


async def test_pressing_s_writes_two_files_to_cwd(tmp_path, monkeypatch):
    from tui_taste.app import TuiTasteApp

    monkeypatch.chdir(tmp_path)  # export writes to Path.cwd()
    app = TuiTasteApp(folder=str(tmp_path))
    async with app.run_test(size=(40, 12)) as pilot:
        await pilot.pause()
        await pilot.press("s")
        await pilot.pause()

    ansi = list(tmp_path.glob("tui-taste-*.txt"))
    plain = list(tmp_path.glob("tui-taste-*.plain.txt"))
    assert len(plain) == 1
    # the colored dump is the .txt that is NOT the .plain.txt
    colored = [p for p in ansi if not p.name.endswith(".plain.txt")]
    assert len(colored) == 1
    # a real composited canvas: the box glyphs land in the plain dump
    # (box spaces letters 1 apart, so they're not contiguous)
    text = plain[0].read_text()
    assert all(ch in text for ch in "uncdax")
