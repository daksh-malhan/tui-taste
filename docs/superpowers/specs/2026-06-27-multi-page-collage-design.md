# Multi-page (collage) system — design

**Date:** 2026-06-27
**Status:** approved, pre-implementation

## Goal

Let the app hold multiple **collages**. A collage is a named scene: its own box
text + its own image folder. Today the app renders exactly one scene (single
`folder`, box text from `config.TEXT`). This adds N named collages and a public
method to switch the live scene to a chosen collage by name.

Out of scope (explicitly deferred): the landing page / navigation UI that lets a
user pick a collage. That is a separate later feature. This work only makes
multiple collages *possible* and exposes the switch hook the landing page will
call.

## Data model

New file `tui_taste/collage.py`:

```python
@dataclass(frozen=True)
class Collage:
    name: str     # also the box text shown for this collage
    folder: str   # absolute path to this collage's image folder
```

Manifest `collages.json` (JSON array) at the project root:

```json
[
  {"name": "uncdax", "folder": "./images"},
  {"name": "xyz",    "folder": "./xyz_imgs"}
]
```

- `folder` entries are resolved **relative to the manifest file's directory**,
  not cwd. So once the manifest is located, its folder paths are portable
  regardless of where you launch from. (Manifest *discovery* itself is a separate
  matter — see Entry point: the default `--collages ./collages.json` is
  cwd-relative; pass an absolute `--collages PATH` to launch from anywhere.)
- Loader: `load_collages(path: str) -> list[Collage]`.
  - Missing file → `[]`.
  - Unreadable / malformed JSON / not a list / entry not an object / entry
    missing `name` or `folder` / **`name` or `folder` not a `str`** → `[]`
    (treated as "no manifest"; logged at warning). The `isinstance(.., str)`
    check matters: a non-string `folder` would otherwise reach `_scan`'s
    `os.listdir` (app.py:242) which catches `OSError`, not `TypeError`, and
    crash. A malformed manifest is all-or-nothing — never half-loaded.
  - Empty `name` or `folder` string → also rejected (whole manifest → `[]`).
  - Duplicate names → keep first, log a warning on the rest (lookup is by name,
    so duplicates are ambiguous).

## App wiring (`app.py`)

`TuiTasteApp.__init__` gains `collages: list[Collage] | None = None` and
`start: str | None = None` (the collage name to open first).

- `collages` non-empty → multi-page mode: store `self.collages`. Choose the
  **start collage**: if `start` is given, the collage named `start` (it MUST
  exist — `build_app` validates `NAME` against the loaded manifest before
  constructing, so the constructor can assert/raise on a missing `start`); if
  `start is None`, default to `collages[0]`. Set `self._collage_idx` to that
  collage's index and initialize `self.folder` + box text from it. This removes
  the round-3 ambiguity: `tui-taste -p NAME` → `build_app` passes `start=NAME`,
  so launch opens NAME, not `collages[0]`.
- `collages` `None`/empty → single-page mode, **identical to today**: use the
  `folder` arg and `config.TEXT`. `self.collages = []`, `start` ignored.
  Existing tests unchanged.

`build_app` (in `__main__.py`) is the single place that resolves `-p NAME`:
load manifest → if `NAME` not present, error-exit (the hard-error rule) →
else `TuiTasteApp(collages=loaded, start=NAME)`. The constructor never has to
search/exit; it trusts the validated `start`.

Per-collage live state already exists in the app: `self.folder` (scanned by
`_scan`) and `self.canvas.text` (box text). Switching a collage = point those at
the new collage and rebuild.

### Resize-after-switch box-width fix (`layout.py`)

