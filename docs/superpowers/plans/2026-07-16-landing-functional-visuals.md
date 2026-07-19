# Landing Functional Visuals Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the landing deck's random-number decor with real fleet data and fill the
full-screen dead zones with functional readouts (spec:
`docs/superpowers/specs/2026-07-16-landing-functional-visuals-design.md`).

**Architecture:** One module-level `_fleet_stats(collages)` pass in `tui_taste/landing.py`
feeds a set of pure module-level line-builder functions (`_timeline_lines`, `_log_entries`,
`_downlink_lines`, `_storage_lines`, `_leader_lines`, `_spark`). `LandingScreen` caches the
stats dict (recomputed on `_refresh`, reused on resize) and its markup methods consume the
builders. No new files, no new dependencies, DEEP FIELD untouched.

**Tech Stack:** Python ≥3.11, Textual, Rich markup, pytest (`asyncio_mode=auto`), ruff
(line-length 100).

## Global Constraints

- Palette constants (VOID/PRIME/DATA/BRIGHT/PALE/DIM/FAINT/RED/CHIP) unchanged — mono paper-ivory only.
- DEEP FIELD (`_orbit_field`, `_Starfield`), BootScreen, command dispatch, breakpoints (MID=96/NARROW=68/SHORT=26) unchanged.
- Timeline/log/gauges derive from file **mtime** (acquisition time), never the links.json `date` field.
- Unreadable folder or malformed links.json contributes nothing; never fatal.
- User-sourced strings (author, tags, collective names) go through `rich.markup.escape` — truncate FIRST, then escape (`escape(str(x)[:N])`), so a trailing `\` from escape is never cut in half.
- `_fleet_stats` is called only from the `_refresh` path / first render — never from the orbit tick.
- ruff line-length 100; run `ruff check .` before each commit.

---

### Task 1: `_fleet_stats` data pass

**Files:**
- Modify: `tui_taste/landing.py` (imports + new module function after `_count_images`)
- Test: `tests/test_landing_visuals.py` (new)

**Interfaces:**
- Consumes: `Collage` (has `.name`, `.folder`), `SUPPORTED_EXTS` from `tui_taste.config`.
- Produces: `_fleet_stats(collages: list[Collage]) -> dict` with keys:
  `files` (list of `(mtime: float, size: int, collective: str, stem: str)`, newest first),
  `meta` (`{stem: dict}` merged links.json), `monthly` (12 ints, index 11 = current calendar
  month), `weekly` (16 ints, index 15 = current 7-day bucket), `coverage` (float 0..1),
  `recent30` (int), `sizes` (`{collective: bytes}` — collectives whose folder listed OK only),
  `authors` (`Counter`), `tags` (`Counter`, lowercased comma-split), `latest`
  (`{mtime, size, collective, stem, meta: dict|None}` or `None`), `recent`
  (up to 30 of `(author-or-stem8, collective, mtime)`, newest first).

- [ ] **Step 1: Write the failing tests**

Create `tests/test_landing_visuals.py`:

```python
"""Landing functional visuals: fleet stats pass + pure line builders."""

import json
import os
import time
from collections import Counter

from tui_taste import landing as L
from tui_taste.collage import Collage


def make_fleet(tmp_path):
    """Two collectives: alpha has 3 images (2 with links.json meta, one 400 days
    old — outside every window), beta has 1 unlinked recent image."""
    a = tmp_path / "alpha"
    b = tmp_path / "beta"
    a.mkdir()
    b.mkdir()
    now = time.time()
    for i, (stem, age_days) in enumerate([("u1", 1), ("u2", 40), ("u3", 400)]):
        p = a / f"{stem}.png"
        p.write_bytes(b"x" * (1000 * (i + 1)))
        os.utime(p, (now - age_days * 86400,) * 2)
    (a / "links.json").write_text(json.dumps({
        "u1": {"author": "zed", "tags": "mono, grid", "w": 10, "h": 20},
        "u2": {"author": "zed", "tags": "mono"},
    }))
    p = b / "u9.png"
    p.write_bytes(b"x" * 500)
    os.utime(p, (now - 2 * 86400,) * 2)
    return [Collage("alpha", str(a)), Collage("beta", str(b))]


