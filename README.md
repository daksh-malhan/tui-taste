# tui-taste

Terminal TUI that turns a folder of images into full-color, per-pixel ASCII-art
"blobs" scattered across the screen. A fixed center box shows `uncdax`, cycling
through 50 text styles in a left→right wave. The box never covers more than 25%
of any blob beneath it.

## Install

Python ≥ 3.11. From the repo root:

```bash
python -m venv .venv
. .venv/bin/activate
pip install -e ".[dev]"
```

## Run

```bash
python -m tui_taste [FOLDER]     # default FOLDER=./images
# or, after install:
tui-taste [FOLDER]
```

Flags:
- `--cell-aspect FLOAT` — terminal cell height:width ratio (default `2.0`).
- `--seed INT` — deterministic random sizes/positions/wave.

Supported images: png, jpg/jpeg, gif, bmp, webp, tiff. Unreadable/corrupt files
are skipped (logged), not fatal. Empty folder → empty canvas, app still runs.

## Controls

| Key | Action |
|-----|--------|
| `r` | rescan folder (add new, re-convert modified, drop deleted) |
| `q` / Ctrl-C | quit |
| resize | re-lay-out the scene (debounced) |

## Develop

```bash
pytest -q          # tests
ruff check .       # lint
```
