#!/usr/bin/env python3
"""Draw all figures of the documentation next to this file.

    python3 make_figures.py              everything
    python3 make_figures.py hero teams   only these (hero, teams, task, layouts,
                                         orchestrator, super, film, orchestrator_film, telegram)

Python standard library only. The films (mosaic.mp4, mosaic.gif, orchestrator.mp4) also need ffmpeg and ImageMagick.
"""
import importlib
import sys
import time
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "src"))

# figure -> module in src/ with a function make_<figure>(folder)
FIGURES = {"hero": "hero", "teams": "flow", "task": "flow", "layouts": "layouts",
           "orchestrator": "orchestrator", "super": "supermosaic", "film": "film", "orchestrator_film": "film",
           "telegram": "telegram"}


def main():
    wanted = sys.argv[1:] or list(FIGURES)
    unknown = [name for name in wanted if name not in FIGURES]
    if unknown:
        sys.exit(f"unknown figure: {', '.join(unknown)} (choose from {', '.join(FIGURES)})")
    for name in wanted:
        start = time.time()
        getattr(importlib.import_module(FIGURES[name]), f"make_{name}")(HERE)
        print(f"{name}: {time.time() - start:.1f} s")


if __name__ == "__main__":
    main()
