# Landing page — design (PRE-APPROVAL, for Codex review)

**Date:** 2026-06-27
**Status:** draft, under review
**Builds on:** `2026-06-27-multi-page-collage-design.md` (the deferred landing/nav UI it named).

## Goal

`tui-taste` (no args) opens a retro-gaming **landing page** instead of building a
collage directly. Landing lets the user start a NEW collage, LOAD an existing one,
or view HELP. `-p NAME` keeps opening NAME directly (no landing).

## Behavior / entry point (`__main__.py`)

- `tui-taste` (no `-p`) → **landing mode**: load `collages.json` (missing/malformed
  → empty list, landing still works), construct app with `start_on_landing=True`.
- `tui-taste -p NAME` → unchanged: validate NAME against manifest, open directly,
  no landing.
- **Breaking:** plain command no longer builds the `./images` single-page scene.
  `tests/test_main.py` (`build_app([]).folder == "./images"`) updated to assert
  `build_app([]).start_on_landing is True` instead. Intentional per user request.

### CLI contract in landing mode (codex #6, #5)
- `--collages PATH` (default `./collages.json`) is now read in **both** modes. In
  landing mode the manifest is loaded for the LOAD list, and **the resolved manifest
  path is stored on the app** (`self.manifest_path`) and passed to `LandingScreen`
  so NEW's `add_collage` writes to the same file the app read.
- Positional `folder` arg: in landing mode it is **the default folder a brand-new
  collage's images live under is unaffected by it** — `folder` is ignored in landing
  mode (it only matters for the legacy single-page `-p`-less... no: there is no more
  `-p`-less single-page). Decision: **drop the positional `folder` arg's single-page
  meaning**; keep it parsed but ignored in landing mode (a later flag could repurpose
  it). Documented so the change is explicit, not silent.
- `--read` composes: in landing mode it disables `w` for any collage later opened
  (passed through to the app as today) and disables NEW (read-only ⇒ no manifest
  writes). LOAD/HELP still work.

## App wiring (`app.py`)

