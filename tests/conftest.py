"""Shared fixtures: seeded rng, tmp image factory, color-system monkeypatch."""

import random

import pytest
from PIL import Image


@pytest.fixture
def rng():
    return random.Random(1234)


@pytest.fixture
def make_image(tmp_path):
    """Factory: write an image to tmp_path, return its path.

    color: solid RGB fill, or a callable(x, y) -> RGB for per-pixel control.
    """

    def _make(name="img.png", size=(8, 8), color=(128, 128, 128), mode="RGB"):
        w, h = size
        img = Image.new(mode, size)
        if callable(color):
            px = img.load()
            for y in range(h):
                for x in range(w):
                    px[x, y] = color(x, y)
        else:
            img.paste(color, (0, 0, w, h))
        path = tmp_path / name
        img.save(path)
        return path

    return _make
