# tui-taste

**Your image folders, rendered as full-color ASCII collages in the terminal.**

[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue.svg)](https://www.python.org/downloads/)
[![Textual](https://img.shields.io/badge/built%20with-textual-5a5aff.svg)](https://textual.textualize.io/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
![terminal](https://img.shields.io/badge/-terminal-lightgrey.svg)
![ascii-art](https://img.shields.io/badge/-ascii--art-lightgrey.svg)
![tui](https://img.shields.io/badge/-tui-lightgrey.svg)

tui-taste scatters a folder of images across one full-screen terminal canvas as
per-pixel, 24-bit color ASCII "blobs" — no image protocol, no sixel, just half-block
glyphs. Each folder is a **collage**; launch drops you on a retrofuturistic flight-deck
landing page where you open, create, and switch between them. Images and videos scraped
from [cosmos.so](https://cosmos.so) or pulled from [archive.org](https://archive.org)
become clickable, opening a detail card with their scraped metadata.

![tui-taste rendering an image collage in the terminal](docs/screenshot.png)

A fixed center box shows `uncdax`, cycling 50 text styles in a left→right wave, and
never covers more than 25% of any blob beneath it.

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

| Flag | Effect |
|------|--------|
| `--cell-aspect FLOAT` | terminal cell height:width ratio (default `2.0`) |
| `--seed INT` | deterministic random sizes / positions / wave |
| `--read` / `-read` | read-only: disable adding links (the `w` key) |
| `-p NAME` | open the named collage from the manifest directly, skipping the landing page — fails loud if `NAME` is absent |
| `--collages PATH` | collage manifest path (default `./collages.json`) |

Env: `TUI_TASTE_TEXT=hello` overrides the center-box text.

Supported images: png, jpg/jpeg, gif, bmp, webp, tiff. Video arrives via archive.org
ingestion (playback needs `ffmpeg`, bundled through `imageio-ffmpeg`). Unreadable or
corrupt files are skipped and logged, never fatal. An empty folder gives an empty
canvas — the app still runs.

## Landing page

Plain launch shows the flight deck: a NAV REGISTRY of your collages, a live DEEP FIELD
orbital plot (collectives ride the rings as clickable planets), a SYSTEMS panel of real
fleet telemetry, and a COMMAND line. A boot systems-check plays first — any key skips it,
and it is suppressed under reduced motion or headless.

![The flight deck: NAV REGISTRY, DEEP FIELD orbital plot, SYSTEMS telemetry, COMMAND line](docs/landing.png)

Type commands into the prompt:

| Command | Action |
|---------|--------|
| `open <name>` / `o` | open a collage |
| `new <name>` / `n` | create one (makes the folder + manifest entry) |
| `del <name>` / `rm` | remove from the manifest (keeps images) |
| `arch <query> [-n N]` / `a` | survey archive.org, import N hits (default 20) into a new collage |
| `ls` | list collages |
| `rand` | jump to a random one |
| `help` / `?` | flight manual |
| `quit` / `q` | exit |

`tab` autocompletes a name · `↵` executes · `esc` clears · click a planet to open it.

## Controls (inside a collage)

| Key | Action |
|-----|--------|
| `r` | rescan folder (add new, re-convert modified, drop deleted) |
| `w` | add a link — cosmos.so (downloads the image) or an archive.org item (registers it, cached remotely) — disabled with `--read` |
| `/` | search: filter blobs by tag / author / title / color; non-matches dim (`esc` clears) |
| `m` | cycle layout: scatter → grid → color-sorted (hue gradient wall) |
| `t` | collage stats: top authors, tag cloud, dominant-color histogram (`esc` closes) |
| `s` | save the composited canvas to `tui-taste-<timestamp>.txt` (ANSI colored) + `.plain.txt` |
| hover blob | floating tag with its author — title, and `· video` when it's a video |
| click blob | open its detail card (when the blob has a link) — video cards play their frames |
| `q` | back to the landing page |
| Ctrl-C | quit |
| resize | re-lay-out the scene (debounced) |

### `/` — search

Type a tag, author, title or color name. Matches stay lit, everything else dims, so the
hits read at a glance. Filtering is done off the in-memory blobs, so no image is decoded
on the app thread. Here, `blue`:

![Searching for "blue" — matching blobs stay lit, the rest dim](docs/search.png)

### `m` — layout modes

`m` cycles scatter → grid → color. Color hue-sorts before shelf-packing, so the wall
runs warm to cool:

![Color layout mode — blobs shelf-packed in a warm-to-cool hue gradient](docs/layout-color.png)

### `t` — collage stats

Top authors, a frequency-weighted tag cloud, and a dominant-color histogram. Frequency
drives weight and color, not glyph size — a cell is a cell:

![Stats overlay showing authors, tag cloud and color histogram](docs/stats.png)

## Videos & archive.org

Beyond images, tui-taste ingests **video** and pulls straight from
[archive.org](https://archive.org). A video sits on the canvas as its poster still with a
`▶` badge on the top-right corner; hovering names it as a video, and opening its card
plays the decoded frames in place.

![A video blob with its play badge, a "· video" hover tag, and its card animating the decoded clip](docs/video-demo.gif)

Remote items are never written into your image folders. `arch <query>` surveys archive.org
from the flight deck, spins up a new collage named for the query, and imports the hits —
each cached as a normalized raster under `~/.cache/tui-taste` and rendered on the canvas.
Nothing but a `links.json` registry lands in the collage folder.

![The `arch` command surveying archive.org and rendering the imported illustrations as blobs](docs/arch-demo.gif)

## How it works

The pipeline is **scan → size → place → convert (worker) → composite**. A scan collects
supported files; each gets a size as a percentage of terminal width (aspect-corrected,
biased small); placement uses a MaxRects free-list, spreading blobs farthest-from-placed
and falling back to stacking when the canvas fills. Decoding and conversion run on
background threads that only read files and return immutable results — every mutation
happens on the app thread, and results tagged with a stale generation are discarded.
Everything then composites into a single canvas widget, where paint order is z-order.

- **Two pixels per cell.** Each cell is a `▀` upper-half block: foreground color is the
  top pixel, background color is the bottom one, doubling vertical resolution for free.
- **24-bit color, downgraded late.** Cells hold raw RGB; the terminal's color depth is
  applied at render time, so it is never a cache key.
- **Cached layers.** Decoded images and sized blobs are `lru_cache`d by
  (realpath, mtime); the expensive blob layer is rebuilt only on content or size change,
  while the wave-animated center box repaints every tick on a copy.

## Fetch standalone

Scrape + download a cosmos.so element page without launching the TUI:

```bash
python -m tui_taste.fetch <cosmos-url> ...
```

Downloads the native-res lossless PNG into the folder and records its metadata in
`links.json` beside the images. Dedup is by image uuid. An archive.org item URL is
recognized too: it records a remote `links.json` entry (image or video) rather than
downloading — the raster is cached under `~/.cache/tui-taste` on first render.

## Develop

```bash
pytest -q          # tests (asyncio_mode=auto)
ruff check .       # lint (line-length 100)
```

Single test file or test:

```bash
pytest tests/test_layout.py -q
pytest tests/test_layout.py::test_name
```

## Contributing

Issues and pull requests welcome. Before opening one, run `pytest -q` and `ruff check .`
— both should be clean. `CLAUDE.md` documents the architecture cluster by cluster (which
module owns what, the threading contract, the landing-page gate that every new key must
respect); `PLAN.md`, `design.md`, and `docs/superpowers/specs/` hold the original
spec and design rationale.

## License

MIT. See [LICENSE](LICENSE).

---

**Topics:** `tui` `terminal` `ascii-art` `textual` `python` `image-viewer` `collage` `cli` `video` `archive-org`
