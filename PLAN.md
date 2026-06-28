# Plan: tui-taste — colored ASCII-art image collage TUI

_Locked via grill — by Claude + daksh. Hardened by Codex round 1._

## Goal
A terminal TUI (Python + Textual) that turns images from a local folder into full-color per-pixel ASCII-art "blobs", placed at random sizes and non-overlapping positions across the screen (stacking on top once the canvas is full). A fixed, always-on-top center box shows the text `uncdax`, cycling through 50 rich text styles every 2–3s. The box never covers more than 25% of any single blob beneath it — a hard invariant. Pressing `r` rescans the folder; `q`/Ctrl-C quits; resizing re-lays-out the scene.

## Definitions (precise, so invariants are testable)
- **Cell coords**: all geometry is in terminal character cells, origin top-left, half-open rectangles `[x, x+w) × [y, y+h)`.
- **CELL_ASPECT**: assumed height:width ratio of a character cell, default `2.0` (a cell is ~2× taller than wide). Configurable via `--cell-aspect` / env; image pixel→cell mapping divides target rows by this. Default documented; not assumed universally correct.
- **Blob bounding rect**: the full `w×h` cell rectangle a blob occupies (we treat the whole rect as opaque for overlap + coverage math; transparent/space cells are ignored for geometry — simpler and deterministic).
- **Box coverage of a blob** = `area(box_rect ∩ blob_rect) / area(blob_rect)` in cells. The 25% invariant: this value ≤ 0.25 for **every** blob, at all times.
- **Identity of a file** = `(os.path.realpath(path), st_mtime_ns)`. New realpath ⇒ new file; same realpath + changed mtime ⇒ modified; realpath gone ⇒ deleted.
- **FULL**: the free-list has no free rectangle large enough for a requested blob size.

