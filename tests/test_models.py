from tui_taste.models import Blob, FileId, Rect


def test_fileid_of_returns_realpath_and_mtime(make_image):
    p = make_image("a.png")
    fid = FileId.of(str(p))
    assert fid is not None
    assert fid.realpath == str(p.resolve())
    assert fid.mtime_ns > 0


def test_fileid_of_missing_returns_none():
    assert FileId.of("/no/such/file.png") is None


def test_fileid_frozen_hashable(make_image):
    fid = FileId.of(str(make_image("b.png")))
    assert fid in {fid}


def test_rect_area():
    assert Rect(0, 0, 4, 3).area() == 12


def test_rect_intersection_half_open():
    a = Rect(0, 0, 4, 4)
    b = Rect(2, 2, 4, 4)
    assert a.intersection(b) == Rect(2, 2, 2, 2)


def test_rect_no_intersection_returns_none():
    # half-open: touching edges do not overlap
    assert Rect(0, 0, 2, 2).intersection(Rect(2, 0, 2, 2)) is None


def test_rect_intersects():
    assert Rect(0, 0, 4, 4).intersects(Rect(3, 3, 4, 4))
    assert not Rect(0, 0, 2, 2).intersects(Rect(2, 2, 2, 2))


def test_rect_contains():
    assert Rect(0, 0, 10, 10).contains(Rect(2, 2, 3, 3))
    assert not Rect(0, 0, 4, 4).contains(Rect(2, 2, 4, 4))


def test_blob_defaults_deferred(make_image):
    fid = FileId.of(str(make_image("c.png")))
    blob = Blob(fid=fid, src_w=8, src_h=8, rect=None, stacked=False, renderable=None)
    assert blob.rect is None  # deferred
