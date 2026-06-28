# Plan Review Log: tui-taste

Act 1 (grill) complete — plan locked with the user. MAX_ROUNDS=5.

## Round 1 — Codex
thread_id: 019f023c-4b50-7de2-ab55-9540b91122e1

Reviewed `PLAN.md` directly; no `PRD.md` assumed.

- `PLAN.md:13` promises the center box “never overlaps >25%,” but `PLAN.md:29` allows starvation fallback to “place anyway,” which explicitly violates the invariant. Fix: remove the violating fallback; shrink/move/retry/skip the blob or declare placement impossible.
- `PLAN.md:24` says “splits it” for the spatial free-list but does not define guillotine/max-rect splitting, overlap pruning, half-open bounds, or fragmentation normalization. Fix: specify the exact rectangle algorithm and invariant tests for free-rect overlap, occupied overlap, and bounds.
- `PLAN.md:29` treats the 25% rule as candidate rejection during placement only, but resize, box size/style changes, and stacked blobs can later violate it. Fix: enforce the coverage invariant after every layout-affecting event and for stacked placements too.
- `PLAN.md:11` assumes a `~2:1` terminal cell ratio, while terminal fonts vary and Textual only deals in cells. Fix: make cell aspect ratio configurable with a documented default and include tests for alternate ratios.
- `PLAN.md:10` requires 24-bit per-cell color, but `PLAN.md:46` only vaguely says to “verify Textual handles this.” Fix: define truecolor detection/fallback/error behavior and test Rich/Textual rendering under mocked color systems.
- `PLAN.md:28` assumes “drawn last” guarantees always-on-top, but Textual widget layering, refreshes, and CSS layers can break that if not designed explicitly. Fix: define the z-order mechanism, either a single canvas render pass or Textual layers, and test overlay dominance after blob refreshes.
- `PLAN.md:15` says “image decoded once per file,” but `PLAN.md:20` only memoizes per `(path, size)` renderable, which can still re-decode on every new size. Fix: separate raw decoded-image cache from converted-renderable cache, keyed with path plus mtime/inode invalidation.
- `PLAN.md:32` says resize re-lays out from scratch but does not address resize storms, stale conversion work, timer ticks, or `r` refresh interleaving. Fix: debounce resize, serialize layout transactions, and discard stale conversion/layout results by generation id.
- `PLAN.md:33` says refresh diffs already-loaded files, but does not define path canonicalization, symlinks, modified files, deleted files, or case sensitivity. Fix: define identity as resolved path plus stable stat metadata and explicitly ignore/delete/refresh modified and removed files.
- `PLAN.md:20` returns “a Textual renderable” for per-pixel styled ASCII, but large images/folders can create enormous Rich segment counts and repaint costs. Fix: set max blob cell area/file count, add LRU cache limits, and benchmark hundreds of images plus a single huge image.
- `PLAN.md:24` tests pairwise occupied-rect overlap only, which can miss free-list corruption that later causes bad placements. Fix: add property tests with randomized allocations checking free rects stay in bounds, non-overlapping or normalized, and never cover occupied cells.
- `PLAN.md:25` sizes blobs as 12-25% of terminal width but does not clamp height for tall images or tiny terminals, so a blob may be impossible or cover the full screen. Fix: clamp both dimensions to viewport and define minimum viable cell size or skip behavior.
- `PLAN.md:29` does not define coverage area precisely: bounding rectangle, non-space glyph cells, alpha-transparent pixels, clipped cells, and border cells can all change the percentage. Fix: define coverage in terminal-cell coordinates over the rendered blob mask or explicit bounding rect.
- `PLAN.md:28` says 50 “distinct” rich styles but does not enumerate them or define uniqueness. Fix: include the concrete style list/generator and assert 50 unique normalized Rich style definitions.
- `PLAN.md:52` says non-image files are skipped, but no success criteria or tests cover empty folders, corrupt images, unsupported formats, permission errors, or mixed folders. Fix: add input-contract tests for empty folder, non-image files, corrupt files, transparent images, one huge image, and hundreds of files.
- `PLAN.md:25` and `PLAN.md:33` rely on randomness, but tests cannot be stable without injected RNG control. Fix: inject a seeded RNG into sizing and placement and record placement decisions for assertions.
- `PLAN.md:47` says `K` is “TBD by feel,” which is not implementable or testable. Fix: choose a fixed retry/search strategy now, preferably exhaustive over feasible free rect candidates before any graceful failure.
- `PLAN.md:39` says one blob per file, but `PLAN.md:12` says stack once full; stacked blobs can overlap each other and the plan does not define whether the 25% center constraint still applies to them. Fix: explicitly define stacked blob overlap semantics and keep the center-box constraint mandatory for all blobs.
- `PLAN.md:9` success is “renders without crashing,” which is too weak for a visual TUI with hard invariants. Fix: require deterministic layout assertions, render snapshot/smoke tests, and performance thresholds.

