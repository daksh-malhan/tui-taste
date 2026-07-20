"""Ingest a remote item: a cosmos.so image (downloaded) or an archive.org item
(registry entry only — the raster is cached elsewhere, never in the images folder).

Usage: python -m tui_taste.fetch <url> [<url> ...]
"""

import html as _html
import json
import logging
import os
import pathlib
import re
import sys
import threading
import urllib.parse
import urllib.request

log = logging.getLogger("tui_taste")

IMAGES_DIR = pathlib.Path(__file__).resolve().parent.parent / "images"
_UA = {"User-Agent": "Mozilla/5.0"}
# match the og:image meta specifically, not the first cdn url anywhere on the page
_OG_RE = re.compile(r'<meta[^>]+og:image[^>]*>', re.I)
_CONTENT_RE = re.compile(r'content=["\']([^"\']+)["\']')
_CDN_RE = re.compile(r"cdn\.cosmos\.so/([0-9a-f-]{36})")
_PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
LINKS_NAME = "links.json"  # {uuid: meta dict} sidecar in the images folder
# scraped info for the summary card (see _scrape); old entries may be a bare url str
_LD_RE = re.compile(r'<script type="application/ld\+json"[^>]*>(.*?)</script>', re.S)
_OGDESC_RE = re.compile(r'<meta[^>]+og:description[^>]*>', re.I)
# fetch worker (`w`) and the launch enrich worker can both write links.json =>
# serialize the read-modify-write so neither clobbers the other's update.
_LINKS_LOCK = threading.Lock()


def load_links(folder) -> dict:
    """The collage's item registry ({key: meta}); {} if missing/corrupt.
    The one reader — app's scan and the landing counts go through it too."""
    try:
        return json.loads((pathlib.Path(folder) / LINKS_NAME).read_text())
    except (OSError, ValueError):
        return {}  # missing/corrupt => no recorded links


def is_remote(entry) -> bool:
    """`src` is the single marker for a remote item — one with no file in the
    collage folder, whose raster is resolved through the cache instead."""
    return isinstance(entry, dict) and bool(entry.get("src"))


def _write_links(folder: pathlib.Path, links: dict) -> None:
    p = folder / LINKS_NAME
    tmp = p.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(links, indent=0))
    tmp.replace(p)  # atomic: a concurrent reader sees old-or-new, never a partial write


def _record_meta(folder: pathlib.Path, uuid: str, meta: dict) -> None:
    with _LINKS_LOCK:
        links = load_links(folder)
        cur = links.get(uuid)
        if isinstance(cur, dict) and cur.get("author"):
            return  # already enriched; keep first real scrape
        links[uuid] = meta  # new, or upgrade a legacy url-only / unscraped entry
        _write_links(folder, links)


def _record_link(folder: pathlib.Path, uuid: str, url: str) -> None:
    _record_meta(folder, uuid, {"url": url})  # url-only record (tests / minimal)


def meta_for(path: str) -> dict:
    """Scraped metadata for an image file (url/author/date/source/tags/size);
    {} if never ingested via `w`. Tolerates old url-string entries."""
    e = load_links(pathlib.Path(path).parent).get(pathlib.Path(path).stem)
    if isinstance(e, dict):
        return e
    return {"url": e} if isinstance(e, str) else {}


def _needs_enrich(entry) -> str | None:
    """The url to (re)scrape if this entry has no scraped fields yet, else None.
    A page that scraped clean but had no data is marked `enrich_failed` so it is
    not retried every launch (a fresh `w` still re-records it)."""
    if isinstance(entry, str):
        return entry  # legacy url-only
    if not isinstance(entry, dict) or entry.get("src"):
        return None  # `src` marks a remote (archive.org) entry — the same marker
                     # App._scan_remote keys off. The cosmos scraper would find no
                     # author there and overwrite it with an enrich_failed stub.
    if not entry.get("author") and not entry.get("enrich_failed"):
        return entry.get("url")
    return None


