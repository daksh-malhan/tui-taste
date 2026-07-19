"""Stats screen (`t`): aggregation + pure line builders."""

from rich.text import Text

from tui_taste.stats import aggregate, cloud_lines, hist_lines


def test_aggregate_counts_authors():
    st = aggregate([{"author": "ana"}, {"author": "ana"}, {"author": "bo"}], [])
    assert st["authors"] == [("ana", 2), ("bo", 1)]  # descending by count
    assert st["total"] == 3


def test_aggregate_splits_comma_tags():
    st = aggregate([{"tags": "plant, font"}, {"tags": "font"}], [])
    assert st["tags"] == [("font", 2), ("plant", 1)]


def test_aggregate_ignores_blank_and_missing():
    st = aggregate([{}, {"author": ""}, {"tags": " , "}, {"author": "  ana  "}], [])
    assert st["authors"] == [("ana", 1)]  # stripped, blanks dropped
    assert st["tags"] == []


def test_aggregate_counts_colors():
    st = aggregate([], ["blue", "blue", "red"])
    assert st["colors"] == [("blue", 2), ("red", 1)]


def test_aggregate_ties_sort_alphabetically():
    st = aggregate([{"author": "zoe"}, {"author": "ana"}], [])
    assert st["authors"] == [("ana", 1), ("zoe", 1)]  # stable, name-ordered ties


def test_cloud_lines_wrap_within_width():
    tags = [(f"tag{i}", 9 - i) for i in range(8)]
    for line in cloud_lines(tags, 30):
        assert isinstance(line, Text)
        assert len(line.plain) <= 30


def test_cloud_lines_include_every_tag():
    tags = [("alpha", 3), ("beta", 2), ("gamma", 1)]
    blob = " ".join(line.plain for line in cloud_lines(tags, 40))
    for name, _ in tags:
        assert name in blob


def test_cloud_lines_empty():
    assert cloud_lines([], 40) == []


def test_hist_lines_bar_scales_with_count():
    lines = hist_lines([("blue", 10), ("red", 1)], 40)
    bars = [ln.plain.count("█") for ln in lines]
    assert bars[0] > bars[1]  # the bigger count draws the longer bar


def test_hist_lines_fit_width_and_label():
    lines = hist_lines([("blue", 10), ("red", 1)], 40)
    assert all(len(ln.plain) <= 40 for ln in lines)
    assert "blue" in lines[0].plain and "10" in lines[0].plain


def test_hist_lines_empty():
    assert hist_lines([], 40) == []
