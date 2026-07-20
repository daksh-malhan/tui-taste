"""Landing page: a retrofuturistic spacecraft flight deck. Two beats —

1. **BootScreen** — a mission systems-check that plays on launch: dotted-leader
   readouts settle one-by-one ([ OK ] guidance ... ALIGNED), a progress gauge
   fills over a scale ruler, then ALL SYSTEMS NOMINAL and it hands off to the
   deck. Any key skips it; never shown under reduced motion / headless.
2. **LandingScreen** — the flight deck, an instrument-panel grid modeled on 80s
   mission consoles (OpenVMS monitor / Super Terrain 86):

       NODE:TASTE   ▓ ORBITAL COMMAND · READY ▓   telemetry……
       ┌[ NAV REGISTRY ]┐┌[ DEEP FIELD ]───────────┐┌[ SYSTEMS ]─┐
       │ ▸ name … n obj ││   orbit rings around a  ││ PWR █████░ │
       │ [ FLIGHT LOG ] ││   ◉ core; collectives   ││ real fleet │
       │ › acquisitions ││   ride the rings as     ││ telemetry  │
       │ [ACQ TIMELINE] ││   clickable ◐ planets   ││ ┏┳┓ TASTE  │
       └────────────────┘└─────────────────────────┘└────────────┘
       ┌[ COMMAND ]──────────────────────────────────────────────┐
       │ taste> _                                                │
       └─────────────────────────────────────────────────────────┘
                ▓OPEN▓ ▓NEW▓ ▓DEL▓ ▓LS▓ ▓RAND▓ ▓HELP▓ ▓QUIT▓

   Type commands (`open`, `new`, `ls`, `rand`, `help`, `quit`); tab
   autocompletes collective names; click a ◐ planet to open it.

Palette is mono paper-ivory phosphor on pure black — one hue, hierarchy
carried by brightness, plus inverse-video (black on ivory) chips for title
bands and command buttons, straight from the reference imagery.
"""

from __future__ import annotations

import math
import os
import random
import re
import threading
import time
import webbrowser
from collections import Counter
from datetime import date

from rich.markup import escape
from rich.style import Style
from rich.text import Text
from textual import events, work
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen, Screen
from textual.widgets import Input, Static

from .collage import Collage, add_collage, remove_collage
from .config import SUPPORTED_EXTS
from .fetch import import_search, is_remote, load_links

# --- palette: mono paper-ivory phosphor on pure black (the DEC-VT paper-white
# CRT look). One hue; hierarchy is brightness only. PRIME is the command/accent
# brightness, DATA the mid-tone for names/values, BRIGHT the brightest emphasis.
# Inverse video (black on PRIME) marks titles and buttons. -------------------
VOID = "#000000"     # canvas black — identical to the collage canvas
PRIME = "#f0e6c8"    # primary: panel titles, caret, prompt, ▸, planets, OK
DATA = "#c8bc9c"     # data mid-tone: collective names, values, "LIVE"
BRIGHT = "#fffef2"   # brightest: banner, emphasis
PALE = "#eee8d5"     # pale body / entered text
DIM = "#6e6650"      # faint: borders, leaders, secondary labels
FAINT = "#39352a"    # faintest — stars, outer orbit rings
RED = "#ff5c5c"      # CAUTION (rare, off-hue on purpose)
CHIP = f"black on {PRIME}"  # inverse-video chip — title bands + footer buttons

# "TASTE" in chunky half-block caps (~18 cols, 2 rows) — the deck's signature
# mark, parked bottom-right like the Terrain 86 logo. Painted in two tones
# (bright top / primary bottom) for the 80s chrome-gradient look.
BANNER_TOP = "▀█▀ ▄▀█ █▀ ▀█▀ █▀▀"
BANNER_BOT = " █  █▀█ ▄█  █  ██▄"


def _chips(*labels: str) -> tuple[str, int]:
    """A row of inverse-video command buttons (the reference footer's chunky
    FIND/COPY/PASTE chips). Returns (markup, display_width)."""
    markup = "  ".join(f"[{CHIP}] {c} [/]" for c in labels)
    width = sum(len(c) + 2 for c in labels) + 2 * (len(labels) - 1)
    return markup, width


FOOTER_FULL, FOOTER_FULL_W = _chips("OPEN", "NEW", "DEL", "ARCH", "LS", "RAND",
                                    "HELP", "QUIT")
FOOTER_SHORT, _ = _chips("OPEN", "NEW", "LS", "?", "QUIT")

# responsive breakpoints (see LandingScreen._fit)
MID = 96      # below this the SYSTEMS panel is hidden
NARROW = 68   # below this the deck stacks vertically
SHORT = 26    # below this vertical flourishes collapse

# deep-field decor
STAR_DENSITY = 0.055
_STAR_GLYPHS = [("·", 40), ("˚", 16), ("⋆", 10), ("✧", 6), ("✦", 5),
                ("◦", 6), ("•", 4)]