def enrich(folder) -> int:
    """Re-scrape legacy / unscraped links.json entries in place; returns the
    count actually enriched. Network happens outside the file lock; a transient
    offline error leaves the entry for the next launch, a fetched-but-dataless
    page is marked so it isn't retried forever."""
    folder = pathlib.Path(folder)
    todo = [(u, url) for u, e in load_links(folder).items()
            if (url := _needs_enrich(e))]
    updates: dict[str, dict] = {}
    for uuid, url in todo:
        try:
            html = http_get(url).decode("utf-8", "replace")
        except Exception:
            continue  # offline/transient: retry next launch
        _, meta = _scrape(html, url)
        updates[uuid] = meta if meta.get("author") else {"url": url, "enrich_failed": True}
    if not updates:
        return 0
    with _LINKS_LOCK:  # merge under lock so a concurrent fetch isn't clobbered
        links = load_links(folder)
        for uuid, meta in updates.items():
            cur = links.get(uuid)
            if isinstance(cur, dict) and cur.get("author"):
                continue  # a fetch enriched it meanwhile — leave it
            links[uuid] = meta
        _write_links(folder, links)
    return sum(1 for m in updates.values() if m.get("author"))


def link_for(path: str) -> str:
    """Recorded cosmos source page for an image file; "" if never ingested via
    `w` (no fabricated cdn link). Persists across sessions via links.json."""
    return meta_for(path).get("url", "")


def _scrape(html: str, url: str) -> tuple[str | None, dict]:
    """(image uuid, summary metadata) from a cosmos element page.

    Reads the JSON-LD ImageObject (author/date/source/size/title) plus the
    og:description tag blurb. uuid still comes from og:image (the reliable path)."""
    meta: dict = {"url": url}
    img = None
    for m in _LD_RE.finditer(html):
        try:
            d = json.loads(m.group(1))
        except ValueError:
            continue
        if d.get("@type") == "ImageObject":
            img = d
            break
    if img:
        author = img.get("author") or {}
        same = img.get("sameAs")
        meta.update(
            title=img.get("name", ""),
            author=author.get("name", ""),
            author_url=author.get("url", ""),
            date=str(img.get("datePublished", ""))[:10],  # YYYY-MM-DD
            source=same if isinstance(same, str) else "",
            w=img.get("width"),
            h=img.get("height"),
        )
    dm = _OGDESC_RE.search(html)
    if dm:
        c = _CONTENT_RE.search(dm.group(0))
        if c:
            desc = _html.unescape(c.group(1))
            meta["desc"] = desc
            if "May present:" in desc:  # cosmos puts the tag list after this marker
                meta["tags"] = desc.split("May present:", 1)[1].strip().rstrip(".")
    return _image_uuid(html), meta


