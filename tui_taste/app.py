"""Textual app shell: a single full-screen canvas that composites in one pass.

Paint order IS the z-order: blobs first (in placement order), the `uncdax`
box last (always on top). Reactivity (resize/refresh, workers) is Cluster 4.
"""

from __future__ import annotations

import colorsys
import datetime as dt
import logging
import os
import random
import threading
import time
from pathlib import Path

from rich.color import Color
from rich.segment import Segment
from rich.style import Style
from textual import events, work
from textual.app import App, ComposeResult
from textual.widget import Widget
from textual.widgets import Input

from . import cache
from .box import TEXT, StyleWave, box_rect, box_width, build_style_pool
from .card import ImageCard
from .collage import Collage
from .config import FILTER_DIM, MAX_RENDERED_FILES, STYLE_STAGGER, SUPPORTED_EXTS
from .convert import HALF, convert
from .export import write_export
from .fetch import enrich, ingest, is_remote, load_links, meta_for
from .filter import color_name, dominant_rgb, matches, search_text
from .layout import LAYOUT_MODES, Layout
from .models import Blob, FileId, Rect
from .stats import StatsScreen, aggregate

log = logging.getLogger("tui_taste")

Cell = tuple[str, Style]

# retro-TV reveal: paint top-down one row at a time on reload (`r`)
REVEAL_STEP = 0.012        # seconds between rows — visible but not painful
REVEAL_ROWS_PER_STEP = 1   # rows revealed per tick

TIP_STYLE = Style(color=Color.from_rgb(20, 20, 20),  # dark ink on a pale chip —
                  bgcolor=Color.from_rgb(230, 230, 230), bold=True)  # reads over any blob

BADGE_GLYPH = "▶"  # play marker on a video blob's top-right cell
BADGE_STYLE = Style(color=Color.from_rgb(255, 255, 255),
                    bgcolor=Color.from_rgb(0, 0, 0), bold=True)  # reads over any poster


def blob_meta(blob: "Blob") -> dict:
    """A blob's registry entry. Remote items carry theirs (their raster lives in
    the cache dir, far from any links.json); local files read the sidecar."""
    if blob.meta is not None:
        return blob.meta
    return meta_for(blob.fid.realpath) if blob.fid else {}


def hover_tip(blob: "Blob | None") -> str | None:
    """The floating hover label for a blob: ``author — title`` from scraped meta,
    whichever of the two exists, else the bare filename. ``None`` when the blob is
    absent or not yet placed/rendered (nothing to point at).

    Video gets a ``· video`` suffix so the media type reads at a glance.
    ponytail: image is the unmarked default — tagging every still would be noise
    on the common case; upgrade to an explicit marker if more kinds ever land.
    """
    if blob is None or blob.rect is None or blob.renderable is None or blob.fid is None:
        return None
    meta = blob_meta(blob)
    parts = [p for p in ((meta.get("author") or "").strip(),
                         (meta.get("title") or "").strip()) if p]
    # ponytail: no scraped meta => bare filename stem, the cheapest useful label
    label = " — ".join(parts) if parts else \
        os.path.splitext(os.path.basename(blob.fid.realpath))[0]
    return f"{label} · video" if blob.kind == "video" else label


def _dim_rgb(rgb: tuple[int, int, int]) -> tuple[int, int, int]:
    """Scale an RGB toward black for search non-matches (see config.FILTER_DIM)."""
    return tuple(int(c * FILTER_DIM) for c in rgb)


class _Grid:
    """Composited cell grid; renders one Segment per cell (paint order = z-order)."""

    def __init__(self, grid: list[list[Cell]]):
        self.grid = grid

    def __rich_console__(self, console, options):
        for row in self.grid:
            for ch, style in row:
                yield Segment(ch, style)
            yield Segment("\n")


