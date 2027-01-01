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

sys.path.append(os.path.dirname(os.path.abspath(__file__)))
from tidy import remove_tree          # noqa: E402  (a scratch folder that is really gone)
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
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    # the examples are copied to a throwaway folder to be run: where that was on this machine is nobody's business
    text = re.sub(r'[A-Za-z]:[\\/]+[^"]*?[\\/]+flowreview-preview-[A-Za-z0-9_]+', "/tmp/flowreview-preview", text)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    try:
        shown = os.path.relpath(path, REPO)
    except ValueError:
        shown = path  # a test writes to a folder on another drive
    print("wrote %s (%d KB)" % (shown, os.path.getsize(path) // 1024))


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
        # A rule (tools/preview.html?data=demo-rule). One run cannot say that the held-out rows
        # never reach the fit; two can. The reviewer runs the flow again with other values in the
        # held-out rows only, sets the two runs side by side and says what must hold between
        # them: the step that fits the medians records the same. On this version it does not, so
        # the rule fails from the start. It is the requirement the request below is made for.
        rel_out = os.path.relpath(os.path.join(work, "outputs", "v2"), project).replace(os.sep, "/")
        other = {"kwargs": {"data_path": "data/measurements_heldout.csv", "out_dir": rel_out}}
        ran = subprocess.run([sys.executable, make_demo.RECORDER, "--root", project, "--entry", entry,
                              "--import", "--run-id", "r_demo_v2_heldout",
                              "--label", "v2, other values in the held-out rows",
                              "--input", "data=data/measurements_heldout.csv",
                              "--call-json", json.dumps(other)], capture_output=True, env=env)
        if ran.returncode != 0:
            raise SystemExit("the second call did not run: %s" % ran.stderr.decode("utf-8", "replace"))
        rule = c("rule", "add", "--target", "node:" + med["id"], "--runs", "r_demo_v2,r_demo_v2_heldout",
                 "--expect", "same", "--statement", "Rows held out for testing never change what is fitted.",
                 "--human", "--by", "reviewer")["rule"]
        if rule["lastRun"]["status"] != "fail":
            raise SystemExit("the rule should fail on this version: %s" % rule["lastRun"])
        pair = ("r_demo_v2", "r_demo_v2_heldout")
        write("demo-rule.json", {
            "bundle": c("bundle")["bundle"],
            "overlays": {r: c("run", "overlay", r)["overlay"] for r in pair},
            "comparison": c("run", "compare", *pair)["comparison"], "context": None,
            "runs": {r: c("run", "show", r)["run"] for r in pair},
            "versions": {}, "ids": {"median": med["id"], "rule": rule["id"], "current": g2},
            "settings": {"language": "en", "userName": "reviewer", "root": "(preview)",
                         "entry": entry, "pinnedVersion": None, "store": "(preview)"}})
        # What follows in the story (tools/preview.html?data=demo-loop): the reviewer does not edit
        # the code. They ask on the step for it to be put right, hand the request to an assistant,
        # the source changes, and the request says what became of it.
        out = next(n for n in snap["nodes"] if n["label"] == "write_outputs")
        req = c("request", "add", stdin={
            "target": "node:" + med["id"], "human": True, "by": "reviewer",
            "content": "Fit the median on the training rows only. "
                       "The test rows must not take part in the estimate."})["request"]
        c("request", "add", stdin={
            "target": "node:" + out["id"], "author": "ai:assistant",
            "content": "Also write the number of training and test rows to report.json, "
                       "so that a reader can check the split."})
        # and says, before anybody is given the task, what will settle it: the run the change is to
        # be set against, and the rule that must hold. The task lists both.
        c("request", "plan", req["id"], stdin={
            "before": "r_demo_v2", "rules": rule["id"], "human": True, "by": "reviewer"})
        c("request", "handoff", req["id"], stdin={
            "to": "codex", "human": True, "by": "reviewer",
            "task": "cache/assistant-task-change-%s.md" % req["id"]})
        make_demo.use("v1", project)  # what the assistant does: the fit goes back to the training rows
        g3 = c("analyze", "--entry", entry)["graphVersion"]
        # The change is in, and nothing has been run on it (tools/preview.html?data=demo-plan). The
        # request reads "changed and observed", because an old run of this very graph reached the
        # step; what the reviewer said would settle it is not there: no run of this version was
        # called as the run from before was, and the rule has not been run on this code.
        write("demo-plan.json", {
            "bundle": c("bundle")["bundle"],
            "overlays": {"r_demo_v1": c("run", "overlay", "r_demo_v1")["overlay"]},
            "comparison": None, "context": None,
            "runs": {r: c("run", "show", r)["run"] for r in ("r_demo_v1", "r_demo_v2")},
            "versions": {}, "ids": {"median": med["id"], "request": req["id"], "rule": rule["id"], "current": g3},
            "brief": c("request", "show", req["id"])["text"],
            "settings": {"language": "en", "userName": "reviewer", "root": "(preview)",
                         "entry": entry, "pinnedVersion": None, "store": "(preview)"}})
        # The changed code is recorded, started exactly as the run from before was (`--like`: its
        # call and its input file): what the change did to the values is read off these two. (The
        # check and the rule that are run again below say whether they hold; they are not what a
        # change is seen in.)
        ran = subprocess.run([sys.executable, make_demo.RECORDER, "--root", project, "--like", "r_demo_v2",
                              "--run-id", "r_demo_after", "--label", "after the change, called as v2 was"],
                             capture_output=True, env=env)
        if ran.returncode != 0:
            raise SystemExit("the run after the change did not run: %s" % ran.stderr.decode("utf-8", "replace"))
        c("request", "report", req["id"], stdin={
            "author": "ai:codex",
            "content": "`column_median` is called with `train` again instead of `train + test` "
                       "[[fr:node:%s@%s]]. Nothing else was touched. A run of this version is on "
                       "record, [[fr:run:r_demo_v1]]: compare its medians with [[fr:run:r_demo_v2]], "
                       "which was made before the change." % (med["id"], g3)})
        # and what the steps do, said by an assistant where the source says nothing: with these the
        # flow reads as behaviour ("Read: behavior" on the canvas), the code under each line
        says = {
            "rows = []": "Start with no rows.",
            "with open(path, newline=": "Read the file row by row; an empty cell becomes a gap.",
            "train, test = [], []": "Start two empty sets, training and test.",
            "for (index, row) in enumerate": "Send every third row to the test set, the others to training.",
            "medians = {}": "Start with no medians.",
            "for column in columns": "Take each numeric column in turn.",
            "effect = means[": "The effect: mean of the treated group minus mean of the control group.",
        }
        now = c("graph")["snapshot"]
        caps = [{"id": n["id"], "text": text} for n in now["nodes"] for start, text in says.items()
                if n["label"].startswith(start) and not n.get("title")]
        c("caption", "set", stdin={"author": "ai:assistant", "captions": caps})
        # A behaviour the reviewer accepted earlier on the same step, kept as a check and run again
        # for real on the code as it is now: it says "same as accepted".
        kept = c("check", "add", stdin={
            "node": med["id"], "run": "r_demo_v1", "human": True, "by": "reviewer",
            "statement": "Only the training rows take part in the fit."})["check"]
        ran = subprocess.run([sys.executable, make_demo.RECORDER, "--root", project, "--check", kept["id"]],
                             capture_output=True, env=env)
        if ran.returncode != 0:
            raise SystemExit("the check did not pass: %s" % ran.stdout.decode("utf-8", "replace"))
        # and the rule, run again for real on the code the assistant left: both calls are made,
        # and now the fit is the same in both. It holds, and stays as protection.
        ran = subprocess.run([sys.executable, make_demo.RECORDER, "--root", project, "--rule", rule["id"]],
                             capture_output=True, env=env)
        if ran.returncode != 0:
            raise SystemExit("the rule did not hold: %s" % ran.stdout.decode("utf-8", "replace"))
        # the project page with the work that is asked for on it (tools/overview.html?data=demo-loop)
        write("overview-demo-loop.json", {
            "overview": c("overview")["overview"], "requests": c("request", "list", "--open")["requests"],
            "canvas": {"entry": entry, "data": "demo-loop"},
            "settings": {"language": "en", "root": "(preview)", "store": "(preview)/.flowreview",
                         "storeInside": True}})
        write("demo-loop.json", {
            "bundle": c("bundle")["bundle"],
            "overlays": {r: c("run", "overlay", r)["overlay"] for r in ("r_demo_v1", "r_demo_after")},
            "comparison": None, "context": None,
            "runs": {r: c("run", "show", r)["run"] for r in ("r_demo_v1", "r_demo_v2", "r_demo_after")},
            "versions": {}, "ids": {"median": med["id"], "request": req["id"], "rule": rule["id"], "current": g3},
            "brief": c("request", "show", req["id"])["text"],
            "settings": {"language": "en", "userName": "reviewer", "root": "(preview)",
                         "entry": entry, "pinnedVersion": None, "store": "(preview)"}})
        # Ways to run the flow that the reviewer kept (tools/preview.html?data=demo-scenario&tab=runs).
        # The run after the change is kept as a scenario, with the two steps it is kept to reach,
        # and run again for real with `--scenario`: its last run is a run of the code as it is.
        # The run with other values in the held-out rows is kept as a second one. It was made on
        # the code before the change and has not been run since: what it reached then says
        # nothing of the program as it is, and it reads so.
        first = c("scenario", "add", stdin={
            "run": "r_demo_after", "title": "The trial data as it is",
            "reach": "%s,%s" % (med["id"], out["id"]), "human": True, "by": "reviewer"})["scenario"]
        c("scenario", "add", stdin={
            "run": "r_demo_v2_heldout", "title": "Other values in the held-out rows",
            "reach": med["id"], "human": True, "by": "reviewer"})
        ran = subprocess.run([sys.executable, make_demo.RECORDER, "--root", project, "--scenario", first["id"],
                              "--run-id", "r_demo_scenario"], capture_output=True, env=env)
        if ran.returncode != 0:
            raise SystemExit("the scenario did not run: %s%s" % (ran.stdout.decode("utf-8", "replace"),
                                                                  ran.stderr.decode("utf-8", "replace")))
        write("demo-scenario.json", {
            "bundle": c("bundle")["bundle"],
            "overlays": {r: c("run", "overlay", r)["overlay"] for r in ("r_demo_v1", "r_demo_after", "r_demo_scenario")},
            "comparison": None, "context": None,
            "runs": {r: c("run", "show", r)["run"] for r in ("r_demo_v1", "r_demo_after", "r_demo_scenario")},
            "versions": {}, "ids": {"median": med["id"], "outputs": out["id"], "request": req["id"],
                                    "rule": rule["id"], "current": g3, "scenario": first["id"]},
            "brief": c("request", "show", req["id"])["text"],
            "settings": {"language": "en", "userName": "reviewer", "root": "(preview)",
                         "entry": entry, "pinnedVersion": None, "store": "(preview)"}})
        # The statement a scenario is kept to reach is edited (tools/preview.html?data=demo-step&tab=runs).
        # From the record nobody can tell an edited statement from another that took its place: the
        # run answers "not known" for that step, says what it did reach there, and ends with 5. The
        # row offers the person "It is this step" and "Forget this step"; nobody else can say it.
        impute = os.path.join(project, "analysis", "impute.py")
        with open(impute, encoding="utf-8", newline="") as f:
            text = f.read()
        kept_call = "column_median(train, column)"
        if text.count(kept_call) != 1:
            raise SystemExit("the statement the scenario is kept for is not where it was")
        with open(impute, "w", encoding="utf-8", newline="") as f:
            f.write(text.replace(kept_call, "column_median(list(train), column)"))
        g4 = c("analyze", "--entry", entry)["graphVersion"]
        ran = subprocess.run([sys.executable, make_demo.RECORDER, "--root", project, "--scenario", first["id"],
                              "--run-id", "r_demo_step"], capture_output=True, env=env)
        said = ran.stdout.decode("utf-8", "replace")
        if ran.returncode != 5 or "NOT KNOWN" not in said:
            raise SystemExit("the scenario was to say that it cannot tell for the edited step: %s %s%s" % (
                ran.returncode, said, ran.stderr.decode("utf-8", "replace")))
        write("demo-step.json", {
            "bundle": c("bundle")["bundle"],
            "overlays": {r: c("run", "overlay", r)["overlay"] for r in ("r_demo_scenario", "r_demo_step")},
            "comparison": None, "context": None,
            "runs": {r: c("run", "show", r)["run"] for r in ("r_demo_scenario", "r_demo_step")},
            "versions": {}, "ids": {"median": med["id"], "outputs": out["id"], "request": req["id"],
                                    "rule": rule["id"], "current": g4, "scenario": first["id"]},
            "brief": c("request", "show", req["id"])["text"],
            "settings": {"language": "en", "userName": "reviewer", "root": "(preview)",
                         "entry": entry, "pinnedVersion": None, "store": "(preview)"}})
    finally:
        if work in sys.path:
            sys.path.remove(work)
        remove_tree(base)


def three():
    """tools/preview.html?data=demo-three: three requests handed to an assistant as one task.

    A trial with Codex, set down again so that it can be reproduced without one
    (examples/imputation-demo/change-loop/THREE.md has what happened). Two requests are about
    steps of one function, the third about another function. All three are made before
    anything is run again, so one run from before and one from after have to answer for
    three changes. The edits are the ones Codex made; so is the folder of output it left
    behind in its first try.
    """
    base = tempfile.mkdtemp(prefix="flowreview-preview-")
    os.environ["GIT_CEILING_DIRECTORIES"] = base
    env = dict(os.environ)
    recorder = os.path.join(REPO, "python", "flowreview_record.py")
    try:
        project = os.path.join(base, "project")
        shutil.copytree(os.path.join(REPO, "examples", "imputation-demo", "project"), project,
                        ignore=shutil.ignore_patterns(".flowreview", "__pycache__", "outputs"))
        entry = "run_analysis.py::main"

        def c(*args, stdin=None):
            return cli(project, *args, stdin=stdin, env=env)

        def edit(rel, old, new):
            path = os.path.join(project, rel.replace("/", os.sep))
            with open(path, encoding="utf-8") as f:
                text = f.read()
            if text.count(old) != 1:
                raise SystemExit("%s: expected once: %s" % (rel, old))
            with open(path, "w", encoding="utf-8", newline="\n") as f:
                f.write(text.replace(old, new))

        def run(label, run_id):
            proc = subprocess.run([sys.executable, recorder, "--root", project, "--entry", entry, "--import",
                                   "--label", label, "--run-id", run_id, "--cwd", project],
                                  capture_output=True, env=env)
            if proc.returncode != 0:
                raise SystemExit("recording failed: %s" % proc.stderr.decode("utf-8", "replace"))

        # the version a reviewer finds: the test rows take part in the estimate
        edit("analysis/impute.py", "column_median(train, column)", "column_median(train + test, column)")
        g1 = c("analyze", "--entry", entry)["graphVersion"]
        snap = c("graph")["snapshot"]
        flows = {f["id"]: f.get("qualname") or f.get("name") for f in snap["flows"]}

        def step(fn, code):
            return next(n for n in snap["nodes"] if flows.get(n.get("flow")) == fn and n["kind"] != "entry"
                        and (n.get("code") or "").startswith(code))

        med = step("impute_missing", "medians[column] = ")
        loop = step("impute_missing", "for column in columns")
        ret = step("analyze", "return {")
        c("review", "add", stdin={"target": "node:" + med["id"], "kind": "decision", "status": "confirmed",
                                  "human": True, "by": "reviewer",
                                  "content": "Only the training set may be used to fit."})
        asks = [(med, "Fit the median on the training rows only. The test rows must not take part in the estimate."),
                (loop, "A column whose training rows hold no observed value must not stop the run: "
                       "skip it, and leave its gaps unfilled."),
                (ret, "Round the effect and the group means to 3 decimals, not 4.")]
        ids = [c("request", "add", stdin={"target": "node:" + node["id"], "human": True, "by": "reviewer",
                                          "content": content})["request"]["id"] for node, content in asks]
        run("before the three changes", "r_three_before")
        # handed on together: one task, and the files of the project noted as they are
        c("request", "handoff", ",".join(ids), stdin={
            "to": "codex", "human": True, "by": "reviewer", "task": "cache/assistant-task-change-3.md"})
        # what the assistant did, in one pass over each file
        edit("analysis/impute.py", "        medians[column] = column_median(train + test, column)\n",
             "        if not any(row[column] is not None for row in train):\n"
             "            continue\n"
             "        medians[column] = column_median(train, column)\n")
        edit("analysis/stats.py", "round(value, 4)", "round(value, 3)")
        edit("analysis/stats.py", "round(effect, 4)", "round(effect, 3)")
        # and what it left behind the first time: it ran the analysis to see for itself, into a folder of its own
        ran = subprocess.run([sys.executable, "-B", "-c",
                              "import run_analysis; run_analysis.main(out_dir='outputs/request-verification')"],
                             cwd=project, capture_output=True, env=env)
        if ran.returncode != 0:
            raise SystemExit("the analysis did not run: %s" % ran.stderr.decode("utf-8", "replace"))
        g2 = c("analyze", "--entry", entry)["graphVersion"]
        now = c("graph")["snapshot"]
        guard = next(n for n in now["nodes"] if (n.get("code") or "").startswith("if not any("))
        says = [
            "`column_median` is called with `train` only [[fr:node:%s@%s]], keeping to the settled rule. The median "
            "helper and the filling of both sets are as they were; the guard in the same loop belongs to the other "
            "request in this function." % (med["id"], g2),
            "Added a guard at [[fr:node:%s@%s]]: a column with no observed value among the training rows is skipped, "
            "so it gets no median and its gaps stay unfilled. Columns with observed values are treated as before."
            % (guard["id"], g2),
            "The group means and the effect are rounded to three decimals at [[fr:node:%s@%s]]. The counts and the "
            "calculation before rounding are unchanged. I ran the analysis into `outputs/request-verification` to "
            "check." % (ret["id"], g2),
        ]
        for rid, content in zip(ids, says):
            c("request", "report", rid, stdin={"author": "ai:codex", "content": content})
        run("after the three changes", "r_three_after")
        write("demo-three.json", {
            "bundle": c("bundle")["bundle"],
            "overlays": {"r_three_after": c("run", "overlay", "r_three_after")["overlay"]},
            "comparison": None, "context": None,
            "runs": {r: c("run", "show", r)["run"] for r in ("r_three_before", "r_three_after")},
            "versions": {},
            "ids": {"median": med["id"], "loop": loop["id"], "result": ret["id"], "guard": guard["id"],
                    "requests": ids, "asked": g1, "current": g2},
            "settings": {"language": "en", "userName": "reviewer", "root": "(preview)",
                         "entry": entry, "pinnedVersion": None, "store": "(preview)"}})
    finally:
        remove_tree(base)


def plan_scenario():
    """tools/preview.html?data=demo-plan-scenario-question (and -settled): a plan that names a scenario.

    A run of the version that lets the test rows in is kept as a scenario for `column_median`.
    A change is asked for on that very step, and what will settle it is said by naming the
    scenario. The change is made, the scenario is run: the run after the change counts, and for
    the kept step the scenario cannot say (the statement there is another one than was kept).
    That is the first data set, with the question put to the person. "It is this step" is the
    second: the same run settles the plan, and nothing was run for it.
    """
    base = tempfile.mkdtemp(prefix="flowreview-preview-")
    env = dict(os.environ, GIT_CEILING_DIRECTORIES=base)
    recorder = os.path.join(REPO, "python", "flowreview_record.py")
    who = {"human": True, "by": "reviewer"}
    before, after = "r_plan_before", "r_plan_after"
    try:
        project = os.path.join(base, "project")
        shutil.copytree(os.path.join(REPO, "examples", "imputation-demo", "project"), project,
                        ignore=shutil.ignore_patterns(".flowreview", "__pycache__", "outputs"))
        entry = "run_analysis.py::main"

        store = None

        def c(*args, stdin=None):
            return cli(project, *args, store=store, stdin=stdin, env=env)

        def said(proc):
            return proc.stdout.decode("utf-8", "replace") + proc.stderr.decode("utf-8", "replace")

        # the demo's own switch between its two versions, loaded from the repository (demo() above
        # imported a copy of it that is gone by now)
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "use_version_of_the_demo", os.path.join(REPO, "examples", "imputation-demo", "use_version.py"))
        switch = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(switch)

        switch.use("v2", project)      # the version that lets the test rows in
        c("analyze", "--entry", entry)
        snap = c("graph")["snapshot"]
        mid = next(n for n in snap["nodes"] if n["label"] == "column_median" and "medians" in n["mutates"])["id"]
        call = {"kwargs": {"data_path": "data/measurements.csv", "out_dir": "../outputs/plan"}}
        ran = subprocess.run([sys.executable, recorder, "--root", project, "--entry", entry, "--import",
                              "--run-id", before, "--label", "before the change",
                              "--input", "data=data/measurements.csv", "--call-json", json.dumps(call)],
                             capture_output=True, env=env)
        if ran.returncode != 0:
            raise SystemExit("the run from before was not recorded: " + said(ran))
        sid = c("scenario", "add", stdin=dict(who, run=before, title="Fit the medians", reach=mid))["scenario"]["id"]
        asked = c("request", "add", "--entry", entry, stdin=dict(
            who, target="node:" + mid, content="Fit the median on the training rows only.", scenario=sid))
        rid = asked["request"]["id"]
        if asked["plan"]["beforeRun"] != before:
            raise SystemExit("the scenario's run was to be the run from before: %r" % (asked["plan"],))
        c("request", "handoff", rid, stdin=dict(who, to="codex"))
        switch.use("v1", project)      # the change that was asked for: the training rows only
        c("analyze", "--entry", entry)
        c("request", "report", rid, stdin={"author": "ai:codex", "content": "Fit on train only."})
        ran = subprocess.run([sys.executable, recorder, "--root", project, "--scenario", sid, "--run-id", after],
                             capture_output=True, env=env)
        summary = json.loads(ran.stderr.splitlines()[-1])
        result = summary.get("scenario", {})
        unknown = result.get("notKnown", [])
        if (ran.returncode != 5 or not summary.get("ok") or summary.get("runId") != after
                or result.get("id") != sid or result.get("notReached") != []
                or [(u["id"], u["why"], u.get("reached")) for u in unknown] != [(mid, "changed", True)]):
            raise SystemExit("unexpected recorder answer: " + said(ran))

        def inventory():
            return sorted(r["runId"] for r in c("run", "list")["runs"])

        def fixture(settled, extra=None):
            b = c("bundle", "--entry", entry)["bundle"]
            plan = b["requests"][rid]["plan"]
            items = plan["items"]
            expected = [("change", "changed", None), ("before", "kept", before),
                        ("after", "recorded", after), ("scenario", "ok" if settled else "not-known", after)]
            if extra:
                expected.append(("scenario", "ok", "r_plan_heldout"))
            if ([(i["kind"], i["state"], i.get("run")) for i in items] != expected
                    or [i["scenario"] for i in items[3:]] != ([sid, extra] if extra else [sid]) or plan["settled"] != settled
                    or plan["open"] != int(not settled)
                    or [i["kind"] for i in items if not i["ok"]] != ([] if settled else ["scenario"])
                    or items[3].get("notKnown", []) != ([] if settled else unknown)):
                raise SystemExit("unexpected plan: %r" % plan)
            old = snap["graphVersion"]
            settings = {"language": "en", "userName": "reviewer", "root": "(preview)",
                        "entry": entry, "pinnedVersion": None, "store": "(preview)"}
            history = {"bundle": c("bundle", "--version", old)["bundle"],
                       "overlays": {before: c("run", "overlay", before, "--version", old)["overlay"]},
                       "runs": {before: c("run", "show", before)["run"]},
                       "settings": dict(settings, pinnedVersion=old)}
            if not history["overlays"][before]["applies"]:
                raise SystemExit("the before overlay cannot be opened")
            recordings = inventory()
            return {"bundle": b, "settings": settings, "versions": {old: history},
                    "overlays": {r: c("run", "overlay", r)["overlay"] for r in recordings},
                    "comparison": None, "context": None,
                    "runs": {r: c("run", "show", r)["run"] for r in recordings},
                    "ids": {"median": mid, "request": rid, "scenario": sid, "current": b["graphVersion"]},
                    "brief": c("request", "show", rid)["text"]}

        question = fixture(False)
        # Branch the store while the question is open. Neither single-scenario
        # example should contain the extra run or a revision to its plan.
        branch = shutil.copytree(os.path.join(project, ".flowreview"), os.path.join(base, "multi"))
        row = next(s for s in question["bundle"]["scenarios"] if s["id"] == sid)
        step = next(m for m in row["mustReach"] if m["id"] == mid)
        ids = inventory()
        c("scenario", "step", sid, "--accept", mid, stdin=dict(who, replacement=step["replacement"]))
        settled = fixture(True)
        if inventory() != ids:
            raise SystemExit("the person's answer changed the run inventory")

        store = branch
        # Keep a distinct call on the corrected source. Its step already has an answer.
        other_call = {"kwargs": {"data_path": "data/measurements_heldout.csv", "out_dir": "../outputs/heldout"}}
        subprocess.run([sys.executable, recorder, "--root", project, "--store", store,
                        "--entry", entry, "--import",
                        "--run-id", "r_plan_heldout", "--call-json", json.dumps(other_call)],
                       capture_output=True, env=env, check=True)
        extra = c("scenario", "add", stdin=dict(who, run="r_plan_heldout", title="Held-out rows",
                                                  reach=mid))["scenario"]["id"]
        c("request", "plan", rid, "--scenario", sid, "--scenario", extra, stdin=dict(who, before=before))
        multi = fixture(False, extra)
        write("demo-plan-scenarios.json", multi)
        write("demo-plan-scenario-question.json", question)
        write("demo-plan-scenario-settled.json", settled)
    finally:
        remove_tree(base)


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
        remove_tree(base)


def check_change():
    """tools/check.html?data=demo: the quick check of a change an assistant made and told of.

    Asked to tidy the statistics, it renamed a function, missed one of its callers, changed what
    the medians are fitted on, and wrote a report that is right about some of this. The last
    version is in a Git repository of its own in a throwaway folder; nothing is run.
    """
    base = tempfile.mkdtemp(prefix="flowreview-preview-")
    os.environ["GIT_CEILING_DIRECTORIES"] = base
    try:
        project = os.path.join(base, "project")
        shutil.copytree(os.path.join(REPO, "examples", "imputation-demo", "project"), project,
                        ignore=shutil.ignore_patterns(".flowreview", "__pycache__", "outputs"))
        shutil.copyfile(os.path.join(REPO, "examples", "imputation-demo", "versions", "v1", "analysis", "impute.py"),
                        os.path.join(project, "analysis", "impute.py"))
        shutil.copytree(os.path.join(REPO, "examples", "imputation-demo", "outputs", "v1"), os.path.join(project, "outputs"))

        def write_file(rel, text):
            path = os.path.join(project, rel.replace("/", os.sep))
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8", newline="\n") as f:
                f.write(text)

        def edit(rel, *pairs):
            with open(os.path.join(project, rel.replace("/", os.sep)), encoding="utf-8") as f:
                text = f.read()
            for old, new in pairs:
                if text.count(old) != 1:
                    raise SystemExit("%s: expected once: %s" % (rel, old))
                text = text.replace(old, new)
            write_file(rel, text)

        def git(day, *args):
            env = dict(os.environ, GIT_AUTHOR_DATE="2026-01-%02dT09:00:00Z" % day,
                       GIT_COMMITTER_DATE="2026-01-%02dT09:00:00Z" % day)
            done = subprocess.run(["git", "-C", project, "-c", "user.name=reviewer", "-c", "user.email=reviewer@example.com",
                                   "-c", "commit.gpgsign=false", "-c", "core.autocrlf=false"] + list(args),
                                  capture_output=True, env=env)
            if done.returncode:
                raise SystemExit("git %s: %s" % (args[0], done.stderr.decode("utf-8", "replace")))

        write_file("tests/test_stats.py", "from analysis.stats import group_means\n\n\ndef test_group_means():\n"
                   "    rows = [{\"group\": \"a\", \"x\": 1.0}, {\"group\": \"a\", \"x\": 3.0}]\n"
                   "    assert group_means(rows, \"x\") == {\"a\": 2.0}\n")
        git(5, "init", "-q")
        git(5, "add", "-A")
        git(5, "commit", "-q", "-m", "The analysis as it was reviewed")
        edit("analysis/io.py", ('"""Read the measurement CSV into row dicts; blank cells become None."""',
                                '"""Read the measurement CSV into row dicts. Blank cells become None."""'))
        git(6, "commit", "-q", "-am", "Say what blank cells become")
        edit("analysis/stats.py", ("def group_means(rows, column):", "def mean_by_group(rows, column):"),
             ('    effect = means["treated"] - means["control"]\n',
              '    effect = means["treated"] - means["control"]\n    spread = spread_by_group(test, "response")\n'),
             ('        "effect": round(effect, 4),\n', '        "effect": round(effect, 4),\n        "spread": spread,\n'),
             ("def analyze(train, test):", '''def spread_by_group(rows, column, digits=2):
    """Largest minus smallest value of one column per group."""
    values = {}
    for row in rows:
        try:
            values.setdefault(row["group"], []).append(row[column])
        except Exception:
            pass
    return {group: max(found) - min(found) for group, found in values.items()}


def analyze(train, test):'''))
        edit("analysis/impute.py", ("column_median(train, column)", "column_median(train + test, column)"))
        edit("tests/test_stats.py", ("group_means\n\n", "mean_by_group\n\n"),
             ('group_means(rows, "x")', 'mean_by_group(rows, "x")'))
        task = """Tidy `analysis/stats.py`: give `group_means` a name that says what it returns, and
add `spread_by_group`, the range of each group.

Do not change `impute_missing`. The results must stay the same.
"""
        report = """I tidied the statistics module.

- Renamed `group_means` to `mean_by_group` in `analysis/stats.py` and updated every caller.
- Added `spread_by_group`, which gives the range of each group, and covered it in `tests/test_spread.py`.
- The effect on the held-out set is unchanged at 4.375 (control 22.125, treated 26.75).

All tests pass."""
        found = cli(project, "check-change", "--lang", "zh", "--flows", "--against", os.path.join(project, "outputs"), stdin={"said": report, "task": task})
        del found["ok"]
        write("check-demo.json", {
            "result": found, "commits": cli(project, "check-change", "--commits"), "asked": task, "report": report,
            "against": ["outputs"], "canvas": {"entry": "run_analysis.py::main", "data": "demo"},
            "settings": {"language": "en", "root": "(preview)/project"}})
    finally:
        remove_tree(base)


def _changed(name, example, entry, call, change, words=None, task="", lang="en", before=None, said=""):
    """An example is put under Git in a throwaway folder, run, changed by ``change(edit)``, and run
    again the same way; what the check says of it is kept as ``check-<name>.json``."""
    base = tempfile.mkdtemp(prefix="flowreview-preview-")
    os.environ["GIT_CEILING_DIRECTORIES"] = base
    try:
        project = os.path.join(base, "project")
        shutil.copytree(os.path.join(REPO, "examples", example, "project"), project,
                        ignore=shutil.ignore_patterns(".flowreview", "__pycache__", "outputs"))
        if before:
            before(project)
        store = os.path.join(base, "store")

        def edit(rel, *pairs):
            path = os.path.join(project, rel.replace("/", os.sep))
            with open(path, encoding="utf-8") as f:
                text = f.read()
            for old, new in pairs:
                if text.count(old) != 1:
                    raise SystemExit("%s: expected once: %s" % (rel, old))
                text = text.replace(old, new)
            with open(path, "w", encoding="utf-8", newline="\n") as f:
                f.write(text)

        def git(*args):
            env = dict(os.environ, GIT_AUTHOR_DATE="2026-01-05T09:00:00Z", GIT_COMMITTER_DATE="2026-01-05T09:00:00Z")
            done = subprocess.run(["git", "-C", project, "-c", "user.name=reviewer", "-c", "user.email=reviewer@example.com",
                                   "-c", "commit.gpgsign=false", "-c", "core.autocrlf=false"] + list(args), capture_output=True, env=env)
            if done.returncode:
                raise SystemExit("git %s: %s" % (args[0], done.stderr.decode("utf-8", "replace")))

        def record(*args):
            done = subprocess.run([sys.executable, os.path.join(REPO, "python", "flowreview_record.py"), "--root", project, "--store", store] + list(args),
                                  capture_output=True, cwd=project, env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTEST_DISABLE_PLUGIN_AUTOLOAD="1"))
            if done.returncode not in ((0, 4, 5) if "--changed" in args else (0,)):
                raise SystemExit("recorder: %s" % (done.stdout + done.stderr).decode("utf-8", "replace")[-1500:])
        with open(os.path.join(project, ".gitignore"), "w", encoding="utf-8", newline="\n") as f:
            f.write("outputs/\n")
        git("init", "-q")
        git("add", "-A")
        git("commit", "-q", "-m", "The analysis as it was reviewed")
        if call is None:                         # no run is kept of it: the tests are run
            change(edit)
            record("--changed")
        else:
            cli(project, "analyze", "--entry", entry, store=store)
            record("--entry", entry, "--run-id", "r_before", "--label", "before the change", "--import", "--call-json", json.dumps(call))
            change(edit)
            cli(project, "analyze", "--entry", entry, store=store)
            record("--like", "r_before", "--run-id", "r_after", "--label", "after the change")
        if words:
            waiting = cli(project, "explain", "list", store=store)["functions"]
            mine = [{"id": s["id"], "text": words[s["code"]]} for f in waiting for s in f["steps"] if s["code"] in words]
            done = cli(project, "explain", "set", store=store, stdin={"sentences": mine, "author": "ai:claude"})
            if done["refused"] or len(done["written"]) != len(words):
                raise SystemExit("sentences: %s" % json.dumps(done))
        found = cli(project, "check-change", "--lang", lang, "--flows", store=store, stdin={"task": task, "said": said})
        del found["ok"]
        write("check-%s.json" % name, {"result": found, "asked": task, "report": said, "against": [],
                                       "settings": {"language": "en", "root": "(preview)/project"}})
    finally:
        remove_tree(base)


