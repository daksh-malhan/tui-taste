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


def add_collage(path: str, name: str, folder: str) -> str | bool:
    """Append {name, folder} to the manifest at `path`.

    Returns True on success; False on blank/duplicate name (no write); the string
    "malformed" if the existing file is present but not a valid manifest array
    (no write — caller must not clobber unknown data). `folder` is stored as given
    (relative to the manifest dir, matching load_collages resolution). Missing file
    => create with a single entry. Write is atomic (temp + os.replace).
    """
    if not (isinstance(name, str) and name and isinstance(folder, str) and folder):
        return False
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        data = []  # truly absent: create it
    except (OSError, json.JSONDecodeError):
        return "malformed"  # present but unreadable — never overwrite unknown data
    if not isinstance(data, list):
        return "malformed"
    for entry in data:
        if not isinstance(entry, dict):
            return "malformed"
        if entry.get("name") == name:
            return False  # duplicate name — no write
    data.append({"name": name, "folder": folder})
    tmp = f"{path}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    os.replace(tmp, path)  # atomic: a crash mid-write can't corrupt the manifest
    return True


def remove_collage(path: str, name: str) -> str | bool:
    """Drop the entry named `name` from the manifest. True on success; False if no
    such name; "malformed" if the file is present but not a valid manifest array
    (no write). The image folder is left on disk — deletion only forgets the
    manifest entry. Write is atomic (temp + os.replace)."""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        return False
    except (OSError, json.JSONDecodeError):
        return "malformed"
    if not isinstance(data, list) or any(not isinstance(e, dict) for e in data):
        return "malformed"
    kept = [e for e in data if e.get("name") != name]
    if len(kept) == len(data):
        return False  # name absent — no write
    tmp = f"{path}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(kept, f, indent=2)
    os.replace(tmp, path)
    return True
