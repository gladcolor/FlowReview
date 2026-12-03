"""Generate the data used by the canvas preview and the JS tests.

    python tools/make_preview_data.py

Writes ``tools/preview-data/demo.json`` (the imputation demo taken through the
whole review story: baseline, changed version, two real runs, review records,
a comparison plan, an AI discussion) and ``tools/preview-data/plumb.json``
(PLUMB_fork analyzed read-only, if it is present on this machine).

Each file is ``{bundle, overlays, comparison, context, settings, runs}``: what
the extension host would send to the webview, precomputed, so the canvas can be
opened in a plain browser (``tools/preview.html``) without VS Code.
"""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CLI = os.path.join(REPO, "python", "flowreview_cli.py")
OUT = os.path.join(REPO, "tools", "preview-data")
# a private project beside this folder on the owner's machine; elsewhere, point FLOWREVIEW_PLUMB at
# any Python project to get "plumb" preview data from it, or leave it: the PLUMB part is skipped
PLUMB = os.environ.get("FLOWREVIEW_PLUMB") or os.path.normpath(os.path.join(REPO, "..", "larvae", "jello_restore", "PLUMB_fork"))
PLUMB_STORE = os.path.join(REPO, "examples", "plumb", "store")


def cli(root, *args, store=None, stdin=None, env=None):
    cmd = [sys.executable, "-I", CLI, "--root", root]
    if store:
        cmd += ["--store", store]
    if stdin is not None:
        cmd += ["--stdin"]
    cmd += list(args)
    data = json.dumps(stdin).encode("utf-8") if stdin is not None else None
    proc = subprocess.run(cmd, input=data, capture_output=True, env=env)
    out = json.loads(proc.stdout.decode("utf-8"))
    if not out.get("ok"):
        raise SystemExit("CLI failed: %s\n%s" % (" ".join(args), json.dumps(out, indent=1)[:1500]))
    return out