def http_get(url: str, timeout: float = 30) -> bytes:
    """One UA + explicit-timeout GET, shared with cache.py so there is a single
    place where this app touches the network synchronously."""
    req = urllib.request.Request(url, headers=_UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def _image_uuid(html: str) -> str | None:
    tag = _OG_RE.search(html)
    if not tag:
        return None
    content = _CONTENT_RE.search(tag.group(0))
    if not content:
        return None
    m = _CDN_RE.search(_html.unescape(content.group(1)))
    return m.group(1) if m else None


def fetch(url: str, dest: pathlib.Path = IMAGES_DIR) -> tuple[pathlib.Path, bool]:
    """Download the cosmos image at `url`, save as <uuid>.png.

    Returns (path, was_new); was_new is False when the image was already present
    (dedup — same cosmos image fetched before).
    """
    uuid, meta = _scrape(http_get(url).decode("utf-8", "replace"), url)
    if uuid is None:
        raise ValueError(f"no cosmos og:image found at {url}")
    dest.mkdir(parents=True, exist_ok=True)
    out = dest / f"{uuid}.png"
    _record_meta(dest, uuid, meta)  # remember source + scraped info (also for dedup hits)
    if out.exists():
        return out, False  # dedup: same cosmos image already fetched

    # ponytail: png (lossless) + no ?w= = native res. Measured: larger w only
    # upscales/interpolates (loses real detail), default webp is lossy VP8.
    data = http_get(f"https://cdn.cosmos.so/{uuid}?format=png")
    if not data.startswith(_PNG_MAGIC):  # error/HTML body => don't poison dedup
        raise ValueError(f"cosmos returned non-PNG for {uuid}")
    out.write_bytes(data)
    return out, True


# --- archive.org ------------------------------------------------------------
# Items are NOT downloaded into the images folder; ingest only records a
# links.json entry ({identifier: meta}) and the renderer resolves `src` through
# its own disposable cache. Dedup is by identifier, as cosmos dedups by uuid.
_ARCHIVE_RE = re.compile(
    r"^https?://(?:www\.)?archive\.org/(?:details|download|metadata|embed)/([^/?#]+)", re.I)
_IMG_FORMATS = ("jpeg", "jpg", "png", "gif", "tiff", "bmp", "webp")
_VID_EXTS = (".mp4", ".m4v", ".webm", ".ogv", ".mpeg", ".mpg", ".avi", ".mkv", ".mov")
# preference order for the playable video derivative: IA's own h.264 mp4 first
_VID_FORMATS = ("h.264 ia", "h.264", "mpeg4", "512kb mpeg4", "webm", "ogg video")
# formats a browser (and Pillow, cheaply) handles; TIFF/JP2 originals are not
_WEB_IMG_EXTS = (".jpg", ".jpeg", ".png", ".gif", ".webp")
_MIN_IMG_BYTES = 20_000  # below this it is an icon/stub, not the item's picture
# only these mediatypes make a collage; see _kind_of
ARCHIVE_MEDIATYPES = "(mediatype:image OR mediatype:movies)"


def archive_id(url: str) -> str | None:
    """The item identifier in an archive.org URL, or None if it isn't one."""
    m = _ARCHIVE_RE.match(url.strip())
    return urllib.parse.unquote(m.group(1)) if m else None


def _joined(v) -> str:
    """archive.org fields are str-or-list-of-str depending on the item."""
    if isinstance(v, list):
        return ", ".join(str(x) for x in v if x)
    return str(v) if v else ""


def _size(f: dict) -> int:
    try:
        return int(f.get("size") or 0)
    except (TypeError, ValueError):
        return 0


def _pick_file(files: list[dict], kind: str) -> dict | None:
    """The one file to render. Video: the smallest playable derivative in format
    preference order, so decode stays cheap. Images: the smallest *web* derivative
    (JPEG/PNG) — an archival TIFF/JP2 original is often hundreds of MB and
    sometimes 500s on download, and we only ever need a few hundred pixels.
    Thumbnails are excluded: that is what `poster` is for.
    ponytail: no resolution/bitrate parsing — size is the only ranking signal."""
    if kind == "video":
        for want in _VID_FORMATS:
            hit = [f for f in files if str(f.get("format", "")).lower() == want]
            if hit:
                return min(hit, key=_size)
        hit = [f for f in files if str(f.get("name", "")).lower().endswith(_VID_EXTS)]
        return min(hit, key=_size) if hit else None
    hit = [f for f in files if _is_image(f)]
    web = [f for f in hit if _ext(f) in _WEB_IMG_EXTS]
    # prefer a web derivative; among equals take the smallest that isn't a stub
    pool = web or hit
    real = [f for f in pool if _size(f) >= _MIN_IMG_BYTES] or pool
    return min(real, key=_size) if real else None


def _ext(f: dict) -> str:
    return os.path.splitext(str(f.get("name", "")).lower())[1]


def _is_image(f: dict) -> bool:
    fmt = str(f.get("format", "")).lower()
    if "thumb" in fmt or "item tile" in fmt or "item image" in fmt:
        return False
    return fmt in _IMG_FORMATS or _ext(f) in tuple(f".{e}" for e in _IMG_FORMATS)


def _kind_of(mediatype: str) -> str | None:
    """"image"/"video", or None when the item is not something we can show.

    Anything outside image/movies (audio, texts, software...) is skipped rather
    than guessed at: an audio item's only renderable file is usually a waveform
    spectrogram PNG, and a survey full of those is pure noise."""
    if mediatype in ("movies", "video"):
        return "video"
    if mediatype == "image":
        return "image"
    return None


def archive_meta(identifier: str) -> dict | None:
    """links.json entry for an archive.org item, or None if it can't be used
    (network error, malformed JSON, or no renderable file). Never raises —
    a bad item is skipped-and-logged so a bulk import survives it."""
    url = f"https://archive.org/metadata/{urllib.parse.quote(identifier)}"
    try:
        doc = json.loads(http_get(url, timeout=20))
    except Exception as e:
        log.warning("archive metadata failed (%s): %s", identifier, e)
        return None
    md = doc.get("metadata") if isinstance(doc, dict) else None
    if not isinstance(md, dict):
        log.warning("archive item has no metadata block: %s", identifier)
        return None
    files = [f for f in (doc.get("files") or []) if isinstance(f, dict)]
    kind = _kind_of(str(md.get("mediatype", "")).lower())
    if kind is None:
        log.warning("archive item is not an image or a movie: %s", identifier)
        return None
    picked = _pick_file(files, kind)
    if picked is None:
        log.warning("archive item has no usable %s file: %s", kind, identifier)
        return None
    ident = urllib.parse.quote(identifier)
    entry = {
        "url": f"https://archive.org/details/{ident}",
        "kind": kind,
        "src": f"https://archive.org/download/{ident}/"
               f"{urllib.parse.quote(str(picked.get('name', '')))}",
        "poster": f"https://archive.org/services/img/{ident}",
        "author": _joined(md.get("creator")),
        "title": _joined(md.get("title")),
        "tags": _joined(md.get("subject")),
        "date": _joined(md.get("date"))[:10],
        "source": "archive.org",
    }
    # real source dimensions so the card reports the item, not the cached raster.
    # archive.org lists these per file on most (not all) image/video derivatives.
    w, h = _int_or_none(picked.get("width")), _int_or_none(picked.get("height"))
    if w and h:
        entry["w"], entry["h"] = w, h
    return entry


def _int_or_none(v) -> int | None:
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def _record_remote(folder: pathlib.Path, ident: str, meta: dict) -> bool:
    """Add a remote entry to links.json; False if the identifier is already
    registered (dedup). Shares the lock + atomic write with the cosmos path."""
    folder.mkdir(parents=True, exist_ok=True)
    with _LINKS_LOCK:
        links = load_links(folder)
        if ident in links:
            return False
        links[ident] = meta
        _write_links(folder, links)
        return True


def archive_search(query: str, rows: int = 20) -> list[str]:
    """Item identifiers for a bulk search. [] on any network/JSON problem."""
    qs = urllib.parse.urlencode({"q": f"({query}) AND {ARCHIVE_MEDIATYPES}",
                                 "output": "json",
                                 "rows": max(1, int(rows)), "page": 1,
                                 "fl[]": "identifier"})
    try:
        doc = json.loads(http_get(f"https://archive.org/advancedsearch.php?{qs}", timeout=15))
        docs = doc["response"]["docs"]
    except Exception as e:
        log.warning("archive search failed (%s): %s", query, e)
        return []
    return [d["identifier"] for d in docs
            if isinstance(d, dict) and isinstance(d.get("identifier"), str)]


def import_search(query: str, rows: int, folder, should_stop=None) -> int:
    """Search archive.org and register every usable hit in `folder`'s
    links.json. Returns the count added. Blocking — call it from a worker.

    `should_stop()` is polled between items so a long survey abandons promptly
    when the app is shutting down; without it a 100-row import holds the process
    open for minutes after the user typed `quit`."""
    folder = pathlib.Path(folder)
    added = 0
    for ident in archive_search(query, rows):
        if should_stop is not None and should_stop():
            log.info("archive import cancelled after %d items", added)
            break
        meta = archive_meta(ident)
        if meta and _record_remote(folder, ident, meta):
            added += 1
    return added


def ingest(url: str, dest: pathlib.Path = IMAGES_DIR) -> tuple[pathlib.Path | None, bool]:
    """Ingest one link. archive.org => (None, was_new): a registry entry only,
    no file in the images folder. Anything else => the cosmos download path."""
    ident = archive_id(url)
    if ident is None:
        return fetch(url, dest=dest)
    meta = archive_meta(ident)
    if meta is None:
        raise ValueError(f"archive.org item unusable: {ident}")
    return None, _record_remote(pathlib.Path(dest), ident, meta)


def main() -> None:
    if len(sys.argv) < 2:
        sys.exit("usage: python -m tui_taste.fetch <cosmos-or-archive-url> ...")
    for url in sys.argv[1:]:
        path, new = ingest(url)
        print(path or archive_id(url), "" if new else "(already exists)")


if __name__ == "__main__":
    main()