class Canvas(Widget):
    """Full-screen single render-pass canvas."""

    can_focus = True  # hold focus so app key-bindings fire (else Input steals them)

    def __init__(self) -> None:
        super().__init__()
        self.text = TEXT  # center-box text; per-page value set via App.set_box_text
        self.blobs: list = []  # Blob with .rect (Rect|None) and .renderable (AsciiBlob|None)
        self.wave: StyleWave | None = None
        self.time_fn = time.monotonic
        self._blob_cache: list[list[Cell]] | None = None  # composited blobs, no box
        self.arrows: list[tuple[int, int, str, Style]] = []  # (x,y,glyph,style) overlay
        self.arrow_visible = True  # blink: app toggles this each tick
        self.reveal_rows: int | None = None  # retro reveal: rows shown from top (None=all)
        self.tip: tuple[int, int, str] | None = None  # (cursor_x, cursor_y, text) hover tag
        self._tip_blob = None  # debounce: re-resolve meta only when the hovered blob changes
        self._tip_text: str | None = None  # cached label for _tip_blob
        self.dimmed: set[int] = set()  # id(blob) of search non-matches (empty => no filter)

    def set_blobs(self, blobs: list) -> None:
        self.blobs = blobs
        self.dimmed = set()  # new content => drop any stale filter (ids no longer valid)
        self._blob_cache = None  # content changed => rebuild the static layer

    def set_filter(self, dimmed: set[int]) -> None:
        """Mark which blobs the search filter dims; rebuilds the cached blob layer
        (filter changes are user-paced, not per-frame, so an invalidate is cheap)."""
        self.dimmed = dimmed
        self._blob_cache = None

    def invalidate(self) -> None:
        self._blob_cache = None

    def _blob_layer(self, w: int, h: int) -> list[list[Cell]]:
        """The static blob composite (only rebuilt on content/size change).

        Rebuilt per frame this is O(all blob cells) with a Style alloc each — far
        too slow for the 90ms wave tick. Cache it; the box layer paints on a copy.
        """
        cache = self._blob_cache
        if cache is not None and len(cache) == h and (not cache or len(cache[0]) == w):
            return cache
        blank = Style()
        grid: list[list[Cell]] = [[(" ", blank) for _ in range(w)] for _ in range(h)]
        styles: dict[tuple, Style] = {}  # memoize Style per (fg, bg) pair
        for blob in self.blobs:  # placement order: later blobs paint over earlier
            if blob.rect is None or blob.renderable is None:
                continue
            ab = blob.renderable
            link = blob.link or None  # OSC 8 hyperlink: whole blob clickable (Rich groups by link)
            dim = id(blob) in self.dimmed  # search filter: non-matches render darkened
            for cy in range(ab.h):
                ry = blob.rect.y + cy
                if not 0 <= ry < h:
                    continue
                base = cy * ab.w
                for cx in range(ab.w):
                    rx = blob.rect.x + cx
                    if not 0 <= rx < w:
                        continue
                    pair = ab.cells[base + cx]  # (fg_top, bg_bottom)
                    key = (pair, link, dim)  # link + dim vary per blob => part of the memo key
                    st = styles.get(key)
                    if st is None:
                        fg, bg = pair
                        if dim:
                            fg, bg = _dim_rgb(fg), _dim_rgb(bg)
                        st = styles[key] = Style(color=Color.from_rgb(*fg),
                                                 bgcolor=Color.from_rgb(*bg), link=link)
                    grid[ry][rx] = (HALF, st)
        self._blob_cache = grid
        return grid

    def grid(self) -> list[list[Cell]]:
        w, h = self.size.width, self.size.height
        grid = [row[:] for row in self._blob_layer(w, h)]  # copy; tuples shared
        if self.reveal_rows is not None and self.reveal_rows < h:  # retro top-down sweep
            blank = (" ", Style())  # masks blobs only — box/arrows paint on top, always shown
            for ry in range(self.reveal_rows, h):
                grid[ry] = [blank] * w
        if w and h:
            self._paint_badges(grid, w, h)  # per-frame like the box: never baked
            # into the cached blob layer, so it survives the dim/filter rebuild
            self._paint_box(grid, w, h)  # box last — on top, repainted for the wave
            if self.arrow_visible:  # blink: hidden on the off phase
                for ax, ay, glyph, st in self.arrows:  # pointers, on top of all
                    if 0 <= ax < w and 0 <= ay < h:
                        grid[ay][ax] = (glyph, st)
            if self.tip is not None:  # hover tag: top-most, on the per-frame copy only
                self._paint_tip(grid, w, h)
        return grid

    def _paint_badges(self, grid: list[list[Cell]], w: int, h: int) -> None:
        """A play marker on each video blob's top-right cell, so a still poster
        still reads as a video. Painted on the per-frame copy (it must outlive
        the search-dim rebuild and follow every layout mode), but masked by the
        retro reveal so a badge never arrives before its blob."""
        for blob in self.blobs:
            if blob.kind != "video" or blob.rect is None or blob.renderable is None:
                continue
            x, y = blob.rect.x + blob.rect.w - 1, blob.rect.y
            if 0 <= x < w and 0 <= y < h and not (
                    self.reveal_rows is not None and y >= self.reveal_rows):
                grid[y][x] = (BADGE_GLYPH, BADGE_STYLE)

    def _paint_tip(self, grid: list[list[Cell]], w: int, h: int) -> None:
        """One-line hover label near the cursor, clamped on-screen and truncated
        to the canvas width. Painted on the copy — never the cached blob layer."""
        x, y, text = self.tip
        text = f" {text} "[:w]  # a little breathing room so the chip reads as a tag
        ty = y + 1 if y + 1 < h else y - 1  # below the cursor, or above near the edge
        if not 0 <= ty < h:
            return
        tx = max(0, min(x, w - len(text)))  # keep the whole chip on-screen
        for i, ch in enumerate(text):
            if 0 <= tx + i < w:
                grid[ty][tx + i] = (ch, TIP_STYLE)

    def _paint_box(self, grid: list[list[Cell]], w: int, h: int) -> None:
        box = box_rect(w, h, box_width(self.text))
        blank = Style()  # box bg = terminal default: the box blends into the canvas
        for by in range(box.y, box.y + box.h):
            for bx in range(box.x, box.x + box.w):
                grid[by][bx] = (" ", blank)
        styles = self.wave.letter_styles(self.time_fn()) if self.wave else None
        ty = box.y + box.h // 2  # middle row
        for i, ch in enumerate(self.text):
            tx = box.x + 1 + i * 2  # pad(1), letters spaced 1 apart
            if box.x <= tx < box.x + box.w and 0 <= tx < w and 0 <= ty < h:
                st = styles[i] if styles else Style()
                grid[ty][tx] = (ch, st)

    def render(self):
        return _Grid(self.grid())

    def _blob_at(self, x: int, y: int) -> "Blob | None":
        for blob in reversed(self.blobs):  # reversed => top-most (last painted) wins
            r = blob.rect
            if r and blob.renderable and r.x <= x < r.x + r.w and r.y <= y < r.y + r.h:
                return blob
        return None

    def _in_box(self, x: int, y: int) -> bool:  # box paints over blobs => swallows the pointer
        box = box_rect(self.size.width, self.size.height, box_width(self.text))
        return box.x <= x < box.x + box.w and box.y <= y < box.y + box.h

    def on_click(self, event: events.Click) -> None:
        # click a scraped image => open its info card (any mouse-reporting terminal)
        if self._in_box(event.x, event.y):
            return
        blob = self._blob_at(event.x, event.y)
        if blob and blob.link:
            self.app.push_screen(ImageCard(blob, (self.size.width, self.size.height)))

    def on_mouse_move(self, event: events.MouseMove) -> None:
        # lightweight preview: a floating tag with the blob's author/title, shown
        # before the click-to-open card. Box overlay wins, matching on_click.
        blob = None if self._in_box(event.x, event.y) else self._blob_at(event.x, event.y)
        if blob is not self._tip_blob:  # debounce the meta_for disk read to blob changes
            self._tip_blob = blob
            self._tip_text = hover_tip(blob)
        tip = (event.x, event.y, self._tip_text) if self._tip_text else None
        if tip != self.tip:
            self.tip = tip
            self.refresh()

    def on_leave(self, event: events.Leave) -> None:
        if self.tip is not None:  # cursor left the canvas => drop the tag
            self.tip = None
            self._tip_blob = self._tip_text = None
            self.refresh()