def write(name, data):
    os.makedirs(OUT, exist_ok=True)
    path = os.path.join(OUT, name)
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    # the examples are copied to a throwaway folder to be run: where that was on this machine is nobody's business
    text = re.sub(r'[A-Za-z]:[\\/]+[^"]*?[\\/]+flowreview-preview-[A-Za-z0-9_]+', "/tmp/flowreview-preview", text)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    print("wrote %s (%d KB)" % (os.path.relpath(path, REPO), os.path.getsize(path) // 1024))


def demo():
    base = tempfile.mkdtemp(prefix="flowreview-preview-")
    # keep git from attributing the throwaway copy to an unrelated repository above it
    os.environ["GIT_CEILING_DIRECTORIES"] = base
    env = dict(os.environ)
    try:
        src = os.path.join(REPO, "examples", "imputation-demo")
        work = os.path.join(base, "imputation-demo")
        shutil.copytree(src, work, ignore=shutil.ignore_patterns(
            ".flowreview", "__pycache__", "outputs", "runs"))
        sys.path.insert(0, work)
        import make_demo
        make_demo.RECORDER = os.path.join(REPO, "python", "flowreview_record.py")
        project = os.path.join(work, "project")
        entry = "run_analysis.py::main"

        def c(*args, stdin=None):
            return cli(project, *args, stdin=stdin, env=env)

        make_demo.use("v1", project)
        g1 = c("analyze", "--entry", entry)["graphVersion"]
        c("baseline", "confirm", "--human", "--by", "reviewer",
          "--note", "median fitted on the training set")
        v1 = make_demo.record("v1", project, os.path.join(work, "runs"), os.path.join(work, "outputs"))
        v2 = make_demo.record("v2", project, os.path.join(work, "runs"), os.path.join(work, "outputs"))
        g2 = c("analyze", "--entry", entry)["graphVersion"]
        c("run", "import", v1, v2)
        snap = c("graph")["snapshot"]
        med = next(n for n in snap["nodes"]
                   if n["label"] == "column_median" and "medians" in n["mutates"])
        split = next(n for n in snap["nodes"] if n["label"] == "split_rows")
        c("review", "add", "--target", "node:" + med["id"], "--kind", "ai_inference",
          "--author", "ai:assistant", "--content",
          "Held-out rows enter the median here, so the test set takes part in the estimate. "
          "The estimated effect moves from 4.375 to 4.6 on the fixed input.")
        c("review", "add", stdin={"target": "node:" + med["id"], "kind": "decision",
                                  "status": "confirmed", "human": True, "by": "reviewer",
                                  "content": "仅允许训练集参与拟合 (only the training set may be used to fit)."})
        c("review", "add", stdin={"target": "node:" + split["id"], "kind": "question",
                                  "human": True, "by": "reviewer",
                                  "content": "Is a fixed every-third-row split acceptable, or should it be stratified by group?"})
        exp = c("experiment", "save", stdin={
            "node": med["id"], "human": True, "by": "reviewer",
            "title": "Median source: training rows vs all rows",
            "replace": "column_median(train) -> column_median(train + test)",
            "keep_fixed": "data/measurements.csv and the deterministic split",
            "criteria": "medians, imputed test rows, estimated effect",
            "run_a": "r_demo_v1", "run_b": "r_demo_v2"})["experiment"]
        ctx = c("context", "--save", stdin={
            "select": med["id"], "run": "r_demo_v1,r_demo_v2",
            "question": "测试集是否参与估计？ (Does the test set take part in the estimate?)"})
        answer = ("Yes. In this version the median is fitted on `train + test` "
                  "[[fr:node:%s@%s]], so held-out rows take part in the estimate. Basis: static "
                  "source, and runs [[fr:run:r_demo_v1]] vs [[fr:run:r_demo_v2]] where `medians` "
                  "differ [[fr:obs:r_demo_v2/%s]]. In the baseline [[fr:node:%s@%s]] only `train` "
                  "is read. Not established by this evidence: behavior on other datasets."
                  % (med["id"], g2, med["id"], med["id"], g1))
        c("discussion", "save", ctx["discussion"], stdin={"answer": answer, "author": "ai:assistant"})
        bundle = c("bundle")["bundle"]
        overlays = {}
        for run in ("r_demo_v1", "r_demo_v2"):
            overlays[run] = c("run", "overlay", run)["overlay"]
        old = {"bundle": c("bundle", "--version", g1)["bundle"],
               "overlays": {"r_demo_v1": c("run", "overlay", "r_demo_v1", "--version", g1)["overlay"]}}
        data = {
            "bundle": bundle, "overlays": overlays,
            "comparison": c("run", "compare", "r_demo_v1", "r_demo_v2")["comparison"],
            "context": c("context", "--select", med["id"], "--run", "r_demo_v1,r_demo_v2",
                         "--question", "Does the test set take part in the estimate?"),
            "runs": {r: c("run", "show", r)["run"] for r in ("r_demo_v1", "r_demo_v2")},
            "versions": {g1: old},
            "ids": {"median": med["id"], "split": split["id"], "experiment": exp["id"],
                    "baseline": g1, "current": g2},
            "settings": {"language": "en", "userName": "reviewer", "root": "(preview)",
                         "entry": entry, "pinnedVersion": None, "store": "(preview)"},
        }
        write("demo.json", data)
        # the project overview page (tools/overview.html?data=demo)
        write("overview-demo.json", {
            "overview": c("overview")["overview"], "canvas": {"entry": entry, "data": "demo"},
            "settings": {"language": "en", "root": "(preview)", "store": "(preview)/.flowreview",
                         "storeInside": True}})
    finally:
        if work in sys.path:
            sys.path.remove(work)
        shutil.rmtree(base, ignore_errors=True)


def plumb():
    if not os.path.isdir(PLUMB):
        print("PLUMB_fork not found on this machine; skipped plumb.json")
        return
    entry = "plumb/pipeline.py::restore_capture"
    # the store lives in this repository: PLUMB_fork itself is never written to
    cli(PLUMB, "analyze", "--entry", entry, store=PLUMB_STORE)
    bundle = cli(PLUMB, "bundle", "--entry", entry, store=PLUMB_STORE)["bundle"]
    write("plumb.json", {
        "bundle": bundle, "overlays": {}, "comparison": None, "context": None, "runs": {},
        "versions": {}, "ids": {},
        "settings": {"language": "en", "userName": "reviewer", "root": "(preview)",
                     "entry": entry, "pinnedVersion": None, "store": "(preview)"}})
    # the whole project as one graph (tools/preview.html?data=plumb-project)
    cli(PLUMB, "analyze", "--entry", ":project", store=PLUMB_STORE)
    write("plumb-project.json", {
        "bundle": cli(PLUMB, "bundle", "--entry", ":project", store=PLUMB_STORE)["bundle"],
        "overlays": {}, "comparison": None, "context": None, "runs": {}, "versions": {}, "ids": {},
        "settings": {"language": "en", "userName": "reviewer", "root": "PLUMB_fork",
                     "entry": ":project", "pinnedVersion": None, "store": "(preview)"}})
    # the project overview page (tools/overview.html?data=plumb): a scan of the whole project
    overview = cli(PLUMB, "overview", store=PLUMB_STORE)["overview"]
    write("overview-plumb.json", {
        "overview": overview, "canvas": {"entry": entry, "data": "plumb"},
        "settings": {"language": "en", "root": "(preview)", "store": "examples/plumb/store",
                     "storeInside": False}})


def image():
    """The image example: two recorded runs whose values are pictures."""
    try:
        import numpy  # noqa: F401  (only the example itself needs it)
    except ImportError:
        print("NumPy is not installed; skipped image.json")
        return
    base = tempfile.mkdtemp(prefix="flowreview-preview-")
    os.environ["GIT_CEILING_DIRECTORIES"] = base
    env = dict(os.environ)
    src = os.path.join(REPO, "examples", "image-demo")
    try:
        project = os.path.join(base, "project")
        shutil.copytree(os.path.join(src, "project"), project, ignore=shutil.ignore_patterns(".flowreview", "__pycache__"))
        sys.path.insert(0, src)
        import make_runs
        entry = "restore.py::main"

        def c(*args):
            return cli(project, *args, env=env)

        c("analyze", "--entry", entry)
        files = make_runs.record(project, os.path.join(base, "runs"))
        c("run", "import", *files)
        ids = [r[0] for r in make_runs.RUNS]
        previews = {}
        for path, run in zip(files, ids):
            with open(path, encoding="utf-8") as f:
                for key, data in (json.load(f).get("previews") or {}).items():
                    previews[run + "/" + key] = data
        snap = c("graph")["snapshot"]
        write("image.json", {
            "bundle": c("bundle")["bundle"],
            "overlays": {run: c("run", "overlay", run)["overlay"] for run in ids},
            "comparison": c("run", "compare", ids[0], ids[1])["comparison"],
            "context": None, "runs": {run: c("run", "show", run)["run"] for run in ids},
            "versions": {}, "previews": previews,
            "ids": {label: next(n["id"] for n in snap["nodes"] if n["label"] == label)
                    for label in ("add_row_wobble", "estimate_shifts", "undo_shifts")},
            "settings": {"language": "en", "userName": "reviewer", "root": "(preview)",
                         "entry": entry, "pinnedVersion": None, "store": "(preview)"}})
    finally:
        if src in sys.path:
            sys.path.remove(src)
        shutil.rmtree(base, ignore_errors=True)


if __name__ == "__main__":
    demo()
    plumb()
    image()