_STAR_COLORS = [(FAINT, 62), (DIM, 16), (DATA, 10), (PRIME, 7), (BRIGHT, 5)]
_RING_SCALES = (1.0, 0.66, 0.38)  # concentric orbit rings, outer → inner
# Kepler-ish angular rates: inner rings orbit faster (v ∝ scale^-1.5)
_RING_SPEED = tuple(s ** -1.5 for s in _RING_SCALES)
ORBIT_FPS = 8          # deep-field animation tick rate
ORBIT_STEP = 0.015     # radians of phase per tick (outer ring ≈ 52 s / orbit)
SPIN_YAW = 0.12        # camera radians per a/d keypress (spin the plane)
SPIN_PITCH = 0.12      # camera radians per w/s keypress (tilt toward edge-on)
FLY_HINT = "w/s tilt · a/d spin · q back"
ARCH_ROWS = 20         # default `arch` survey size
ARCH_MAX_ROWS = 100    # cap: one command should never queue a thousand fetches
# collision probe order for moving planets: same row first, sliding sideways,
# then adjacent rows — deterministic, so motion stays continuous frame to frame
_PROBES = [(dr, dc) for dr in (0, 1, -1, 2, -2)
           for dc in (0, 1, -1, 2, -2, 3, -3, 4, -4, 5, -5, 6, -6)]

QUIPS = [  # rotating mission flavor — one picked per launch
    "taste is just gravity for images",
    "every image finds its orbit",
    "collect light, arrange dust",
    "the cosmos, but curated",
    "pull links, paint stars",
]

SOCIALS = [
    ("◈ instagram", "https://www.instagram.com/daksh._.malhan/"),
    ("⌂ github", "https://github.com/daksh-malhan"),
    ("✦ cosmos", "https://www.cosmos.so/uncdax"),
]

HELP_KEYS = f"""\
[{CHIP}] FLIGHT MANUAL [/]
  [{PRIME}]open <name>[/]   dock a collective (orbital body)
  [{PRIME}]new <name>[/]    commission a new one
  [{PRIME}]del <name>[/]    decommission (keeps images)
  [{PRIME}]arch <q>[/]      survey archive.org into a new collective
  [{PRIME}]arch <q> -n N[/] …with N results (default 20, max 100)
  [{PRIME}]ls[/]            list orbital bodies
  [{PRIME}]rand[/]          jump to a random one
  [{PRIME}]help[/] / [{PRIME}]?[/]      this screen
  [{PRIME}]quit[/]          power down

[{DIM}]tab[/] autocompletes a name · [{DIM}]↵[/] executes · [{DIM}]esc[/] clears

[{PRIME}]inside a collective[/]
  [{PRIME}]r[/] rescan · [{PRIME}]w[/] add link (cosmos / archive.org) · click image → card · [{PRIME}]q[/] undock"""


def _count_images(folder: str) -> int:
    """Objects in a collective: local image files plus remote registry entries.
    An archive.org collective has no files at all, so counting the folder alone
    would report every survey as empty."""
    try:
        n = sum(1 for f in os.listdir(folder)
                if os.path.splitext(f)[1].lower() in SUPPORTED_EXTS)
    except OSError:
        return 0
    return n + _count_remote(folder)


def _count_remote(folder: str) -> int:
    """Remote registry entries — items with no file in the folder (see fetch)."""
    return sum(1 for e in load_links(folder).values() if is_remote(e))


