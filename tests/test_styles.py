"""Cluster 3 — 50-style pool: unique + contrast."""

from tui_taste.box import BOX_BG, build_style_pool, contrast


def test_style_pool():
    pool = build_style_pool()
    assert len(pool) == 50
    assert len(set(pool)) == 50  # all unique (normalized)
    for st in pool:
        rgb = st.color.get_truecolor()
        assert contrast((rgb.red, rgb.green, rgb.blue), BOX_BG) >= 4.5
