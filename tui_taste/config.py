"""Constants for tui-taste (see PLAN.md > Constants)."""

import os

RAMP = " .:-=+*#%@"
CELL_ASPECT = 2.0  # cell height:width; knob via --cell-aspect

MIN_CELL = (4, 2)  # (cols, rows)
BLOB_W_PCT = (0.06, 0.15)  # of terminal width — small blobs, biased smaller (see _draw_frac)
MAX_BLOB_CELLS = 10_000  # cap overrides percentage range (cells; each cell = 2 vertical pixels)

# Center box text. Override at launch: TUI_TASTE_TEXT=hello tui-taste
# Geometry derives from it: n letters spaced 1 apart => 2n-1 cols + pad(1) each
# side => BOX_W = 2n+1; single text row with pad above/below => BOX_H = 3.
TEXT = os.environ.get("TUI_TASTE_TEXT", "uncdax")
BOX_W = 2 * len(TEXT) + 1
BOX_H = 3

MAX_RENDERED_FILES = 200

FILTER_DIM = 0.28  # search filter: RGB scale for non-matching (dimmed) blob cells

DECODE_CACHE_SIZE = 64
RENDER_CACHE_SIZE = 256

STYLE_INTERVAL = 2.5  # seconds, base
STYLE_JITTER_MAX = 0.5
STYLE_STAGGER = 0.090  # seconds per letter

SUPPORTED_EXTS = {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp", ".tiff"}
