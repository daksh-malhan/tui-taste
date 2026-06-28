"""Collage manifest: a named scene (box text + image folder). See spec
docs/superpowers/specs/2026-06-27-multi-page-collage-design.md."""

from __future__ import annotations

import json
import logging
import os
import tempfile
from dataclasses import dataclass

log = logging.getLogger("tui_taste")


@dataclass(frozen=True)
class Collage:
    name: str  # also the box text shown for this collage
    folder: str  # absolute path to this collage's image folder


def valid_collage_name(name: str) -> bool:
    """True when a user-supplied collage name is also a single safe folder name."""
    if not name or name in {".", ".."}:
        return False
    return "/" not in name and "\\" not in name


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


def add_collage(path: str, name: str, folder: str, dry_run: bool = False) -> str | bool:
    """Append a collage manifest entry.

    Returns True on success, False for blank or duplicate data, and "malformed"
    when an existing manifest cannot be safely appended without clobbering data.
    """
    name = name.strip()
    folder = folder.strip()
    if not valid_collage_name(name) or not folder:
        return False

    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        data = []
    except (OSError, json.JSONDecodeError):
        return "malformed"

    if not isinstance(data, list):
        return "malformed"
    for entry in data:
        if not isinstance(entry, dict):
            return "malformed"
        existing = entry.get("name")
        if not isinstance(existing, str):
            return "malformed"
        if existing == name:
            return False

    if dry_run:
        return True

    data.append({"name": name, "folder": folder})
    base = os.path.dirname(os.path.abspath(path)) or "."
    os.makedirs(base, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".collages-", suffix=".json", dir=base, text=True)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
            f.write("\n")
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return True
