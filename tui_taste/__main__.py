"""Entry point: parse args, launch the App."""

from __future__ import annotations

import argparse
import os
import sys

from .app import TuiTasteApp
from .collage import load_collages
from .config import CELL_ASPECT


def build_app(argv: list[str]) -> TuiTasteApp:
    p = argparse.ArgumentParser(prog="tui-taste")
    p.add_argument("folder", nargs="?", default="./images")
    p.add_argument("--cell-aspect", type=float, default=CELL_ASPECT)
    p.add_argument("--seed", type=int, default=None)
    p.add_argument("--read", "-read", action="store_true",
                   help="read-only: disable adding images (w key)")
    p.add_argument("-p", "--page", default=None,
                   help="open the named collage from the manifest (multi-page mode)")
    p.add_argument("--collages", default="./collages.json",
                   help="collage manifest path (read in both landing and -p modes)")
    args = p.parse_args(argv)

    if args.page is None:  # plain command: open the landing page
        # manifest loaded for the LOAD list; resolved path stored so NEW writes back
        # to the same file. Missing/malformed => empty list, landing still works.
        return TuiTasteApp(folder=args.folder, cell_aspect=args.cell_aspect,
                           seed=args.seed, read_only=args.read,
                           collages=load_collages(args.collages),
                           start_on_landing=True,
                           manifest_path=os.path.abspath(args.collages))

    # -p NAME: manifest MUST load and contain NAME, else fail loud (no fallback).
    collages = load_collages(args.collages)
    if not collages:
        p.error(f"no collages loaded from {args.collages} (missing or malformed)")
    if not any(c.name == args.page for c in collages):
        names = ", ".join(c.name for c in collages)
        p.error(f"collage {args.page!r} not found; available: {names}")
    return TuiTasteApp(cell_aspect=args.cell_aspect, seed=args.seed,
                       read_only=args.read, collages=collages, start=args.page,
                       manifest_path=os.path.abspath(args.collages))


def main() -> None:
    build_app(sys.argv[1:]).run()


if __name__ == "__main__":
    main()