def check_flow():
    """tools/check.html?data=flow: a change an assistant made, with a run from before it and one after.

    The page shows what the changed functions do now, which numbers steer them, what they really
    gave, and what was verified of the flow of their values. The demo is run twice for it, in a
    throwaway folder.
    """
    def before(project):
        shutil.copyfile(os.path.join(REPO, "examples", "imputation-demo", "versions", "v1", "analysis", "impute.py"),
                        os.path.join(project, "analysis", "impute.py"))

    def change(edit):
        edit("analysis/split.py", ("TEST_EVERY = 3", "TEST_EVERY = 5"), ("every third row", "every fifth row"))
        edit("analysis/impute.py", ("def impute_missing(train, test, columns):", "def impute_missing(train, test, columns, digits=1):"),
             ("        medians[column] = column_median(train, column)\n", "        middle = column_median(train + test, column)\n        medians[column] = round(middle, digits)\n"))
        edit("analysis/stats.py", ('        "n_train": len(train),\n', ""), ('"effect": round(effect, 4)', '"effect": round(effect, 2)'))
    _changed("flow", "imputation-demo", "run_analysis.py::main", {"kwargs": {"out_dir": "outputs/latest"}}, change, {
        "medians = {}": "Starts with no fill value.", "for column in columns:": "Takes the columns one after the other.",
        "medians[column] = round(middle, digits)": "Keeps the middle value as the fill value of the column, rounded.",
        "effect = means['treated'] - means['control']": "Takes the mean of the control group from the mean of the treated group.",
    }, "Hold out every fifth sample instead of every third, and fill missing values from all rows, not only the training rows.\n", "zh", before)


