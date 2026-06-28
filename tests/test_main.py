from tui_taste.__main__ import build_app


def test_default_folder():
    app = build_app([])
    assert app.start_on_landing is True
    assert app.manifest_path.endswith("collages.json")
    assert app.cell_aspect == 2.0


def test_args_parsed():
    app = build_app(["pics", "--cell-aspect", "1.5", "--seed", "42"])
    assert app.start_on_landing is True
    assert app.cell_aspect == 1.5
    assert app.seed == 42
