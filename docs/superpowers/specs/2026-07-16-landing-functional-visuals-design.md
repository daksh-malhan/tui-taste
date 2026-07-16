# Landing: functional visuals (full-screen fill)

2026-07-16 · approved by user in-session

## Problem

At full screen (~210×55) the landing deck has large dead zones: ~35 blank rows in
NAV between FLIGHT LOG and SECTOR SCAN, ~30 blank rows in SYSTEMS between telemetry
and the banner. Several instruments are random-number decor (PWR/SIG/THM gauges,
TRC waveform, SECTOR SCAN dots, hex dump), and FLIGHT LOG is empty until the user
types. DEEP FIELD is explicitly out of scope — it stays as-is.

## Goal

Every instrument except PWR shows real fleet data; empty panel space fills with
new functional readouts. Palette (mono paper-ivory), flight-deck framing, and all
responsive breakpoints unchanged.

## Data layer

`_fleet_stats(collages)` — module-level function in `landing.py`, returns a plain
dict. One pass per call: for each collective, `os.listdir` + `os.stat` supported
image files (mtime, size), and `json.load` its `links.json` if present. Derived
fields:

- `files`: list of (mtime, size, collective, uuid-stem), newest first
- `meta`: merged `{uuid: link-meta}` across collectives
- `monthly`: 12 ints, images acquired per calendar month ending now (mtime-based —
  acquisition time, NOT the artwork `date` field in links.json)
- `weekly`: 16 ints, same but per week
- `coverage`: fraction of images that have a links.json entry
- `recent30`: count of images acquired in the last 30 days
- `sizes`: {collective: total bytes}
- `authors`: Counter of `author` across meta
- `tags`: Counter of comma-split `tags` across meta
- `latest`: newest file tuple + its meta (or None)
- `recent`: last 30 acquisitions as (stem-or-author, collective, mtime) — enough
  to feed the tallest height-aware flight log; renderers slice what fits

Called from the `_refresh` path and initial compose only — never from the orbit
tick. Tens of files → cheap enough for the app thread (matches `_count_images`
precedent). Unreadable folder or malformed links.json → that collective
contributes nothing; never fatal.

## Panels

### NAV (left)

- Registry: unchanged.
- FLIGHT LOG: seeded with recent acquisitions, one per line:
  `› sarsanedas → uncdax · jan 13` (author from meta, else filename stem
  truncated). Session commands still append as today. Entry count is
  height-aware: grows to fill available panel rows (min 4) so tall screens fill.
- SECTOR SCAN → `[ ACQ TIMELINE ]`: 12-month bar chart from `monthly` — columns
  of `▁▂▃▄▅▆▇█` block glyphs (2–3 rows tall), month-initial ruler beneath.
  Hex dump removed (was fake).

### SYSTEMS (right)

- Gauges: PWR unchanged (flavor). SIG → `coverage` %. THM → `recent30` as a
  fraction of total. TRC → real 16-week sparkline from `weekly`.
- Dotted telemetry list (BODIES/OBJECTS/UPLINK/USER/ENTRY): unchanged.
- New blocks below, in priority order:
  1. `[ LAST DOWNLINK ]` — newest image: author · date · W×H · tags · collective
  2. `[ STORAGE ]` — per-collective MB with small bars scaled to max
  3. `[ TOP AUTHORS ]` — top 4 authors, dotted leaders + counts
  4. `[ TAG SCAN ]` — top 4 tags, dotted leaders + counts
- Height budget: blocks drop lowest-priority-first (TAG SCAN, then TOP AUTHORS,
  then STORAGE, then LAST DOWNLINK) when panel rows run out, computed from the
  screen height in the markup builder. Banner stays docked bottom.

### No-metadata case

Collective with no links.json: coverage counts it as unlinked; LAST DOWNLINK /
TOP AUTHORS / TAG SCAN render a dim `— no downlink data —` line when their source
Counter/meta is empty (blocks don't vanish).

## Out of scope

DEEP FIELD, BootScreen, command handling, breakpoints (MID/NARROW/SHORT values),
palette, banner, footer.

## Testing

- Unit: `_fleet_stats` aggregation against a tmp fixture tree (folders +
  links.json), markup builders for seeded flight log, timeline bars, gauge
  remap, block dropping at small heights, empty/no-metadata cases.
- Visual: pty driver render at 210×55 (fill check) and 120×35 (block-drop check).
