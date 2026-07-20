"""archive.org ingestion: URL parse, metadata mapping, file picking, dedup.

No network — every test monkeypatches `fetch.http_get` with fixture bytes."""

import json

import pytest

from tui_taste import fetch as F

META_IMAGE = {
    "metadata": {
        "identifier": "sample-image",
        "title": "A Sample Plate",
        "creator": "Ansel Nobody",
        "date": "1954-03-02T00:00:00Z",
        "subject": ["desert", "monochrome"],
        "mediatype": "image",
    },
    "files": [
        {"name": "plate_thumb.jpg", "format": "Thumbnail", "size": "900"},
        {"name": "plate.jpg", "format": "JPEG", "size": "50000"},
        {"name": "plate.png", "format": "PNG", "size": "120000"},
        {"name": "notes.txt", "format": "Text", "size": "10"},
    ],
}

META_VIDEO = {
    "metadata": {
        "identifier": "sample-movie",
        "title": "A Sample Reel",
        "creator": ["Studio One", "Studio Two"],
        "date": "1961",
        "subject": "newsreel;history",
        "mediatype": "movies",
    },
    "files": [
        {"name": "reel.mpeg", "format": "MPEG2", "size": "900000000"},
        {"name": "reel.mp4", "format": "h.264", "size": "8000000"},
        {"name": "reel.gif", "format": "Animated GIF", "size": "300"},
    ],
}

SEARCH = {
    "response": {
        "docs": [
            {"identifier": "one"},
            {"identifier": "two"},
            {"nope": "no identifier"},
            {"identifier": "three"},
        ]
    }
}


def _stub(mapping):
    """http_get replacement: url substring -> payload (dict => json bytes)."""
    def http_get(url, timeout=None):
        for key, payload in mapping.items():
            if key in url:
                if isinstance(payload, Exception):
                    raise payload
                if isinstance(payload, bytes):
                    return payload
                return json.dumps(payload).encode()
        raise AssertionError(f"unexpected fetch: {url}")
    return http_get


# --- url parsing -------------------------------------------------------------
@pytest.mark.parametrize("url,ident", [
    ("https://archive.org/details/sample-image", "sample-image"),
    ("http://archive.org/details/sample-image/page/n3", "sample-image"),
    ("https://www.archive.org/details/sample-image?x=1", "sample-image"),
    ("https://archive.org/download/sample-image/plate.jpg", "sample-image"),
    ("https://archive.org/metadata/sample-image", "sample-image"),
    ("https://archive.org/embed/sample-movie", "sample-movie"),
    ("https://www.cosmos.so/e/123", None),
    ("https://archive.org/", None),
    ("not a url", None),
])
def test_archive_id(url, ident):
    assert F.archive_id(url) == ident


# --- metadata mapping --------------------------------------------------------
META_TIFF = {  # the shape that used to make us pick a 45 MB archival original
    "metadata": {"identifier": "plate-tif", "mediatype": "image"},
    "files": [
        {"name": "plate_itemtile.jpg", "format": "Item Tile", "size": "10519"},
        {"name": "plate.tif", "format": "TIFF", "size": "45654748"},
        {"name": "plate.jpg", "format": "JPEG", "size": "3552968"},
    ],
}

META_AUDIO = {  # only renderable file is a spectrogram — not a collage item
    "metadata": {"identifier": "podcast-ep11", "mediatype": "audio"},
    "files": [
        {"name": "ep11_spectrogram.png", "format": "PNG", "size": "300000"},
        {"name": "ep11.mp3", "format": "VBR MP3", "size": "9000000"},
    ],
}


def test_image_prefers_web_derivative_over_archival_original(monkeypatch):
    monkeypatch.setattr(F, "http_get", _stub({"metadata/": META_TIFF}))
    m = F.archive_meta("plate-tif")
    assert m["src"].endswith("/plate.jpg")  # not the 45 MB .tif, not the item tile