def test_fleet_stats_aggregates(tmp_path):
    stats = L._fleet_stats(make_fleet(tmp_path))
    assert len(stats["files"]) == 4
    assert stats["files"][0][3] == "u1"            # newest first (1 day old)
    assert stats["coverage"] == 0.5                 # 2 of 4 linked
    assert stats["recent30"] == 2                   # 1d + 2d
    assert stats["authors"]["zed"] == 2
    assert stats["tags"]["mono"] == 2 and stats["tags"]["grid"] == 1
    assert stats["sizes"]["alpha"] == 6000 and stats["sizes"]["beta"] == 500
    assert stats["latest"]["meta"]["author"] == "zed"
    assert stats["recent"][0][0] == "zed"           # author over stem when linked
    assert stats["recent"][1][0] == "u9"            # unlinked falls back to stem
    assert sum(stats["monthly"]) == 3               # 400-day file outside 12 mo
    assert stats["weekly"][15] == 2                 # 1d + 2d land in current week
    assert sum(stats["weekly"]) == 3                # 40d in window (wk 5), 400d out


def test_fleet_stats_survives_bad_folder_and_json(tmp_path):
    a = tmp_path / "a"
    a.mkdir()
    (a / "u.png").write_bytes(b"x")
    (a / "links.json").write_text("{nope")           # malformed
    cols = [Collage("a", str(a)), Collage("gone", str(tmp_path / "missing"))]
    stats = L._fleet_stats(cols)
    assert len(stats["files"]) == 1
    assert stats["coverage"] == 0.0 and stats["meta"] == {}
    assert stats["sizes"] == {"a": 1} and "gone" not in stats["sizes"]


