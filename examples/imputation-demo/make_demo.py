"""Re-create the demo run records by really running both versions.

    python make_demo.py

For each version it switches the source, runs the analysis once under the
optional recorder (``python/flowreview_record.py``) and keeps the intermediate
products in ``outputs/<version>/``. The run records land in ``runs/``.
The project is left on v1 (the baseline) when it finishes.

Run it again after upgrading the analyzer: run records name the graph version
they were recorded against.
"""

import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
RECORDER = os.path.join(REPO, "python", "flowreview_record.py")
ENTRY = "run_analysis.py::main"
LABELS = {"v1": "v1 baseline: median from the training set",
          "v2": "v2 new version: median from all rows"}

sys.path.insert(0, HERE)
from use_version import use  # noqa: E402


def record(version, project=None, runs_dir=None, outputs_dir=None):
    """Switch to ``version``, run it once under the recorder, return the record path."""
    project = project or os.path.join(HERE, "project")
    runs_dir = runs_dir or os.path.join(HERE, "runs")
    out_dir = os.path.join(outputs_dir or os.path.join(HERE, "outputs"), version)
    use(version, project)
    out = os.path.join(runs_dir, "%s.json" % version)
    # relative to the project (the recorder runs with the project as working directory)
    rel_out = os.path.relpath(out_dir, project).replace(os.sep, "/")
    call = {"kwargs": {"data_path": "data/measurements.csv", "out_dir": rel_out}}
    cmd = [sys.executable, RECORDER, "--root", project, "--entry", ENTRY, "--out", out,
           "--label", LABELS[version], "--run-id", "r_demo_" + version,
           "--call-json", json.dumps(call),
           "--input", "data=data/measurements.csv"]
    for name in ("train_filled.csv", "test_filled.csv", "medians.json", "report.json"):
        cmd += ["--artifact", "%s=%s" % (name.split(".")[0], os.path.join(out_dir, name))]
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if proc.returncode != 0:
        raise SystemExit("recording %s failed:\n%s\n%s" % (version, proc.stdout, proc.stderr))
    return out


if __name__ == "__main__":
    for v in ("v1", "v2"):
        print("recorded", os.path.relpath(record(v), HERE))
    use("v1")
    print("project is back on v1 (baseline)")