VERDICT: REVISE
### Claude's response (round 1)
Accepted ~all 18 findings; revised PLAN.md:
- Resolved 25%-vs-fallback contradiction: 25% is a HARD invariant; unsatisfiable => defer blob, never place in violation; assert_invariant() after every event.
- Added precise Definitions block (cell coords, CELL_ASPECT knob, bounding-rect geometry, coverage formula, file identity = realpath+mtime, FULL).
- Free-list specified: guillotine split + containment prune + half-open bounds + EXHAUSTIVE candidate search (killed magic K). Randomized seeded property test.
- Two-tier LRU cache (decode per realpath+mtime; render per realpath+mtime+w+h).
- Single-canvas render pass as the z-order mechanism (not stacked widgets).
- Truecolor detection + 256/standard fallback (mini-goal 1.2).
- Resize: debounce + generation-id stale-discard; refresh: full add/modify/delete identity semantics.
- Size clamp on BOTH dims + MIN_CELL skip; MAX_BLOB_CELLS + max-files caps.
- 50 styles via generator with uniqueness assert; seeded RNG injected everywhere.
- Stacking semantics defined; 25% applies to ALL blobs incl stacked.
- Stronger top-level criteria (pilot/snapshot asserts + perf budget), input-contract tests (empty/corrupt/transparent/huge/hundreds).
Rejected/scoped: no heavy property-test framework (hypothesis) — used seeded randomized loops instead; thread-offload for huge images left as a perf-check decision in 1.1, not pre-committed.

## Round 2 — Codex
Most prior findings are addressed: the hard 25% invariant is now explicit, the violating `K` fallback is gone, coverage math is defined, z-order is handled by a single render pass, cache identity is split, RNG is injectable, resize is debounced/generation-guarded, and the plan now covers modified/deleted files and several edge cases.

Remaining blockers:

- `PLAN.md:18` still says each readable image is rendered once on launch, but `PLAN.md:40` and `PLAN.md:61` allow blobs to be deferred/skipped when the 25% invariant is unsatisfiable. Fix: change the success criterion to “attempted once; rendered unless skipped/deferred by explicit invariant/cap rules,” or require eventual rendering.
- `PLAN.md:34` changed placement to the top-left of a chosen free rect, which no longer satisfies the goal’s “random positions” language in `PLAN.md:6`. Fix: either randomize valid `(x,y)` positions inside free rects with a split algorithm that supports that, or explicitly revise the goal to deterministic top-left guillotine packing.
- `PLAN.md:40` says coverage search is exhaustive over fitting free rects, but with top-left-only placement it is not exhaustive over valid positions inside those rects. Fix: search actual candidate positions, not just candidate free rectangles.
- `PLAN.md:36` says on `FULL` blobs stack at a random in-bounds position, but `PLAN.md:40` defines candidate search over fitting free rects; by definition `FULL` means no such rect exists. Fix: define a separate stacking search over the full viewport that ignores blob overlap but still enforces bounds and 25% coverage.
- `PLAN.md:44` says modified files re-convert “in place,” but a modified image can change aspect ratio and required blob dimensions, making the old rect wrong or invalid. Fix: on mtime change, recompute size and rerun layout for that blob or the whole scene.
- `PLAN.md:24`, `PLAN.md:59`, and `PLAN.md:60` still leave performance acceptance vague: “documented budget,” “offload/limit as needed,” and “documented max-files render cap” are not actual criteria. Fix: set concrete caps and timing targets now, e.g. max files, max cells per blob, launch budget, resize budget, and whether conversion uses a Textual worker.
- `PLAN.md:18` and `PLAN.md:65` still do not define the image input contract tightly enough: supported formats, EXIF orientation, alpha handling, animated images, and corrupt/partial files are implementation traps. Fix: state Pillow-supported formats, `ImageOps.exif_transpose`, alpha compositing behavior, animated-first-frame or skip behavior, and logged skip rules.
- `PLAN.md:39` says “2–3s seeded timer,” but timer behavior is not testably specified: random jitter, fixed cadence, and interaction with resize/render work differ. Fix: define a deterministic schedule for tests and runtime jitter bounds for production.
- `PLAN.md:39` validates 50 unique normalized styles, but not that they are visibly distinct or compatible with foreground/background contrast. Fix: constrain the style generator or enumerate the 50 styles with contrast/readability checks.

