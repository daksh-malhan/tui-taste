"""Stats overlay (`t`): what's in this collage, as flight-deck telemetry.

One pass over the scraped `links.json` metadata gives author / tag counts; the
blobs' already-computed dominant colors give the color histogram. Aggregation
and the line builders are pure so they test without a screen.
"""

from __future__ import annotations

from collections import Counter

from rich.console import Group
from rich.panel import Panel
from rich.text import Text
from textual import events
from textual.screen import ModalScreen
from textual.widgets import Static

# ponytail: the deck palette is duplicated here rather than imported from
# landing.py — that module is mid-flight and importing it couples this overlay
# to it. Fold into one shared palette when landing settles.
PRIME = "#f0e6c8"   # panel titles, emphasis
DATA = "#c8bc9c"    # values
PALE = "#eee8d5"    # body
DIM = "#6e6650"     # secondary labels, leaders
CHIP = f"black on {PRIME}"  # inverse-video title band

TOP_N = 8  # rows per block — a deck panel, not a full report


def _counts(pairs: Counter) -> list[tuple[str, int]]:
    """Descending by count, ties alphabetical (stable across runs)."""
    return sorted(pairs.items(), key=lambda kv: (-kv[1], kv[0]))


def aggregate(metas: list[dict], colors: list[str]) -> dict:
    """One pass over scraped metadata + dominant-color names → counted blocks."""
    authors: Counter = Counter()
    tags: Counter = Counter()
    for meta in metas:
        author = (meta.get("author") or "").strip()
        if author:
            authors[author] += 1
        for tag in (meta.get("tags") or "").split(","):
            tag = tag.strip()
            if tag:
                tags[tag] += 1
    return {"authors": _counts(authors), "tags": _counts(tags),
            "colors": _counts(Counter(c for c in colors if c)),
            "total": len(metas)}


def cloud_lines(tags: list[tuple[str, int]], width: int) -> list[Text]:
    """Tag cloud: frequency drives weight/color, not glyph size (one cell is one
    cell in a terminal). Greedy wrap so every tag lands inside `width`."""
    if not tags:
        return []
    top = tags[0][1]
    lines: list[Text] = []
    cur = Text()
    for name, n in tags:
        chunk = f"{name} " if not cur else f" {name} "
        if len(cur.plain) + len(chunk) > width and cur.plain:
            lines.append(cur)
            cur = Text()
            chunk = f"{name} "
        share = n / top
        style = (f"bold {PRIME}" if share >= 0.66 else
                 DATA if share >= 0.33 else DIM)
        cur.append(chunk, style=style)
    if cur.plain:
        lines.append(cur)
    return [Text(ln.plain[:width], spans=ln.spans) if len(ln.plain) > width else ln
            for ln in lines]


def hist_lines(colors: list[tuple[str, int]], width: int) -> list[Text]:
    """Horizontal bars for the dominant-color mix: `name ███ n`, scaled to the
    largest bucket so the widest bar always fills the space available."""
    if not colors:
        return []
    label_w = max(len(name) for name, _ in colors)
    count_w = max(len(str(n)) for _, n in colors)
    bar_w = max(1, width - label_w - count_w - 2)  # two spaces of padding
    top = colors[0][1]
    lines = []
    for name, n in colors:
        bar = "█" * max(1, round(n / top * bar_w))
        line = Text()
        line.append(f"{name:<{label_w}} ", style=PALE)
        line.append(bar, style=DATA)
        line.append(f" {n:>{count_w}}"[: width - len(name) - len(bar) - 1], style=DIM)
        lines.append(line)
    return lines


def _block(title: str, rows: list[Text]) -> list[Text]:
    out = [Text(f" {title} ", style=CHIP)]
    out.extend(rows or [Text("  (none recorded)", style=DIM)])
    out.append(Text(""))
    return out


def build_stats(st: dict, width: int = 54):
    """The whole overlay body: three counted blocks under a header."""
    inner = max(20, width - 4)
    body: list[Text] = []
    head = Text()
    head.append(f"{st['total']}", style=f"bold {PRIME}")
    head.append(" images · ", style=DIM)
    head.append(f"{len(st['authors'])}", style=f"bold {PRIME}")
    head.append(" authors · ", style=DIM)
    head.append(f"{len(st['tags'])}", style=f"bold {PRIME}")
    head.append(" tags", style=DIM)
    body.append(head)
    body.append(Text(""))
    authors = [Text.assemble((f"{name:<20}", PALE), (f"{n:>3}", DATA))
               for name, n in st["authors"][:TOP_N]]
    body += _block("AUTHORS", authors)
    body += _block("TAG CLOUD", cloud_lines(st["tags"][:20], inner))
    body += _block("COLOR MIX", hist_lines(st["colors"][:TOP_N], inner))
    body.append(Text("esc closes", style=DIM))
    return Panel(Group(*body), title=Text(" COLLAGE STATS ", style=CHIP),
                 border_style=DIM, width=width)


class StatsScreen(ModalScreen):
    """`t` overlay. Esc (or any other key) drops back to the canvas."""

    # width/height auto => the widget is the card itself, not a full-width black
    # band across the canvas (same shape ImageCard uses).
    CSS = """
    StatsScreen { background: $background 30%; align: center middle; }
    #stats { width: auto; height: auto; }
    """

    def __init__(self, st: dict):
        super().__init__()
        self.st = st

    def compose(self):
        yield Static(build_stats(self.st), id="stats")

    def on_key(self, event: events.Key) -> None:
        event.stop()
        self.dismiss()