def test_audio_item_is_skipped_not_guessed_as_image(monkeypatch):
    monkeypatch.setattr(F, "http_get", _stub({"metadata/": META_AUDIO}))
    assert F.archive_meta("podcast-ep11") is None


def test_search_filters_to_showable_mediatypes(monkeypatch):
    seen = []

    def http_get(url, timeout=None):
        seen.append(url)
        return json.dumps(SEARCH).encode()

    monkeypatch.setattr(F, "http_get", http_get)
    F.archive_search("apollo 11", 3)
    assert "mediatype%3Aimage" in seen[0] and "mediatype%3Amovies" in seen[0]


def test_import_stops_when_asked(monkeypatch, tmp_path):
    monkeypatch.setattr(F, "archive_search", lambda q, r: ["a", "b", "c"])
    seen = []

    def meta(ident):
        seen.append(ident)
        return {"url": ident, "kind": "image", "src": "s", "poster": "p"}

    monkeypatch.setattr(F, "archive_meta", meta)
    # stop after the first item: the survey must not run the whole list
    added = F.import_search("q", 3, tmp_path, should_stop=lambda: len(seen) >= 1)
    assert seen == ["a"] and added == 1

def test_image_item_maps_to_entry(monkeypatch):
    monkeypatch.setattr(F, "http_get", _stub({"metadata/": META_IMAGE}))
    m = F.archive_meta("sample-image")
    assert m["kind"] == "image"
    assert m["title"] == "A Sample Plate"
    assert m["author"] == "Ansel Nobody"
    assert m["date"] == "1954-03-02"
    assert m["tags"] == "desert, monochrome"
    assert m["source"] == "archive.org"
    assert m["url"] == "https://archive.org/details/sample-image"
    assert m["poster"] == "https://archive.org/services/img/sample-image"
    # smallest real web derivative wins — we only ever need a few hundred pixels
    assert m["src"] == "https://archive.org/download/sample-image/plate.jpg"


def test_video_item_classified_and_picks_mp4(monkeypatch):
    monkeypatch.setattr(F, "http_get", _stub({"metadata/": META_VIDEO}))
    m = F.archive_meta("sample-movie")
    assert m["kind"] == "video"
    assert m["src"] == "https://archive.org/download/sample-movie/reel.mp4"
    assert m["author"] == "Studio One, Studio Two"
    assert m["date"] == "1961"
    assert m["tags"] == "newsreel;history"


def test_records_real_dimensions_when_archive_lists_them(monkeypatch):
    """The card shows the item's true resolution, not the cached raster's, when
    archive.org exposes per-file width/height."""
    doc = {"metadata": {"identifier": "big", "mediatype": "image"},
           "files": [{"name": "art.jpg", "format": "JPEG", "size": "40000",
                      "width": "1280", "height": "1024"}]}
    monkeypatch.setattr(F, "http_get", _stub({"metadata/": doc}))
    m = F.archive_meta("big")
    assert (m["w"], m["h"]) == (1280, 1024)


def test_omits_dimensions_when_archive_does_not_list_them(monkeypatch):
    """No w/h keys rather than zeros — the card then falls back to the raster
    header, which is still a valid aspect source."""
    monkeypatch.setattr(F, "http_get", _stub({"metadata/": META_IMAGE}))
    m = F.archive_meta("sample-image")
    assert "w" not in m and "h" not in m


def test_malformed_json_returns_none(monkeypatch):
    monkeypatch.setattr(F, "http_get", _stub({"metadata/": b"<html>nope"}))
    assert F.archive_meta("bad") is None


def test_no_usable_file_returns_none(monkeypatch):
    payload = {"metadata": {"identifier": "x", "mediatype": "texts"},
               "files": [{"name": "book.txt", "format": "Text"}]}
    monkeypatch.setattr(F, "http_get", _stub({"metadata/": payload}))
    assert F.archive_meta("x") is None