VERDICT: REVISE
### Claude's response (round 2)
Accepted all 9; revised PLAN.md:
- 'rendered once' => 'attempted once; renders unless skipped/deferred; deferred blobs re-attempted next event'.
- Placement now RANDOMIZES position inside free rects (candidate_positions over valid offset sub-rect) — restores 'random positions', kills top-left packing.
- 25% filter operates over candidate POSITIONS, not just rects.
- Separate stacking search over full viewport on FULL (ignores blob overlap, keeps bounds+25%).
- Modified file: recompute size (aspect may change) + re-place via normal path, old rect freed (not in-place).
- Added Constants block: MAX_BLOB_CELLS=10000, MAX_RENDERED_FILES=200, LRU sizes, STYLE_INTERVAL 2.5s±0.5 jitter, perf budgets (200 img <=2s, resize <=500ms, 6000^2 in worker thread).
- Added Image input contract: formats, exif_transpose, alpha->black composite, animated first-frame, corrupt/perm skip+log, empty folder ok.
- Timer deterministic-under-seed; 50 styles now require uniqueness AND >=4.5:1 contrast vs box bg.
All accepted — round 2 was pure sharpening, no rejections.

## Round 3 — Codex
The second revision addresses the prior blockers in substance: launch now says “attempted once” with explicit defer/skip semantics, placement is no longer top-left-only, stacking has a separate search, modified files are re-sized and re-placed, performance caps are concrete, image input handling is specified, timer behavior is deterministic, and style contrast is testable.

Remaining issues:

- `PLAN.md:48` is still underspecified for arbitrary-position free-list splitting. Splitting an interior occupied rect “out of every free rect it touches” plus only containment pruning can leave overlapping free rects unless the exact non-overlapping split/max-rect algorithm is defined. Fix: specify the exact disjoint remainder generation or MaxRects subtraction algorithm, and assert free-rect pairwise non-overlap.
- `PLAN.md:22` introduces a Textual worker thread, but `PLAN.md:58` and `PLAN.md:69` still rely on “single-threaded” mutation assumptions. Fix: state that workers return immutable results tagged by generation/file identity, and all cache/layout/UI mutation happens on the app thread or behind explicit locks.
- `PLAN.md:12` and `PLAN.md:54` depend on `box_rect`, but the box dimensions are never defined: border, padding, width, height, and tiny-terminal behavior all affect the 25% invariant. Fix: add concrete `BOX_W/BOX_H` or padding/border rules and define what happens if the viewport is smaller than the box.
- `PLAN.md:32` says deferred blobs get “eventual placement,” but they are only re-attempted on the next layout-affecting event and may remain impossible forever. Fix: reword to “retained for future attempts” or add an actual scheduled retry/changed-condition mechanism.
- `PLAN.md:19` caps rendered files at 200, but file enumeration order is not defined, so truncation and seeded placement are not reproducible across filesystems. Fix: sort candidates deterministically, e.g. by normalized realpath, before applying the cap.
- `PLAN.md:18` and `PLAN.md:33` can conflict on very wide terminals: `MAX_BLOB_CELLS` downscaling can make final blob width fall outside the promised 12-25% terminal-width range. Fix: explicitly say the max-cell cap overrides the percentage rule, or make the cap viewport-relative.
- `PLAN.md:22` performance budgets say “full launch layout,” but it is unclear whether that includes file scan, decode, conversion, Rich renderable construction, and first paint. Fix: define separate measured budgets or make the launch budget end-to-end to first rendered frame.
- `PLAN.md:73` and `PLAN.md:74` are stale relative to the constants: worker threading and max-file caps are no longer undecided. Fix: update the risks section so it does not contradict the implementation plan.

