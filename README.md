# tui-taste

Terminal TUI that turns folders of images into full-color, per-pixel ASCII-art
"blobs" scattered across the screen. Each folder is a **collage** (a "collective");
launch drops you on a retrofuturistic flight-deck landing page where you open,
create, and switch between them. Inside a collage a fixed center box shows
`uncdax`, cycling 50 text styles in a left→right wave, never covering more than
25% of any blob beneath it. Images scraped from [cosmos.so](https://cosmos.so)
become clickable — click one to open a detail card with its scraped metadata.

## Install

Python ≥ 3.11. From the repo root:

```bash
python -m venv .venv
. .venv/bin/activate
pip install -e ".[dev]"
```

## Run

```bash
python -m tui_taste            # landing page (flight deck)
python -m tui_taste [FOLDER]   # landing page; new collages seed into FOLDER (default ./images)
# or, after install:
tui-taste
```

Flags:
- `--cell-aspect FLOAT` — terminal cell height:width ratio (default `2.0`).
- `--seed INT` — deterministic random sizes/positions/wave.
- `--read` / `-read` — read-only: disable adding links (the `w` key).
- `-p NAME` — open the named collage from the manifest directly, skipping the
  landing page. Fails loud if `NAME` is absent.
- `--collages PATH` — collage manifest path (default `./collages.json`).

Env: `TUI_TASTE_TEXT=hello` overrides the center-box text.

Supported images: png, jpg/jpeg, gif, bmp, webp, tiff. Unreadable/corrupt files
are skipped (logged), not fatal. Empty folder → empty canvas, app still runs.

## Landing page

Plain launch shows the flight deck: a NAV REGISTRY of your collages, a live
DEEP FIELD orbital plot (collectives ride the rings as clickable planets), a
SYSTEMS panel of real fleet telemetry, and a COMMAND line. A boot systems-check
plays first (any key skips it; suppressed under reduced motion / headless).

Type commands into the prompt:

| Command | Action |
|---------|--------|
| `open <name>` / `o` | open a collage |
| `new <name>` / `n` | create one (makes the folder + manifest entry) |
| `del <name>` / `rm` | remove from the manifest (keeps images) |
| `ls` | list collages |
| `rand` | jump to a random one |
| `help` / `?` | flight manual |
| `quit` / `q` | exit |

`tab` autocompletes a name · `↵` executes · `esc` clears · click a planet to open it.

## Controls (inside a collage)

| Key | Action |
|-----|--------|
| `r` | rescan folder (add new, re-convert modified, drop deleted) |
| `w` | add a cosmos.so link (scrapes + downloads the image) — disabled with `--read` |
| `/` | search: filter blobs by tag / author / title / color; non-matches dim (`esc` clears) |
| `m` | cycle layout: scatter → grid → color-sorted (hue gradient wall) |
| `t` | collage stats: top authors, tag cloud, dominant-color histogram (`esc` closes) |
| `s` | save the composited canvas to `tui-taste-<timestamp>.txt` (ANSI colored) + `.plain.txt` |
| hover image | floating tag with its author — title |
| click image | open its detail card (when the blob has a scraped link) |
| `q` | back to the landing page |
| Ctrl-C | quit |
| resize | re-lay-out the scene (debounced) |

## Fetch standalone

Scrape + download a cosmos.so element page without launching the TUI:

```bash
python -m tui_taste.fetch <cosmos-url> ...
```

Downloads the native-res PNG into the folder and records its metadata in
`links.json` beside the images.

## Develop

```bash
pytest -q          # tests (asyncio_mode=auto)
ruff check .       # lint (line-length 100)
```

`CLAUDE.md` documents the architecture; `PLAN.md`, `design.md`, and
`docs/superpowers/specs/` hold the original spec/design rationale.
