"""Pokémon-style info card for a scraped image: full ASCII image on the left,
scraped details on the right (themed to the image's dominant color). The card
opens to the side of the clicked image and stays compact."""

from __future__ import annotations

import logging
import webbrowser

from PIL import Image
from rich.console import Group
from rich.panel import Panel
from rich.rule import Rule
from rich.table import Table
from rich.text import Text
from textual import events, work
from textual.screen import ModalScreen
from textual.widgets import Static

from .config import CELL_ASPECT
from .convert import (blob_from_image, clamp_cells, decoded_size, dominant_color,
                      render_cache)
from .fetch import meta_for

log = logging.getLogger("tui_taste")

CARD_IMG_W = 30  # image width in cells on the card
RIGHT_PAD = 6    # right column = image width + this (a bit wider than the image)
PLAY_FPS = 8         # card playback rate (and the decode downsample)
MAX_FRAMES = 48      # ~6 seconds at PLAY_FPS


def _hex(rgb) -> str:
    return "#{:02x}{:02x}{:02x}".format(*rgb)


def _scale(rgb, f: float):
    return tuple(max(0, min(255, round(c * f))) for c in rgb)


def _bright(rgb):
    return tuple(min(255, max(c, 150)) for c in rgb)  # readable on black


def _elem_id(url: str) -> str:
    return url.rstrip("/").rsplit("/", 1)[-1] if url else "?"


def _swatch(rgb) -> Text:
    """A little 5-step palette ramp of the image color — the 'creative' flourish."""
    t = Text()
    for f in (0.45, 0.7, 1.0, 1.3, 1.6):
        t.append("█", style=_hex(_bright(_scale(rgb, f)) if f >= 1 else _scale(rgb, f)))
    return t


def _pixel_size(meta: dict, fid=None) -> tuple[int, int] | None:
    """The item's real pixel size. Cosmos entries carry w/h from the scrape;
    remote (archive.org) entries carry none, so fall back to the raster on disk
    — decoded_size reads the header only, so this is app-thread safe."""
    w, h = meta.get("w"), meta.get("h")
    if isinstance(w, (int, float)) and isinstance(h, (int, float)) and w and h:
        return int(w), int(h)
    if fid is None:
        return None
    px = decoded_size(fid)  # (0, 0) when the file is unreadable
    return px if px[0] and px[1] else None


def card_image_size(meta: dict, fid=None) -> tuple[int, int]:
    """Cell size of the card's image panel, from the item's real aspect. Shared
    with video playback so decoded frames land at exactly the poster's size."""
    size = _pixel_size(meta, fid)
    ah = round(size[1] / size[0] * CARD_IMG_W / CELL_ASPECT) if size else CARD_IMG_W
    return clamp_cells(CARD_IMG_W, max(1, ah))


def video_frames(src: str, aw: int, ah: int, limit: int = MAX_FRAMES,
                 fps: int = PLAY_FPS) -> list:
    """Decode `src` into at most `limit` card-sized blobs. WORKER THREADS ONLY.

    Returns [] (logged) when ffmpeg is missing or the decode fails — the card
    then just keeps its poster still, badge and hover type still correct.
    ponytail: a hard frame cap plus an fps downsample keeps a long clip out of
    RAM, so playback covers only its first ~6 seconds. Upgrade path: stream into
    a ring buffer and loop the reader instead of materializing a list.
    """
    try:
        import imageio_ffmpeg
    except ImportError:
        log.warning("imageio-ffmpeg missing: %s stays a still", src)
        return []
    reader = None
    try:
        reader = imageio_ffmpeg.read_frames(
            src, pix_fmt="rgb24",
            output_params=["-vf", f"fps={fps},scale={aw}:{2 * ah}"])
        vw, vh = next(reader)["size"]  # first yield is metadata
        frames = []
        for raw in reader:
            frames.append(blob_from_image(Image.frombytes("RGB", (vw, vh), raw), aw, ah))
            if len(frames) >= limit:
                break
        return frames
    except Exception as e:  # ffmpeg surfaces failures as anything from OSError up
        log.warning("video decode failed %s: %s", src, e)
        return []
    finally:
        if reader is not None:
            reader.close()


