"""URL-keyed raster cache for remote collage items.

Remote items must never write into the user's images folder, so their pixels
land in a disposable cache dir instead. Each raster is stored ONCE at the blob
size cap, so every on-canvas render *downscales* from it and stays sharp — we
never upscale, and a refresh picking a bigger blob size still reads a raster it
cannot outgrow.

Because the cache writes a real file, `FileId.of(cache_path)` keeps working and
the whole convert/layout/render pipeline stays untouched.
"""

from __future__ import annotations

import hashlib
import io
import logging
import math
import os
import uuid as _uuid
from pathlib import Path

from PIL import Image

from .config import MAX_BLOB_CELLS
from .convert import load_image
from .fetch import http_get

log = logging.getLogger("tui_taste")

# A cell packs two vertical pixels (see convert.HALF), so the pixel budget for
# a max-size blob is twice the cell cap.
MAX_RASTER_PX = 2 * MAX_BLOB_CELLS

_PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
_PNG_END = b"IEND\xaeB`\x82"  # final chunk; a short/crashed write has no trailer


def cache_dir() -> Path:
    root = os.environ.get("XDG_CACHE_HOME") or (Path.home() / ".cache")
    return Path(root) / "tui-taste"


def path_for(url: str) -> Path:
    """Where `url`'s raster lives. Pure: a hash of the URL, so the same remote
    item resolves to the same file across runs and collages."""
    return cache_dir() / f"{hashlib.sha256(url.encode()).hexdigest()[:32]}.png"


def _intact(p: Path) -> bool:
    """PNG magic + IEND trailer. Header/trailer only — `cached` runs on the app
    thread once per scanned item, so it must never decode."""
    try:
        size = p.stat().st_size
        if size < len(_PNG_MAGIC) + len(_PNG_END):
            return False
        with p.open("rb") as f:
            if f.read(len(_PNG_MAGIC)) != _PNG_MAGIC:
                return False
            f.seek(-len(_PNG_END), os.SEEK_END)
            return f.read() == _PNG_END
    except OSError:
        return False


def cached(url: str) -> Path | None:
    """The cache path when a whole raster is on disk, else None.

    A partial or non-PNG file is discarded here rather than handed to convert:
    a bad entry self-heals into a refetch instead of poisoning the render.
    """
    p = path_for(url)
    if not p.exists():
        return None
    if _intact(p):
        return p
    log.warning("discarding corrupt cache entry for %s", url)
    try:
        p.unlink()
    except OSError:
        pass
    return None


def _fit(size: tuple[int, int]) -> tuple[int, int] | None:
    """Downscale target for the pixel budget, or None if already within it."""
    w, h = size
    if w <= 0 or h <= 0 or w * h <= MAX_RASTER_PX:
        return None
    s = math.sqrt(MAX_RASTER_PX / (w * h))
    return max(1, int(w * s)), max(1, int(h * s))


def store(url: str, data: bytes) -> Path | None:
    """Normalize `data` and cache it under `url`. Returns the path, or None
    (logged) if the bytes aren't a readable image. Worker threads only — this
    decodes. The write is temp + `os.replace`, so a crash never leaves a half
    file that a later scan reads as corrupt."""
    img = load_image(io.BytesIO(data))
    if img is None:
        return None
    fit = _fit(img.size)
    if fit is not None:
        img = img.resize(fit, Image.LANCZOS)
    out = path_for(url)
    out.parent.mkdir(parents=True, exist_ok=True)
    # unique per call: two worker threads racing the same url must not share a
    # temp path, or one truncates the other mid-write and os.replace promotes it.
    tmp = out.with_suffix(f".{os.getpid()}.{_uuid.uuid4().hex}.tmp")
    try:
        img.save(tmp, "PNG")
        os.replace(tmp, out)
    except OSError as e:
        log.warning("cache write failed for %s: %s", url, e)
        tmp.unlink(missing_ok=True)
        return None
    return out


def fetch_and_store(url: str) -> Path | None:
    """Download + cache `url`'s raster. WORKER THREADS ONLY (network + decode).
    Returns the cache path, or None (logged) on any failure — a dead link just
    means the item doesn't appear, never a crash."""
    try:
        data = http_get(url)
    except Exception as e:  # urllib raises a zoo of these; none are fatal here
        log.warning("remote fetch failed %s: %s", url, e)
        return None
    return store(url, data)