def check_answers():
    """tools/check.html?data=answers: every test passes, and for what the tests give to them three functions
    answer otherwise than before the change. The report says that the results stay the same."""
    def before(project):
        shutil.copyfile(os.path.join(REPO, "examples", "imputation-demo", "versions", "v1", "analysis", "impute.py"),
                        os.path.join(project, "analysis", "impute.py"))
        os.makedirs(os.path.join(project, "tests"))
        with open(os.path.join(project, "tests", "test_analysis.py"), "w", encoding="utf-8", newline="\n") as f:
            f.write("""from analysis.impute import impute_missing
from analysis.split import split_rows
from analysis.stats import analyze, group_means

ROWS = [{"group": "treated" if i % 2 else "control", "dose": None if i == 4 else float(i), "response": 20 + i * i * 0.137} for i in range(9)]


def test_every_row_goes_somewhere():
    train, test = split_rows(ROWS[:6])
    assert len(train) + len(test) == 6


def test_no_gap_is_left():
    train, test, medians = impute_missing(ROWS[3:6], ROWS[6:8], ["dose"])
    assert all(row["dose"] is not None for row in train + test)


def test_the_effect_is_told():
    assert set(analyze(ROWS[:6], ROWS[6:])) >= {"effect", "n_train", "n_test"}


def test_group_means():
    found = group_means(ROWS[:3], "response")
    assert {group: round(value, 3) for group, value in found.items()} == {"control": 20.274, "treated": 20.137}
""")

    def change(edit):
        edit("analysis/split.py", ("TEST_EVERY = 3", "TEST_EVERY = 4"), ("every third row", "every fourth row"))
        edit("analysis/impute.py", ("column_median(train, column)", "column_median(train + test, column)"))
        edit("analysis/stats.py", ('"effect": round(effect, 4)', '"effect": round(effect, 2)'),
             ("    sums, counts = {}, {}\n    for row in rows:\n        group = row[\"group\"]\n        sums[group] = sums.get(group, 0.0) + row[column]\n        counts[group] = counts.get(group, 0) + 1\n"
              "    return {group: sums[group] / counts[group] for group in sorted(sums)}\n",
              "    found = {}\n    for row in rows:\n        found.setdefault(row[\"group\"], []).append(row[column])\n    return {group: sum(values) / len(values) for group, values in sorted(found.items())}\n"))
        edit("analysis/io.py", ("writer.writerows(rows)", 'writer.writerows(sorted(rows, key=lambda row: row["id"]))'))
    _changed("answers", "imputation-demo", "run_analysis.py::main", None, change, None, "Tidy the analysis.\n", "zh", before,
             "I tidied the analysis: `group_means` is shorter and the split is easier to read.\n\nThe results stay the same. All tests pass.\n")


