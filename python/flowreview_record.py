"""Launcher for the optional run recorder.

    python flowreview_record.py --root <project> --entry run.py::main --out runs/a.json

Unlike everything else in this folder, this EXECUTES the target program (in the
interpreter and environment you start it with). The extension never runs it.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from flowreview.recorder import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