def test_missing_metadata_key_returns_none(monkeypatch):
    monkeypatch.setattr(F, "http_get", _stub({"metadata/": {"files": []}}))
    assert F.archive_meta("x") is None


def test_network_error_returns_none(monkeypatch):
    monkeypatch.setattr(F, "http_get", _stub({"metadata/": OSError("offline")}))
    assert F.archive_meta("x") is None


# --- ingest + registry -------------------------------------------------------
def test_ingest_records_entry_and_dedups(tmp_path, monkeypatch):
    monkeypatch.setattr(F, "http_get", _stub({"metadata/": META_IMAGE}))
    path, new = F.ingest("https://archive.org/details/sample-image", dest=tmp_path)
    assert path is None and new is True  # remote: nothing lands in the images folder
    assert not list(tmp_path.glob("*.png"))
    links = json.loads((tmp_path / "links.json").read_text())
    assert links["sample-image"]["kind"] == "image"

    path, new = F.ingest("https://archive.org/details/sample-image", dest=tmp_path)
    assert new is False  # dedup by identifier
    assert len(json.loads((tmp_path / "links.json").read_text())) == 1


def test_ingest_unusable_item_raises(tmp_path, monkeypatch):
    monkeypatch.setattr(F, "http_get", _stub({"metadata/": b"junk"}))
    with pytest.raises(ValueError):
        F.ingest("https://archive.org/details/bad", dest=tmp_path)
    assert not (tmp_path / "links.json").exists()


def test_ingest_falls_through_to_cosmos(tmp_path, monkeypatch):
    called = {}
    monkeypatch.setattr(F, "fetch", lambda url, dest: called.setdefault("u", url) or (None, True))
    F.ingest("https://www.cosmos.so/e/abc", dest=tmp_path)
    assert called["u"] == "https://www.cosmos.so/e/abc"


# --- bulk search -------------------------------------------------------------
def test_search_returns_identifiers(monkeypatch):
    monkeypatch.setattr(F, "http_get", _stub({"advancedsearch": SEARCH}))
    assert F.archive_search("desert", 20) == ["one", "two", "three"]


def test_search_malformed_returns_empty(monkeypatch):
    monkeypatch.setattr(F, "http_get", _stub({"advancedsearch": b"<html>"}))
    assert F.archive_search("desert", 20) == []


def test_import_skips_bad_items_and_counts(tmp_path, monkeypatch):
    def http_get(url, timeout=None):
        if "advancedsearch" in url:
            return json.dumps(SEARCH).encode()
        if "/metadata/one" in url:
            return json.dumps(META_IMAGE).encode()
        if "/metadata/two" in url:
            return b"garbage"  # malformed: skipped, not fatal
        if "/metadata/three" in url:
            return json.dumps(META_VIDEO).encode()
        raise AssertionError(url)
    monkeypatch.setattr(F, "http_get", http_get)
    added = F.import_search("desert", 3, tmp_path)
    assert added == 2  # "two" skipped
    links = json.loads((tmp_path / "links.json").read_text())
    assert set(links) == {"one", "three"}  # keyed by the searched identifier
    assert links["three"]["kind"] == "video"


def test_enrich_leaves_archive_entries_alone(tmp_path, monkeypatch):
    """The cosmos scraper finds no ImageObject on an archive.org page; without a
    guard `enrich` would replace the whole mapped entry with an failure stub."""
    entry = {"url": "https://archive.org/details/an-item", "kind": "image",
             "src": "s", "poster": "p", "source": "archive.org", "author": ""}
    (tmp_path / "links.json").write_text(json.dumps({"an-item": entry}))
    monkeypatch.setattr(F, "http_get", lambda *a, **k: pytest.fail("should not fetch"))
    assert F.enrich(tmp_path) == 0
    assert json.loads((tmp_path / "links.json").read_text())["an-item"] == entry