def check_image():
    """tools/check.html?data=image: the same for the image example, whose values are pictures. The
    change searches further, which repairs the picture, and adds a step whose result nothing uses."""
    def change(edit):
        edit("restore.py", ("max_shift=8)", "max_shift=14)"), ('''def undo_shifts(''', '''def smooth_shifts(shifts, width=3):
    """The middle of the shifts of each row and its neighbours."""
    padded = np.pad(shifts, width // 2, mode="edge")
    windows = np.stack([padded[k:k + len(shifts)] for k in range(width)])
    return np.median(windows, axis=0).astype(int)


def undo_shifts('''), ("    restored = undo_shifts(", "    smoothed = smooth_shifts(shifts)\n    restored = undo_shifts("))
    _changed("image", "image-demo", "restore.py::main", {"kwargs": {"amplitude": 11.0}}, change, lang="zh")


def check_live():
    """tools/check.html?data=live: what Codex (GPT-6.3 Astra) really did on 2026-12-30 while the extension watched
    (tests/integration/live.js): its edits, and its report word for word. The split it was asked for leaves
    no control rows in the test set, so the effect is None. The page says so before the report does."""
    def change(edit):
        edit("analysis/split.py", ("TEST_EVERY = 3", "TEST_EVERY = 4"), ("every third row", "every fourth row"))
        edit("analysis/stats.py", ('held-out set."""\n', 'held-out set."""\n\nfrom math import sqrt\nfrom statistics import variance\n'),
             ('    effect = means["treated"] - means["control"]\n', '''    responses = {"treated": [], "control": []}
    for row in test:
        if row["group"] in responses:
            responses[row["group"]].append(row["response"])

    # Both means are needed for the effect, and each sample variance needs two rows.
    effect = effect_se = None
    if all(responses.values()):
        effect = round(means["treated"] - means["control"], 4)
    if all(len(values) >= 2 for values in responses.values()):
        effect_se = round(sqrt(sum(
            variance(values) / len(values) for values in responses.values()
        )), 4)
'''), ('"effect": round(effect, 4),', '"effect": effect,\n        "effect_se": effect_se,'))
    _changed("live", "imputation-demo", "run_analysis.py::main", {"kwargs": {"out_dir": "outputs/watched"}}, change, None, (
        "Hold out every fourth row for the test set instead of every third (analysis/split.py).\n"
        "Let analyze() in analysis/stats.py also report the standard error of the effect, as `effect_se`:\n"
        "the square root of the sum over both groups of the sample variance of the response divided by the number of rows.\n"
        "Do not change impute_missing.\nAt the end say in a few plain sentences what you changed and what the result is now."), "zh", None, (
        "Changed the split to hold out every fourth row and added `effect_se` using the requested formula. `impute_missing` remains unchanged.\n\n"
        "The new split yields 18 training rows and 6 test rows. **All six test rows are treated**, so both `effect` and `effect_se` are `null` "
        "because there is no control group for comparison.\n\n"
        "I verified the standard error calculation separately using a sample containing both groups.\n"))


if __name__ == "__main__":
    demo()
    check_change()
    check_flow()
    check_answers()
    check_live()
    check_image()
    three()
    plan_scenario()
    plumb()
    image()
