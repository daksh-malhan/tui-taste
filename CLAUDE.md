# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Commands

```bash
pip install -e ".[dev]"      # dev install (Python ≥ 3.11; textual, pillow)
pytest -q                    # all tests
pytest tests/test_layout.py -q            # single file
pytest tests/test_layout.py::test_name    # single test
ruff check .                 # lint (line-length 100)
python -m tui_taste [FOLDER] # run (default FOLDER=./images); or `tui-taste` after install
python -m tui_taste.fetch <cosmos-url> ...   # scrape+download an image standalone
```

`pytest` uses `asyncio_mode=auto` — async test funcs run without an explicit marker.

Run flags: `--cell-aspect FLOAT` (cell h:w, default 2.0), `--seed INT` (deterministic
layout/wave), `--read`/`-read` (disable `w` add-link), `-p NAME` (open a manifest collage
directly, skipping the landing page), `--collages PATH` (manifest, default `./collages.json`).
Env override: `TUI_TASTE_TEXT=hello` sets the default center-box text.

In-collage keys: `r` rescan, `w` add-link (cosmos or archive.org), `/` search-filter, `m` cycle layout mode,
`t` stats overlay, `s` export canvas, `q` back to landing. All except `r`/`w` are
gated on `start_on_landing` too — see the landing-gate note under Multi-page collages.

## Architecture

Textual TUI that scatters folder images as full-color half-block ASCII "blobs" across one
full-screen canvas, with a wave-animated center text box on top. The pipeline is
**scan → size → place → convert(worker) → composite**.

### Single-canvas render model
`app.py` has ONE `Canvas` widget; **paint order is z-order**. Per frame it composites in
`Canvas.grid()`: cached blob layer → retro reveal mask → center box (always on top,
repainted when the wave's letter styles actually change — `_tick` skips identical frames and
pauses the timer while the terminal is unfocused) → post-upload arrows. The blob layer (`_blob_layer`) is
expensive (one Rich `Style` per cell) so it's cached and only rebuilt on content/size change
via `set_blobs()`/`invalidate()`; the box paints on a per-frame copy. Don't move box/arrow
painting into the cached layer.

### Cluster layering (modules map to build clusters, referenced in comments/PLAN.md)
- **config.py** — all tunable constants in one place: `RAMP`, blob size/cap, cache sizes,
  box geometry (derived from `TEXT`), style timing, `SUPPORTED_EXTS`. Change a knob here.
- **models.py** — `Rect` (half-open geometry), `Blob` (mutable: rect/renderable filled in
  over its lifetime; `w_frac` persists the width fraction so resize rescales proportionally),
  `FileId` (realpath + mtime_ns — the cache identity key).
- **convert.py** — image → `AsciiBlob`. Each cell packs TWO vertical pixels via `▀` (fg=top,
  bg=bottom) → double vertical resolution. Two-tier `@lru_cache`: `decode_cache(fid)` (decoded
  RGB) → `render_cache(fid, aw, ah)` (sized blob). **Color system is NOT a cache key** — cells
  hold raw 24-bit RGB, Rich downgrades at render time. `decoded_size` reads header only (no
  full decode on the app thread).
- **cache.py** — URL-keyed raster cache under `~/.cache/tui-taste` (`XDG_CACHE_HOME` honored)
  for **remote items**: nothing remote is ever written into the user's images folder. The
  raster is stored ONCE at the blob cell cap (`2 * MAX_BLOB_CELLS` pixels, since a cell is two
  vertical pixels), so every render downscales and never upscales. Write is temp + `os.replace`;
  `cached()` does a header/trailer-only integrity check on the app thread and discards a
  partial file so it self-heals into a refetch. `fetch_and_store` is worker-thread only.
  Because the cache writes a real file, `FileId.of(cache_path)` keeps the whole pipeline intact.
- **freelist.py** — MaxRects free-list. Free rects may overlap; invariants: no free rect hits
  an occupied rect, every empty cell is covered. `check()` is test-only.
- **layout.py** — sizing (% of term width, triangular-biased small, aspect + dual clamp +
  `clamp_cells`), placement (free-list candidates → `_spread` farthest-from-placed → stacking
  fallback when full → deferred), and the **≤25% box-coverage invariant** asserted after every
  layout-affecting op. Also `LAYOUT_MODES` + `arrange(mode)`: scatter (free-list spread),
  grid and color (both `_shelf_pack`, color hue-sorts first). Mode persists across reloads.
- **box.py** — center box geometry, a fixed 50-style pool (10 WCAG-≥4.5:1 colors × 5 attr sets),
  and `StyleWave` (per-letter ripple, deterministic in cycle index + rng seed).
- **filter.py** — pure search helpers: `search_text` (meta → haystack), `matches`, and
  `dominant_rgb`/`color_name` (color read off the in-memory `AsciiBlob`, so `/` and the stats
  histogram never decode an image on the app thread).
