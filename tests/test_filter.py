"""Search/filter matching: haystack build, substring match, dominant color name."""

from tui_taste.convert import AsciiBlob
from tui_taste.filter import color_name, dominant_rgb, matches, search_text


def test_search_text_includes_meta_fields():
    hay = search_text({"title": "Element #7", "author": "Alice",
                       "tags": "cat, moon", "desc": "a sleepy Cat"})
    assert "element #7" in hay
    assert "alice" in hay
    assert "cat" in hay
    assert "moon" in hay
    assert hay == hay.lower()  # haystack is lowercased for case-insensitive match


def test_search_text_empty_meta():
    assert search_text({}) == ""


def test_matches_case_insensitive_substring():
    hay = search_text({"author": "Alice", "tags": "cat"})
    assert matches("ALICE", hay)
    assert matches("cat", hay)
    assert not matches("dog", hay)


def test_matches_empty_query_matches_all():
    assert matches("", "anything")
    assert matches("   ", "anything")


def test_color_name_maps_primaries():
    assert color_name((220, 20, 20)) == "red"
    assert color_name((20, 40, 210)) == "blue"
    assert color_name((30, 170, 40)) == "green"


def test_dominant_rgb_averages_cells():
    # a 1x1 blob whose single cell is pure red top+bottom => dominant is red-ish
    ab = AsciiBlob(1, 1, (((255, 0, 0), (255, 0, 0)),))
    assert color_name(dominant_rgb(ab)) == "red"
