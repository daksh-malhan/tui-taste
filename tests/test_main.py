from tui_taste.__main__ import build_app


def test_plain_opens_landing():
    # plain command opens the landing page (positional folder no longer builds a scene)
    app = build_app([])
    assert app.start_on_landing is True
    assert app.cell_aspect == 2.0


def test_args_parsed():
    app = build_app(["pics", "--cell-aspect", "1.5", "--seed", "42"])
    assert app.start_on_landing is True
    assert app.cell_aspect == 1.5
    assert app.seed == 42
