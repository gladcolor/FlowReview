"""Launcher for the flowreview command line.

    python flowreview_cli.py --root <project> analyze --entry pkg/mod.py::func

Works under ``python -I`` (isolated mode) and from any working directory, so the
analyzed project's files and environment variables cannot shadow this package.
Nothing reachable from here imports or executes the analyzed project's code.
"""

import gc
import os
import sys

gc.set_threshold(200000, 50, 100)       # one command and it ends: looking through every parsed file again and again is a third of its time

if "--hook" in sys.argv:
    sys.dont_write_bytecode = True      # the tool can itself be inside the reviewed project

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from flowreview.cli import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
