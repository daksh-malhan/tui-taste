"""Collage manifest: a named scene (box text + image folder). See spec
docs/superpowers/specs/2026-06-27-multi-page-collage-design.md."""

from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass

log = logging.getLogger("tui_taste")


@dataclass(frozen=True)
class Collage:
    name: str  # also the box text shown for this collage
    folder: str  # absolute path to this collage's image folder


def load_collages(path: str) -> list[Collage]:
    """Parse a collages.json manifest. Returns [] on any problem (missing /
    malformed / not-a-list / bad entry) — all-or-nothing, never half-loaded.

    `folder` entries resolve relative to the manifest's own directory, so the
    folder paths are portable once the manifest is found.
    """
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        return []
    except (OSError, json.JSONDecodeError) as e:
        log.warning("collage manifest unreadable (%s): %s", path, e)
        return []

    if not isinstance(data, list):
        log.warning("collage manifest not a list: %s", path)
        return []

    base = os.path.dirname(os.path.abspath(path))
    out: list[Collage] = []
    seen: set[str] = set()
    for entry in data:
        if not isinstance(entry, dict):
            log.warning("collage entry not an object: %r", entry)
            return []
        name, folder = entry.get("name"), entry.get("folder")
        # non-string folder would reach _scan's os.listdir (catches OSError, not
        # TypeError) and crash — reject here, before it can.
        if not (isinstance(name, str) and name and isinstance(folder, str) and folder):
            log.warning("collage entry missing/blank name or folder: %r", entry)
            return []
        if name in seen:
            log.warning("duplicate collage name %r — keeping first", name)
            continue
        seen.add(name)
        out.append(Collage(name=name, folder=os.path.join(base, folder)))
    return out
