"""Serialize a composited canvas grid to on-disk .txt dumps.

The grid handed in here is exactly what `Canvas.grid()` composites and paints —
a list of rows of `(char, Style)` cells — so the export is pixel-for-pixel what
the user is looking at. Two variants: an ANSI-colored `.txt` (SGR escapes, the
styled cells) and a plain `.txt` (glyphs only, no color).

ponytail: ANSI + plain text only for now; a PNG/SVG raster export is the obvious
next step but not needed for a first useful "save what I see".
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path

from rich.color import ColorSystem
from rich.style import Style

Cell = tuple[str, Style]
Grid = list[list[Cell]]


def grid_to_ansi(grid: Grid) -> str:
    """Render each cell via Rich's own SGR emitter (truecolor), rows newline-joined.

    Unstyled cells emit their bare glyph (Rich adds no codes for a blank Style),
    so blank canvas stays blank. Empty grid -> empty string (no stray newline).
    """
    if not grid:
        return ""
    lines = [
        "".join(style.render(ch, color_system=ColorSystem.TRUECOLOR) for ch, style in row)
        for row in grid
    ]
    return "\n".join(lines) + "\n"


def grid_to_plain(grid: Grid) -> str:
    """The same layout with all color/attributes stripped — glyphs only."""
    if not grid:
        return ""
    return "\n".join("".join(ch for ch, _ in row) for row in grid) + "\n"


def write_export(grid: Grid, dest_dir: Path, now: dt.datetime) -> tuple[Path, Path]:
    """Write the ANSI + plain dumps to `dest_dir` with a timestamped basename.

    Returns (ansi_path, plain_path). `now` is injected (not read from the clock)
    so the filename is deterministic and the function stays pure/testable.
    """
    stamp = now.strftime("%Y%m%d-%H%M%S")
    dest_dir = Path(dest_dir)
    ansi_path = dest_dir / f"tui-taste-{stamp}.txt"
    plain_path = dest_dir / f"tui-taste-{stamp}.plain.txt"
    ansi_path.write_text(grid_to_ansi(grid), encoding="utf-8")
    plain_path.write_text(grid_to_plain(grid), encoding="utf-8")
    return ansi_path, plain_path