VERDICT: REVISE
### Claude's response (round 3)
Accepted all 8; revised PLAN.md:
- Free-list: specified exact MaxRects subtraction (up to 4 remainder slabs per intersecting free rect) + corrected the invariant (NOT free-rect disjointness; instead no free∩occupied AND every empty cell covered by >=1 free rect).
- Threading rule added: workers read-only, return immutable results tagged (file id, generation); all cache/layout/UI mutation on app thread; no locks.
- Box geometry defined: BOX_W=10, BOX_H=3, centered; tiny-viewport clamps box + all blobs defer, app still runs.
- Deferred reworded: retained + re-attempted each event; may stay unplaced forever (tracked, not dropped).
- Enumeration sorted by normalized realpath before cap+placement (reproducible).
- MAX_BLOB_CELLS precedence over 12-25%% stated (cap wins on wide terminals).
- Launch budget defined end-to-end (scan->decode->convert->renderable->first frame <=2s).
- Risks updated: worker-thread + file caps now 'decided', no longer contradict the plan.
All accepted — round 3 was edge-tightening, no rejections.

## Round 4 — Codex
The prior blockers are addressed. The plan now defines box geometry, cap precedence, deterministic file ordering, end-to-end performance scope, worker-thread ownership, retained deferred blobs, and a concrete MaxRects-style free-list model with explicit invariants.

I do not see a remaining implementation-blocking flaw. There are a couple stale summary phrases in the tradeoffs section, like “guillotine split” and “no real threads,” but the detailed constants and cluster specs are precise enough to implement from and clearly supersede those summaries.

VERDICT: APPROVED
### Claude's response (round 4)
APPROVED. Fixed the two stale summary phrases Codex noted: 'guillotine split' -> 'MaxRects subtraction'; 'no real threads to lock' -> worker threads return immutable tagged results, mutation on app thread, no locks.

## Resolution: APPROVED after 4 rounds (Act 1 grill + Act 2 Codex).

## Round 5 — Codex (3.1 wave delta)
The per-letter styling itself is sound: contrast still holds because every style in the 50-style pool must pass the box-background contrast check, render-pass cost is negligible for 6 styled letters, and worker interaction is unaffected because this is app-thread timer/render state.

Concrete flaw: the wave ordering is not actually guaranteed as written. `STYLE_STAGGER ≈ 90ms`, but `STYLE_INTERVAL` allows seeded jitter up to `±0.5s`; if jitter is applied independently per letter, column `i+1` can update before column `i`, breaking the left-to-right ripple and making the pilot test flaky.

Fix: define jitter once per wave cycle, shared by all six letters, then schedule letters at `cycle_start + shared_jitter + i * STYLE_STAGGER`; or make per-letter jitter strictly smaller than the stagger and monotonic.

VERDICT: REVISE
### Claude's response (round 5)
Accepted. Fixed wave-ordering flaw: jitter now drawn ONCE per cycle and shared by all 6 letters; column i updates at cycle_start + shared_jitter + i*STYLE_STAGGER => strict left-to-right ripple, no independent per-letter jitter. Updated Constants + 3.1.

## Round 6 — Codex (3.1 wave fix)
The shared-jitter fix is sound. `PLAN.md` now specifies that jitter is drawn once per wave cycle, shared by all letters, and each column updates at `cycle_start + shared_jitter + i * STYLE_STAGGER`, which preserves deterministic left-to-right ordering and makes the pilot test meaningful.

No new issue introduced in 3.1: per-letter contrast still inherits from the validated 50-style pool, render cost remains trivial, and worker interaction is unaffected.

VERDICT: APPROVED
## Resolution: APPROVED. 3.1 wave change accepted after fixing shared-jitter ordering.

## Round 7 — Codex (acceptance-gates delta)
The added acceptance-gates section is sound. It maps cleanly to the approved cluster scopes and covers the hard parts: input contract, cache behavior, color fallback, free-list invariants, sizing/skips, stacking, 25% coverage accept/reject/defer behavior, invariant checks after launch/resize/stack, topmost box rendering, per-letter wave ordering, resize/refresh behavior, stale worker results, file cap/order, and perf budgets.