class TuiTasteApp(App):
    BINDINGS = [
        ("q", "to_landing", "Back / Quit"),
        ("ctrl+c", "quit", "Quit"),
        ("r", "refresh", "Rescan folder"),
        ("w", "add_link", "Add cosmos link"),
        ("s", "export", "Save canvas"),
        ("m", "cycle_layout", "Layout mode"),
        ("/", "search", "Search"),
        ("t", "stats", "Collage stats"),
    ]
    # overlay layer => the input floats over the canvas without resizing it
    # (a docked widget on `base` would shrink the canvas and trigger a relayout)
    CSS = """
    Screen { layers: base overlay; }
    #link, #search {
        layer: overlay;
        dock: bottom;
        width: 100%;
        border: round $accent;
        display: none;
    }
    #link.show, #search.show { display: block; }
    """

    def __init__(self, folder: str = "./images", cell_aspect: float = 2.0,
                 seed: int | None = None, read_only: bool = False,
                 collages: list[Collage] | None = None, start: str | None = None,
                 start_on_landing: bool = False, manifest_path: str | None = None,
                 **kwargs):
        super().__init__(**kwargs)
        self.read_only = read_only
        self.start_on_landing = start_on_landing  # landing screen up; no folder chosen yet
        self.manifest_path = manifest_path  # where NEW's add_collage writes
        if read_only:  # drop the `w` binding entirely — no way to open the add-link input
            self._bindings.key_to_bindings.pop("w", None)
        self.cell_aspect = cell_aspect
        self.seed = seed
        self.rng = random.Random(seed)
        self.layout: Layout | None = None
        self._mode_idx = 0  # index into LAYOUT_MODES; `m` cycles, persists across reloads
        self.canvas = Canvas()
        # multi-page: pick the start collage (validated by build_app); single-page
        # leaves folder = arg and box text = config.TEXT (today's behavior).
        self.collages = collages or []
        self._collage_idx = 0
        if self.collages:
            self._collage_idx = self._index_of(start) if start else 0
            c = self.collages[self._collage_idx]
            self.folder = c.folder
            self.canvas.text = c.name
        else:
            self.folder = folder
        # Cluster 4 reactivity: generation guard + debounce
        self._gen = 0
        self.resize_debounce = 0.1  # seconds
        self._resize_timer = None
        self._pending_size: tuple[int, int] | None = None
        self._layouts_committed = 0
        self._worker_thread_names: list[str] = []
        self._ticks = 0  # event-loop ticks (proves UI responsiveness during workers)
        self._wave_timer = None  # wave repaint interval — paused while unfocused
        self._last_styles = None  # last painted wave styles; unchanged => skip repaint
        self._arrow_timer = None  # post-upload arrows clear timer (30s)
        self._arrow_blink = None  # blink interval timer
        self._arrow_gen = 0  # token: stale timer cb must not clear newer arrows
        self._reveal_timer = None  # retro top-down reveal interval (reload)
        self._reveal_gen = 0  # token: stale tick from a prior reveal must not mutate
        self._color_names: dict[int, str] = {}  # id(blob) -> dominant color name (search)
        self._remote_meta: dict[str, dict] = {}  # cached raster realpath -> links.json entry
        self._remote_failed: set[str] = set()  # raster urls that failed; don't retry forever
        self._remote_inflight: set[str] = set()  # urls a worker is already fetching
        # Set at teardown. Long blocking workers (the archive.org survey) poll it
        # between network calls: `timer.stop()`-style cancellation doesn't exist
        # for a thread already inside urlopen, so it has to check out itself.
        self.shutting_down = threading.Event()

    def on_unmount(self) -> None:
        self.shutting_down.set()  # release any blocking worker (see the flag's note)

    def compose(self) -> ComposeResult:
        yield self.canvas
        yield Input(id="link",
                    placeholder="paste cosmos link — enter to fetch, esc to cancel")
        yield Input(id="search",
                    placeholder="filter: tags / author / title / color — esc clears")

    def on_mount(self) -> None:
        self.canvas.focus()  # keep focus off the Input until `w` is pressed
        self.canvas.wave = StyleWave(self.rng, build_style_pool(), len(self.canvas.text))
        # tick the wave (and repaint) — also proves the event loop runs during
        # worker conversions (UI responsiveness, see test_threading)
        self._wave_timer = self.set_interval(STYLE_STAGGER, self._tick)
        if self.start_on_landing:
            from .landing import BootScreen, LandingScreen
            self.push_screen(LandingScreen(self.manifest_path))
            # boot systems-check plays over the landing, then dismisses to reveal
            # it. Skip under reduced motion / headless so the landing is the
            # active screen immediately (tests + a11y).
            if not getattr(self, "is_headless", False) and \
                    getattr(self, "animation_level", "full") != "none":
                self.push_screen(BootScreen())
            return  # defer scene build + enrich until a collage is chosen
        if self.canvas.size.width and self.canvas.size.height:
            self._ensure_scene(self.canvas.size.width, self.canvas.size.height)
        self._enrich_links(self.folder)  # backfill scraped info for legacy/url-only entries

    @work(thread=True)
    def _enrich_links(self, folder: str) -> None:
        try:
            n = enrich(folder)  # captured folder — never read mutable self.folder in a worker
        except Exception:
            return  # offline / no folder: cards just stay sparse
        if n:  # only refresh if still on the collage we enriched
            self.call_from_thread(self._enrich_done, folder)

    def _enrich_done(self, folder: str) -> None:
        if self.folder == folder:
            self.action_refresh()  # rebuild blobs with fresh meta

    def _tick(self) -> None:
        self._ticks += 1
        # grid() copies every row and Rich re-renders the whole screen, so an
        # unconditional 11 fps repaint burns battery painting identical frames.
        # Only the wave animates here; repaint when a letter's style actually
        # changed (~6 of every 28 ticks) and never behind the landing screen.
        if self.start_on_landing or self.canvas.wave is None:
            return
        styles = self.canvas.wave.letter_styles(self.canvas.time_fn())
        if styles == self._last_styles:
            return
        self._last_styles = styles
        self.canvas.refresh()

    # Terminal unfocused => nothing to animate. Textual fires these on focus
    # change; timers resume where they left off, so the wave just skips ahead.
    def on_app_blur(self) -> None:
        if self._wave_timer is not None:
            self._wave_timer.pause()

    def on_app_focus(self) -> None:
        if self._wave_timer is not None:
            self._wave_timer.resume()

    # --- remote items: links.json entries resolved through the raster cache -----
    def _scan_remote(self) -> list[FileId]:
        """FileIds for remote items whose raster is already cached.

        A miss dispatches a fetch worker and is simply absent this frame — the
        app thread never touches the network. Entries that aren't remote (see
        fetch.is_remote) are metadata for a file already in the folder.
        """
        self._remote_meta = {}
        fids, misses = [], []
        for entry in load_links(self.folder).values():
            if not is_remote(entry):
                continue
            raster = entry.get("poster")
            if not raster:
                if entry.get("kind") == "video":
                    # the raster must be a still; feeding an mp4 to the image
                    # decoder only poisons the url. Ingestion always records a
                    # poster (fetch.archive_meta), so this is a malformed entry.
                    # ponytail: could decode a mid frame instead — needs ffmpeg on
                    # the scan path, which no other item type pays for today.
                    log.warning("video entry has no poster, skipping: %s", entry["src"])
                    continue
                raster = entry["src"]
            path = cache.cached(raster)
            if path is None:
                if raster not in self._remote_failed and raster not in self._remote_inflight:
                    misses.append(raster)
                continue
            fid = FileId.of(str(path))
            if fid is not None:
                self._remote_meta[fid.realpath] = entry
                fids.append(fid)
        if misses:
            urls = tuple(sorted(set(misses)))
            self._remote_inflight.update(urls)  # a second scan must not refetch these
            self._cache_remote(urls, self.folder, self._gen)
        return fids

    def _scan(self) -> list[FileId]:
        try:
            names = os.listdir(self.folder)
        except OSError:
            names = []
        fids = []
        for name in names:
            if os.path.splitext(name)[1].lower() in SUPPORTED_EXTS:
                fid = FileId.of(os.path.join(self.folder, name))
                if fid is not None:
                    fids.append(fid)
        fids.extend(self._scan_remote())
        fids.sort(key=lambda f: f.realpath)  # reproducible truncation + placement
        if len(fids) > MAX_RENDERED_FILES:
            log.warning("truncated %d files beyond MAX_RENDERED_FILES=%d",
                        len(fids) - MAX_RENDERED_FILES, MAX_RENDERED_FILES)
            fids = fids[:MAX_RENDERED_FILES]
        return fids

    @work(thread=True)
    def _cache_remote(self, urls: tuple[str, ...], folder: str, gen: int) -> None:
        """Download missing remote rasters. Workers only read the network and
        write the cache dir; every bit of app state is touched back on the app
        thread. `urls`/`folder` are an immutable snapshot taken pre-dispatch."""
        got = tuple(u for u in urls if cache.fetch_and_store(u) is not None)
        self.call_from_thread(self._remote_cached, urls, got, folder, gen)

    def _remote_cached(self, urls: tuple[str, ...], got: tuple[str, ...],
                       folder: str, gen: int) -> None:
        # Remember the dead ones so a refresh doesn't retry them every reload.
        self._remote_inflight.difference_update(urls)
        self._remote_failed.update(set(urls) - set(got))
        if gen != self._gen or folder != self.folder or self.start_on_landing:
            return  # stale scene / switched collage / back on the deck
        if got:
            self.action_refresh()  # newly cached rasters join the scene

    def _build_scene(self, w: int, h: int) -> None:
        """Build a fresh layout + convert all blobs (the launch / `r`-reload path)."""
        # bump first: _scan_remote dispatches workers tagged with the generation
        # they feed, so the tag has to be read, never predicted.
        self._gen += 1
        self.layout = Layout(w, h, self.rng, box=box_rect(w, h, box_width(self.canvas.text)))
        self.layout.populate(self._scan())
        self._attach_remote_meta()
        if self._mode_idx:  # keep the chosen arrangement across reloads (populate is scatter)
            self.layout.arrange(LAYOUT_MODES[self._mode_idx])
        self._color_names.clear()  # fresh blobs => stale id()-keyed color names are gone
        self.canvas.set_blobs(self.layout.blobs)
        self._convert_blobs(self.canvas.blobs, self._gen)

    def _attach_remote_meta(self) -> None:
        """Hang each remote item's registry entry on its blob. Layout reads meta
        from the file's folder, which for a cached raster holds no links.json."""
        for blob in self.layout.blobs:
            entry = self._remote_meta.get(blob.fid.realpath) if blob.fid else None
            if entry is not None:
                blob.meta = entry
                blob.link = entry.get("url", "")
                blob.meta_text = search_text(entry)

    def _ensure_scene(self, w: int, h: int) -> None:
        """Build + convert the launch scene exactly once (when canvas size is known)."""
        if self.layout is not None:
            return
        self._build_scene(w, h)
        self._start_reveal(h)  # retro TV reveal on first paint (boot), like `r`

    # --- conversion via worker threads (immutable inputs + results) -------------
    def _convert_blobs(self, blobs: list[Blob], gen: int) -> None:
        """Dispatch one worker to (re)render every placed blob with a stale renderable.

        The worker is handed an immutable snapshot `(token, fid, w, h)` per job —
        it never reads a live `Blob`'s mutable fields — and returns immutable
        results tagged by generation. `token` is the blob's identity handle the
        app thread uses to resolve the result back to its blob.
        """
        jobs = [(b, b.fid, b.rect.w, b.rect.h) for b in blobs
                if b.rect is not None and not (
                    b.renderable is not None
                    and (b.renderable.w, b.renderable.h) == (b.rect.w, b.rect.h))]
        if jobs:
            cs = self.console.color_system or "standard"
            self._convert_worker(jobs, cs, gen)

    @work(thread=True)
    def _convert_worker(self, jobs, cs: str, gen: int) -> None:
        name = threading.current_thread().name
        results = []  # workers only READ files + return immutable (token, result)
        for token, fid, w, h in jobs:
            results.append((token, convert(fid, w, h, cs)))
        # one hop back to the app thread (not one per blob) keeps launch fast;
        # all mutation (incl. instrumentation) happens there
        self.call_from_thread(self._apply_results, results, gen, name)

    def _apply_results(self, results, gen: int, worker_name: str) -> None:
        self._worker_thread_names.append(worker_name)  # app-thread mutation
        if gen != self._gen:
            return  # stale generation — discard the whole batch
        drops = []
        for blob, res in results:
            if res is None:
                drops.append(blob)  # unreadable/corrupt (e.g. truncated body)
            else:
                self._apply_conversion(blob, res, gen)
        for blob in drops:  # input-contract: skip + log, never leave a blank rect
            if any(b is blob for b in self.canvas.blobs):
                log.warning("skip unconvertible %s",
                            blob.fid.realpath if blob.fid else "?")
                self.layout.remove(blob)
        if drops:
            self.canvas.set_blobs(self.layout.blobs)
            self.canvas.refresh()

    def _apply_conversion(self, blob: Blob, res, gen: int) -> None:
        if gen != self._gen:
            return  # stale generation — discard
        if blob.rect is None or not any(b is blob for b in self.canvas.blobs):
            return  # blob removed/deferred since dispatch (identity, not value, match)
        if res is not None:
            renderable, aw, ah = res
            blob.renderable = renderable
            if (aw, ah) != (blob.rect.w, blob.rect.h):  # keep rect in sync
                blob.rect = Rect(blob.rect.x, blob.rect.y, aw, ah)
            self.canvas.invalidate()  # blob layer changed => rebuild it next frame
            self.canvas.refresh()

    # --- resize (debounced + generation-guarded) --------------------------------
    def on_resize(self, event: events.Resize) -> None:
        if self.start_on_landing:
            return  # landing screen up: a resize must not build a scene behind it
        w, h = event.size.width, event.size.height
        if self.layout is None:  # first real size => build the scene now
            self._ensure_scene(w, h)
            return
        self._pending_size = (w, h)
        if self._resize_timer is not None:
            self._resize_timer.stop()
        self._resize_timer = self.set_timer(self.resize_debounce, self._commit_resize)

    def _commit_resize(self) -> None:
        self._resize_timer = None
        if self.layout is None or self._pending_size is None:
            return
        w, h = self._pending_size
        if (w, h) == (self.layout.term_w, self.layout.term_h):
            return  # no real change
        self._gen += 1  # stale worker results from prior layouts are dropped
        self.layout.relayout(w, h, box_width(self.canvas.text))  # logical width, not clamped
        self.canvas.set_blobs(self.layout.blobs)
        self._convert_blobs(self.canvas.blobs, self._gen)
        self._layouts_committed += 1
        self.canvas.refresh()

    # --- refresh (`r`): full reload — rescan + re-randomize the whole layout ----
    def set_box_text(self, text: str) -> None:
        """Swap the center-box text (multi-page hook). Resizes the box, rebuilds
        the wave to the new letter count, and re-lays-out so blobs avoid it."""
        self.canvas.text = text
        self.canvas.wave = StyleWave(self.rng, build_style_pool(), len(text))
        self.action_refresh()  # no-op until canvas has a size

    def _index_of(self, name: str) -> int:
        for i, c in enumerate(self.collages):
            if c.name == name:
                return i
        raise KeyError(f"unknown collage {name!r}")  # build_app validates first

    def register_collage(self, c: Collage) -> None:
        """Add a freshly-created collage so show_collage can find it. Idempotent
        on an existing name."""
        if not any(x.name == c.name for x in self.collages):
            self.collages.append(c)

    def unregister_collage(self, name: str) -> bool:
        """Forget a collage by name. False if unknown. Keeps _collage_idx pointing
        at the same collage (or clamps it when the list shrinks past the end)."""
        idx = next((i for i, c in enumerate(self.collages) if c.name == name), None)
        if idx is None:
            return False
        del self.collages[idx]
        if idx < self._collage_idx or self._collage_idx >= len(self.collages):
            self._collage_idx = max(0, self._collage_idx - 1)
        return True

    def show_collage(self, name: str) -> bool:
        """Switch the live scene to the named collage. False (no mutation) if the
        name is unknown. The landing page calls this. Idempotent: re-showing the
        current collage returns True without a rebuild flash."""
        idx = next((i for i, c in enumerate(self.collages) if c.name == name), None)
        if idx is None:
            return False
        self.start_on_landing = False  # selection made: re-enable folder-dependent work
        if idx == self._collage_idx and self.layout is not None:
            return True  # already showing it
        self._collage_idx = idx
        self.folder = self.collages[idx].folder
        self.set_box_text(name)  # rebuilds wave + rescans new folder + reveal anim
        self._enrich_links(self.folder)  # backfill scraped info for this collage
        return True

    def action_to_landing(self) -> None:
        """`q`: in a collective, go back to the landing screen; on landing, quit."""
        if self.start_on_landing:
            self.exit()  # already on landing — q quits the app
            return
        from .landing import LandingScreen
        self.start_on_landing = True  # re-enable landing guards (resize/refresh/add_link)
        self.push_screen(LandingScreen(self.manifest_path))

    def action_refresh(self) -> None:
        if self.start_on_landing:
            return  # no folder chosen yet; don't build a scene behind the landing screen
        w, h = self.canvas.size.width, self.canvas.size.height
        if not (w and h):
            return
        self._clear_arrows()  # any manual refresh drops the post-upload arrows
        self._build_scene(w, h)  # fresh layout every press, like a new run
        self._start_reveal(h)  # retro TV: paint top-down row by row
        self.canvas.refresh()

    # --- export (`s`): dump the composited canvas to timestamped .txt files ------
    def action_export(self) -> None:
        """Save exactly what's composited on screen: a colored ANSI `.txt` plus a
        plain-glyph `.txt`, into the working dir with a timestamped name.

        The grid snapshot is taken here on the app thread (reads live canvas
        state); serialization is pure and the write is a tiny local dump, so it
        runs inline rather than on a worker.
        """
        if self.start_on_landing:
            return  # landing deck up: the canvas behind it isn't the user's view
        if not (self.canvas.size.width and self.canvas.size.height):
            return  # no canvas yet: nothing to export
        grid = self.canvas.grid()  # the same cells Canvas.render paints
        try:
            ansi_path, _plain = write_export(grid, Path.cwd(), dt.datetime.now())
        except OSError as e:
            self.notify(f"export failed: {e}", severity="error")
            return
        self.notify(f"saved {ansi_path.name} (+ .plain.txt)")

    def action_cycle_layout(self) -> None:
        """`m`: cycle scatter -> grid -> color and re-arrange in place. Blob sizes
        are unchanged between modes, so existing renderables stay valid; we just
        rebump the generation and rebuild the cached blob layer for the new rects."""
        if self.layout is None or self.start_on_landing:
            return  # scene not built yet, or the landing deck is up
        self._mode_idx = (self._mode_idx + 1) % len(LAYOUT_MODES)
        self.layout.arrange(LAYOUT_MODES[self._mode_idx])  # mutates on the app thread
        self.canvas.set_blobs(self.layout.blobs)  # invalidates the cached blob layer
        self._gen += 1  # drop stale worker results; re-render any not-yet-converted blob
        self._convert_blobs(self.canvas.blobs, self._gen)
        self.notify(f"layout: {LAYOUT_MODES[self._mode_idx]}")
        self.canvas.refresh()

    # --- retro reveal: top-down line-by-line paint after reload -----------------
    def _start_reveal(self, h: int) -> None:
        if not h:
            return
        self._reveal_gen += 1  # any queued tick from the prior reveal is now stale
        gen = self._reveal_gen
        self.canvas.reveal_rows = 0
        if self._reveal_timer is not None:
            self._reveal_timer.stop()
        self._reveal_timer = self.set_interval(REVEAL_STEP, lambda: self._reveal_tick(gen))

    def _reveal_tick(self, gen: int) -> None:
        if gen != self._reveal_gen:
            return  # superseded by a newer reveal — do not touch its state/timer
        c = self.canvas
        if c.reveal_rows is None:
            return
        c.reveal_rows += REVEAL_ROWS_PER_STEP
        if c.reveal_rows >= c.size.height:
            c.reveal_rows = None  # fully revealed
            if self._reveal_timer is not None:
                self._reveal_timer.stop()
                self._reveal_timer = None
        c.refresh()

    # --- add cosmos link (`w`): input box -> fetch worker -> refresh ------------
    def action_add_link(self) -> None:
        if self.read_only or self.start_on_landing:
            return  # read-only or no collage chosen yet: adding images disabled
        inp = self.query_one("#link", Input)
        inp.add_class("show")
        inp.focus()

    def _close_link(self) -> None:
        inp = self.query_one("#link", Input)
        inp.value = ""
        inp.remove_class("show")
        self.canvas.focus()

    # --- search / filter (`/`): live-dim non-matching blobs by scraped metadata ---
    def action_search(self) -> None:
        if self.start_on_landing:
            return  # nothing to filter until a collage is open
        inp = self.query_one("#search", Input)
        inp.value = ""  # start a fresh search
        inp.add_class("show")
        inp.focus()
        self._apply_filter("")  # empty => show all, then live-filter as they type

    def _close_search(self, clear_filter: bool) -> None:
        inp = self.query_one("#search", Input)
        inp.value = ""
        inp.remove_class("show")
        self.canvas.focus()
        if clear_filter:  # esc cancels; enter keeps the current view
            self._apply_filter("")

    # --- stats (`t`): aggregate this collage's scraped metadata into an overlay --
    def action_stats(self) -> None:
        """Count authors / tags / dominant colors over the current blobs and show
        the overlay. Reads run on the app thread: `blob_meta` is an attached dict
        or a small cached sidecar read, and the colors come from rendered blobs."""
        if self.layout is None or self.start_on_landing:
            return  # no scene yet, or the landing deck is up: nothing to count
        metas, colors = [], []
        for blob in self.canvas.blobs:
            if blob.fid is not None:
                # blob_meta, not meta_for: a remote item's raster lives in the
                # cache dir with no links.json beside it
                metas.append(blob_meta(blob))
            if blob.renderable is not None:
                colors.append(self._color_name(blob))
        self.push_screen(StatsScreen(aggregate(metas, colors)))

    def _color_name(self, blob: Blob) -> str:
        """Cached dominant-color name for a rendered blob (shared by search + stats)."""
        name = self._color_names.get(id(blob))
        if name is None:
            name = self._color_names[id(blob)] = color_name(dominant_rgb(blob.renderable))
        return name

    def _haystack(self, blob: Blob) -> str:
        """Blob's search text: scraped metadata + dominant color name (cached; the
        color is derived from the in-memory renderable, so no decode on this path)."""
        hay = blob.meta_text
        if blob.renderable is not None:
            hay = f"{hay} {self._color_name(blob)}"
        return hay

    def _apply_filter(self, query: str) -> None:
        if not query.strip() or self.layout is None:
            self.canvas.set_filter(set())  # empty query => restore all
        else:
            self.canvas.set_filter({id(b) for b in self.canvas.blobs
                                    if not matches(query, self._haystack(b))})
        self.canvas.refresh()

    def on_input_changed(self, event: Input.Changed) -> None:
        if event.input.id == "search":
            self._apply_filter(event.value)  # live filter as the user types

    def on_input_submitted(self, event: Input.Submitted) -> None:
        if event.input.id == "search":
            self._close_search(clear_filter=False)  # enter keeps the filtered view
            return
        if self.read_only:
            return  # read-only: never fetch, even if a submit event slips through
        seen, urls = set(), []  # comma-separated, dedup duplicate links in one submit
        for u in event.value.split(","):
            u = u.strip()
            if u and u not in seen:
                seen.add(u)
                urls.append(u)
        self._close_link()
        if urls:
            self._fetch_link(urls, self.folder)  # capture folder on app thread, pre-dispatch

    def on_key(self, event: events.Key) -> None:
        if event.key == "escape" and self.query_one("#link", Input).has_class("show"):
            self._close_link()
            event.stop()
        elif event.key == "escape" and self.query_one("#search", Input).has_class("show"):
            self._close_search(clear_filter=True)  # esc clears the filter, restores all
            event.stop()

    @work(thread=True)
    def _fetch_link(self, urls: list[str], folder: str) -> None:
        dest, new_paths, existed, fails = Path(folder), [], 0, 0  # captured folder
        remote = 0
        for url in urls:
            try:
                path, new = ingest(url, dest=dest)
                if not new:
                    existed += 1
                elif path is None:
                    remote += 1  # archive.org: a links.json entry, no local file,
                                 # so there's nothing to point an arrow at
                else:
                    new_paths.append(os.path.realpath(str(path)))
            except Exception as e:  # per-link: one bad link never sinks the batch
                fails += 1
                self.call_from_thread(self.notify, f"fetch failed: {e}",
                                      severity="error")
        self.call_from_thread(self._after_fetch, new_paths, existed, fails, folder,
                              remote)

    def _after_fetch(self, new_paths: list[str], existed: int, fails: int,
                     folder: str, remote: int = 0) -> None:
        parts = []
        if new_paths:
            parts.append(f"added {len(new_paths)}")
        if remote:
            parts.append(f"{remote} remote")
        if existed:
            parts.append(f"{existed} already exists")
        if fails:
            parts.append(f"{fails} failed")
        if parts:
            self.notify(", ".join(parts))
        if self.folder != folder:
            return  # switched collage mid-fetch: files saved to `folder`, but it's
                    # no longer on screen — don't refresh/arrow the current one
        self.action_refresh()  # one reload after the whole batch (clears old arrows)
        if new_paths:
            self._point_arrows(new_paths)  # bright arrows at the new images, 5s

    # --- post-upload arrows (single bright glyph, blinking, 30s) -----------------
    # (corner cell, outward step, arrowhead) — one glyph just outside the corner.
    _ARROW_CORNERS = (
        ((0, 0), (-1, -1), "↘"),   # TL: from up-left
        ((1, 0), (1, -1), "↙"),    # TR: from up-right
        ((0, 1), (-1, 1), "↗"),    # BL: from down-left
        ((1, 1), (1, 1), "↖"),     # BR: from down-right
    )
    _ARROW_SECS = 30.0   # how long the arrows stay
    _BLINK_SECS = 0.5    # toggle period (real blink — SGR blink is unreliable)

    def _arrow_head(self, r: Rect, w: int, h: int) -> tuple[int, int, str] | None:
        for (fx, fy), (sx, sy), head in self._ARROW_CORNERS:
            x = r.x + (r.w - 1) * fx + sx
            y = r.y + (r.h - 1) * fy + sy
            if 0 <= x < w and 0 <= y < h:
                return x, y, head
        return None

    def _point_arrows(self, paths: list[str]) -> None:
        if self.layout is None:
            return
        w, h = self.canvas.size.width, self.canvas.size.height
        by_path = {b.fid.realpath: b for b in self.layout.blobs}
        arrows = []
        for rp in paths:
            b = by_path.get(rp)
            if b is None or b.rect is None:
                continue
            cell = self._arrow_head(b.rect, w, h)
            if cell is None:
                continue
            x, y, g = cell
            rgb = tuple(int(c * 255)  # one random bright color per arrow
                        for c in colorsys.hsv_to_rgb(self.rng.random(), 1.0, 1.0))
            arrows.append((x, y, g, Style(color=Color.from_rgb(*rgb), bold=True)))
        self.canvas.arrows = arrows
        self.canvas.arrow_visible = True
        self.canvas.refresh()
        # token guard: a stale timer cb from an earlier upload must not touch arrows
        # armed by a later one (timer.stop can't cancel an already-queued callback)
        self._arrow_gen += 1
        gen = self._arrow_gen
        self._stop_arrow_timers()
        self._arrow_blink = self.set_interval(self._BLINK_SECS, lambda: self._blink(gen))
        self._arrow_timer = self.set_timer(self._ARROW_SECS, lambda: self._clear_arrows(gen))

    def _blink(self, gen: int) -> None:
        if gen != self._arrow_gen:
            return
        self.canvas.arrow_visible = not self.canvas.arrow_visible
        self.canvas.refresh()

    def _stop_arrow_timers(self) -> None:
        for t in (self._arrow_timer, self._arrow_blink):
            if t is not None:
                t.stop()
        self._arrow_timer = self._arrow_blink = None

    def _clear_arrows(self, gen: int | None = None) -> None:
        if gen is not None and gen != self._arrow_gen:
            return  # superseded by a newer upload — leave its arrows alone
        self._arrow_gen += 1  # invalidate any timer still pending
        self._stop_arrow_timers()
        if self.canvas.arrows:
            self.canvas.arrows = []
            self.canvas.arrow_visible = True
            self.canvas.refresh()