def _fleet_stats(collages: list[Collage]) -> dict:
    """One pass over every collective: image mtimes/sizes plus merged links.json.
    Everything time-based derives from mtime — when the image was ACQUIRED — not
    the artwork date scraped into links.json. Unreadable folders / malformed json
    contribute nothing; never fatal (matches `_count_images`).

    Remote items have no file in the folder, so they carry no mtime and no local
    byte size. They count toward OBJECTS and feed the author/tag leaders, but sit
    out the time series, STORAGE and LAST DOWNLINK.
    ponytail: give them a real acquisition time by stamping the links.json entry
    at ingest, then they can join the timeline like any local file."""
    now = time.time()
    today = date.today()
    cur_month = today.year * 12 + today.month
    files: list[tuple[float, int, str, str]] = []  # (mtime, size, collective, stem)
    meta: dict[str, dict] = {}
    sizes: dict[str, int] = {}
    remotes: list[dict] = []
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
        links = {k: v for k, v in load_links(col.folder).items() if isinstance(v, dict)}
        meta.update(links)
        remotes += [v for v in links.values() if is_remote(v)]
    files.sort(reverse=True)

    monthly, weekly, recent30 = [0] * 12, [0] * 16, 0
    for mtime, _, _, _ in files:
        d = date.fromtimestamp(mtime)
        m_idx = cur_month - (d.year * 12 + d.month)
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
    # a remote entry IS its own metadata — it is linked by definition
    for m in [meta.get(stem) for _, _, _, stem in files] + remotes:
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
    objects = len(files) + len(remotes)
    return {"files": files, "meta": meta, "monthly": monthly, "weekly": weekly,
            "coverage": linked / objects if objects else 0.0,
            "objects": objects,  # local files + remote registry entries
            "recent30": recent30, "sizes": sizes, "authors": authors,
            "tags": tags, "latest": latest, "recent": recent}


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
    trimmed to the last `rows` so commands always survive the cut. No date on
    the line — 26 visible cols; the ACQ TIMELINE below carries the when."""
    entries = [f"[{DATA}]›[/] [{DIM}]{escape(str(who)[:10])} → {escape(coll[:8])}[/]"
               for who, coll, _ in reversed(recent)]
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


def _weighted(rng: random.Random, pairs: list[tuple[str, int]]) -> str:
    total = sum(w for _, w in pairs)
    x = rng.randrange(total)
    for item, w in pairs:
        x -= w
        if x < 0:
            return item
    return pairs[-1][0]  # pragma: no cover - unreachable, x < total


def _orbit_field(seed: int, names: list[str], rows: int, cols: int,
                 pitch: float = 0.0, yaw: float = 0.0, phase: float = 0.0,
                 ) -> tuple[str, list[tuple[int, int, str, int]]]:
    """The deck's centerpiece: a true-3D orbital plot sized to the visible
    window. The galaxy lives in world space — star dust in a flattened unit
    sphere, orbit rings + planets in the z=0 plane — and the camera orbits it:
    `pitch`/`yaw` rotate the view (0/0 = the default top-down plot; pitch to
    edge-on, past it to see the underside; yaw spins the plane). `phase` is
    orbital time in radians: planets circle their rings at Kepler-ish per-ring
    rates; whatever ends up behind the plane after rotation is dimmed.
    Deterministic in `seed` so the sky holds still across repaints. Returns
    (markup, hits) where each hit is (row, col, name, width) in field coords
    for click-testing."""
    rows, cols = max(3, rows), max(10, cols)
    rng = random.Random(seed)
    cy, cx = (rows - 1) / 2, (cols - 1) / 2
    ry_max = max(1.0, rows / 2 - 1)
    rx_max = min(cols / 2 - 2, ry_max * 2.6)  # ~2:1 cell aspect reads circular
    cp, sp = math.cos(pitch), math.sin(pitch)
    cw, sw = math.cos(yaw), math.sin(yaw)

    def project(x: float, y: float, z: float) -> tuple[int, int, float]:
        """World → screen: yaw spins the galactic plane, pitch tilts it toward
        the viewer. Returns (row, col, depth); depth > 0 is out of the screen."""
        x, y = x * cw - y * sw, x * sw + y * cw
        y, z = y * cp - z * sp, y * sp + z * cp
        return round(cy + y * ry_max), round(cx + x * rx_max), z

    grid = [[" "] * cols for _ in range(rows)]
    # star dust: fixed points in a flattened unit sphere, rotating with the view
    for _ in range(int(rows * cols * STAR_DENSITY)):
        while True:
            x, y, z = rng.uniform(-1, 1), rng.uniform(-1, 1), rng.uniform(-1, 1)
            if x * x + y * y + z * z <= 1:
                break
        color = _weighted(rng, _STAR_COLORS)
        glyph = _weighted(rng, _STAR_GLYPHS)
        r, c, _ = project(x, y, z * 0.55)
        if 0 <= r < rows and 0 <= c < cols and grid[r][c] == " ":
            grid[r][c] = f"[{color}]{glyph}[/]"

    # rings: circles in the plane, projected point by point
    for k, scale in enumerate(_RING_SCALES):
        color = FAINT if k == 0 else DIM
        steps = max(24, int(rx_max * scale * 8))
        for step in range(steps):
            t = 2 * math.pi * step / steps
            r, c, _ = project(scale * math.cos(t), scale * math.sin(t), 0.0)
            if 0 <= r < rows and 0 <= c < cols and grid[r][c] == " ":
                grid[r][c] = f"[{color}]·[/]"
    core_r = min(rows - 1, max(0, round(cy)))
    core_c = min(cols - 2, max(1, round(cx)))
    grid[core_r][core_c] = f"[{PRIME}]◉[/]"

    # planets: even angular spread, rings cycled outer→inner, each orbiting at
    # its ring's rate as `phase` advances. Behind-the-plane halves dim (at pure
    # top-down nothing is behind, so everything is bright). Overlaps slide
    # aside via the deterministic probe order — no rng in placement, so a
    # planet's path is continuous frame to frame instead of hopping.
    occupied: set[tuple[int, int]] = {(core_r, cc) for cc in range(core_c - 1, core_c + 2)}
    hits: list[tuple[int, int, str, int]] = []
    for i, name in enumerate(names):
        width = 2 + len(name)  # "◐ " + name
        if width >= cols - 2:
            continue  # won't fit — the nav registry still lists it
        ring = i % len(_RING_SCALES)
        scale = _RING_SCALES[ring]
        t = 2 * math.pi * (i / max(1, len(names))) + rng.random() + phase * _RING_SPEED[ring]
        r0, c0, depth = project(scale * math.cos(t), scale * math.sin(t), 0.0)
        c0 -= width // 2
        mark, tone = (PRIME, DATA) if depth >= 0 else (DIM, DIM)
        label = f"[{mark}]◐[/] [{tone}]{name}[/]"
        for dr, dc in _PROBES:
            r = min(rows - 1, max(0, r0 + dr))
            c = min(cols - width - 1, max(1, c0 + dc))
            span = [(r, cc) for cc in range(c - 1, c + width + 1)]
            if any(cell in occupied for cell in span):
                continue
            occupied.update(span)
            grid[r][c] = label
            for cc in range(c + 1, c + width):  # blank the cells the label spans
                grid[r][cc] = ""
            hits.append((r, c, name, width))
            break
        # ponytail: probe exhausted (tiny panel, many names) → planet sits this
        # frame out; the nav registry still lists it. Widen probe if it matters.
    return "\n".join("".join(row) for row in grid), hits


class _Social(Static):
    """A small ASCII logo carrying an OSC 8 hyperlink; clicking opens it too."""

    def __init__(self, label: str, url: str) -> None:
        super().__init__(Text(label, style=Style(link=url, color=DIM, bold=True)))
        self.url = url

    def on_click(self) -> None:
        webbrowser.open(self.url)  # fallback for terminals without OSC 8 click


class _Starfield(Static):
    """The DEEP FIELD viewport. Holds the planets' hit-boxes so a click on a
    `◐ name` opens that collective (coords are widget-relative, so the hits
    stored here already include the panel's border offset). Clicking empty sky
    takes the helm instead: while focused, w/s tilts the camera from the
    default top-down through edge-on to the underside, a/d spins the galactic
    plane, and q/esc hands focus back to the command line. (Keys, not mouse
    drag — terminals grab drags for text selection.)"""

    can_focus = True

    _KEYS = {"w": (0, -1), "s": (0, 1), "a": (-1, 0), "d": (1, 0)}  # (yaw, pitch)

    def __init__(self, *, id: str) -> None:
        super().__init__(id=id)
        self._hits: list[tuple[int, int, str, int]] = []  # (y, x, name, width)

    def set_field(self, markup: str, hits: list[tuple[int, int, str, int]]) -> None:
        self._hits = hits
        self.update(markup)

    def on_click(self, event: events.Click) -> None:
        for y, x, name, width in self._hits:
            if event.y == y and x <= event.x < x + width:
                self.screen._open(name)  # LandingScreen._open — pops to the collage
                return
        self.focus()  # empty sky — take the helm

    def on_key(self, event: events.Key) -> None:
        if event.key in self._KEYS:
            dyaw, dpitch = self._KEYS[event.key]
            self.screen._spin(dyaw * SPIN_YAW, dpitch * SPIN_PITCH)  # LandingScreen
            event.stop()
        elif event.key in ("q", "escape"):
            self.screen.query_one("#cmd").focus()
            event.stop()

    def on_focus(self) -> None:
        self.border_subtitle = FLY_HINT

    def on_blur(self) -> None:
        self.border_subtitle = f"\"{self.screen.quip}\" · click sky to fly"


# --- boot: the mission systems-check that plays before the flight deck --------
class BootScreen(ModalScreen):
    """A brief Apollo-style systems check, styled after the OpenVMS monitor:
    a node/title/mission status band, readout lines that settle one at a time,
    a progress gauge over a scale ruler, then ALL SYSTEMS NOMINAL and it
    dismisses to reveal the LandingScreen underneath. Any key / click skips.
    Never mounted under reduced motion or headless (app.py gates it)."""

    STEP = 0.16  # seconds between reveals
    BAR_W = 26   # gauge width — the ruler below is built to match

    CSS = f"""
    BootScreen {{ align: center middle; background: {VOID}; }}
    #boot {{ width: auto; height: auto; color: {PALE}; }}
    """

    def compose(self) -> ComposeResult:
        yield Static("", id="boot")

    def on_mount(self) -> None:
        cols = self.app.collages
        total = sum(_count_images(c.folder) for c in cols)
        uplink = "STANDBY" if self.app.read_only else "ACQUIRED"
        # (label, value) readouts — cosmetic mission telemetry over real counts
        self._lines = [
            ("power bus", "28.0 V"),
            ("guidance computer", "ALIGNED"),
            ("star tracker", f"{max(len(cols), 0)} FIXES"),
            ("cosmos uplink", uplink),
            ("manifest", f"{len(cols)} MODULES"),
            ("render pipeline", "TRUECOLOR"),
        ]
        self._mission = total
        self._step = 0
        # total ticks: reveal each line, then a few beats on NOMINAL before handoff
        self._last = len(self._lines) + 4
        self._paint()
        self._timer = self.set_interval(self.STEP, self._advance)

    def _advance(self) -> None:
        self._step += 1
        self._paint()
        if self._step >= self._last:
            self._timer.stop()
            self.dismiss()

    def _paint(self) -> None:
        done = min(self._step, len(self._lines))
        pct = min(100, round(100 * self._step / len(self._lines)))
        fill = round(self.BAR_W * pct / 100)
        bar = f"[{PRIME}]{'█' * fill}[/][{FAINT}]{'░' * (self.BAR_W - fill)}[/]"
        # scale ruler under the gauge — 0 / 50 / 100, matching BAR_W = 26 cols
        ruler = "0" + "·" * 10 + "50" + "·" * 10 + "100"
        blink = "█" if self._step % 2 else " "

        rows = [
            f" [{DIM}]NODE:[/][{DATA}]TASTE[/]  "
            f"[{CHIP}] T A S T E  F L I G H T  C O M P U T E R [/]  "
            f"[{DIM}]AGC v0.1 · MISSION {self._mission}[/]",
            f" [{DIM}]{'─' * 76}[/]",
            "",
            f"   [{PRIME}]T-00:03[/]  [{PALE}]IGNITION SEQUENCE START[/]",
            "",
        ]
        for i, (label, value) in enumerate(self._lines):
            # \[ escapes the opening bracket (Rich would otherwise eat "[ OK ]")
            if i < done:
                leader = "." * max(3, 26 - len(label))
                rows.append(f"   [{PRIME}]\\[ OK ][/]  [{PALE}]{label}[/] "
                            f"[{DIM}]{leader}[/] [{DATA}]{value}[/]")
            elif i == done:
                rows.append(f"   [{PRIME}]\\[ ·· ][/]  [{PALE}]{label}[/] "
                            f"[{DIM}]{'.' * max(3, 26 - len(label))}[/] [{PRIME}]····[/]")
            else:
                rows.append(f"   [{DIM}]\\[    ]  {label}[/]")
        rows.append("")
        rows.append(f"   [{PRIME}]\\[[/]{bar}[{PRIME}]][/]  [{PRIME}]{pct:>3}%[/]")
        rows.append(f"    [{DIM}]{ruler}[/]")
        rows.append("")
        if pct >= 100:
            rows.append(f"   [{PRIME}]> ALL SYSTEMS NOMINAL[/]")
            rows.append(f"   [{PALE}]> standby for flight deck[/] [{PRIME}]{blink}[/]")
        else:
            rows.append(f"   [{DIM}]> running preflight…[/] [{PRIME}]{blink}[/]")
            rows.append("")
        self.query_one("#boot", Static).update("\n".join(rows))

    def _skip(self) -> None:
        if getattr(self, "_timer", None):
            self._timer.stop()
        self.dismiss()

    def on_key(self, event: events.Key) -> None:
        event.stop()
        self._skip()

    def on_click(self, event: events.Click) -> None:
        event.stop()
        self._skip()


class HelpScreen(ModalScreen):
    CSS = f"""
    HelpScreen {{ align: center middle; background: {VOID} 70%; }}
    #help {{
        width: auto; padding: 1 3;
        border: double {PRIME}; background: {VOID};
        border-title-color: {PRIME}; border-title-align: center;
    }}
    """
    BINDINGS = [("escape", "dismiss"), ("q", "dismiss")]

    def compose(self) -> ComposeResult:
        yield Static(HELP_KEYS, id="help")

    def on_mount(self) -> None:
        self.query_one("#help").border_title = "◉ FLIGHT MANUAL"


class LandingScreen(Screen):
    # tab must complete a name, not move focus off the single command input
    BINDINGS = [Binding("tab", "complete", show=False, priority=True)]

    CSS = f"""
    LandingScreen {{ background: {VOID}; }}

    #root {{ width: 100%; height: 100%; padding: 0 1; background: {VOID}; }}

    #topband {{ height: 1; padding: 0 1; }}

    /* the deck: three bordered instrument panels side by side */
    #deck {{ height: 1fr; }}
    #navpanel, #flair, #systems {{
        border: solid {DIM}; background: {VOID};
        border-title-color: {PRIME}; border-subtitle-color: {FAINT};
    }}
    #navpanel {{ width: 30; height: 1fr; padding: 0 1; }}
    #nav {{ height: 1fr; overflow-y: auto; }}
    #navdeco {{ height: auto; }}
    #flair {{ width: 1fr; height: 1fr; margin-left: 1; }}
    #flair:focus {{ border: solid {PRIME}; }}
    #systems {{ width: 30; height: 1fr; margin-left: 1; padding: 0 1; }}
    #sysdata {{ height: 1fr; }}
    #banner {{ height: auto; }}

    /* narrow: stack the deck; the gauges give way to the sky */
    LandingScreen.-narrow #deck {{ layout: vertical; }}
    LandingScreen.-narrow #navpanel {{ width: 1fr; height: auto; max-height: 40%; }}
    LandingScreen.-narrow #navdeco {{ display: none; }}
    LandingScreen.-narrow #flair {{ width: 1fr; margin: 0; }}
    LandingScreen.-narrow #systems {{ display: none; }}
    LandingScreen.-mid #systems {{ display: none; }}

    /* the command bay */
    #cmdpanel {{
        height: auto; border: solid {DIM}; background: {VOID};
        border-title-color: {PRIME}; padding: 0 1;
    }}
    #promptrow {{ height: 1; }}
    #caret {{ width: auto; color: {PRIME}; text-style: bold; }}
    #cmd {{ width: 1fr; height: 1; border: none; background: transparent;
            color: {PALE}; padding: 0; }}
    #matches {{ height: 1; }}
    LandingScreen.-short #matches {{ display: none; }}

    #footer {{ height: 1; }}
    #footchips {{ width: 1fr; text-align: center; }}
    #footer > _Social {{ width: auto; margin-left: 2; }}
    LandingScreen.-short #footer > _Social {{ display: none; }}
    """

    def __init__(self, manifest_path: str | None) -> None:
        super().__init__()
        self.manifest_path = manifest_path or "./collages.json"
        self.history: list[str] = []
        self.quip = random.choice(QUIPS)
        self._seed = random.randrange(1 << 30)  # stable sky for this screen
        self._session = f"{random.randrange(16 ** 3):03X}"  # cosmetic session id
        rng = random.Random(self._seed)
        # PWR stays cosmetic flavor (the bus never browns out); SIG/THM/TRC are
        # computed from real fleet stats in _systems_markup.
        self._pwr = rng.uniform(0.78, 0.96)
        self._stats: dict | None = None  # _fleet_stats cache; _refresh invalidates
        self._narrow = False  # compact top band active (set by _fit)
        self._phase = 0.0  # orbital time (radians) — advanced by the deck timer
        self._pitch = 0.0  # camera tilt; 0 = top-down plot
        self._yaw = 0.0    # camera spin around the galaxy axis
        # `arch` survey tokens: a survey is a long chain of blocking urlopen
        # calls, so it must be abandonable (superseded, or app shutting down).
        # _arch_gen is app-thread only (staleness of the *result*); the worker
        # polls _arch_stop, an immutable Event handed to it pre-dispatch.
        self._arch_gen = 0
        self._arch_stop: threading.Event | None = None

    # --- layout -----------------------------------------------------------------
    def compose(self) -> ComposeResult:
        with Vertical(id="root"):
            yield Static(self._topband_markup(), id="topband")
            with Horizontal(id="deck"):
                with Vertical(id="navpanel"):
                    yield Static(self._nav_markup(), id="nav")
                    yield Static(self._deco_markup(), id="navdeco")
                yield _Starfield(id="flair")
                with Vertical(id="systems"):
                    yield Static(self._systems_markup(), id="sysdata")
                    yield Static(self._banner_markup(), id="banner")
            with Vertical(id="cmdpanel"):
                with Horizontal(id="promptrow"):
                    yield Static("taste> ", id="caret")
                    yield Input(placeholder="enter command… (try: ls)", id="cmd")
                yield Static(self._matches_markup(""), id="matches")
            with Horizontal(id="footer"):
                yield Static(FOOTER_FULL, id="footchips")
                for label, url in SOCIALS:
                    yield _Social(label, url)

    def on_mount(self) -> None:
        self.query_one("#navpanel").border_title = "\\[ NAV REGISTRY ]"
        flair = self.query_one("#flair")
        flair.border_title = "\\[ DEEP FIELD ]"
        flair.border_subtitle = f"\"{self.quip}\" · click sky to fly"
        self.query_one("#systems").border_title = "\\[ SYSTEMS ]"
        cmd = self.query_one("#cmdpanel")
        cmd.border_title = "\\[ COMMAND ]"
        cmd.border_subtitle = "↹ tab · ↵ exec · esc clear"
        self.query_one("#cmd", Input).focus()
        self._fit(self.size.width, self.size.height)
        # orbit the planets — same reduced-motion / headless gate as BootScreen;
        # screen timers stop on pop, so no leak into the collage
        if not getattr(self.app, "is_headless", False) and \
                getattr(self.app, "animation_level", "full") != "none":
            self._orbit_timer = self.set_interval(1 / ORBIT_FPS, self._tick_orbit)

    def on_app_blur(self) -> None:  # unfocused terminal: stop replotting the field
        if getattr(self, "_orbit_timer", None) is not None:
            self._orbit_timer.pause()

    def on_app_focus(self) -> None:
        if getattr(self, "_orbit_timer", None) is not None:
            self._orbit_timer.resume()

    def _tick_orbit(self) -> None:
        self._phase += ORBIT_STEP
        self._render_flair()

    def _spin(self, dyaw: float, dpitch: float) -> None:
        """Helm handler: orbit the camera by radians and re-plot."""
        self._yaw += dyaw
        self._pitch += dpitch
        self._render_flair()

    def on_resize(self, event: events.Resize) -> None:
        self._fit(event.size.width, event.size.height)

    def _fit(self, width: int, height: int) -> None:
        """Responsive layout: drop the SYSTEMS panel first, then stack the deck
        vertically, then collapse the flourishes when short."""
        self.set_class(width < MID, "-mid")
        self.set_class(width < NARROW, "-narrow")
        self.set_class(height < SHORT, "-short")
        self._narrow = width < NARROW
        self.query_one("#topband", Static).update(self._topband_markup())
        self.query_one("#footchips", Static).update(
            FOOTER_SHORT if width < FOOTER_FULL_W + 30 else FOOTER_FULL)
        # height-aware panels re-render from the CACHED stats — no disk pass here
        self.query_one("#nav", Static).update(self._nav_markup())
        self.query_one("#sysdata", Static).update(self._systems_markup())
        # re-plot the orbital field to the flair's NEW visible size — after this
        # layout pass settles, so content_size is current.
        self.call_after_refresh(self._render_flair)

    # --- rendered fragments -----------------------------------------------------
    def _banner_markup(self) -> str:
        # the Terrain-86 move: logo parked bottom-right with a year chip
        return (f"[bold {BRIGHT}]{BANNER_TOP}[/]\n"
                f"[bold {PRIME}]{BANNER_BOT}[/]\n"
                f"[{DIM}]cosmos collective console[/] [{CHIP}] 26 [/]")

    def _topband_markup(self) -> str:
        cols = self.app.collages
        total = sum(_count_images(c.folder) for c in cols)
        ready = "STANDBY" if self.app.read_only else "READY"
        uplink = "READ-ONLY" if self.app.read_only else "LIVE"
        dot = FAINT if self.app.read_only else PRIME
        # OpenVMS status band: node id left, inverse-video title chip, dotted
        # telemetry right. Narrow terminals drop the telemetry so it never wraps.
        if self._narrow:
            return (f"[{DIM}]NODE:[/][{DATA}]TASTE[/]  "
                    f"[{CHIP}] {ready} [/]  [{dot}]◉[/] [{DATA}]{uplink}[/]")
        return (f"[{DIM}]NODE:[/][{DATA}]TASTE[/]  "
                f"[{CHIP}] ORBITAL COMMAND · {ready} [/]  "
                f"[{DIM}]BODIES[/] [{DATA}]{len(cols)}[/] [{DIM}]· OBJECTS[/] "
                f"[{DATA}]{total}[/] [{DIM}]· SESSION[/] [{DATA}]#{self._session}[/] "
                f"[{DIM}]·[/] [{dot}]◉[/] [{DATA}]{uplink}[/]")

    def _nav_markup(self) -> str:
        cols = self.app.collages
        lines = []
        if cols:
            for c in cols:
                val = f"{_count_images(c.folder)} obj"
                dots = "·" * max(2, 20 - len(c.name) - len(val))
                lines.append(f"[{PRIME}]▸[/] [{DATA}]{c.name}[/] "
                             f"[{DIM}]{dots}[/] [{DATA}]{val}[/]")
        else:
            lines.append(f"[{DIM}]none yet — type[/] [{PRIME}]new <name>[/]")
        lines.append("")
        lines.append(_sect("FLIGHT LOG"))
        # height-aware body: screen rows minus registry rows and fixed chrome
        # (top band + panel borders + timeline deco + command bay + footer ≈ 15)
        rows = max(4, min(30, self.size.height - len(cols) - 15))
        lines += _log_entries(self._fleet()["recent"], self.history, rows)
        return "\n".join(lines)

    def _deco_markup(self) -> str:
        """Dead-space filler under the registry, now a real instrument: the
        12-month acquisition timeline."""
        return "\n".join(_timeline_lines(self._fleet()["monthly"], date.today().month))

    def _systems_markup(self) -> str:
        """The OpenVMS gauge stack, now on real telemetry: SIG = links.json
        coverage, THM = 30-day acquisition activity, TRC = 16-week sparkline.
        Below, data blocks fill the dead middle in priority order and drop
        lowest-first when the terminal is short. PWR alone stays flavor."""
        cols = self.app.collages
        stats = self._fleet()
        total = stats["objects"]  # must agree with the registry's per-body counts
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
        # chrome outside this widget = 12 rows (top band 1, borders 2, banner 3,
        # command bay 4, footer 1, +1 slack) — verified against 210×55 and
        # 120×35 pty renders; adjust here if the shell layout changes
        budget = self.size.height - 12 - len(lines)
        for block in (_downlink_lines(stats["latest"]),
                      _storage_lines(stats["sizes"]),
                      _leader_lines("TOP AUTHORS", stats["authors"]),
                      _leader_lines("TAG SCAN", stats["tags"])):
            if budget < len(block) + 1:
                break
            lines += [""] + block
            budget -= len(block) + 1
        return "\n".join(lines)

    def _render_flair(self) -> None:
        """(Re)plot the orbital field to the flair's current visible size, every
        collective riding a ring as a clickable planet. Hits shift by +1/+1 for
        the panel border so they match widget-relative click coords."""
        flair = self.query_one("#flair", _Starfield)
        cs = flair.content_size  # visible window; 0 before first layout — fall back
        names = [c.name for c in self.app.collages]
        field, placements = _orbit_field(self._seed, names, cs.height or 18,
                                         cs.width or 60, self._pitch, self._yaw,
                                         self._phase)
        hits = [(row + 1, col + 1, name, width) for row, col, name, width in placements]
        flair.set_field(field, hits)

    def _matches_markup(self, value: str) -> str:
        names = self._complete_candidates(value)
        hint = f"[{DIM}]· type[/] [{PRIME}]?[/] [{DIM}]for the flight manual[/]"
        if names:
            shown = "  ".join(f"[{DATA}]{n}[/]" for n in names[:6])
            return f"[{DIM}]matches:[/] {shown}   {hint}"
        return (f"[{DIM}]open · new · del · ls · rand — click a[/] "
                f"[{PRIME}]◐[/] [{DIM}]body to dock[/]   {hint}")

    # --- refresh helpers --------------------------------------------------------
    def _fleet(self) -> dict:
        if self._stats is None:
            self._stats = _fleet_stats(self.app.collages)
        return self._stats

    def _refresh(self) -> None:
        self._stats = _fleet_stats(self.app.collages)
        self.query_one("#topband", Static).update(self._topband_markup())
        self.query_one("#nav", Static).update(self._nav_markup())
        self.query_one("#navdeco", Static).update(self._deco_markup())
        self.query_one("#sysdata", Static).update(self._systems_markup())
        self._render_flair()

    # --- command name completion ------------------------------------------------
    def _complete_candidates(self, value: str) -> list[str]:
        parts = value.strip().split(maxsplit=1)
        if len(parts) < 1 or parts[0] not in ("open", "o", "del", "rm"):
            return []
        prefix = parts[1] if len(parts) == 2 else ""
        return [c.name for c in self.app.collages if c.name.startswith(prefix)]

    def action_complete(self) -> None:
        inp = self.query_one("#cmd", Input)
        names = self._complete_candidates(inp.value)
        if names:
            verb = inp.value.strip().split(maxsplit=1)[0]
            inp.value = f"{verb} {names[0]}"
            inp.cursor_position = len(inp.value)

    def on_input_changed(self, event: Input.Changed) -> None:
        self.query_one("#matches", Static).update(self._matches_markup(event.value))

    def on_input_submitted(self, event: Input.Submitted) -> None:
        event.stop()
        value = event.value.strip()
        self.query_one("#cmd", Input).value = ""
        if value:
            self._run(value)

    # --- command dispatch -------------------------------------------------------
    def _run(self, value: str) -> None:
        self.history.append(value)
        parts = value.split()
        cmd, arg = parts[0].lower(), " ".join(parts[1:]).strip()
        if cmd in ("open", "o"):
            self._open(arg)
        elif cmd in ("new", "n"):
            self._create(arg)
        elif cmd in ("del", "rm"):
            self._delete(arg)
        elif cmd in ("arch", "a"):
            self._arch(arg)
        elif cmd == "ls":
            self._refresh()  # nav registry is always shown; just re-render
        elif cmd == "rand":
            self._open(random.choice(self.app.collages).name
                       if self.app.collages else "")
        elif cmd in ("help", "?"):
            self._help()
        elif cmd in ("quit", "q", "exit"):
            self.app.exit()
        else:
            self.app.notify(f"unknown command: {cmd} — type ? for the manual",
                            severity="error")
        self._refresh()  # reflect new log / telemetry

    def _help(self) -> None:
        if isinstance(self.app.screen, HelpScreen):
            return
        self.app.push_screen(HelpScreen())

    def _open(self, name: str) -> None:
        if not name:
            self.app.notify("open <name> — name required", severity="error")
            return
        if self.app.show_collage(name):
            self.app.pop_screen()
        else:
            self.app.notify(f"no orbital body named {name!r}", severity="error")

    # --- NEW: fixed order — validate, folder, manifest, register, show ----------
    def _make_collage(self, name: str) -> str | None:
        """Validate then create in fixed order — folder, manifest entry, in-app
        registration. Returns the absolute folder, or None after notifying why
        not. Shared by `new` and `arch` so both keep the same ordering."""
        app = self.app
        if not name or any(c.name == name for c in app.collages):
            app.notify("blank or duplicate name", severity="error")
            return None
        # path-traversal guard: name becomes a folder under collectives_data/, so it
        # must be a plain identifier — no separators, no dot-segments, no drive junk.
        if not re.fullmatch(r"[\w -]+", name) or name in (".", ".."):
            app.notify("name must be letters, numbers, spaces, - or _",
                       severity="error")
            return None
        base = os.path.dirname(self.manifest_path)
        rel = os.path.join("collectives_data", name)
        try:  # folder BEFORE manifest: a manifest entry never points at a failed dir
            os.makedirs(os.path.join(base, rel), exist_ok=True)
        except OSError as e:
            app.notify(f"could not create folder: {e}", severity="error")
            return None
        res = add_collage(self.manifest_path, name, rel)
        if res == "malformed":
            app.notify("manifest is malformed — fix or remove it", severity="error")
            return None
        if res is False:
            app.notify("duplicate name", severity="error")
            return None
        folder = os.path.join(base, rel)
        app.register_collage(Collage(name, folder))
        return folder

    def _create(self, name: str) -> None:
        app = self.app
        if app.read_only:
            app.notify("read-only mode — no new collectives", severity="warning")
            return
        if self._make_collage(name) is None:
            return
        if app.show_collage(name):
            app.pop_screen()

    # --- ARCH: survey archive.org into a brand-new collective -------------------
    def _arch(self, arg: str) -> None:
        """`arch QUERY [-n N]` — make a collective named for the query, then import
        N archive.org hits into its links.json on a worker. The deck stays up:
        the import is network-bound, so it reports back instead of blocking.

        The count needs the explicit `-n` marker: numeric queries are the norm on
        archive.org (`arch apollo 11`, `arch sputnik 1`), so a bare trailing digit
        is part of the query, not a row count."""
        app = self.app
        if app.read_only:
            app.notify("read-only mode — no surveys", severity="warning")
            return
        parts = arg.split()
        rows = ARCH_ROWS
        if len(parts) > 2 and parts[-2] == "-n" and parts[-1].isdigit():
            rows = max(1, min(int(parts.pop()), ARCH_MAX_ROWS))
            parts.pop()  # the -n marker
        query = " ".join(parts)
        # the query doubles as a folder name, so strip it to the _make_collage
        # charset first; the unsanitized query is what actually gets searched.
        name = re.sub(r"\s+", " ", re.sub(r"[^\w -]+", " ", query)).strip()
        if not name:
            app.notify("arch <query> [n] — query required", severity="error")
            return
        folder = self._make_collage(name)
        if folder is None:
            return
        app.notify(f"surveying archive.org for {name!r}…")
        self._refresh()
        self._arch_gen += 1
        if self._arch_stop is not None:
            self._arch_stop.set()  # supersede any survey already running
        self._arch_stop = threading.Event()
        # Both stop signals are grabbed here, on the app thread, and passed in by
        # value: a worker must not reach back through `self` for live state (it
        # would be reading an app-thread field off-thread). Mirrors how _gen is
        # snapshotted pre-dispatch everywhere else.
        self._import(name, query, rows, folder, self._arch_gen,
                     app.shutting_down, self._arch_stop)

    @work(thread=True, group="arch")
    def _import(self, name: str, query: str, rows: int, folder: str, gen: int,
                stop, superseded) -> None:
        """Worker: network + links.json writes only, no app state touched.

        `should_stop` is polled between items — a superseded survey or a closing
        app must not hold the process open, since this is otherwise a long chain
        of blocking urlopen calls that Textual waits on at shutdown."""
        try:
            added = import_search(query, rows, folder,
                                  should_stop=lambda: stop.is_set() or superseded.is_set())
        except Exception as e:  # a dead network never takes the deck down
            self.app.call_from_thread(self.app.notify, f"survey failed: {e}",
                                      severity="error")
            return
        self.app.call_from_thread(self._import_done, name, added, gen)

    def _import_done(self, name: str, added: int, gen: int) -> None:
        app = self.app
        if gen != self._arch_gen or not any(c.name == name for c in app.collages):
            return  # stale: superseded, or decommissioned mid-survey
        if added == 0:
            # an empty collective is litter — undo the folder-then-manifest order
            remove_collage(self.manifest_path, name)
            app.unregister_collage(name)
            app.notify(f"{name}: nothing usable found — collective discarded",
                       severity="warning")
        else:
            app.notify(f"{name}: {added} item{'' if added == 1 else 's'} acquired"
                       f" — type `open {name}`")
        if self.is_mounted:
            self._refresh()

    # --- DELETE: manifest entry first, then forget it in-app. Folder + images
    # stay on disk (non-destructive — delete just unlists the collective).
    def _delete(self, name: str) -> None:
        app = self.app
        if app.read_only:
            app.notify("read-only mode — no deletes", severity="warning")
            return
        if not name:
            app.notify("del <name> — name required", severity="error")
            return
        res = remove_collage(self.manifest_path, name)
        if res == "malformed":
            app.notify("manifest is malformed — fix or remove it", severity="error")
            return
        if res is False:
            app.notify(f"no orbital body named {name!r}", severity="error")
            return
        app.unregister_collage(name)
        app.notify(f"decommissioned {name} (folder kept on disk)")
        self._refresh()
