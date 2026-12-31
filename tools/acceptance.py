"""End-to-end acceptance of spec section 8, at the model level.

    python tools/acceptance.py            # prints a checklist, exit 0 when all pass
    python tools/acceptance.py --keep     # keep the temporary working copy

It works on a throwaway copy of ``examples/imputation-demo`` and
``examples/dynamic-calls``, drives everything through the same CLI the
extension and AI assistants use, and really runs both versions of the demo
under the optional recorder. The checks follow the bullets of spec section 8;
the canvas itself is exercised separately (see docs/ACCEPTANCE.md).
"""

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

sys.path.append(os.path.dirname(os.path.abspath(__file__)))
from tidy import remove_tree          # noqa: E402  (a scratch folder that is really gone)
CLI = os.path.join(REPO, "python", "flowreview_cli.py")
ENTRY = "run_analysis.py::main"
QUESTION = "测试集是否参与估计？ (Does the test set take part in the estimate?)"
JUDGEMENT = "仅允许训练集参与拟合 (only the training set may be used to fit the median)"


class Acceptance:
    def __init__(self, verbose=True):
        self.verbose = verbose
        self.results = []
        self.base = tempfile.mkdtemp(prefix="flowreview-acceptance-")
        self.demo = os.path.join(self.base, "imputation demo")     # a space on purpose
        self.project = os.path.join(self.demo, "project")
        self.dynamic = os.path.join(self.base, "dynamic-calls")
        # keep git from attributing the throwaway copy to an unrelated repository above it
        self._ceiling = os.environ.get("GIT_CEILING_DIRECTORIES")
        os.environ["GIT_CEILING_DIRECTORIES"] = self.base
        self.env = dict(os.environ)

    # -- plumbing ------------------------------------------------------------
    def check(self, section, name, ok, detail=""):
        self.results.append({"section": section, "name": name, "ok": bool(ok), "detail": detail})
        if self.verbose:
            print("  [%s] %s%s" % ("PASS" if ok else "FAIL", name,
                                   ("  -- " + detail) if detail and not ok else ""), flush=True)
        return bool(ok)

    def section(self, title):
        if self.verbose:
            print("\n" + title, flush=True)

    def cli(self, root, *args, stdin=None):
        cmd = [sys.executable, "-I", CLI, "--root", root] + list(args)
        data = json.dumps(stdin).encode("utf-8") if stdin is not None else None
        proc = subprocess.run(cmd, input=data, capture_output=True, cwd=self.base, env=self.env)
        try:
            return json.loads(proc.stdout.decode("utf-8"))
        except ValueError:
            return {"ok": False, "error": {"code": "no-json",
                                           "message": proc.stderr.decode("utf-8", "replace")[-800:]}}

    def git(self, *args):
        try:
            proc = subprocess.run(["git", "-C", self.project] + list(args), capture_output=True,
                                  text=True, encoding="utf-8", errors="replace", env=dict(self.env, GIT_AUTHOR_NAME="demo",
                                                      GIT_AUTHOR_EMAIL="demo@example.invalid",
                                                      GIT_COMMITTER_NAME="demo",
                                                      GIT_COMMITTER_EMAIL="demo@example.invalid"))
        except OSError:
            return None
        return proc.stdout if proc.returncode == 0 else None

    def hashes(self, root):
        out = {}
        for folder, dirs, files in os.walk(root):
            dirs[:] = [d for d in dirs if d not in (".flowreview", ".git", "__pycache__")]
            for name in files:
                path = os.path.join(folder, name)
                with open(path, "rb") as f:
                    out[os.path.relpath(path, root).replace(os.sep, "/")] = \
                        hashlib.sha256(f.read()).hexdigest()
        return out

    def make_demo(self):
        sys.path.insert(0, self.demo)
        try:
            import importlib
            if "make_demo" in sys.modules:
                del sys.modules["make_demo"]
            if "use_version" in sys.modules:
                del sys.modules["use_version"]
            return importlib.import_module("make_demo")
        finally:
            sys.path.remove(self.demo)

    # -- the walk ------------------------------------------------------------
    def run(self):
        src = os.path.join(REPO, "examples", "imputation-demo")
        os.makedirs(self.demo)
        shutil.copytree(os.path.join(src, "project"), self.project,
                        ignore=shutil.ignore_patterns(".flowreview", "__pycache__", "outputs"))
        shutil.copytree(os.path.join(src, "versions"), os.path.join(self.demo, "versions"))
        for name in ("use_version.py", "make_demo.py"):
            shutil.copyfile(os.path.join(src, name), os.path.join(self.demo, name))
        shutil.copytree(os.path.join(REPO, "examples", "dynamic-calls"), self.dynamic,
                        ignore=shutil.ignore_patterns(".flowreview", "__pycache__", "EXECUTED_PROOF.txt"))
        demo = self.make_demo()
        # patch the copied helper so it uses this repository's recorder
        demo.RECORDER = os.path.join(REPO, "python", "flowreview_record.py")
        demo.use("v1", self.project)
        has_git = self.git("init", "-q") is not None
        if has_git:
            self.git("add", "-A")
            self.git("commit", "-q", "-m", "v1 baseline")
        head = (self.git("rev-parse", "HEAD") or "").strip()
        before_v1 = self.hashes(self.project)
        runs_dir = os.path.join(self.demo, "runs")
        outputs = os.path.join(self.demo, "outputs")
        P = self.project

        # 1 ------------------------------------------------------------------
        self.section("1. Choose an entry and see the generated flow")
        a1 = self.cli(P, "analyze", "--entry", ENTRY)
        self.check(1, "analysis succeeds without executing the project", a1.get("ok"), str(a1.get("error")))
        g1 = a1.get("graphVersion")
        snap1 = self.cli(P, "graph")["snapshot"]
        nodes1 = {n["id"]: n for n in snap1["nodes"]}
        entry_root = nodes1[snap1["entry"]["root"]]
        steps = [nodes1[c]["label"] for c in entry_root["children"]]
        self.check(1, "flow reads data -> splits -> imputes -> analyzes -> writes",
                   steps == ["read_rows", "split_rows", "impute_missing", "analyze",
                             "write_outputs", "return result"], str(steps))
        # the estimate: `medians[column] = column_median(train, column)` inside impute_missing
        med = next(n for n in snap1["nodes"]
                   if n["label"] == "column_median" and "medians" in n["mutates"])
        fill_test = next(n for n in snap1["nodes"] if n["label"] == "fill" and "test_filled" in n["writes"])
        self.check(1, "imputation separates the data used for the estimate from the data being filled",
                   "train" in med["reads"] and "test" not in med["reads"]
                   and "test" in fill_test["reads"] and "medians" in fill_test["reads"],
                   "estimate reads %s; fill reads %s" % (med["reads"], fill_test["reads"]))
        read = next(n for n in snap1["nodes"] if n["label"].startswith("with open(path"))
        self.check(1, "data read is identified with its source", any(i["mode"] == "read" for i in read["io"]),
                   str(read["io"]))

        # 2 ------------------------------------------------------------------
        self.section("2. Confirm the baseline, open the new version, see the change")
        b = self.cli(P, "baseline", "confirm", "--human", "--by", "reviewer",
                     "--note", "median fitted on the training set")
        self.check(2, "baseline confirmed by a person", b.get("ok") and b["baseline"]["graphVersion"] == g1)
        v1_run = demo.record("v1", self.project, runs_dir, outputs)       # the user's own run of v1
        demo.use("v2", self.project)                                      # "someone edited the code"
        after_edit = self.hashes(self.project)
        a2 = self.cli(P, "analyze", "--entry", ENTRY)
        g2 = a2.get("graphVersion")
        self.check(2, "new source gives a new graph version", a2.get("ok") and g2 and g2 != g1)
        diff = self.cli(P, "diff")["diff"]
        changed = [nid for nid, d in diff["nodes"].items() if d["status"] == "changed"]
        self.check(2, "topology is unchanged", diff["summary"]["topologyChanged"] is False,
                   json.dumps(diff["summary"]))
        self.check(2, "exactly the imputation estimate is marked as changed",
                   changed == [med["id"]] and diff["nodes"][med["id"]]["reasons"] == ["code"], str(changed))
        ver = diff["verification"].get(med["id"], {})
        self.check(2, "before any run is imported it says 实现已变，行为待验证",
                   ver.get("state") == "pending" and ver.get("textZh") == "实现已变，行为待验证", str(ver))
        edge = [e for e in diff["edges"].values() if e["status"] == "changed" and e["edge"]["to"] == med["id"]]
        self.check(2, "the data now feeding the estimate includes the test set",
                   len(edge) == 1 and "test" in edge[0]["after"] and "test" not in edge[0]["before"],
                   str([(e["before"], e["after"]) for e in edge]))

        # 3 ------------------------------------------------------------------
        self.section("3. Import both runs, go back from the old result, compare side by side")
        v2_run = demo.record("v2", self.project, runs_dir, outputs)       # the user's own run of v2
        imp = self.cli(P, "run", "import", v1_run, v2_run)
        links = {r["runId"]: r["link"] for r in imp.get("imported", [])}
        self.check(3, "both records come from real runs and link to their own graph versions",
                   links.get("r_demo_v1", {}).get("graphVersion") == g1
                   and links.get("r_demo_v2", {}).get("graphVersion") == g2, str(links))
        diff = self.cli(P, "diff")["diff"]
        ver = diff["verification"].get(med["id"], {})
        self.check(3, "with a run of the new version the change is no longer 'pending'",
                   ver.get("state") == "observed" and ver.get("runs") == ["r_demo_v2"], str(ver))
        res = self.cli(P, "resolve", "[[fr:run:r_demo_v1]]")["references"][0]
        on_new = self.cli(P, "run", "overlay", "r_demo_v1")["overlay"]
        on_old = self.cli(P, "run", "overlay", "r_demo_v1", "--version", g1)["overlay"]
        old_bundle = self.cli(P, "bundle", "--version", g1)
        obs_old = on_old["nodes"].get(med["id"], {})
        self.check(3, "the old result leads back to the old graph and its original run",
                   res["graphVersion"] == g1 and on_new["applies"] is False and g1 in on_new["reason"]
                   and on_old["applies"] is True and old_bundle.get("ok")
                   and old_bundle["bundle"]["snapshot"]["graphVersion"] == g1
                   and obs_old.get("state") == "observed",
                   "resolve=%s overlay-on-new=%s" % (res.get("graphVersion"), on_new.get("reason")))
        art = self.cli(P, "run", "show", "r_demo_v1")["run"]["artifacts"]
        self.check(3, "intermediate products of the run are kept and found",
                   len(art) == 4 and all(a.get("available") for a in art), str(art)[:300])
        cmp = self.cli(P, "run", "compare", "r_demo_v1", "r_demo_v2")["comparison"]
        early = cmp["earliestDifference"] or {}
        snap2 = self.cli(P, "graph")["snapshot"]
        states = {r["node"]: r["state"] for r in cmp["nodes"]}
        upstream_flows = {f["id"] for f in snap2["flows"]
                          if f["key"] in ("analysis/io.py::read_rows", "analysis/split.py::split_rows")}
        upstream = [n["id"] for n in snap2["nodes"] if n["flow"] in upstream_flows]
        upstream_same = all(states.get(nid) in ("same", "not-comparable") for nid in upstream
                            if nid in states)
        compared = sum(1 for nid in upstream if states.get(nid) == "same")
        self.check(3, "reading and splitting produce identical outputs in both runs",
                   upstream_same and compared >= 6,
                   "%d upstream nodes compared equal; states=%s"
                   % (compared, sorted({states.get(n) for n in upstream if n in states})))
        self.check(3, "the earliest observed difference is inside the imputation step",
                   early.get("file") == "analysis/impute.py"
                   and early.get("label", "").startswith("observed = "),
                   "earliest=%s (%s:%s)" % (early.get("label"), early.get("file"), early.get("line")))
        self.check(3, "the final results differ and are shown side by side",
                   cmp["result"]["state"] == "different" and "4.375" in cmp["result"]["a"]["repr"]
                   and "4.6" in cmp["result"]["b"]["repr"], str(cmp["result"])[:300])
        kinds = {(i["kind"], i["name"]) for i in cmp["inconsistencies"]}
        self.check(3, "inputs held equal; differing code and parameters are pointed out",
                   ("code", "codeVersion") in kinds and ("param", "out_dir") in kinds
                   and not any(k == "input" for k, _ in kinds), str(sorted(kinds)))

        # 4 ------------------------------------------------------------------
        self.section("4. Ask an AI about the node; the answer cites the graph")
        ctx = self.cli(P, "--stdin", "context", "--save", stdin={
            "select": med["id"], "question": QUESTION, "run": "r_demo_v1,r_demo_v2"})
        md = ctx.get("markdown", "")
        token = "[[fr:node:%s@%s]]" % (med["id"], g2)
        self.check(4, "the context carries the question, object ids, graph version, code and run evidence",
                   QUESTION in md and token in md and "column_median(train + test, column)" in md
                   and "code at baseline" in md and "[[fr:run:r_demo_v1]]" in md
                   and "Earliest observed difference" in md and ctx["stats"]["containsRawData"] is False,
                   md[:400])
        lean = self.cli(P, "context", "--select", med["id"], "--question", "q")
        no_run = self.cli(P, "context", "--select", read["id"], "--question", "q", "--version", g1)
        self.check(4, "it is local by default and lists evidence gaps explicitly",
                   "def read_rows" not in md and lean.get("ok")
                   and "## Evidence gaps" in no_run.get("markdown", ""), "")
        answer = ("Yes. In this version the median is fitted on `train + test` %s, so held-out rows "
                  "take part in the estimate. Basis: static source, and run %s vs %s where `medians` "
                  "first differs %s. Not shown by the evidence: any other dataset. See also "
                  "[[fr:node:n_doesnotexist@%s]]."
                  % (token, "[[fr:run:r_demo_v1]]", "[[fr:run:r_demo_v2]]",
                     "[[fr:obs:r_demo_v2/%s]]" % med["id"], g2))
        disc = self.cli(P, "--stdin", "discussion", "save", ctx.get("discussion") or "",
                        stdin={"answer": answer, "author": "ai:assistant"})
        statuses = [r["status"] for r in disc.get("discussion", {}).get("refs", [])]
        self.check(4, "references in the answer resolve back to graph objects; a bad one is reported",
                   statuses == ["ok", "ok", "ok", "ok", "missing"], str(statuses))
        stale = self.cli(P, "resolve", "[[fr:node:%s@%s]]" % (med["id"], g1))["references"][0]
        self.check(4, "a reference to the old version opens the historical graph and says it is stale",
                   stale["status"] == "stale" and stale["graphVersion"] == g1
                   and stale["current"] == {"exists": True, "changed": True}, str(stale)[:300])
        ai_try = self.cli(P, "review", "add", "--target", "node:" + med["id"], "--kind", "conclusion",
                          "--author", "ai:assistant", "--status", "confirmed", "--content", "leak")
        ai_note = self.cli(P, "review", "add", "--target", "node:" + med["id"], "--kind", "ai_inference",
                           "--author", "ai:assistant",
                           "--content", "Held-out rows enter the median; effect estimate shifts 4.375 -> 4.6.")
        self.check(4, "an AI may record an inference but cannot mark anything confirmed",
                   ai_try.get("ok") is False and ai_try["error"]["code"] == "human-required"
                   and ai_note.get("ok") and ai_note["review"]["provenance"] == "ai_inference", "")

        # 5 ------------------------------------------------------------------
        self.section("5. Leave a judgement; a reopened project and a fresh AI session both find it")
        note = self.cli(P, "--stdin", "review", "add", stdin={
            "target": "node:" + med["id"], "kind": "decision", "status": "confirmed",
            "content": JUDGEMENT, "human": True, "by": "reviewer"})
        self.check(5, "the judgement is stored against the node and its graph version",
                   note.get("ok") and note["review"]["graphVersion"] == g2
                   and note["review"]["provenance"] == "human_confirmed", str(note.get("error")))
        again = self.cli(P, "analyze", "--entry", ENTRY)             # "reopen the project"
        st = self.cli(P, "status")                                    # "a brand-new AI session"
        e = (st.get("entries") or [{}])[0]
        confirmed = [r for r in e.get("reviews", {}).get("confirmed", []) if r["content"] == JUDGEMENT]
        chg = (e.get("changesSinceBaseline") or {}).get("nodes", [])
        self.check(5, "a fresh session recovers the judgement",
                   again.get("changed") is False and len(confirmed) == 1
                   and confirmed[0]["target"]["id"] == med["id"], str(confirmed)[:200])
        self.check(5, "...and the baseline it was judged against, and the later change",
                   e.get("baseline", {}).get("graphVersion") == g1
                   and e["baseline"]["confirmedBy"] == "human:reviewer"
                   and [c["node"] for c in chg] == [med["id"]] and chg[0]["verification"] == "observed"
                   and e.get("currentGraph") == g2, str(chg)[:200])
        readme = os.path.join(P, ".flowreview", "README.md")
        readme_text = ""
        if os.path.isfile(readme):
            with open(readme, encoding="utf-8") as f:
                readme_text = f.read()
        self.check(5, "the store explains itself to a newcomer (README with query commands)",
                   "status" in readme_text and "[[fr:node:" in readme_text)
        exp = self.cli(P, "--stdin", "experiment", "save", stdin={
            "node": med["id"], "human": True, "by": "reviewer",
            "title": "Median source: training rows vs all rows",
            "replace": "column_median(train) -> column_median(train + test)",
            "keep_fixed": "data/measurements.csv, the deterministic split",
            "criteria": "medians, imputed test rows, estimated effect",
            "run_a": "r_demo_v1", "run_b": "r_demo_v2"})
        xid = exp.get("experiment", {}).get("id", "")
        early_export = self.cli(P, "experiment", "export", xid)
        conf = self.cli(P, "--stdin", "experiment", "confirm", xid, stdin={
            "human": True, "by": "reviewer", "expected_run": "r_demo_v1",
            "expectation": "Medians come from the training rows only: dose 2.0, response 20.1."})
        reg = self.cli(P, "experiment", "export", xid)
        outs = reg.get("regressionCheck", {}).get("expect", {}).get("nodeOutputs", {})
        self.check(5, "a comparison plan with a human-confirmed expectation exports as a regression check",
                   exp.get("ok") and early_export.get("ok") is False and conf.get("ok") and reg.get("ok")
                   and "medians" in outs and os.path.isfile(reg["regressionCheck"]["exportedTo"]),
                   str(reg.get("error") or outs)[:300])

        # levels: steps grouped into a stage, by an assistant and then taken over by a person
        blocks = (self.cli(P, "stage", "list").get("stages") or {}).get("blocks") or [{}]
        ids = [s["id"] for s in blocks[0].get("steps", [])]
        made = self.cli(P, "stage", "add", "--nodes", ",".join(ids[1:3]),
                        "--title", "Split and impute", "--author", "ai:assistant")
        sid = made.get("stage", {}).get("id", "")
        level = [(c["kind"], c["label"]) for c in
                 self.cli(P, "graph", "--outline").get("tree", {}).get("children", [])]
        self.check(5, "steps grouped into a stage are one level of the graph, for the canvas and for queries",
                   made.get("ok") and made["stage"]["basis"] == "ai" and len(level) == len(ids) - 1
                   and ("group", "Split and impute") in level, str(made.get("error") or level)[:300])
        taken = self.cli(P, "--stdin", "stage", "rename", sid, stdin={
            "title": "Split, then impute", "human": True, "by": "reviewer"})
        undo = self.cli(P, "stage", "remove", sid, "--author", "ai:assistant")
        now = (self.cli(P, "status").get("entries") or [{}])[0]
        self.check(5, "a stage is interpretation: same graph version; an assistant cannot undo a person's stage",
                   now.get("currentGraph") == g2 and taken.get("ok")
                   and taken["stage"]["author"] == "human:reviewer"
                   and undo.get("ok") is False and undo["error"]["code"] == "human-required",
                   str(taken.get("error") or undo)[:300])

        # the project at a glance: a scan finds the entry by itself, and what it reads and writes
        ov = self.cli(P, "overview").get("overview") or {}
        top = (ov.get("entries") or [{}])[0]
        self.check(5, "a scan of the project finds where it starts, what it reads and what it writes",
                   top.get("entry") == ENTRY and top.get("analyzed") is True
                   and (top.get("analysis") or {}).get("ok")
                   and len(ov.get("inputs", {}).get("files", [])) >= 1
                   and len(ov.get("outputs", {}).get("files", [])) >= 1,
                   str([e.get("entry") for e in ov.get("entries", [])])[:300])

        # 6 ------------------------------------------------------------------
        self.section("6. Unknowns are shown; analysis never executes or modifies the project")
        dyn = self.cli(self.dynamic, "analyze", "--entry", "plugin_runner.py::apply")
        dsnap = self.cli(self.dynamic, "graph")["snapshot"]
        dyn_calls = {c["expr"]: c for n in dsnap["nodes"] for c in n["calls"] if c["resolution"] == "dynamic"}
        self.check(6, "dynamic calls are surfaced as unknown, with candidates where they can be listed",
                   dyn.get("ok") and dyn["stats"]["dynamicCalls"] >= 4
                   and dyn_calls.get("HANDLERS[kind]", {}).get("candidates") ==
                   ["plugin_runner.py::double", "plugin_runner.py::negate"]
                   and "callback" in dyn_calls and "eval" in dyn_calls, str(sorted(dyn_calls)))
        script = self.cli(self.dynamic, "analyze", "--entry", "plugin_runner.py")
        proof = os.path.join(self.dynamic, "EXECUTED_PROOF.txt")
        self.check(6, "a script with an import-time side effect is analyzed without being run",
                   script.get("ok") and not os.path.exists(proof), "EXECUTED_PROOF.txt exists" )
        self.cli(P, "export")
        final = self.hashes(self.project)
        self.check(6, "source files are byte-identical after every review operation",
                   final == after_edit,
                   str(sorted(k for k in set(final) | set(after_edit) if final.get(k) != after_edit.get(k))))
        diff_files = sorted(k for k in after_edit if after_edit[k] != before_v1.get(k))
        self.check(6, "the only source difference is the edit the user made",
                   diff_files == ["analysis/impute.py"], str(diff_files))
        if has_git:
            status = sorted(line for line in (self.git("status", "--porcelain") or "").splitlines())
            self.check(6, "git sees only that edit plus the untracked review store",
                       status == [" M analysis/impute.py", "?? .flowreview/"], str(status))
            self.check(6, "git history and index are untouched",
                       (self.git("rev-parse", "HEAD") or "").strip() == head
                       and (self.git("diff", "--cached", "--name-only") or "") == ""
                       and (self.git("stash", "list") or "") == "", "")
        else:
            self.check(6, "git checks (skipped: git not available)", True)
        extra = sorted(os.listdir(self.project))
        self.check(6, "nothing but the store directory was added to the project",
                   ".flowreview" in extra and "__pycache__" not in extra and "outputs" not in extra,
                   str(extra))
        return self.results

    def cleanup(self):
        if self._ceiling is None:
            os.environ.pop("GIT_CEILING_DIRECTORIES", None)
        else:
            os.environ["GIT_CEILING_DIRECTORIES"] = self._ceiling
        remove_tree(self.base)


def run(verbose=False, keep=False):
    acc = Acceptance(verbose=verbose)
    try:
        return acc.run()
    finally:
        if keep:
            print("\nworking copy kept at", acc.base)
        else:
            acc.cleanup()


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    print("Algorithm Flow Review - acceptance (spec section 8)")
    results = run(verbose=True, keep="--keep" in sys.argv)
    failed = [r for r in results if not r["ok"]]
    print("\n%d checks, %d passed, %d failed" % (len(results), len(results) - len(failed), len(failed)))
    sys.exit(1 if failed else 0)