def build_card(fid, meta: dict, frame=None):
    rgb = dominant_color(fid) if fid is not None else (170, 170, 170)
    accent, head, dim = _hex(rgb), _hex(_bright(rgb)), _hex(_scale(rgb, 0.55))

    # left: the full image (or the current video frame), sized from its real aspect
    size = _pixel_size(meta, fid)
    aw = CARD_IMG_W
    img = None
    if fid is not None:
        aw, ah = card_image_size(meta, fid)
        img = render_cache(fid, aw, ah)
    if frame is not None:
        img, aw = frame, frame.w
    left = img if img is not None else Text("(image unavailable)", style="dim")
    right_w = max(26, aw + RIGHT_PAD)

    def section(title: str, body, icon: str):
        return Panel(body, title=f"{icon} {title}", title_align="left",
                     border_style=accent, padding=(0, 1), width=right_w)

    def kv(label: str, value: str):
        t = Text()
        t.append(f"{label:<8}", style=f"bold {dim}")
        t.append(value or "—", style=head)
        return t

    elem = _elem_id(meta.get("url", ""))
    header = Group(
        Text(f"No.{elem}", style=f"bold {head}"),
        _swatch(rgb),
        Rule(style=accent),
    )
    profile = Group(
        kv("OT", meta.get("author", "")),
        kv("ADDED", meta.get("date", "")),
        kv("SIZE", f"{size[0]}×{size[1]} px" if size else ""),
    )

    sections = [header, section("PROFILE", profile, "⬡")]
    if meta.get("tags"):
        sections.append(section("TAGS", Text(meta["tags"], style=head), "✦"))
    if meta.get("desc"):
        sections.append(section("ABOUT", Text(meta["desc"]), "✎"))
    src = meta.get("source") or meta.get("url", "")
    sections.append(section("SOURCE", Text(src, style=head, overflow="fold"), "⌘"))
    sections.append(Text(" [o] open   [esc] close", style="dim"))

    grid = Table.grid(padding=(0, 1))
    grid.add_column()
    grid.add_column()
    grid.add_row(Panel(left, border_style=accent, padding=0, width=aw + 2), Group(*sections))
    title = meta.get("title") or "COSMOS"
    return Panel(grid, title=f"◆ {title}", title_align="left", subtitle="COSMOS INFO",
                 subtitle_align="right", border_style=head, padding=(1, 2), expand=False)


class ImageCard(ModalScreen):
    CSS = """
    ImageCard { background: $background 30%; }
    #card { width: auto; height: auto; }
    """
    BINDINGS = [("escape", "dismiss"), ("q", "dismiss"), ("o", "open"), ("enter", "open")]

    def __init__(self, blob, canvas_size=None) -> None:
        super().__init__()
        self.blob = blob
        self.canvas_size = canvas_size  # (w, h) of the canvas, for side placement
        # remote items carry their registry entry (their raster lives in the
        # cache dir, with no links.json beside it); local files read the sidecar
        self.meta = blob.meta if blob.meta is not None else (
            meta_for(blob.fid.realpath) if blob.fid else {})
        self.link = self.meta.get("url", "")
        self.frames: list = []  # decoded video frames; [] => still poster
        self._frame_idx = 0
        self._play_timer = None
        self._play_gen = 0  # token: a queued tick from a closed card must not paint

    def compose(self):
        yield Static(build_card(self.blob.fid, self.meta), id="card")

    # --- video playback (decode on a worker, animate on the app thread) --------
    @work(thread=True)
    def _decode(self, src: str, aw: int, ah: int, gen: int) -> None:
        """Worker: read the clip, return immutable blobs. Every field it feeds is
        set back on the app thread, and a stale gen is dropped there."""
        self.app.call_from_thread(self._frames_ready, video_frames(src, aw, ah), gen)

    def _frames_ready(self, frames: list, gen: int) -> None:
        if gen != self._play_gen or not frames:
            return  # card closed mid-decode, or decode failed => keep the poster
        self.frames = frames
        self._play_timer = self.set_interval(1 / PLAY_FPS, lambda: self._advance(gen))

    def _advance(self, gen: int) -> None:
        if gen != self._play_gen or not self.frames or not self.is_mounted:
            return  # superseded / torn down (set_interval.stop can't cancel a
                    # callback already queued, and #card is gone after unmount)
        self._frame_idx += 1
        self.query_one("#card", Static).update(
            build_card(self.blob.fid, self.meta,
                       self.frames[self._frame_idx % len(self.frames)]))

    def _stop_playback(self) -> None:
        self._play_gen += 1  # invalidate anything already queued
        if self._play_timer is not None:
            self._play_timer.stop()
            self._play_timer = None

    def on_unmount(self) -> None:
        self._stop_playback()

    def on_mount(self) -> None:
        src = self.meta.get("src")
        if self.blob.kind == "video" and src:
            aw, ah = card_image_size(self.meta, self.blob.fid)
            self._decode(src, aw, ah, self._play_gen)  # lazy: decode on open, not on scan
        # open to the side of the image: opposite horizontal half, matching vertical band
        h, v = "center", "middle"
        if self.canvas_size and self.blob.rect is not None:
            cw, ch = self.canvas_size
            r = self.blob.rect
            h = "right" if (r.x + r.w / 2) < cw / 2 else "left"
            cy = r.y + r.h / 2
            v = "top" if cy < ch / 3 else "bottom" if cy > 2 * ch / 3 else "middle"
        self.styles.align = (h, v)
        self.query_one("#card").styles.margin = (1, 2)

    def action_open(self) -> None:
        if self.link:
            webbrowser.open(self.link)

    def on_click(self, event: events.Click) -> None:
        # ponytail: rapid clicks fire on_click again after pop; only dismiss if still on top
        if self.is_current:
            self.dismiss()  # click outside the card dismisses