- **stats.py** — `t` overlay. `aggregate` counts authors/tags/colors in one pass; `cloud_lines`
  and `hist_lines` are pure builders. Frequency drives weight/color, not glyph size (a cell is
  a cell). `StatsScreen` sets `width: auto` so it's a card, not a full-width band.
- **export.py** — `s` dump. `grid_to_ansi`/`grid_to_plain`/`write_export`, all pure (clock
  injected). Serializes the same composited cells `Canvas.grid()` paints, via Rich's own
  `Style.render`.

### Threading contract (critical)
Conversions run on Textual `@work(thread=True)` workers. Workers **only read files and return
immutable results**; ALL mutation happens on the app thread via `call_from_thread`. Every
scene rebuild bumps `self._gen`; worker results tagged with a stale gen are discarded
(`_apply_results`). Jobs carry an immutable snapshot `(token, fid, w, h)` — never read a live
`Blob`'s mutable fields in a worker. Same pattern guards `_fetch_link` and `_enrich_links`
(capture `folder` on the app thread pre-dispatch; bail on `_apply` if the user switched
collage mid-flight). Timers use generation tokens too (`_arrow_gen`, `_reveal_gen`) because
`timer.stop()` can't cancel an already-queued callback.

### Multi-page collages
`collage.py` reads/writes `collages.json` (list of `{name, folder}`, folder relative to the
manifest dir; load is all-or-nothing, write is atomic temp+`os.replace`). Plain launch shows
`landing.py` — a `BootScreen` systems-check (skipped on any key / under reduced motion /
headless) hands off to `LandingScreen`, a command-driven flight deck (NAV REGISTRY of
collages, live DEEP FIELD orbital plot with clickable planets, SYSTEMS telemetry, COMMAND
prompt). Commands `open`/`new`/`del`/`arch`/`ls`/`rand`/`help`/`quit` (each with short
aliases); `arch QUERY [-n N]` (alias `a`, N default 20) makes a collage named for the
sanitized query via the same `_make_collage` order `new` uses, then imports archive.org
hits into its links.json on a thread worker and stays on the deck. The worker polls
`should_stop` between items (survey generation token + `App.shutting_down`) so `quit`
during a long survey is not a multi-minute hang; a survey that finds nothing rolls its
collective back out of the manifest;
`new` creates folder-then-manifest-entry, `open`/planet-click switch scene via
`App.show_collage`. `-p NAME` bypasses landing and fails loud if the name is absent. The
`start_on_landing` flag gates folder-dependent work (resize/refresh/add-link no-op while the
landing screen is up). **Every collage-only action must check it** — `/`, `m`, `t` and `s` all
do. This is the seam a clean textual merge won't catch: the canvas still exists behind the
deck, so an unguarded action happily filters/exports a view the user isn't looking at.
`tests/test_landing_gate.py` locks it down; add a case there with any new key.

### Fetch & cards
`fetch.py` scrapes cosmos.so element pages: `og:image` → cdn uuid (filename), JSON-LD
`ImageObject` + `og:description` → metadata stored in `links.json` (`{uuid: meta}`) beside the
images. `_LINKS_LOCK` serializes the read-modify-write since the fetch worker and launch
`enrich` worker both write it. Dedup is by uuid; downloads native-res lossless PNG.
`ingest(url, dest)` is the entry point `w` uses: an archive.org item URL records a
links.json entry only and returns `(None, was_new)` — nothing lands in the images folder;
anything else falls through to the cosmos `fetch`. `archive_search`/`import_search` back the
landing `arch` command (`arch QUERY [-n N]` — the count needs the explicit
`-n` marker, since numeric queries like `apollo 11` are the norm).

links.json is therefore also the **remote item registry**: an entry carrying `src` is remote
(`{url, kind: "image"|"video", src, poster, author, title, tags, date, source}`, keyed by the
archive.org identifier) and has no file in the folder — `App._scan` resolves it through
`cache.py` (miss => worker fetch, the item appears a frame later) and hangs the entry on
`Blob.meta`, since a cached raster has no links.json beside it. `src` presence is the single
remote marker: `_needs_enrich` skips those entries, `_scan_remote` picks them up. A `video`
blob paints a play badge on its top-right cell (per-frame in `Canvas.grid()`, never in the
cached layer), reads `· video` on hover, and animates decoded frames inside its card
(`card.video_frames`, bounded + generation-token stop). A blob's
`link` (set from `links.json`) makes it clickable → `card.py` `ImageCard` modal (full ASCII
image + scraped details, themed to the image's dominant color).

## Notes
- `PLAN.md`, `PLAN-REVIEW-LOG.md`, `design.md`, and `docs/superpowers/specs/` hold the original
  spec/design rationale — consult them for intent behind a cluster.
- Unreadable/corrupt images are skipped-and-logged, never fatal; empty folder → empty canvas.
- Comments tagged `ponytail:` mark deliberate simplifications with their upgrade path.