I do not see a concrete missing test or untestable assertion in the new section that should block implementation.

VERDICT: APPROVED
## Resolution: APPROVED. Per-cluster acceptance gates accepted, no changes needed.

## Round 8 — Codex (cross-session / module-contracts delta)
The added sections are close, but the module contracts introduce real cross-session hazards.

- `Layout(term_w, term_h, rng, *, box_rect: Rect)` conflicts with Cluster 2 scope, which explicitly stubs the 25% filter and has no box yet. A cold Cluster 2 session now has to invent a dummy box contract. Fix: make `box_rect: Rect | None = None` until Cluster 3, or inject a `coverage_filter` that defaults to accept-all.
- `FreeList.candidate_positions(w,h) -> list[Rect]` is documented as “free rects that fit,” but the approved plan needs candidate top-left regions/positions inside free rects. Fix: rename/spec it as `candidate_regions(w,h) -> list[Rect]` where each rect is a valid top-left coordinate region, or return concrete `(x,y)` candidates.
- `convert(fid, w, h, color_system) -> Renderable` says it returns exactly `w×h` cells while also honoring `MAX_BLOB_CELLS` by clamping oversized requests. That can desync blob rects from renderable size across clusters. Fix: either require callers to pass `clamp_cells(w,h)` first, or have `convert` return `(renderable, actual_w, actual_h)`.
- No public contract owns box geometry. `box.py` exposes styles/wave only, while `layout.coverage()` and `app.py` rendering both need the same centered/clamped `BOX_W/BOX_H` rect. Fix: publish a single `box_rect(term_w, term_h) -> Rect` helper, used by both layout and rendering.
- The signature-change log rule references `PLAN-REVIEW-LOG.md`, which exists, so the workflow is viable; no issue there.

VERDICT: REVISE
### Claude's response (round 8)
Accepted all 4 contract hazards; revised PLAN.md:
- Layout now box: Rect|None = None (C2 default) -> coverage 0.0, filter accept-all, assert_invariant no-op; C3 passes box=box_rect(...). Removes the dummy-box problem.
- FreeList.candidate_positions -> candidate_regions(w,h)->list[Rect], each Rect = valid TOP-LEFT coordinate region (not the free rect). Synced 2.1/3.2/C2-scope refs.
- convert() now returns (renderable, actual_w, actual_h) and clamps internally; clamp_cells documented as caller-side pre-clamp; cache keyed on actual size. Blob rect stays in sync with renderable.
- Published box_rect(term_w,term_h)->Rect in box.py as single source of box geometry, imported by both layout.coverage() and app.py render.
All accepted.

## Round 9 — Codex (contract fixes)
The four intended contract fixes are mostly correct: `Layout(box=None)` cleanly supports Cluster 2, `convert()` now publishes actual rendered dimensions, and `box_rect()` gives layout/app one geometry source.

One concrete contract flaw remains in `candidate_regions`: it returns a `Rect` representing valid top-left coordinate positions, but `Rect` is globally defined as half-open geometry. The prose uses inclusive coordinate bounds `[fx, fx+fw-w] × [fy, fy+fh-h]`. If an implementer treats that as a half-open `Rect(fx, fy, fw-w, fh-h)`, exact-fit cases produce a zero-sized region and are wrongly treated as no fit.

Fix: define the returned coordinate-region rect explicitly as half-open: `Rect(fx, fy, fw - w + 1, fh - h + 1)`, representing valid integer top-left coordinates `x in [fx, fx+fw-w]`, `y in [fy, fy+fh-h]`; or introduce a separate inclusive `CoordRegion` type.

VERDICT: REVISE
### Claude's response (round 9)
Accepted. Fixed off-by-one: candidate_regions returns half-open Rect(fx, fy, fw-w+1, fh-h+1) so exact-fit yields a 1x1 region (not empty). Synced contract + 2.1 prose.

## Round 10 — Codex (off-by-one fix)
The `candidate_regions` fix is sound. The contract and Mini-goal 2.1 now both define the returned coordinate region as a half-open `Rect(fx, fy, fw-w+1, fh-h+1)`, which preserves exact-fit placement as a 1x1 candidate region and removes the off-by-one ambiguity.