`_build_scene` builds the layout box from the live text via
`box_width(self.canvas.text)` (app.py:260), but `Layout.relayout` recenters the
box with bare `box_rect(term_w, term_h)` (layout.py:212) → defaults to
`config.BOX_W` (the launch text's width). After switching to a name of a
different length, the next resize lays blobs out against a wrong-width box.

This is a latent pre-existing bug on the `set_box_text` path; multi-page makes it
reachable. **Fix:** `relayout` must rebuild the box from the **logical** text
width, not the previous rect width. `self.box.w` is *not* usable — `box_rect`
clamps width to the terminal (box.py:37), so on a narrow terminal `self.box.w`
is the clamped value; a later wider-terminal relayout would then avoid a
too-small box. The logical width is `box_width(text) = 2*len(text)+1`.

`relayout` has no handle on the live text, so the app passes the logical width
in. Signature: `relayout(term_w, term_h, box_w: int | None = None)` —
`box_w` **optional** to keep the 3 existing direct callers
(`tests/test_coverage.py:65`, `tests/test_perf.py:41`, `tests/test_layout.py:65`)
working unchanged. When `box_w is None`, fall back to the current `self.box.w`
(today's behavior); when given, use it. `_commit_resize` (app.py:351) always
passes it: `self.layout.relayout(w, h, box_width(self.canvas.text))`. `relayout`
then does `self.box = box_rect(term_w, term_h, box_w)` (only when `self.box` is
not None, as today). This matches how `Canvas._paint_box` (app.py:130) and
`_build_scene` (app.py:260) derive the box — single source of truth:
`box_width(self.canvas.text)`.

New public method:

```python
def show_collage(self, name: str) -> bool:
    """Switch the live scene to the named collage. False if name unknown
    (no mutation). The landing page calls this."""
```

Behavior:
1. Find the collage with matching `name`. Not found → return `False`, mutate
   nothing.
2. Already on it → still rebuild? No — return `True` without a rebuild flash if
   it is already current. (Cheap idempotence; landing page may call redundantly.)
3. Set `self.folder = collage.folder`, update `self._collage_idx`.
4. Call existing `set_box_text(collage.name)` — which rebuilds the wave to the
   new letter count and calls `action_refresh()` → `_build_scene` (rescans the
   new folder) → `_start_reveal` (retro reveal animation). All existing
   machinery; no new render path.
5. Return `True`.

`set_box_text` (app.py:358) and `_build_scene` (app.py:258, reads `self.folder`)
already do exactly what's needed — `show_collage` is thin glue over them.

`show_collage` also re-runs `_enrich_links()` after the swap, so a newly-shown
collage gets the same link-backfill the launch collage gets (see Concurrency).

## Concurrency & state reset (codex round 1)

Switching collages mid-flight must not let a worker spawned for collage A mutate
collage B's scene. Audit of async paths:

- **Conversion workers** — already `_gen`-guarded (app.py:263/300/320).
  `_build_scene` bumps `_gen`; `show_collage` rebuilds via it, so stale
  conversions are dropped. No change.
- **Reveal / arrow timers** — reset by `action_refresh` (app.py:369/371) which
  `show_collage` triggers. No change.
- **Fetch worker** (`_fetch_link` / `_after_fetch`, app.py:431-459) — NOT
  `_gen`-guarded and reads `self.folder` *inside* the worker (app.py:433).
  Capturing inside the worker still races: submit on collage A, switch to B
  before the worker body runs, and it writes to B. **Fix:** capture
  `self.folder` on the **app thread**, in `on_input_submitted` (app.py:413),
  *before* scheduling the worker; pass it as an explicit arg into
  `_fetch_link(urls, folder)` and thread it through to `_after_fetch(..., folder)`.
  The worker writes to the captured folder. In `_after_fetch`, if
  `self.folder != folder` (user switched collage), still notify but skip
  `action_refresh()`/arrows — the new files belong to a collage no longer on
  screen.
- **Enrich worker** (`_enrich_links`, app.py:227-234) — NOT guarded, reads
  `self.folder` inside the worker (app.py:230), and only ran once at mount.
  **Fix:** capture the folder on the app thread before dispatch and pass it in:
  `_enrich_links(folder)`; on completion only `action_refresh()` if
  `self.folder == folder`. And call `_enrich_links(self.folder)` from
  `show_collage` so each shown collage gets backfill.

Capture-before-dispatch is the rule: read `self.folder` on the app thread and
pass the value into the worker — never read mutable `self.folder` from inside a
worker. No new generation counter needed; the captured folder string IS the
collage identity for these paths.

The `w` add-link path writes to `self.folder` (app.py:433), so it always writes
to the collage that was current when the worker started (captured), and now also
refreshes safely per the fetch fix above.

## Entry point (`__main__.py`)

The plain command is **collage-free** — it never touches the manifest:

- `tui-taste` (no `-p`) → single-page default, **identical to today**: `./images`
  (or the positional `folder` arg), box text from `config.TEXT`. The manifest is
  not even read. This is the "free" default look.
- `tui-taste -p NAME` → multi-page: load the manifest, build
  `TuiTasteApp(collages=...)`, start on the collage named `NAME`.
- `-p` / `--page` is the flag (short `-p` primary, per the requested
  `tui-taste -p uncdax` UX). Manifest path: `--collages PATH`, default
  `./collages.json` (cwd-relative), consulted **only** when `-p` is present.
  Manifest discovery is therefore cwd-dependent by default; pass an absolute
  `--collages PATH` to run from anywhere.

**One unambiguous rule for `-p` failures (all fail loud, exit non-zero):**
when `-p NAME` is given, the manifest MUST load and MUST contain `NAME`.
Manifest missing → error. Manifest malformed (`load_collages` returns `[]`)
→ error. `NAME` not in the loaded collages → error. There is **no** single-page
fallback under `-p` — a typo or bad config fails at launch with a clear message,
never silently shows the default scene. (Single-page is reachable only by *not*
passing `-p`.)

- `--read` read-only flag composes unchanged with either mode.

## Error handling

- Manifest is read **only under `-p`**. So "absent/malformed manifest" has
  exactly one behavior, no contradiction:
  - No `-p` → manifest never read; single-page default (cannot fail on a bad
    manifest because it's never opened).
  - `-p NAME` → manifest must load and contain `NAME`, else **hard error exit**
    (see Entry point's one-rule block). No silent fallback under `-p`.
  - `load_collages` still logs a warning on a malformed manifest (useful when a
    user runs `-p` against a broken file), but the *launch decision* is the hard
    error above — the warning is diagnostic, not a fallback.
- A collage folder that doesn't exist / is empty → the existing `_scan` already
  returns `[]` on `OSError` and renders just the box. No special handling. (The
  loader guarantees `folder` is a non-empty `str`, so `_scan` never sees a
  `TypeError`.)
- `show_collage` unknown name → `False`, no mutation, no exception (it's a
  programmatic API; the caller decides what to do).

## Testing (`tests/test_collage.py`)

- `load_collages`: missing file → `[]`; malformed JSON → `[]`; not-a-list → `[]`;
  entry missing a key → `[]`; **non-string `name`/`folder` → `[]`**; empty
  string → `[]`; valid manifest → correct `Collage` list with folders resolved
  absolute relative to the manifest dir; duplicate names → first kept.
- `show_collage`: known name swaps `self.folder` + box text and returns `True`;
  unknown name returns `False` and leaves `self.folder`/text untouched.
- **Relayout box width after switch (regression for codex #1):** calling
  `Layout.relayout(w, h, box_width(new_text))` on a roomy terminal sets
  `layout.box.w == box_width(new_text)`, not `config.BOX_W`. Also assert the
  narrow→wide path: relayout at a narrow width then at a wide width still yields
  `box.w == box_width(new_text)` (proves the logical width, not a prior clamped
  rect width, drives it).
- **Fetch/enrich folder guard (codex #2/#3):** a completion callback given a
  captured folder different from the live `self.folder` does not call
  `action_refresh` (assert via a spy/flag); same folder → does refresh.
- Backward compat: `TuiTasteApp(folder=...)` with no `collages` behaves as today
  (box text == `config.TEXT`, folder == arg). Existing suite covers the
  single-page run; `tests/test_main.py:4` (`build_app([]).folder == "./images"`)
  stays green because the plain command never reads the manifest (see below).

`show_collage` tests run against an app instance without a live terminal where
possible (folder/text state is set before `action_refresh`'s size guard, which
no-ops when the canvas has no size — so the swap is observable without a render).

## Files touched

- `tui_taste/collage.py` — new: `Collage` + `load_collages`.
- `tui_taste/app.py` — `__init__` gains `collages`; new `show_collage`.
- `tui_taste/__main__.py` — load manifest, `-p`/`--page` + `--collages` flags;
  resolve/validate `-p NAME`, construct with `start=NAME`.
- `tests/test_collage.py` — new.

## Codex round 1 — finding #6 (cwd-dependent default)

Codex flagged that an auto-loaded default `./collages.json` would make
`build_app([])` cwd-dependent and could break `tests/test_main.py:4`. **Resolved
by the `-p` design:** the plain command is collage-free and never reads the
manifest; `collages.json` is consulted only when `-p NAME` is passed. So
`build_app([])` is unchanged and the backward-compat test stays green with no
cwd isolation needed.

## Deliberately skipped (YAGNI)

- Per-collage seed / cell-aspect.
- Manifest write/create API (the landing page will own collage creation).
- Navigation UI / keybinding to cycle collages.
- `box.txt` display-text override (name == box text for now).