def test_fleet_stats_empty():
    stats = L._fleet_stats([])
    assert stats["files"] == [] and stats["latest"] is None
    assert stats["coverage"] == 0.0 and stats["recent"] == []
    assert stats["monthly"] == [0] * 12 and stats["weekly"] == [0] * 16
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_landing_visuals.py -q`
Expected: FAIL / ERROR with `AttributeError: module 'tui_taste.landing' has no attribute '_fleet_stats'`

- [ ] **Step 3: Implement `_fleet_stats`**

In `tui_taste/landing.py`, extend the stdlib imports (keep alphabetical):

```python
import json
import math
import os
import random
import re
import time
import webbrowser
from collections import Counter
from datetime import date
```

and add `from rich.markup import escape` next to the other rich imports.

Insert after `_count_images` (around line 140):

```python
def _fleet_stats(collages: list[Collage]) -> dict:
    """One pass over every collective: image mtimes/sizes plus merged links.json.
    Everything time-based derives from mtime — when the image was ACQUIRED — not
    the artwork date scraped into links.json. Unreadable folders / malformed json
    contribute nothing; never fatal (matches `_count_images`)."""
    now = time.time()
    today = date.today()
    cur_month = today.year * 12 + today.month
    files: list[tuple[float, int, str, str]] = []  # (mtime, size, collective, stem)
    meta: dict[str, dict] = {}
    sizes: dict[str, int] = {}
    for col in collages:
        try:
            names = os.listdir(col.folder)
        except OSError:
            continue
        total = 0
        for fname in names:
            stem, ext = os.path.splitext(fname)
            if ext.lower() not in SUPPORTED_EXTS:
                continue
            try:
                st = os.stat(os.path.join(col.folder, fname))
            except OSError:
                continue
            files.append((st.st_mtime, st.st_size, col.name, stem))
            total += st.st_size
        sizes[col.name] = total
        try:
            with open(os.path.join(col.folder, "links.json"), encoding="utf-8") as fh:
                data = json.load(fh)
            if isinstance(data, dict):
                meta.update({k: v for k, v in data.items() if isinstance(v, dict)})
        except (OSError, ValueError):
            pass
    files.sort(reverse=True)

    monthly, weekly, recent30 = [0] * 12, [0] * 16, 0
    for mtime, _, _, _ in files:
        m_idx = cur_month - (date.fromtimestamp(mtime).year * 12
                             + date.fromtimestamp(mtime).month)
        if 0 <= m_idx < 12:
            monthly[11 - m_idx] += 1
        w_idx = int((now - mtime) // (7 * 86400))
        if 0 <= w_idx < 16:
            weekly[15 - w_idx] += 1
        if now - mtime <= 30 * 86400:
            recent30 += 1

    authors: Counter[str] = Counter()
    tags: Counter[str] = Counter()
    linked = 0
    for _, _, _, stem in files:
        m = meta.get(stem)
        if not m:
            continue
        linked += 1
        if m.get("author"):
            authors[str(m["author"])] += 1
        for t in str(m.get("tags", "")).split(","):
            if t := t.strip().lower():
                tags[t] += 1

    latest = None
    if files:
        mt, size, coll, stem = files[0]
        latest = {"mtime": mt, "size": size, "collective": coll, "stem": stem,
                  "meta": meta.get(stem)}
    recent = [((meta.get(stem) or {}).get("author") or stem[:8], coll, mt)
              for mt, _, coll, stem in files[:30]]
    return {"files": files, "meta": meta, "monthly": monthly, "weekly": weekly,
            "coverage": linked / len(files) if files else 0.0,
            "recent30": recent30, "sizes": sizes, "authors": authors,
            "tags": tags, "latest": latest, "recent": recent}
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_landing_visuals.py -q`
Expected: 3 passed

- [ ] **Step 5: Lint + commit**

```bash
ruff check .
git add tui_taste/landing.py tests/test_landing_visuals.py
git commit -m "feat(landing): _fleet_stats one-pass fleet data aggregation"
```

---

### Task 2: pure line builders

**Files:**
- Modify: `tui_taste/landing.py` (new module functions after `_fleet_stats`)
- Test: `tests/test_landing_visuals.py` (append)

**Interfaces:**
- Consumes: `_fleet_stats` dict fields; palette constants.
- Produces (all return Rich-markup strings; builders return `list[str]` lines):
  - `_sect(title: str) -> str` — `──[ TITLE ]──` section header (matches existing FLIGHT LOG header style)
  - `_fmt_size(b: int) -> str` — `2.0M` / `512K` / `17B`
  - `_spark(weekly: list[int]) -> str` — 16-char `▁..█` sparkline, never blank
  - `_timeline_lines(monthly: list[int], month: int) -> list[str]` — 5 lines: header, two bar rows (16 levels via stacked eighth-blocks), month-initial ruler (current month = last column), total
  - `_log_entries(recent, history: list[str], rows: int) -> list[str]` — acquisitions oldest-first then session commands, trimmed to last `rows`
  - `_downlink_lines(latest: dict | None) -> list[str]`
  - `_storage_lines(sizes: dict[str, int]) -> list[str]` — top 5 by bytes
  - `_leader_lines(title: str, counter: Counter) -> list[str]` — top 4 with dotted leaders (shared by TOP AUTHORS / TAG SCAN)

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_landing_visuals.py`:

```python
def test_timeline_lines():
    lines = L._timeline_lines([0] * 11 + [4], month=7)
    assert len(lines) == 5 and "ACQ TIMELINE" in lines[0]
    assert lines[1].count("█") == 1 and lines[2].count("█") == 1  # max = full 2-row bar
    assert lines[3].rstrip().endswith("J[/]")       # July initial under current bucket
    assert "4 acq" in lines[4]
    ones = L._timeline_lines([1] * 12, month=1)
    assert "█" in ones[2] and " " not in ones[2].split("]")[1][:1]  # nonzero visible


def test_spark_and_fmt_size():
    assert L._spark([0] * 16) == "▁" * 16            # zeros render, never blank
    s = L._spark([0] * 15 + [5])
    assert len(s) == 16 and s[-1] == "█"
    assert L._fmt_size(2 * 1048576) == "2.0M"
    assert L._fmt_size(2048) == "2K"
    assert L._fmt_size(17) == "17B"


def test_log_entries():
    recent = [("zed", "alpha", 1e9), ("stem1234", "beta", 1e9 - 86400)]
    out = L._log_entries(recent, ["ls"], rows=10)
    assert len(out) == 3
    assert "ls" in out[-1]                           # commands always last
    assert "zed" in out[-2] and "alpha" in out[-2]   # newest acq just above
    assert "stem1234"[:8] in out[0]
    assert L._log_entries([], [], rows=5) == [f"[{L.DIM}]— nothing logged —[/]"]
    out3 = L._log_entries(recent, ["a", "b", "c"], rows=2)
    assert len(out3) == 2 and "c" in out3[-1]        # commands survive the trim


def test_downlink_storage_leaders():
    assert "no downlink data" in L._downlink_lines(None)[1]
    assert "no downlink data" in L._downlink_lines(
        {"mtime": 0, "size": 1, "collective": "a", "stem": "s", "meta": None})[1]
    d = L._downlink_lines({"mtime": 0, "size": 2048, "collective": "alpha",
                           "stem": "u1", "meta": {"author": "zed", "w": 5, "h": 6,
                                                  "tags": "mono"}})
    assert any("zed" in ln for ln in d) and any("5×6" in ln for ln in d)
    assert any("mono" in ln for ln in d) and any("alpha" in ln for ln in d)

    s = L._storage_lines({"alpha": 2 * 1048576, "beta": 500})
    assert "STORAGE" in s[0] and "alpha" in s[1] and "2.0M" in s[1]  # sorted desc
    assert "beta" in s[2] and "500B" in s[2]
    assert "empty manifest" in L._storage_lines({})[1]

    aa = L._leader_lines("TOP AUTHORS", Counter(zed=3, kay=1))
    assert "TOP AUTHORS" in aa[0] and "zed" in aa[1] and "3" in aa[1]
    assert "no downlink data" in L._leader_lines("TAG SCAN", Counter())[1]


def test_builders_escape_markup(tmp_path):
    # a '[' in user data must not leak as live Rich markup
    hostile = Counter({"[red]x": 1})
    line = L._leader_lines("TAG SCAN", hostile)[1]
    assert "[red]" not in line.replace("\\[red]", "")
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_landing_visuals.py -q`
Expected: new tests FAIL with `AttributeError` (`_timeline_lines` etc. missing); Task-1 tests still pass.

- [ ] **Step 3: Implement the builders**

In `tui_taste/landing.py`, right after `_fleet_stats`:

```python
_BARS = " ▁▂▃▄▅▆▇█"  # eighth-block ramp; index 0 is blank


def _sect(title: str) -> str:
    """`──[ TITLE ]── ‹` section header — same shape as the FLIGHT LOG band."""
    return f"[{DIM}]──[/][{PRIME}]\\[ {title} ][/][{DIM}]──[/] [{PRIME}]‹[/]"


def _fmt_size(b: int) -> str:
    if b >= 1 << 20:
        return f"{b / (1 << 20):.1f}M"
    if b >= 1 << 10:
        return f"{b // (1 << 10)}K"
    return f"{b}B"


def _spark(weekly: list[int]) -> str:
    """16-week activity sparkline; zero weeks still show a baseline ▁."""
    mx = max(weekly) or 1
    return "".join(_BARS[1 + round(7 * v / mx)] for v in weekly)


def _timeline_lines(monthly: list[int], month: int) -> list[str]:
    """12-month acquisition bar chart: two stacked rows of eighth-blocks
    (16 levels) over a month-initial ruler. `month` is the current calendar
    month 1-12 and lands in the rightmost column."""
    mx = max(monthly) or 1
    top = bot = ""
    for v in monthly:
        lvl = max(1, round(16 * v / mx)) if v else 0  # nonzero is always visible
        bot += _BARS[min(8, lvl)] + " "
        top += _BARS[max(0, lvl - 8)] + " "
    ruler = " ".join("JFMAMJJASOND"[(month + i - 13) % 12] for i in range(1, 13))
    return [_sect("ACQ TIMELINE"),
            f"[{DATA}]{top.rstrip()}[/]",
            f"[{PRIME}]{bot.rstrip()}[/]",
            f"[{DIM}]{ruler}[/]",
            f"[{FAINT}]12 mo · {sum(monthly)} acq[/]"]


def _log_entries(recent: list[tuple[str, str, float]], history: list[str],
                 rows: int) -> list[str]:
    """Flight-log body: real acquisitions oldest-first, then session commands,
    trimmed to the last `rows` so commands always survive the cut."""
    entries = [f"[{DATA}]›[/] [{DIM}]{escape(str(who)[:10])} → {escape(coll[:8])} · "
               f"{time.strftime('%b %d', time.localtime(mt)).lower()}[/]"
               for who, coll, mt in reversed(recent)]
    entries += [f"[{DATA}]›[/] [{DIM}]{escape(h[:24])}[/]" for h in history]
    return entries[-rows:] or [f"[{DIM}]— nothing logged —[/]"]


def _downlink_lines(latest: dict | None) -> list[str]:
    """LAST DOWNLINK: the newest image's scraped metadata."""
    lines = [_sect("LAST DOWNLINK")]
    if not latest or not latest["meta"]:
        lines.append(f"[{DIM}]— no downlink data —[/]")
        return lines
    m = latest["meta"]
    who = escape(str(m.get("author") or latest["stem"])[:18])
    when = time.strftime("%b %d", time.localtime(latest["mtime"])).lower()
    lines.append(f"[{DATA}]{who}[/] [{DIM}]· {when}[/]")
    dims = f"{m['w']}×{m['h']} · " if m.get("w") and m.get("h") else ""
    lines.append(f"[{DIM}]{dims}{_fmt_size(latest['size'])}[/]")
    if m.get("tags"):
        lines.append(f"[{FAINT}]{escape(str(m['tags'])[:24])}[/]")
    lines.append(f"[{DIM}]→[/] [{DATA}]{escape(latest['collective'][:20])}[/]")
    return lines


def _storage_lines(sizes: dict[str, int]) -> list[str]:
    """STORAGE: disk use per collective, top 5, bars scaled to the largest."""
    lines = [_sect("STORAGE")]
    if not sizes:
        lines.append(f"[{DIM}]— empty manifest —[/]")
        return lines
    ranked = sorted(sizes.items(), key=lambda kv: -kv[1])[:5]
    mx = max(b for _, b in ranked) or 1
    for name, b in ranked:
        fill = round(6 * b / mx)
        bar = f"[{PRIME}]{'█' * fill}[/][{FAINT}]{'░' * (6 - fill)}[/]"
        lines.append(f"[{DATA}]{escape(f'{name[:9]:<9}')}[/] {bar} [{DATA}]{_fmt_size(b)}[/]")
    return lines


def _leader_lines(title: str, counter: Counter) -> list[str]:
    """Dotted leaderboard (TOP AUTHORS / TAG SCAN): top 4 with counts."""
    lines = [_sect(title)]
    if not counter:
        lines.append(f"[{DIM}]— no downlink data —[/]")
        return lines
    for name, n in counter.most_common(4):
        label = escape(str(name)[:16])
        dots = "·" * max(2, 20 - len(label) - len(str(n)))
        lines.append(f"[{PRIME}]▸[/] [{DATA}]{label}[/] [{DIM}]{dots}[/] [{DATA}]{n}[/]")
    return lines
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_landing_visuals.py -q`
Expected: all passed

- [ ] **Step 5: Lint + commit**

```bash
ruff check .
git add tui_taste/landing.py tests/test_landing_visuals.py
git commit -m "feat(landing): pure line builders for timeline, log, downlink, storage, leaders"
```

---

### Task 3: wire NAV — seeded flight log + ACQ TIMELINE, stats caching

**Files:**
- Modify: `tui_taste/landing.py` (`LandingScreen.__init__`, `compose`, `_fit`, `_refresh`, `_nav_markup`; delete `_scan_markup`, add `_deco_markup` + `_fleet`)
- Test: `tests/test_landing_visuals.py` (append)

**Interfaces:**
- Consumes: `_fleet_stats`, `_sect`, `_timeline_lines`, `_log_entries` (Tasks 1–2).
- Produces: `LandingScreen._fleet() -> dict` (cached stats; invalidated by `_refresh`),
  `LandingScreen._deco_markup() -> str` (the `#navdeco` timeline). Task 4 relies on both.

- [ ] **Step 1: Write the failing test**

Append to `tests/test_landing_visuals.py`:

```python
async def test_nav_seeded_log_and_timeline(tmp_path):
    from tui_taste.app import TuiTasteApp
    cols = make_fleet(tmp_path)
    app = TuiTasteApp(collages=cols, start_on_landing=True,
                      manifest_path=str(tmp_path / "m.json"), seed=0)
    async with app.run_test(size=(120, 50)) as pilot:
        ls = app.screen
        nav = ls._nav_markup()
        assert "FLIGHT LOG" in nav
        assert "nothing logged" not in nav          # seeded from real acquisitions
        assert "zed" in nav                          # author from links.json
        assert "→ alpha" in nav
        deco = ls._deco_markup()
        assert "ACQ TIMELINE" in deco and "acq" in deco
        assert "SECTOR SCAN" not in deco
        ls._run("ls")                                # command appends after seeds
        nav = ls._nav_markup()
        assert nav.rstrip().splitlines()[-1].find("ls") != -1
        await pilot.press("escape")
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_landing_visuals.py::test_nav_seeded_log_and_timeline -q`
Expected: FAIL — `AttributeError: 'LandingScreen' object has no attribute '_deco_markup'`
(or "nothing logged" assertion, depending on order).

- [ ] **Step 3: Implement**

In `LandingScreen.__init__`, replace the `self._gauges = [...]` block with:

```python
        # PWR stays cosmetic flavor (the bus never browns out); SIG/THM/TRC are
        # computed from real fleet stats in _systems_markup.
        self._pwr = rng.uniform(0.78, 0.96)
        self._stats: dict | None = None  # _fleet_stats cache; _refresh invalidates
```

Add next to `_refresh`:

```python
    def _fleet(self) -> dict:
        if self._stats is None:
            self._stats = _fleet_stats(self.app.collages)
        return self._stats
```

Replace `_refresh` with:

```python
    def _refresh(self) -> None:
        self._stats = _fleet_stats(self.app.collages)
        self.query_one("#topband", Static).update(self._topband_markup())
        self.query_one("#nav", Static).update(self._nav_markup())
        self.query_one("#navdeco", Static).update(self._deco_markup())
        self.query_one("#sysdata", Static).update(self._systems_markup())
        self._render_flair()
```

In `_fit`, after the `#footchips` update, add (re-render height-aware panels from the
cached stats — no disk pass on resize):

```python
        self.query_one("#nav", Static).update(self._nav_markup())
        self.query_one("#sysdata", Static).update(self._systems_markup())
```

Replace the FLIGHT LOG tail of `_nav_markup` (everything from `lines.append("")` down)
with:

```python
        lines.append("")
        lines.append(_sect("FLIGHT LOG"))
        # height-aware body: screen rows minus registry rows and fixed chrome
        # (top band + panel borders + timeline deco + command bay + footer ≈ 15)
        rows = max(4, min(30, self.size.height - len(cols) - 15))
        lines += _log_entries(self._fleet()["recent"], self.history, rows)
        return "\n".join(lines)
```

Delete `_scan_markup` entirely; add in its place:

```python
    def _deco_markup(self) -> str:
        """Dead-space filler under the registry, now a real instrument: the
        12-month acquisition timeline."""
        return "\n".join(_timeline_lines(self._fleet()["monthly"], date.today().month))
```

In `compose`, change the navdeco line to `yield Static(self._deco_markup(), id="navdeco")`.

Also update the existing FLIGHT LOG header literal in `_nav_markup` — it is replaced by
`_sect("FLIGHT LOG")` above (same rendered output; keeps one source of truth).

- [ ] **Step 4: Run tests**

Run: `pytest tests/test_landing_visuals.py tests/test_collage.py -q`
Expected: all pass (test_collage exercises `_run`/`_refresh` on tmp folders — now also
walks `_fleet_stats`).

- [ ] **Step 5: Lint + commit**

```bash
ruff check .
git add tui_taste/landing.py tests/test_landing_visuals.py
git commit -m "feat(landing): seeded height-aware flight log + real ACQ TIMELINE replaces sector scan"
```

---

### Task 4: wire SYSTEMS — real gauges + data blocks with height budget

**Files:**
- Modify: `tui_taste/landing.py` (`_systems_markup`)
- Test: `tests/test_landing_visuals.py` (append)

**Interfaces:**
- Consumes: `self._fleet()`, `self._pwr` (Task 3), builders (Task 2).
- Produces: final `_systems_markup` — no one downstream consumes it beyond the widget.

- [ ] **Step 1: Write the failing test**

Append to `tests/test_landing_visuals.py`:

```python
async def test_systems_real_gauges_and_block_budget(tmp_path):
    from tui_taste.app import TuiTasteApp
    cols = make_fleet(tmp_path)

    app = TuiTasteApp(collages=cols, start_on_landing=True,
                      manifest_path=str(tmp_path / "m.json"), seed=0)
    async with app.run_test(size=(120, 60)) as pilot:
        text = app.screen._systems_markup()
        assert "50%" in text                          # SIG = coverage 2/4
        assert "2/30d" in text                        # THM value
        for block in ("LAST DOWNLINK", "STORAGE", "TOP AUTHORS", "TAG SCAN"):
            assert block in text                      # tall screen: all blocks fit
        assert "zed" in text and "alpha" in text
        await pilot.press("escape")

    app2 = TuiTasteApp(collages=cols, start_on_landing=True,
                       manifest_path=str(tmp_path / "m.json"), seed=0)
    async with app2.run_test(size=(120, 45)) as pilot:
        text = app2.screen._systems_markup()
        assert "LAST DOWNLINK" in text                # highest priority survives
        assert "TAG SCAN" not in text                 # lowest priority dropped
        await pilot.press("escape")
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_landing_visuals.py::test_systems_real_gauges_and_block_budget -q`
Expected: FAIL — old `_systems_markup` still reads `self._gauges` (AttributeError after
Task 3) or lacks the block headers.

- [ ] **Step 3: Implement**

Replace `_systems_markup` entirely:

```python
    def _systems_markup(self) -> str:
        """The OpenVMS gauge stack, now on real telemetry: SIG = links.json
        coverage, THM = 30-day acquisition activity, TRC = 16-week sparkline.
        Below, data blocks fill the dead middle in priority order and drop
        lowest-first when the terminal is short. PWR alone stays flavor."""
        cols = self.app.collages
        stats = self._fleet()
        total = len(stats["files"])
        user = cols[-1].name if cols else "unregistered"
        uplink = "READ-ONLY" if self.app.read_only else "LIVE"
        act = stats["recent30"] / total if total else 0.0
        gauges = [
            ("PWR", self._pwr, "28.0V"),
            ("SIG", stats["coverage"], f"{round(stats['coverage'] * 100)}%"),
            ("THM", act, f"{stats['recent30']}/30d"),
        ]
        lines = []
        for label, frac, value in gauges:
            fill = round(10 * max(0.0, min(1.0, frac)))
            lines.append(f"[{DIM}]{label}[/] [{PRIME}]{'█' * fill}[/]"
                         f"[{FAINT}]{'░' * (10 - fill)}[/] [{DATA}]{value}[/]")
        lines.append(f"[{FAINT}]    0····50····100[/]")
        lines.append(f"[{DIM}]TRC[/] [{DATA}]{_spark(stats['weekly'])}[/] [{DIM}]‹[/]")
        lines.append("")
        for label, value in (("BODIES", len(cols)), ("OBJECTS", total),
                             ("UPLINK", uplink), ("USER", user),
                             ("ENTRY", "●●●●●●")):
            dots = "·" * max(2, 10 - len(label))
            lines.append(f"[{DIM}]{label} {dots}[/] [{DATA}]{value}[/]")
        lines.append("")
        lines.append(f"[{PRIME}]‹‹‹[/] [{DIM}]TELEMETRY LOCK[/]")
        # chrome outside this widget ≈ 24 rows (top band, borders, banner,
        # command bay, footer) — verified visually; adjust there, not here
        budget = self.size.height - 24 - len(lines)
        for block in (_downlink_lines(stats["latest"]),
                      _storage_lines(stats["sizes"]),
                      _leader_lines("TOP AUTHORS", stats["authors"]),
                      _leader_lines("TAG SCAN", stats["tags"])):
            if budget < len(block) + 1:
                break
            lines += [""] + block
            budget -= len(block) + 1
        return "\n".join(lines)
```

(The `rng = random.Random(self._seed ^ 0xCAFE)` fake-waveform line from the old body is
gone with it.)

- [ ] **Step 4: Run tests**

Run: `pytest tests/test_landing_visuals.py -q`
Expected: all pass. If the budget test fails on block presence, fix the chrome constant
(24) by ±1–2 after the Task 5 visual check — but get the ordering asserts green now.

- [ ] **Step 5: Lint + commit**

```bash
ruff check .
git add tui_taste/landing.py tests/test_landing_visuals.py
git commit -m "feat(landing): real SIG/THM/TRC gauges + downlink/storage/authors/tags blocks"
```

---

### Task 5: full verification — suite, visual, docs

**Files:**
- Modify: `tui_taste/landing.py` (module docstring only, if the sketch reads stale)
- Modify: `~/.claude/projects/-Users-dakshmalhan-Documents-tui-taste/memory/landing-design-direction.md` (append functional-visuals note; NOT committed — outside repo)

**Interfaces:** none new.

- [ ] **Step 1: Full suite + lint**

Run: `pytest -q && ruff check .`
Expected: 0 failures, 0 lint errors. Fix anything that broke (likeliest: test_collage
landing tests touching `_refresh`).

- [ ] **Step 2: Visual verify at full screen and mid size**

The pty driver from the verify skill lives at
`<scratchpad>/drive_tui.py` (rewrite from `.claude/skills/verify/SKILL.md` if gone):

```bash
python3 <scratchpad>/drive_tui.py 210 55 > /tmp/f55.txt || true
python3 <scratchpad>/drive_tui.py 120 35 > /tmp/f35.txt || true
```

Check in the 210×55 frame: FLIGHT LOG shows many `› author → collective · date` rows
(no giant gap), ACQ TIMELINE bars + month ruler at nav bottom, SYSTEMS shows all four
data blocks, no wrapped/overflowing lines in either 30-col panel. In the 120×35 frame:
blocks dropped from the bottom, nothing clipped mid-block, banner still docked. Adjust
the two chrome constants (15 in `_nav_markup`, 24 in `_systems_markup`) if off, re-run
the suite, and re-render.

- [ ] **Step 3: Docstring touch-up**

In the landing.py module docstring sketch, the NAV/SYSTEMS panel captions still read as
decor. Update the two panel body lines to mention real data, e.g. `│ › acquisitions   │`
under FLIGHT LOG and `│ real telemetry │` for SYSTEMS. Keep the sketch shape; three-line
edit max.

- [ ] **Step 4: Memory update**

Append to the `landing-design-direction.md` memory body: one paragraph noting that as of
2026-07-16 the deck instruments are functional — `_fleet_stats` feeds seeded FLIGHT LOG,
ACQ TIMELINE (replaced SECTOR SCAN), SIG/THM/TRC gauges, and the four SYSTEMS data
blocks with priority-drop height budget; PWR alone stays cosmetic.

- [ ] **Step 5: Final commit**

```bash
git add tui_taste/landing.py
git commit -m "docs(landing): refresh module sketch for functional instruments"
```