VERDICT: APPROVED
## Resolution: APPROVED. Cross-session execution model + module contracts locked.

---

## Cluster 1 implementation — Codex verification (2026-06-26)
Codex read-only review returned VERDICT: ISSUES (7 findings). All addressed:

1. **render_cache key** — dropped `color_system` from the cache key (it never affected cached content; cells hold raw RGB, Rich downgrades at render time). Now keyed `(fid, actual_w, actual_h)` per contract.
2. **convert() -> ... | None** — contract drift now documented: `convert` returns `None` on unreadable source. Module-contracts entry for `convert.py` updated accordingly. (Additive: callers must handle `None`; placement in C2 already skips unreadable files.)
3. test_ramp_mapping strengthened with `test_ramp_monotonic` (full gradient, index non-decreasing).
4. test_max_blob_cells_clamp augmented with `test_clamp_cells_preserves_aspect` (non-square oversize keeps aspect within 5%).
5. input-contract tests now assert logging (caplog), permission-denied (chmod 0), and unsupported-format skips.
6. test_app_shell now asserts the canvas is full-screen (size == viewport) and renders without error.
7. Status test count corrected (29 tests after the above additions).

VERDICT after fixes: tests 29 green, ruff clean.

---

## Cluster 4 implementation — contract notes (2026-06-26)
1. **`decoded_size` impl change** — contract said "source pixel size (cached decode)"; now reads the image **header only** (`Image.open(...).size` + EXIF-orientation w/h swap), no full pixel decode. Reason: `populate`/sizing runs on the app thread, and a full 6000×6000 decode there would block the event loop. The heavy decode now happens only in the conversion worker thread. Return value identical for non-rotated images; rotated images get the post-`exif_transpose` dimensions via the orientation tag. `decode_cache`/`convert` unchanged (still cache the full decode); the decode-count cache test does not call `decoded_size`, so it is unaffected.
2. **`Blob.w_frac`** — additive field: the chosen width fraction (% of terminal) is persisted so resize re-layout rescales each blob proportionally instead of redrawing a fresh random width.
3. **`layout.add`/`modify`/`remove`** — additive incremental-refresh helpers (no full relayout, so existing blob rects stay put on add); `place(blob, size=None)` signature retained.
4. **Render perf** — Canvas now caches the static blob layer and memoizes `Style` per RGB; per-frame cost 390ms→0.3ms (required so the 90ms wave repaint stays smooth and the resize budget holds).

61 tests green, ruff clean. All four clusters complete.

## Cluster 4 implementation — Codex verification (2026-06-26)
Codex read-only review, 3 rounds.

**Round 1 — VERDICT: ISSUES** (3 BUGs, 5 weak-tests). All 3 bugs valid vs the PLAN Threading rule + input contract; fixed:
1. **Worker read live mutable `Blob`** — `_convert_blobs` now builds an immutable per-job snapshot `(token, fid, w, h)`; `_convert_worker` reads only fid/w/h (never `blob.*`) and returns `(token, result)`. No shared mutable state crosses threads.
2. **Worker mutated app state** (`_worker_thread_names.append` off-thread) — worker captures the name locally, passes it through `call_from_thread`; the append happens in `_apply_results` on the app thread.
3. **`decoded_size` header-only regressed truncated-skip** — kept header-only (huge decode must stay off the app thread per the perf gate), but `_apply_results` now drops any blob whose worker `convert()` returns None (frees rect + logs "skip unconvertible"). Truncated/corrupt files are still skip+log per the input contract, just caught at conversion if they pass the header read. (In practice `decoded_size`'s `getexif()` catches most truncated files at sizing.)

**Round 2 — VERDICT: ISSUES** (implementation confirmed clean; 3 test-adequacy gaps). Closed:
- truncated test now asserts the skip warning is logged (caplog).
- `test_worker_gets_immutable_snapshot` mutates the live blob after dispatch and asserts the captured job keeps the pre-mutation fid/size.
- `test_apply_results_drops_stale_and_unconvertible` asserts a sentinel worker-name is recorded by `_apply_results` (proves the app-thread append).

**Round 3 — VERDICT: APPROVED.** No remaining implementation bug or test inadequacy.

69 tests green, ruff clean. All four clusters complete.
