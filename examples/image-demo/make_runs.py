"""Record the two runs of this example.

    python make_runs.py

This RUNS ``project/restore.py`` (it needs NumPy) under the optional recorder,
once with a wobble the repair can handle and once with one it cannot, and
writes ``runs/r_wobble_6.json`` and ``runs/r_wobble_11.json``. The records hold
small previews of every image the steps produced.
"""

import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
RECORDER = os.path.join(REPO, "python", "flowreview_record.py")
RUNS = [
    ("r_wobble_6", "wobble 6 px: within the search range", 6.0),
    ("r_wobble_11", "wobble 11 px: beyond the search range", 11.0),
]


def record(project, out_dir):
    """Record every run of RUNS for ``project`` into ``out_dir``; returns the files written."""
    files = []
    for run_id, label, amplitude in RUNS:
        out = os.path.join(out_dir, run_id + ".json")
        subprocess.run(
            [sys.executable, RECORDER, "--root", project, "--entry", "restore.py::main", "--out", out,
             "--label", label, "--run-id", run_id, "--param", "amplitude=%s" % amplitude,
             "--call-json", json.dumps({"kwargs": {"amplitude": amplitude}})],
            check=True, stdout=subprocess.DEVNULL)
        files.append(out)
    return files


if __name__ == "__main__":
    for path in record(os.path.join(HERE, "project"), os.path.join(HERE, "runs")):
        with open(path, encoding="utf-8") as f:
            rec = json.load(f)
        print("%s  %s  result %s  %d previews, %d KB" % (
            os.path.relpath(path, HERE), rec["status"], rec["result"]["repr"],
            len(rec.get("previews") or {}), os.path.getsize(path) // 1024))
