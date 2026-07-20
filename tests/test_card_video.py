"""Video cards: lazy bounded frame decode, animated playback, clean stop."""

import io

import pytest
from PIL import Image

from tui_taste import cache, card
from tui_taste.app import TuiTasteApp
from tui_taste.card import ImageCard
from tui_taste.convert import AsciiBlob


@pytest.fixture(autouse=True)
def _cache_home(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "xdg"))


VID = {
    "url": "https://archive.org/details/reel",
    "kind": "video",
    "src": "https://archive.org/download/reel/reel.mp4",
    "poster": "https://archive.org/services/img/reel",
    "title": "Arrival",
}


def _png(size=(64, 48)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, (200, 40, 40)).save(buf, "PNG")
    return buf.getvalue()


def _fake_frames(n=3):
    return [AsciiBlob(1, 1, ((((i * 40) % 256, 0, 0), (0, 0, 0)),)) for i in range(n)]


async def _open_card(tmp_path, monkeypatch, frames=None, meta=VID):
    """Boot an app with one remote blob and push its card. Returns (app, card)."""
    monkeypatch.setattr(card, "video_frames",
                        lambda *a, **k: _fake_frames() if frames is None else frames)
    path = cache.store(meta.get("poster") or meta["src"], _png())
    (tmp_path / "links.json").write_text("{}")
    app = TuiTasteApp(folder=str(tmp_path))
    return app, path


async def test_video_card_decodes_and_animates(tmp_path, monkeypatch):
    app, path = await _open_card(tmp_path, monkeypatch)
    async with app.run_test(size=(80, 30)) as pilot:
        from tui_taste.models import Blob, FileId, Rect

        b = Blob(fid=FileId.of(str(path)), src_w=64, src_h=48, rect=Rect(0, 0, 6, 4),
                 stacked=False, renderable=None, meta=VID)
        scr = ImageCard(b, (80, 30))
        app.push_screen(scr)
        await pilot.pause()
        await app.workers.wait_for_complete()
        await pilot.pause()
        assert len(scr.frames) == 3            # decoded lazily, on card open
        assert scr._play_timer is not None     # playing
        start = scr._frame_idx
        scr._advance(scr._play_gen)
        assert scr._frame_idx == start + 1


async def test_video_card_stops_cleanly_on_close(tmp_path, monkeypatch):
    app, path = await _open_card(tmp_path, monkeypatch)
    async with app.run_test(size=(80, 30)) as pilot:
        from tui_taste.models import Blob, FileId, Rect

        b = Blob(fid=FileId.of(str(path)), src_w=64, src_h=48, rect=Rect(0, 0, 6, 4),
                 stacked=False, renderable=None, meta=VID)
        scr = ImageCard(b, (80, 30))
        app.push_screen(scr)
        await pilot.pause()
        await app.workers.wait_for_complete()
        await pilot.pause()
        # stop first, THEN read the index: reading before a live 125 ms tick and
        # asserting after it is what made this test flaky under load.
        gen = scr._play_gen
        scr._stop_playback()  # exactly what on_unmount does
        idx = scr._frame_idx
        assert scr._play_timer is None
        assert scr._play_gen != gen
        scr._advance(gen)  # a callback already queued when the card closed
        assert scr._frame_idx == idx  # stale token => no mutation
        scr.dismiss()
        await pilot.pause()


async def test_failed_decode_keeps_the_poster_still(tmp_path, monkeypatch):
    app, path = await _open_card(tmp_path, monkeypatch, frames=[])
    async with app.run_test(size=(80, 30)) as pilot:
        from tui_taste.models import Blob, FileId, Rect

        b = Blob(fid=FileId.of(str(path)), src_w=64, src_h=48, rect=Rect(0, 0, 6, 4),
                 stacked=False, renderable=None, meta=VID)
        scr = ImageCard(b, (80, 30))
        app.push_screen(scr)
        await pilot.pause()
        await app.workers.wait_for_complete()
        await pilot.pause()
        assert scr.frames == [] and scr._play_timer is None  # no crash, no animation


async def test_image_card_never_starts_playback(tmp_path, monkeypatch):
    meta = dict(VID, kind="image", poster=None)
    app, path = await _open_card(tmp_path, monkeypatch, meta=meta)
    async with app.run_test(size=(80, 30)) as pilot:
        from tui_taste.models import Blob, FileId, Rect

        b = Blob(fid=FileId.of(str(path)), src_w=64, src_h=48, rect=Rect(0, 0, 6, 4),
                 stacked=False, renderable=None, meta=meta)
        scr = ImageCard(b, (80, 30))
        app.push_screen(scr)
        await pilot.pause()
        await app.workers.wait_for_complete()
        await pilot.pause()
        assert scr.frames == [] and scr._play_timer is None


# --- real decode (no network: we author the clip ourselves) -------------------

def test_video_frames_decodes_a_real_clip_and_stays_bounded(tmp_path):
    imageio_ffmpeg = pytest.importorskip("imageio_ffmpeg")
    clip = tmp_path / "clip.mp4"
    w, h = 32, 32
    writer = imageio_ffmpeg.write_frames(str(clip), (w, h), fps=10)
    writer.send(None)
    for i in range(40):
        writer.send(bytes([i * 6 % 256, 40, 200]) * (w * h))
    writer.close()

    frames = card.video_frames(str(clip), 8, 4, limit=5)
    assert 0 < len(frames) <= 5  # bounded, never the whole clip
    assert all(f.w == 8 and f.h == 4 for f in frames)


def test_video_frames_returns_empty_on_a_bad_source(tmp_path):
    bad = tmp_path / "nope.mp4"
    bad.write_bytes(b"not a video")
    assert card.video_frames(str(bad), 8, 4) == []


def test_card_size_falls_back_to_the_raster_when_meta_has_no_dimensions(tmp_path):
    """Remote (archive.org) entries carry no w/h, so the aspect has to come off
    the cached raster — otherwise every remote card renders as a square."""
    from PIL import Image

    from tui_taste.card import CARD_IMG_W, card_image_size
    from tui_taste.models import FileId

    p = tmp_path / "wide.png"
    Image.new("RGB", (320, 180), (10, 10, 10)).save(p)
    fid = FileId.of(str(p))
    assert card_image_size({}, fid) == (CARD_IMG_W, 8)   # 16:9 at CELL_ASPECT 2.0
    assert card_image_size({}, None) == (CARD_IMG_W, CARD_IMG_W)  # nothing to go on
    # explicit w/h in the meta still wins (the cosmos path)
    assert card_image_size({"w": 100, "h": 100}, fid) == (CARD_IMG_W, 15)