## Constants (concrete, not "TBD")
- `CELL_ASPECT = 2.0` (knob) ; `MIN_CELL = (4 cols, 2 rows)`.
- `BLOB_W_PCT = (0.10, 0.40)` of terminal width, drawn `triangular(lo, hi, mode=lo)` — wide spread, **biased small** (mean ≈0.20) so most blobs are small with a few large; detail comes from sub-cell rendering, not size ; `MAX_BLOB_CELLS = 10_000` cells — convert requests above this are downscaled to fit. **Precedence:** the cap overrides the percentage range — on very wide terminals a blob may end up narrower than 12% to respect MAX_BLOB_CELLS; this is intended.
- **Rendering = colored half-blocks (`▀`):** each character cell packs TWO vertical pixels — foreground color = top pixel, background color = bottom pixel — so vertical resolution is doubled in the same cell footprint (cells are ~2× taller than wide, so this yields ~square pixels). A blob of `aw×ah` cells is sampled at `aw × (2*ah)` pixels. (Supersedes the original luminance→glyph ramp; `RAMP` is now unused.)
- **Conversion legibility:** the downscaled (LANCZOS) pixel image gets `ImageOps.autocontrast(cutoff=1, preserve_tone=True)` to stretch the real tonal range, then a color (×1.3) and brightness (×1.15) lift so darks read on the black canvas (`convert._enhance`). Identity on flat/uniform fixtures.
- **Box geometry:** `uncdax` rendered as a **5-row block font** (`█`), 4 cols/letter + 1 gap ⇒ 29 cols × 5 rows of text; box = border(1)+pad(1)+29+pad(1)+border(1) ⇒ `BOX_W = 33`, `BOX_H = 9`, centered at viewport midpoint. Each letter's blocks take its own wave style (left→right ripple preserved). The box background uses the terminal default (no fill color) so the box blends into the canvas — only the colored letters show. If the viewport is smaller than the box, the box is clamped to the viewport (centered) and essentially every blob defers — the app still runs and renders the box.
- **Enumeration order:** files are sorted by normalized realpath before the MAX_RENDERED_FILES cap and before seeded placement, so truncation and layout are reproducible across filesystems.
- `MAX_RENDERED_FILES = 200` — beyond this (after sorting), extra files are not rendered and the count is logged (no silent truncation).
- Caches: decoded-image LRU `maxsize=64` ; rendered-ASCII LRU `maxsize=256`.
- `STYLE_INTERVAL = 2.5s` base ± seeded jitter `≤0.5s` (yields the 2–3s range); jitter RNG injected so tests run a deterministic schedule.
- `STYLE_STAGGER ≈ 90ms` per letter. A wave **cycle** starts every `STYLE_INTERVAL`; jitter (`≤0.5s`, seeded) is drawn **once per cycle and shared by all letters**. Column `i` of `uncdax` (i = 0..5) updates at `cycle_start + shared_jitter + i * STYLE_STAGGER` and then picks a fresh random style (seeded) from the 50. Shared jitter + deterministic per-column stagger guarantees strict left→right ordering (no per-letter jitter that could reorder the ripple).
- Perf budgets (asserted in tests, headless): 200 small (≤256²) images → **end-to-end** launch (scan → decode → convert → renderable build → first painted frame) **≤2.0s**; resize re-layout of a populated scene **≤500ms**; a single 6000×6000 image must not block the event loop — its decode/convert runs in a **Textual worker thread**, UI stays responsive.
- **Threading rule:** worker threads only **read** files and return *immutable* converted results tagged by `(file identity, generation id)`. All cache writes, layout mutation, and UI updates happen on the Textual app thread (worker results delivered via Textual's worker/message mechanism). No shared mutable state crosses threads — no locks needed.

## Image input contract
- Accept Pillow-readable raster formats: png, jpg/jpeg, gif, bmp, webp, tiff.
- Apply `ImageOps.exif_transpose` (honor orientation); convert to RGB by **alpha-compositing onto black** (matches the dark canvas).
- Animated images (gif/webp): use the **first frame**.
- Unreadable / corrupt / truncated / permission-denied / unsupported → **skip + log** (never crash). Empty folder → empty canvas, app still runs.

## Top-level success criteria
- Launches via Textual and renders; headless pilot tests pass (not merely "no crash").
- Each readable image file is **attempted once** on launch; it renders as a full-color (24-bit where supported, gracefully degraded otherwise) per-pixel ASCII blob **unless** explicitly skipped (unreadable / below MIN_CELL / beyond MAX_RENDERED_FILES) or deferred by the 25% invariant. Deferred blobs are **retained and re-attempted on each subsequent layout-affecting event**; one may remain unplaced indefinitely if no compliant position ever exists (documented behavior, not a leak — the file is tracked, not dropped).
- Blob width = seeded-random 12–25% of terminal width; height = aspect-corrected via CELL_ASPECT, then **both** dims clamped to viewport; images that cannot meet MIN_CELL size are skipped with a logged reason.
- Non-stacked blobs have provably zero pairwise overlap (asserted from recorded rects); once FULL, new blobs stack and may overlap each other.
- The 25% box-coverage invariant holds for every blob after **every** layout-affecting event (launch, refresh, resize, stacking). Verified by an invariant-check run after each event in tests.
- `q`/Ctrl-C quits; `r` adds new files, re-converts modified files, drops deleted files; resize re-lays-out (debounced) with blobs rescaled.
- Two-tier cache: decoded image cached per `(realpath, mtime)`; rendered ASCII cached per `(realpath, mtime, w, h)`; both LRU-capped.
- Performance: meets the Constants perf budgets (200 images ≤2.0s launch; resize ≤500ms; 6000×6000 image converts in a worker without blocking the event loop).

## Stack, setup & how to run
- **Python ≥ 3.11**, **Textual** (TUI), **Pillow** (image decode/convert), **pytest** (tests), **ruff** (lint).
- Dependency + build via **`pyproject.toml`** (PEP 621). Recommended: a venv (`python -m venv .venv && . .venv/bin/activate`) then `pip install -e ".[dev]"`.
- Run the app: `python -m tui_taste [FOLDER]` (default `FOLDER=./images`). CLI flags: `--cell-aspect FLOAT` (default 2.0), `--seed INT` (deterministic runs).
- Run tests: `pytest -q`. Lint: `ruff check .`.
- Cluster 1's session creates `pyproject.toml`, the package skeleton, and `images/` with a couple of sample pictures (or a tiny Pillow-generated fixture) so the app is runnable from the start.

## Repo layout (target)
```
tui-taste/
  pyproject.toml
  images/                 # default source folder (sample images)
  tui_taste/
    __init__.py
    __main__.py           # entry: parse args, launch App
    config.py             # all Constants (see above) as module-level values
    models.py             # Rect, Blob, FileId dataclasses + geometry helpers
    convert.py            # C1: load_image, convert(), two-tier caches, color fallback
    freelist.py           # C2: FreeList (MaxRects)
    layout.py             # C2+C3: sizing, placement, stacking, coverage, defer, assert_invariant
    box.py                # C3: 50-style pool + per-letter wave scheduler
    app.py                # C1 shell + C3 box render + C4 resize/refresh orchestration
  tests/
    conftest.py           # shared fixtures: seeded rng, tmp image factory, color-system monkeypatch
    test_*.py             # per the acceptance gates
```
Each cluster adds/owns specific files; later clusters import the **stable public contracts** below rather than reaching into internals.

## Module contracts (the API each cluster exposes; keep stable across sessions)
Concrete signatures — a later session codes against these, not against the prose.
- **`models.py`** (Cluster 1):
  - `@dataclass(frozen=True) class FileId: realpath: str; mtime_ns: int`  — `FileId.of(path) -> FileId | None` (None if unreadable).
  - `@dataclass(frozen=True) class Rect: x:int; y:int; w:int; h:int` with `area()`, `intersection(o)->Rect|None`, `intersects(o)->bool`, `contains(o)->bool` (half-open).
  - `@dataclass class Blob: fid: FileId; src_w:int; src_h:int; rect: Rect|None; stacked: bool; renderable: object|None` (rect=None ⇒ deferred).
- **`convert.py`** (Cluster 1):
  - `load_image(path) -> PIL.Image.Image | None`  — applies exif_transpose, alpha→black composite, animated→first frame; returns None on corrupt/unsupported/permission (logged).
  - `decoded_size(fid) -> tuple[int,int]`  — source pixel size (cached decode).
  - `clamp_cells(w, h) -> tuple[int,int]`  — apply MAX_BLOB_CELLS cap (callers clamp **before** sizing a blob's rect).
  - `convert(fid, w, h, color_system) -> tuple[Renderable, int, int] | None`  — returns `(renderable, actual_w, actual_h)`, or **`None` if the source is unreadable** (decode failed; logged). `convert` applies `clamp_cells` internally and returns the **actual** rendered size so the caller can keep the blob's `Rect` in sync with the renderable (never assume the requested `w×h` survived). `color_system` is accepted for API symmetry but is **not** part of the cache key: cells store raw 24-bit RGB and Rich downgrades at render time, so the rendered cache is keyed only on `(fid, actual_w, actual_h)`. [C1 amendment, see PLAN-REVIEW-LOG.md]
- **`freelist.py`** (Cluster 2):
  - `class FreeList(W:int, H:int)` with `candidate_regions(w,h) -> list[Rect]` — each returned `Rect` enumerates the **valid top-left coordinates** for a `w×h` blob inside a fitting free rect, expressed as the **same half-open `Rect` type**: `Rect(fx, fy, fw - w + 1, fh - h + 1)` (so valid `x ∈ [fx, fx+fw-w]`, `y ∈ [fy, fy+fh-h]` — the `+1` makes exact-fit produce a 1×1 region, not an empty one). Empty list ⇒ no fit ⇒ FULL. Plus `place(rect: Rect) -> None` (subtract+prune), `fits(w,h) -> bool`, `free_rects -> list[Rect]`, `check() -> None` (raises on invariant violation).
- **`layout.py`** (Cluster 2, extended in Cluster 3):
  - `class Layout(term_w, term_h, rng, *, box: Rect | None = None)` holding `blobs: list[Blob]`. `box=None` (Cluster 2 default) ⇒ no box: coverage is `0.0` and the filter accepts every position (the explicit "accept all" stub). Cluster 3 constructs it with `box=box_rect(term_w, term_h)`.
  - `size_for(src_w, src_h) -> tuple[int,int] | None`  — % width + aspect + dual clamp + `clamp_cells`; None ⇒ skip (below MIN_CELL).
  - `coverage(rect: Rect) -> float`  — `box∩rect / rect.area` if `box` set else `0.0` (Cluster 3 behavior, safe no-op in Cluster 2).
  - `place(blob) -> bool`  — pick a seeded random valid position (free-list `candidate_regions`, else stacking search), applying the ≤0.25 coverage filter when a box is set; False ⇒ deferred.
  - `relayout(term_w, term_h) -> None`  — rebuild free-list + re-place all blobs.
  - `assert_invariant() -> None`  — no-op when `box=None`; raises if any blob exceeds 25% coverage when a box is set (Cluster 3).
- **`box.py`** (Cluster 3):
  - `box_rect(term_w, term_h) -> Rect`  — the single source of truth for box geometry: `BOX_W×BOX_H` centered at the viewport midpoint, clamped to the viewport on tiny terminals. Imported by **both** `layout.coverage()` and `app.py` rendering so they never disagree.
  - `build_style_pool() -> list[Style]`  — exactly 50 unique Rich styles, each ≥4.5:1 contrast vs box bg.
  - `class StyleWave(rng, pool)` with `letter_styles(now: float) -> list[Style]` (length 6) implementing shared-jitter + `i*STYLE_STAGGER` ordering.
- **`app.py`** (Cluster 1 shell; Cluster 3 box; Cluster 4 reactivity): single canvas widget; composites blobs then box last; `q`/Ctrl-C quit; resize (debounced, generation-guarded) and `r` refresh wired in Cluster 4; heavy conversions dispatched via Textual workers returning generation-tagged immutable results.

> If a cluster genuinely needs to change a published signature, it must update this section **and** note it in `PLAN-REVIEW-LOG.md` so later sessions stay in sync.

## Clusters

### Cluster 1 — Core conversion + app shell
- [x] Mini-goal 1.1 — Image→colored-ASCII converter (Pillow). Pipeline: decode (cached per `(realpath,mtime)`) → downscale to `w × h` cells (h via CELL_ASPECT) → map luminance→glyph from ramp `" .:-=+*#%@"` → emit a Rich renderable styling each cell with its truecolor pixel. Renderable cached per `(realpath,mtime,w,h)`; both caches LRU-bounded (sizes documented). Enforce MAX_BLOB_CELLS cap (downscale request if exceeded). Success: unit test — sample image → renderable of exact `w×h`; second identical call is a cache hit (assert); decode count stays 1 across multiple sizes of same file; oversized request is clamped to MAX_BLOB_CELLS.
- [x] Mini-goal 1.2 — Truecolor capability + fallback. Detect color system via Textual/Rich (`app.console.color_system`); render path identical, Rich downgrades truecolor→256/standard when unsupported. Success: unit test renders the same blob under mocked `truecolor`, `256`, and `standard` color systems without error and produces non-empty output in each.
- [x] Mini-goal 1.3 — Textual app shell: a single full-screen **canvas widget** that composites everything in one render pass (this is the z-order mechanism — no widget stacking), plus `q`/Ctrl-C quit. Success: pilot test starts app headless, renders empty canvas, exits cleanly on `q`.

### Cluster 2 — Layout engine
- [x] Mini-goal 2.1 — Spatial free-list (guillotine), **randomized position**. State = list of free rects covering the viewport. `candidate_regions(w,h)`: for every free rect that fits, the valid top-left offsets form the half-open `Rect(fx, fy, fw-w+1, fh-h+1)` (the `+1` so an exact fit yields a 1×1 region, not empty); sample positions from these via seeded RNG (this preserves the goal's "random positions", not top-left packing). `place(w,h)` picks an accepted position (see 3.2 for the 25% filter), then updates the free-list by **MaxRects subtraction**: for every free rect that intersects the newly-occupied rect `O`, remove it and re-insert up to four axis-aligned remainder slabs (left `[fx, Ox)`, right `[Ox+Ow, fx+fw)`, top `[fy, Oy)`, bottom `[Oy+Oh, fy+fh)`, each intersected with the original free rect), then prune any free rect fully contained in another. **Invariant is NOT free-rect disjointness** (MaxRects free rects may overlap each other by design) — the invariant is: (a) no free rect intersects any occupied rect, and (b) every empty viewport cell is covered by ≥1 free rect. If no free rect fits `(w,h)` → `FULL`. Half-open bounds throughout; injected seeded RNG. Success: randomized seeded test (500 allocations) asserts invariants (a) and (b) hold after every step, occupied rects are pairwise non-overlapping until FULL, placement positions vary (not all top-left), and FULL returns once saturated.
- [x] Mini-goal 2.2 — Blob sizing: width = seeded-random 12–25% of terminal width; height = `round(src_h/src_w * w / CELL_ASPECT)`; clamp both to viewport; if either < MIN_CELL → skip file (logged). Success: unit test over varied source aspect ratios + tiny terminal asserts every produced size fits the viewport and respects MIN_CELL, and impossible cases are skipped (not crashed).
- [x] Mini-goal 2.3 — Launch population + stacking search. Place each readable file once via the free-list. On `FULL`, switch to a **separate stacking search** over the whole viewport (`[0, W-w] × [0, H-h]`) that ignores blob–blob overlap but still enforces bounds **and** the 25% coverage filter (3.2); pick via seeded RNG; if even stacking finds no ≤25% spot, defer the blob. Success: headless run records one blob per readable file (or deferred); non-stacked blobs assert zero overlap; stacked blobs flagged; every committed blob (stacked included) satisfies the 25% invariant.

### Cluster 3 — Center box + the 25% invariant
- [x] Mini-goal 3.1 — `uncdax` overlay, **per-letter wave**: fixed centered box composited **last** in the single render pass (always-on-top by construction). Each of the 6 letters carries its **own** current style; on column `i`'s update tick it picks a fresh random style (seeded) from the 50. A wave cycle starts every `STYLE_INTERVAL` with jitter drawn **once per cycle, shared by all letters**; column `i` then updates at `cycle_start + shared_jitter + i * STYLE_STAGGER`, so style changes ripple strictly left→right (per-letter jitter is never applied independently — that could reorder the wave). A fixed seed gives a deterministic schedule for tests. Style generator yields exactly 50 styles, each a combo of a foreground color (curated palette pre-checked for ≥4.5:1 contrast against the box background) × attribute set (bold/italic/underline/reverse). Success: unit test asserts 50 **unique** normalized styles each meeting the contrast threshold; pilot test asserts (a) the box renders over blob cells, (b) the 6 letters hold independent styles (not all identical at a given frame), and (c) on the deterministic seeded schedule a style change appears in column `i` before column `i+1` (wave ordering).
- [x] Mini-goal 3.2 — 25% coverage as a hard invariant. `coverage(blob)` per the Definitions formula. The placement filter operates over **candidate positions** (sampled from 2.1's `candidate_regions`, or 2.3's stacking search), not merely candidate rects: a position is accepted only if the resulting blob has coverage ≤ 0.25; pick an accepted position via seeded RNG. Because the box rect is known, the set of compliant positions is well-defined — sample/enumerate positions within each fitting region and reject violators. If no compliant position exists (placement, stacking, resize, or box change), the blob is **deferred** — invariant never violated. `assert_invariant()` runs after every layout-affecting event. Success: unit tests — a position at >25% coverage is rejected, a ≤25% one accepted; when no compliant position exists the blob is deferred (not placed in violation); `assert_invariant()` passes after simulated launch/resize/stack sequences.

### Cluster 4 — Reactivity (resize + refresh, race-safe)
- [x] Mini-goal 4.1 — Resize re-layout, debounced + generation-guarded. Resize events debounced (~100ms); each layout run tagged with an incrementing generation id; results from a stale generation are discarded. Recompute cell dims, rebuild free-list, re-place all current blobs (rescaled; reuse caches when size matches), then `assert_invariant()`. Success: pilot test fires a burst of resizes; exactly one layout commits (latest generation), blobs rescale to new width, no exception, invariant holds.
- [x] Mini-goal 4.2 — `r` refresh with full identity semantics. Rescan folder; diff by `(realpath, mtime)`: add new files (place respecting no-overlap/stack); for modified files (mtime changed) **recompute blob size from the new image** (aspect may have changed) and **re-place** it via the normal placement path (old rect freed first) rather than reusing the stale rect; drop blobs for deleted files (free their rects). Interleaves safely with the resize generation guard and the style timer (single-threaded Textual event loop; layout mutations serialized through one layout function). Success: pilot tests — (a) add a file + `r` ⇒ exactly one new blob, others unchanged; (b) modify a file (new aspect) + `r` ⇒ that blob re-converts, resizes, and re-places (old rect freed); (c) delete a file + `r` ⇒ its blob disappears; invariant holds after each.

## Key decisions & tradeoffs
- **Full-color per-pixel ASCII supersedes the original "dominant color" idea** (design.md updated). User-confirmed.
- **"Top 50 fonts" → 50 Textual/Rich styles** (terminals can't load TTF). design.md updated.
- **Single-canvas render pass, not stacked widgets** — guarantees z-order (box last) and makes overlap/coverage math authoritative in one coordinate space. Avoids Textual layer/refresh ordering pitfalls.
- **25% is a hard invariant enforced after every event**; the resolution when unsatisfiable is **defer the blob**, never place in violation. Removes the round-1 contradiction.
- **Geometry uses full bounding rects** (ignore transparent/space cells for overlap+coverage) — deterministic and simple; trade-off is a slightly conservative coverage estimate.
- **Spatial free-list = MaxRects subtraction + containment prune + randomized candidate positions** (see 2.1) — concrete, testable; fragmentation slivers are acceptable since FULL→stack is the defined fallback.
- **Two-tier LRU cache** keyed on mtime — decode once, convert per size, invalidate on file change.
- **Seeded RNG injected everywhere** (sizing, placement, timer) for deterministic tests.
- **Debounce + generation id** for resize/refresh races. Conversion uses worker threads but they only return immutable tagged results (see Threading rule); all mutation stays on the app thread, so no locks are needed.

## Risks / open questions
- **CELL_ASPECT default (2.0)** is an approximation; exposed as a knob, but a wrong value skews all aspect ratios. Mitigation: configurable + tested at alternate ratios.
- **Very large source images**: decode cost up front; **decided** — decode/convert runs in a Textual worker thread (see Threading rule) so the UI never freezes; downscale-before-ramp + MAX_BLOB_CELLS + decoded-image LRU bound the work.
- **Hundreds of files**: **decided** — MAX_RENDERED_FILES=200 (sorted, logged truncation), MAX_BLOB_CELLS, and the LRU caps bound per-cell Rich segment counts.
- **Defer-on-unsatisfiable**: in a dense scene many blobs near center could be repeatedly deferred; acceptable (they reappear on next layout) but visually some files may not show until space frees — documented behavior, not a bug.
- **Truecolor downgrade fidelity**: 256/standard fallback loses color accuracy; acceptable, just verified to render.

## Out of scope
- Remote/URL sources; background filesystem watcher (refresh is manual `r`); persisting layout across runs; mouse interaction; animating the blobs themselves (only the box style animates); a config file beyond a couple of CLI flags; recovering corrupt images (they're skipped + logged).

---

## Cluster acceptance gates (scope + tests to pass)

**Test infra (shared):** `pytest` + Textual `App.run_test()` pilot for UI; seeded RNG injected via fixture (no `hypothesis`); image fixtures built with Pillow into `tmp_path`; `monkeypatch` for `console.color_system` and a counter around `Image.open`. A cluster is **done** only when every test below is green and lint (`ruff`) is clean. Clusters are signed off in order (later clusters depend on earlier).

### Cluster 1 — Core conversion + app shell
**Scope:** image→colored-ASCII converter, two-tier LRU cache, truecolor detect + fallback, single-canvas Textual shell + quit. **Not** in scope: any layout/placement, the box, the wave.
**Tests to pass** (`test_convert.py`, `test_cache.py`, `test_app_shell.py`):
- `test_convert_dims` — sample image at size `(w,h)` → renderable of exactly `w×h`; styled-cell count == `w*h`.
- `test_ramp_mapping` — darkest pixel → first ramp glyph, brightest → `@` (luminance→glyph monotonic).
- `test_truecolor_cell` — a known RGB pixel maps to a cell carrying that exact color.
- `test_decode_cache_hit` — same `(realpath,mtime,w,h)` twice → second call is a cache hit (no recompute).
- `test_decode_once_multi_size` — same file at 3 sizes → `Image.open` called exactly once (decode-cache works).
- `test_max_blob_cells_clamp` — request above `MAX_BLOB_CELLS` is downscaled to fit.
- `test_color_fallback` — render under mocked `truecolor` / `256` / `standard` color systems → non-empty output, no error in each.
- `test_app_starts_and_quits` (pilot) — app boots headless, renders empty canvas, `q` exits cleanly.
- `test_input_contract_basics` — exif orientation applied (`exif_transpose`), alpha image composited onto black, animated image uses first frame, corrupt/unsupported/permission-denied file → skipped + logged (no crash).

### Cluster 2 — Layout engine
**Scope:** MaxRects free-list (`candidate_regions`, subtraction, prune, `FULL`), blob sizing + dual clamp + `MIN_CELL` skip, launch population + stacking search. **Not** in scope: the box / 25% filter — `Layout` is constructed with `box=None`, so `coverage()` returns 0.0 and the filter accepts all (explicit stub until Cluster 3).
**Tests to pass** (`test_freelist.py`, `test_sizing.py`, `test_layout.py`):
- `test_freelist_invariants` — seeded loop of 500 allocations asserts after every step: (a) no free rect intersects any occupied rect, (b) every empty viewport cell is covered by ≥1 free rect; occupied rects pairwise non-overlapping until `FULL`.
- `test_positions_vary` — placements are not all top-left (randomized positions inside free rects).
- `test_full_returned` — saturating the viewport returns `FULL`.
- `test_size_within_viewport` — varied source aspect ratios + a tiny terminal → every produced size fits the viewport, both dims ≥ `MIN_CELL`.
- `test_size_skip_impossible` — image that can't meet `MIN_CELL` is skipped (logged), not crashed.
- `test_launch_one_per_file` — sample folder → one blob per readable file (or recorded deferred); non-stacked blobs assert zero overlap.
- `test_stack_on_full` — more files than fit → overflow blobs flagged stacked, all within bounds; files sorted by realpath so order is reproducible.

### Cluster 3 — Center box + 25% invariant + wave
**Scope:** single-pass top-most `uncdax` box, 25% coverage filter over candidate positions, defer-on-unsatisfiable, `assert_invariant()`, per-letter shared-jitter wave. Wires the 25% filter into Cluster 2's placement.
**Tests to pass** (`test_styles.py`, `test_coverage.py`, `test_box.py`, `test_wave.py`):
- `test_style_pool` — generator yields exactly 50 **unique** normalized Rich styles, each ≥4.5:1 contrast vs the box background.
- `test_coverage_formula` — known box+blob rects → coverage equals the hand-computed ratio.
- `test_reject_over_25` / `test_accept_under_25` — a position at >25% coverage rejected, a ≤25% one accepted.
- `test_defer_when_no_valid` — when no compliant position exists, the blob is deferred (tracked), never placed in violation.
- `test_invariant_after_events` — simulated launch/resize/stack sequences → `assert_invariant()` passes after each.
- `test_box_topmost` (pilot) — box cells overwrite blob cells at the center (composited last).
- `test_letters_independent` (pilot) — at a sampled frame the 6 letters are not all the same style.
- `test_wave_ordering` (pilot, seeded) — within a cycle, column `i`'s style change occurs before column `i+1`'s (strict left→right); deterministic under the fixed seed.

### Cluster 4 — Reactivity (resize + refresh)
**Scope:** debounced + generation-guarded resize re-layout, `r` refresh with add/modify/delete identity, thread-safe worker results, perf budgets.
**Tests to pass** (`test_resize.py`, `test_refresh.py`, `test_threading.py`, `test_perf.py`):
- `test_resize_rescales` (pilot) — resize → blob widths rescale to the new terminal width; invariant holds; no exception.
- `test_resize_debounce_single_commit` — a burst of resize events commits exactly one layout (latest generation); stale generations discarded.
- `test_refresh_add` — add a file + `r` → exactly one new blob, existing blob rects unchanged.
- `test_refresh_modify_reaspect` — modify a file to a new aspect + `r` → blob re-converts, resizes, re-places; old rect freed.
- `test_refresh_delete` — delete a file + `r` → its blob disappears, rect freed.
- `test_worker_result_stale_discarded` — a worker result tagged with an old generation/identity is dropped, not applied.
- `test_perf_launch` — 200 small (≤256²) images: end-to-end (scan→decode→convert→renderable→first frame) ≤ 2.0s.
- `test_perf_resize` — resize re-layout of a populated scene ≤ 500ms.
- `test_perf_huge_image` — a 6000×6000 image converts in a worker; the event loop stays responsive (UI tick observed during conversion).
- `test_cap_and_order` — folder with >200 files → exactly `MAX_RENDERED_FILES` rendered (sorted by realpath), truncation count logged.

---

## Working across separate sessions (one cluster per session)
This plan is built to be executed one cluster at a time in **independent, cold-start sessions**. Each session has no memory of the others — `PLAN.md` + `design.md` + the committed code are the only shared context. Follow this every session:

**On session start:**
1. Read this entire `PLAN.md` and `design.md`.
2. Check the cluster checkboxes + the **Status** line below to see what's already done. Implement the **lowest-numbered unchecked cluster only** (clusters depend on earlier ones — don't skip).
3. Skim the existing code for the **Module contracts** the prior clusters published; code against those signatures.

**During the session:**
4. Implement only this cluster's mini-goals. Use TDD against this cluster's "Tests to pass" gate. Honor the Constants and Module contracts; if you must change a published signature, update the contract section + log it.
5. Keep prior clusters' tests green (don't regress). Run `pytest -q` and `ruff check .`.

**On session end (definition of done for the cluster):**
6. All of this cluster's gate tests pass + lint clean + no regressions.
7. Tick this cluster's mini-goal checkboxes and update the **Status** line (date + what's done + any contract changes).
8. Commit with a message naming the cluster (e.g. `feat: cluster 2 — layout engine`). Leave the working tree clean for the next session.

**Cross-session guarantees that make this safe:** deterministic seeded RNG (no flaky handoffs), stable module contracts (later clusters import, don't rewrite), each cluster is a vertical slice that runs + tests on its own, and stubs are explicit (e.g. Cluster 2 stubs the 25% filter as "accept all" until Cluster 3 wires it — noted in its scope).

## Status
- Cluster 1 done 2026-06-26 — contracts as published (models.FileId/Rect/Blob, convert.load_image/decoded_size/clamp_cells/convert, app.TuiTasteApp+Canvas). convert returns `None` on unreadable source (contract updated + logged in PLAN-REVIEW-LOG.md). Codex-verified; 29 tests green, ruff clean. Sample images in images/.
- Cluster 2 done 2026-06-26 — layout engine. freelist.FreeList (candidate_regions/place/fits/free_rects/check, FULL=[]); layout.Layout (size_for/coverage/place/relayout/assert_invariant + `populate(fids)` helper, additive — no contract change). box=None stub: coverage 0.0, accept-all filter. Stacking on FULL. 41 tests green (12 new: test_freelist/test_sizing/test_layout), ruff clean. Repo not git-init'd — no commit made. Next: **Cluster 3 — Center box + 25% invariant + wave**.
- Cluster 4 done 2026-06-26 — reactivity (resize + refresh, race-safe). app.py: generation counter `_gen`, debounced (`resize_debounce=0.1`) generation-guarded `on_resize`/`_commit_resize`, `r`→`action_refresh` add/modify/delete by (realpath, mtime); conversions run in ONE `@work(thread=True)` worker that batches results back via a single `call_from_thread` (tagged by gen; stale gen or non-identity blob dropped). layout.py: additive `add`/`modify`/`remove`/`_make_blob`/`_rebuild_freelist`/`_size_from_frac`; sizing refactored to a persisted `Blob.w_frac` (additive field) so resize rescales proportionally; `place(blob, size=None)` kept (size override retained for C3 coverage tests). convert.py: `decoded_size` now reads the **header only** (no full decode) so a 6000×6000 image never blocks the app thread — the heavy decode happens in the worker (contract impl change logged in PLAN-REVIEW-LOG.md). app render: Canvas caches a static blob layer + memoizes Style per RGB (`set_blobs`/`invalidate`); per-frame render 390ms→0.3ms so the 90ms wave tick is smooth. Codex-verified (ISSUES→ISSUES→APPROVED): round 1 fixed 3 real bugs — (a) workers now get an immutable `(token, fid, w, h)` snapshot instead of reading live mutable `Blob` fields cross-thread; (b) the worker-thread-name instrumentation is delivered via `call_from_thread` and appended on the app thread; (c) header-only `decoded_size` could let a header-valid/body-truncated file slip past sizing, so `_apply_results` now drops any blob whose `convert()` returns None (frees rect + logs), keeping skip+log per the input contract while the heavy decode stays off the app thread. Round 2 closed 3 test-adequacy gaps (assert the truncation log, lock the snapshot-vs-post-dispatch-mutation, lock the app-thread append). 69 tests green (18 new: test_resize/test_refresh/test_threading/test_perf + exif/unreadable/snapshot/responsiveness hardening), ruff clean. Smoke: real images/ → launch 2 blobs, resize commits exactly 1, refresh idempotent, invariant holds, quit clean. Repo not git-init'd — no commit. **All 4 clusters complete.**
- Cluster 3 done 2026-06-26 — center box + 25% invariant + wave. box.py: box_rect, build_style_pool (50 unique styles, 10 pastel colors × 5 attr sets, min contrast 7.4 vs BOX_BG=(30,30,40)), StyleWave.letter_styles + additive helpers `_cycle`/`update_time` (per-cycle Random(base*P+c) — no contract change). app.py wired: Canvas composites blobs then box last via `_Grid` renderable + `canvas.grid()`; launch population (scan→Layout.populate→convert placed blobs) in on_mount. Layout's coverage/filter/assert_invariant (built C2) now driven with box=box_rect. Codex-verified (REVISE→APPROVED): fixed relayout stale-box (recompute box_rect on resize), populate now asserts invariant (launch event), app wires set_interval(STYLE_STAGGER, canvas.refresh) so wave repaints; strengthened weak tests (direct _ok predicate, explicit-size coverage rejection vs MIN_CELL, resize re-center assertion, wave no-early-update, single _Grid render pass). 51 tests green (10 new: test_styles/test_coverage/test_box/test_wave), ruff clean. Smoke: real images/ → 2 blobs placed, invariant holds, box on top. Repo not git-init'd — no commit. Next: **Cluster 4 — Reactivity (resize + refresh)**.