- `__init__` gains `start_on_landing: bool = False` and `manifest_path: str | None`.
- `on_mount` (codex #1, #2): if `start_on_landing`, push `LandingScreen` and **return
  early before any folder-dependent work** — do NOT call `_ensure_scene` and do NOT
  call `_enrich_links(self.folder)`. The wave/tick interval can still start (cheap,
  harmless). Both scene build and enrichment wait until a collage is selected.
- `on_resize` (codex #1): add an explicit guard **before** the `layout is None`
  branch — if `start_on_landing`, return without `_ensure_scene`. Otherwise a resize
  under the landing screen would build a scene prematurely.
- **Suppress global `r`/`w` actions while in landing (codex r2 #3):** `action_refresh`
  (`r`) and `action_add_link` (`w`) are app-level bindings that touch `self.folder`
  before a collage is chosen. Both must early-return when `start_on_landing` is True
  (the landing screen is up; no folder is selected). `action_refresh` already no-ops
  without a canvas size, but add the explicit `start_on_landing` guard so a sized
  terminal can't build a scene behind the landing screen via `r`; `action_add_link`
  guards on `start_on_landing` in addition to `read_only`. (Textual routes unhandled
  keys from the focused screen to app bindings, so these fire even while LandingScreen
  is on top.)
- New `register_collage(c: Collage)`: append to `self.collages` if name not present
  (idempotent on existing name), so a freshly-created collage is findable by
  `show_collage`.
- `show_collage(name)` success semantics (codex #3) — revise the existing method:
  - Unknown name → return `False`, mutate nothing (unchanged).
  - Known name → **clear `start_on_landing` first**, set folder/idx, build.
  - Idempotent no-rebuild short-circuit (`idx == _collage_idx`) is allowed **only
    when `self.layout is not None`**. When `layout is None` (first selection from
    landing), the current/first collage MUST still build. The existing condition
    `idx == self._collage_idx and self.layout is not None` already encodes the
    layout check — the new requirement is clearing `start_on_landing` on every
    successful return, including the idempotent one.
  - Caller (`LandingScreen`) pops the landing screen after it returns `True`.

## Landing screen (`tui_taste/landing.py`, new)

`LandingScreen(Screen)` — two-column layout:

- **Left half**: "TASTE" in ANSI Shadow ASCII (hardcoded multi-line string constant,
  no figlet dependency — 5 fixed letters). Static accent color (not the rippling
  wave). Below it: a row of 3 clickable mini ASCII logos (instagram, github, cosmos)
  and a NEW / LOAD / HELP menu.
- **Right half**: the newest screenshot rendered as full-color ASCII via the existing
  `convert()` pipeline (FileId + w,h + console color_system). Sized to the right
  column. **Screenshot worker race (codex #4):** the convert runs in a worker; tag it
  with a screen-local generation int bumped on each landing resize. On completion,
  apply the result **only if** (a) the screen is still mounted and (b) the result's
  generation matches the current one — mirrors the app's `_gen` pattern
  (`app.py:280/317`). A stale-size or post-pop result is dropped.
- **Screenshot asset (codex #7):** the source is `Screenshot 2026-06-27 at
  08.42.55.png`. It lives at the repo root today; copy it into the package as
  `tui_taste/assets/landing.png` and reference it via `importlib.resources` /
  `Path(__file__).parent` so it ships in the wheel (add `assets/*` to
  `[tool.hatch.build.targets.wheel]` include). If the asset is missing at runtime →
  render a placeholder box ("screenshot unavailable") on the right, no crash.

### Social logos
Three hand-drawn small ASCII-art logos, each carrying an OSC 8 hyperlink via Rich
`Style(link=url)` so the terminal opens it on click — the **same OSC 8 mechanism the
canvas uses to make scraped blobs clickable** (`Canvas._blob_layer`, `app.py:95`).
(Note: `card.py` instead opens links with `webbrowser.open` on `o`/Enter — a
different mechanism; the precedent cited here is the canvas blob link, not the card.)
A `webbrowser.open` on-click fallback is acceptable if OSC 8 click support is a
concern. URLs:
- instagram → https://www.instagram.com/daksh._.malhan/
- github → https://github.com/daksh-malhan
- cosmos → https://www.cosmos.so/uncdax

### Menu actions
- **NEW**: first, if `app.read_only` → NEW is disabled entirely (button hidden /
  action no-ops with a notify "read-only mode"); never reached (codex r2 #2).
  Otherwise Input prompts for a name. On submit, in this **fixed order** (codex r2 #1):
  1. Reject blank / duplicate name (name already in `app.collages`) → notify, stay.
  2. **Create the folder** `./collages_data/<name>/` (relative to manifest dir),
     `makedirs(exist_ok=True)`. Failure (permission) → notify, **abort — no manifest
     write** (this is the single ordering contract: folder before manifest, so a
     manifest entry never points at a dir that failed to create).
  3. `add_collage(app.manifest_path, name, "collages_data/<name>")`. On `"malformed"`
     → notify and abort (the just-created empty dir is harmless/orphaned — acceptable,
     no manifest ref to it). On `False` (race dup) → notify, stay.
  4. On `True`: `app.register_collage(Collage(name, abs_folder))`.
  5. `app.show_collage(name)`; on True, pop the landing screen.
  User then adds images with the existing `w` (cosmos-link fetch) flow.
- **LOAD**: list current manifest collage names (a Textual selection list / buttons).
  Pick → `app.show_collage(name)` → pop landing. Empty manifest → message
  "no collages yet — press NEW".
- **HELP**: overlay (ModalScreen) with the keybind table:
  `q` / `Ctrl-C` quit · `r` rescan folder · `w` add cosmos link · click image →
  info card · `esc` cancel input. Plus landing keys (NEW/LOAD/HELP). Dismiss with esc.

## Manifest writer (`collage.py`)

`collage.py` is read-only today. Add:

```python
def add_collage(path: str, name: str, folder: str) -> str | bool:
    """Append {name, folder} to the manifest at `path`.
    Returns True on success; False on blank/duplicate name (no write); the string
    "malformed" if the existing file is present but not a valid manifest array
    (no write — caller must not clobber unknown data)."""
```

- **Missing file** → create it with `[{name, folder}]`.
- **Present + valid array** → append if name not already present.
- **Present + malformed** (codex #7) → do **not** overwrite. Return `"malformed"`;
  the LandingScreen notifies the user ("collages.json is malformed — fix or remove
  it before creating a collage") and aborts NEW. Missing-file creation and
  malformed-recovery are thus distinct: create only when truly absent.
- Reject blank name/folder or duplicate name → return `False`.
- Write back atomically (temp file + `os.replace`) so a crash can't corrupt the
  manifest.
- Folder string stored relative to the manifest dir (matches `load_collages`
  resolution), so the manifest stays portable.

## Concurrency / state

- Picking a collage from landing goes through existing `show_collage` →
  `set_box_text` → `action_refresh` → `_build_scene` (`_gen` bump, reveal/arrow
  timer reset). No new async path. The capture-before-dispatch rule from the
  multi-page design is unchanged.
- Landing performs no background work except the one-shot screenshot `convert()`.
  Guard it with a screen-local generation token (codex #4): bump on each landing
  resize, drop any result whose generation is stale or whose screen is unmounted.
- In landing mode the app skips `_enrich_links` entirely until `show_collage` runs
  (codex #2), so no worker touches a folder before a collage is chosen.

## Error handling

- Missing/malformed manifest in landing mode → empty LOAD list, no crash.
- Screenshot file missing → render a placeholder box on the right, do not crash.
- NEW with blank/duplicate name → notify, no write, stay on landing.
- Folder creation failure (permission) → notify, abort before any manifest write
  (folder-first ordering — see NEW step 2).
- `add_collage` write failure / malformed → notify, collage not registered.

## Testing

- `add_collage`: appends to existing manifest; creates file when absent; rejects
  duplicate name (no write); rejects blank; atomic replace leaves valid JSON.
- `register_collage`: adds new name; idempotent on existing name.
- `start_on_landing`: app constructed with it does not build a scene on mount **or
  resize** (layout stays None until `show_collage`) and does not start `_enrich_links`;
  `show_collage` clears the flag and builds even when `idx == _collage_idx` and
  `layout is None`.
- `add_collage` malformed: a present-but-malformed manifest returns `"malformed"` and
  leaves the file byte-for-byte unchanged.
- Landing-mode action guards (codex r2 #3): with `start_on_landing` True, calling
  `action_refresh` does not build a layout and `action_add_link` does not show the
  input; after a `show_collage`, both work again.
- NEW read-only guard (codex r2 #2): NEW with `read_only` True writes no manifest and
  creates no folder.
- NEW ordering (codex r2 #1): folder-create failure leaves the manifest unwritten;
  successful folder + write registers and shows.
- `__main__`: plain `build_app([])` → `start_on_landing=True`; `-p NAME` unchanged
  (no landing, opens NAME).
- Landing menu: NEW happy path writes manifest + folder + registers + shows;
  duplicate name path writes nothing.

## Files touched

- `tui_taste/landing.py` — new: `LandingScreen`, ASCII art constants, menu/help,
  screenshot worker with gen token.
- `tui_taste/assets/landing.png` — new: the screenshot, copied into the package.
- `tui_taste/collage.py` — add `add_collage` writer (missing-create vs malformed).
- `tui_taste/app.py` — `start_on_landing` + `manifest_path`, deferred build/enrich,
  `on_resize` guard, `register_collage`, `show_collage` flag-clear, push
  `LandingScreen` on mount.
- `tui_taste/__main__.py` — plain command → landing mode; load manifest in both
  modes; pass `manifest_path`; `-p` unchanged.
- `pyproject.toml` — include `tui_taste/assets/*` in the wheel.
- `tests/test_landing.py` — new. `tests/test_collage.py` — writer tests.
  `tests/test_main.py` — updated backward-compat assertion.

## Deliberately skipped (YAGNI)

- Delete/rename collage from landing (NEW + LOAD only for now).
- NEW pointing at an existing folder (empty + cosmos-link flow only, per user choice).
- Animated/rippling TASTE art (static accent color).
- Per-collage seed / cell-aspect.
