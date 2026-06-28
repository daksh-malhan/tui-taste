"""Fetch a cosmos.so image into the images folder.

Usage: python -m tui_taste.fetch <cosmos-url> [<cosmos-url> ...]
"""

import html as _html
import json
import pathlib
import re
import sys
import threading
import urllib.request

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


def _load_links(folder: pathlib.Path) -> dict:
    try:
        return json.loads((folder / LINKS_NAME).read_text())
    except (OSError, ValueError):
        return {}  # missing/corrupt => no recorded links


def _write_links(folder: pathlib.Path, links: dict) -> None:
    p = folder / LINKS_NAME
    tmp = p.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(links, indent=0))
    tmp.replace(p)  # atomic: a concurrent reader sees old-or-new, never a partial write


def _record_meta(folder: pathlib.Path, uuid: str, meta: dict) -> None:
    with _LINKS_LOCK:
        links = _load_links(folder)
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
    e = _load_links(pathlib.Path(path).parent).get(pathlib.Path(path).stem)
    if isinstance(e, dict):
        return e
    return {"url": e} if isinstance(e, str) else {}


def _needs_enrich(entry) -> str | None:
    """The url to (re)scrape if this entry has no scraped fields yet, else None.
    A page that scraped clean but had no data is marked `enrich_failed` so it is
    not retried every launch (a fresh `w` still re-records it)."""
    if isinstance(entry, str):
        return entry  # legacy url-only
    if isinstance(entry, dict) and not entry.get("author") and not entry.get("enrich_failed"):
        return entry.get("url")
    return None


def enrich(folder) -> int:
    """Re-scrape legacy / unscraped links.json entries in place; returns the
    count actually enriched. Network happens outside the file lock; a transient
    offline error leaves the entry for the next launch, a fetched-but-dataless
    page is marked so it isn't retried forever."""
    folder = pathlib.Path(folder)
    todo = [(u, url) for u, e in _load_links(folder).items()
            if (url := _needs_enrich(e))]
    updates: dict[str, dict] = {}
    for uuid, url in todo:
        try:
            html = _get(url).decode("utf-8", "replace")
        except Exception:
            continue  # offline/transient: retry next launch
        _, meta = _scrape(html, url)
        updates[uuid] = meta if meta.get("author") else {"url": url, "enrich_failed": True}
    if not updates:
        return 0
    with _LINKS_LOCK:  # merge under lock so a concurrent fetch isn't clobbered
        links = _load_links(folder)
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


def _get(url: str) -> bytes:
    req = urllib.request.Request(url, headers=_UA)
    with urllib.request.urlopen(req, timeout=30) as r:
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
    uuid, meta = _scrape(_get(url).decode("utf-8", "replace"), url)
    if uuid is None:
        raise ValueError(f"no cosmos og:image found at {url}")
    dest.mkdir(parents=True, exist_ok=True)
    out = dest / f"{uuid}.png"
    _record_meta(dest, uuid, meta)  # remember source + scraped info (also for dedup hits)
    if out.exists():
        return out, False  # dedup: same cosmos image already fetched

    # ponytail: png (lossless) + no ?w= = native res. Measured: larger w only
    # upscales/interpolates (loses real detail), default webp is lossy VP8.
    data = _get(f"https://cdn.cosmos.so/{uuid}?format=png")
    if not data.startswith(_PNG_MAGIC):  # error/HTML body => don't poison dedup
        raise ValueError(f"cosmos returned non-PNG for {uuid}")
    out.write_bytes(data)
    return out, True


def main() -> None:
    if len(sys.argv) < 2:
        sys.exit("usage: python -m tui_taste.fetch <cosmos-url> ...")
    for url in sys.argv[1:]:
        path, new = fetch(url)
        print(path, "" if new else "(already exists)")


if __name__ == "__main__":
    main()
