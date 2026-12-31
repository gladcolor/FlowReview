"""A rule compares two calls on one graph, including every execution of the step."""

import csv
import json
import shutil
import subprocess
import sys
from pathlib import Path

from helpers import ProjectCase, REPO, starts
from flowreview import rules, runs
from flowreview.model import FlowReviewError
from flowreview.store import Store

RECORDER = str(Path(REPO, "python", "flowreview_record.py"))
DEMO = Path(REPO, "examples", "imputation-demo")
ENTRY = "run_analysis.py::main"


class RuleCase(ProjectCase):
    def setUp(self):
        super().setUp()
        self.db = Store(self.root, str(Path(self._base, "store")))

    def record(self, *args, exit_code=0):
        cmd = [sys.executable, "-I", "-B", RECORDER, "--root", self.root, "--store", self.db.dir, *args]
        proc = subprocess.run(cmd, capture_output=True, encoding="utf-8")
        self.assertEqual(proc.returncode, exit_code, proc.stdout + proc.stderr)
        return proc

    def query(self, *args, **opts):
        return self.cli("--store", self.db.dir, *args, **opts)


class HeldOut(RuleCase):
    def test_training_is_independent_of_held_out_rows(self):
        shutil.copytree(DEMO / "project", self.root, dirs_exist_ok=True,
                        ignore=shutil.ignore_patterns(".flowreview", "__pycache__", "outputs"))
        source = Path(self.root, "analysis", "impute.py")
        shutil.copyfile(DEMO / "versions/v2/analysis/impute.py", source)
        paths = ["data/measurements.csv", "data/measurements_heldout.csv"]
        tables = []
        for rid, path in zip(("first", "second"), paths):
            with open(Path(self.root, path), encoding="utf-8", newline="") as f:
                tables.append(list(csv.reader(f)))
            self.record("--entry", ENTRY, "--run-id", rid, "--import",
                        "--call-json", json.dumps({"kwargs": {"data_path": path}}))
        self.assertEqual(len(tables[0]), len(tables[1]))
        for i, (a, b) in enumerate(zip(*tables)):
            if i % 3 == 2:
                self.assertEqual(a[:2], b[:2])
                self.assertNotEqual(a[2:], b[2:])
                self.assertEqual([bool(x) for x in a], [bool(x) for x in b])
            else:
                self.assertEqual(a, b)

        snap = self.db.current_snapshot(ENTRY)
        nid = next(n["id"] for n in snap["nodes"] if n["code"].startswith("medians[column] ="))
        a, b = (runs.observed_nodes(self.db.load_run(r))[nid] for r in ("first", "second"))
        self.assertEqual((a["count"], b["count"]), (2, 2))
        self.assertEqual(a["outputs"], b["outputs"])
        self.assertNotEqual(a["lastOutputs"], b["lastOutputs"])

        args = ("rule", "add", "--entry", ENTRY, "--target", "node:" + nid, "--runs", "first,second",
                "--expect", "same", "--statement", "Held-out rows  cannot change training medians.",
                "--outputs", "medians", "--request", "rv_fit")
        denied = self.query(*args, "--author", "ai:codex", expect_ok=False)
        self.assertEqual(denied["error"]["code"], "human-required")
        rule = self.query(*args, "--human", "--by", "ann")["rule"]
        key = rule["id"]
        self.assertTrue(key.startswith("rl_"))
        self.assertEqual(rule["statement"], "Held-out rows cannot change training medians.")
        self.assertEqual(rule["basis"]["confirmedBy"], "human:ann")
        self.assertEqual(rule["basis"]["request"], "rv_fit")
        self.assertEqual(rule["basis"]["runs"], ["first", "second"])
        self.assertEqual(rule["basis"]["graphVersion"], snap["graphVersion"])
        self.assertEqual(rule["outputs"], ["medians"])
        self.assertEqual(rule["differs"], [{"kind": "param", "name": "data_path", "a": paths[0], "b": paths[1]}])
        last = rule["lastRun"]
        self.assertEqual(last["runs"], rule["basis"]["runs"])
        self.assertEqual(last["status"], "fail")
        self.assertIn("later execution", last["reason"])
        self.assertEqual(last["diffs"][0]["kind"], "later")
        self.assertEqual(self.query("rule", "show", key)["rule"], rule)
        self.assertEqual(self.db.read_json(self.db.path("rules.json")),
                         {"schema": "flowreview.rules/1", "rules": [rule]})
        bad = self.record("--rule", key, exit_code=4)
        self.assertIn("FAIL", bad.stdout)
        self.assertIn(last["reason"], bad.stdout)
        self.assertEqual(json.loads(bad.stderr.splitlines()[-1])["failed"], 1)
        self.assertEqual(self.query("rule", "list")["rules"][0]["state"], "fail")
        shutil.copyfile(DEMO / "versions/v1/analysis/impute.py", source)
        self.query("analyze", "--entry", ENTRY)
        self.assertEqual(self.query("bundle", "--entry", ENTRY)["bundle"]["rules"][0]["state"], "stale")
        good = self.record("--rule", "all")
        self.assertIn("PASS", good.stdout)
        saved = self.query("rule", "list", "--entry", ENTRY)["rules"][0]
        self.assertEqual(saved["state"], "pass")
        self.assertEqual(saved["basis"], rule["basis"])
        self.assertEqual(self.query("bundle", "--entry", ENTRY)["bundle"]["rules"], [saved])
        self.assertEqual(saved["lastRun"]["graphVersion"], saved["currentGraph"])
        self.assertEqual(saved["lastRun"]["diffs"], [])
        self.assertEqual(len(self.db.list_runs()), 6)
        for side, rid in zip("AB", saved["lastRun"]["runs"]):
            rec = self.db.load_run(rid)
            # named by what the rule says; which rule and which of its calls is in the record
            self.assertIn("(%s)" % side, rec["label"])
            self.assertEqual(rec["madeFor"], {"kind": "rule", "id": key, "side": side})
            self.assertEqual(rec["call"], rule["calls"][side.lower()])
        self.assertFalse(Path(self.root, ".flowreview").exists())
        denied = self.query("rule", "remove", key, "--author", "ai:codex", expect_ok=False)
        self.assertEqual(denied["error"]["code"], "human-required")
        self.assertEqual(self.query("rule", "remove", key, "--human", "--by", "ann")["removed"], key)
        self.assertEqual(self.query("rule", "list")["rules"], [])
        missing = self.record("--rule", key, exit_code=1)
        self.assertEqual(json.loads(missing.stderr.splitlines()[-1])["error"]["code"], "rule-missing")


JOB = """
    calls = []
    def run(value):
        calls.append(value)
        for i in range(2):
            fixed, varying = len(calls), value * i
        return varying
"""
JOB_ENTRY = "job.py::run"


class Rules(RuleCase):
    def setUp(self):
        super().setUp()
        self.write({"job.py": JOB})
        self.snap = self.analyze(JOB_ENTRY)
        self.db.save_snapshot(self.snap)
        self.node = starts(self.snap, "fixed, varying")["id"]
        self.a = self.imported("a", 1)
        self.b = self.imported("b", 2)

    def imported(self, rid, value, **changes):
        obs = {"node": self.node, "outputs": {"fixed": {"digest": "1"}, "varying": {"digest": str(value)}}}
        rec = {"runId": rid, "graphVersion": self.snap["graphVersion"], "call": {"args": [value], "kwargs": {}},
               "observations": [obs]}
        return runs.import_run(self.db, dict(rec, **changes))

    def add(self, expect="same", **opts):
        options = dict(run_a="a", run_b="b", statement="Compare the step.", by="human:ann", human=True)
        return rules.add(self.db, JOB_ENTRY, self.node, expect=expect, **dict(options, **opts))

    def test_replay_isolates_calls_and_filters_sequence_evidence(self):
        # B would see two calls if the recorder reused the target module from A.
        same = self.add(outputs=["fixed"])
        differs = self.add("differs", outputs=["varying"])
        self.assertEqual(same["lastRun"]["status"], "pass")
        self.assertEqual(differs["lastRun"]["status"], "pass")
        self.assertEqual(self.add("differs", outputs=["fixed"])["lastRun"]["status"], "fail")
        proc = self.record("--rule", "all", "--max-captures", "0", exit_code=4)
        report = json.loads(proc.stderr.splitlines()[-1])
        self.assertEqual((report["passed"], report["failed"]), (2, 1))
        self.assertEqual(len(proc.stdout.splitlines()), 3)
        saved = rules.listing(self.db)
        self.assertEqual([r["state"] for r in saved], ["pass", "pass", "fail"])
        self.assertEqual(saved[1]["lastRun"]["diffs"][0]["kind"], "later")
        self.assertEqual(len(self.db.list_runs()), 8)

    def test_refusals(self):
        self.imported("same", 1, inputs={"other": "a different file"})
        self.imported("failed", 2, status="failed")
        self.imported("unseen", 2, observations=[])
        self.imported("unlinked", 2, graphVersion=None)
        self.imported("unrepeatable", 2, call={"unrepeatable": "args unavailable"})
        self.imported("wrongentry", 2, entry={"key": "other.py::run"})
        self.write({"job.py": JOB.replace("range(2)", "range(3)")})
        other = self.analyze(JOB_ENTRY)
        self.db.save_snapshot(other)
        self.imported("other", 2, graphVersion=other["graphVersion"])
        for code, opts in [
            ("human-required", {"by": "ai:agent"}), ("human-required", {"human": False}),
            ("run-missing", {"run_b": "missing"}), ("run-unlinked", {"run_a": "unlinked"}),
            # a record that names this graph and another entry is tied to no graph (`runs.link`)
            ("rule-invalid", {"run_b": "./b"}), ("run-unlinked", {"run_a": "wrongentry"}),
            ("rule-invalid", {"run_a": "unrepeatable"}),
            ("rule-invalid", {"run_b": "same"}), ("rule-invalid", {"run_b": "other"}),
            ("run-failed", {"run_a": "failed"}), ("not-observed", {"run_b": "unseen"}),
            ("rule-invalid", {"expect": "maybe"}), ("rule-invalid", {"outputs": []}),
        ]:
            with self.subTest(opts=opts):
                with self.assertRaises(FlowReviewError) as caught:
                    self.add(**opts)
                self.assertEqual(caught.exception.code, code)
                if opts.get("run_b") == "same":
                    self.assertIn("two calls that differ", str(caught.exception))
        self.assertEqual(rules.listing(self.db), [])

    def test_removed_step_and_failed_run(self):
        rule = self.add("differs")
        self.write({"job.py": "def run(value): return value\n"})
        self.record("--rule", rule["id"], exit_code=4)
        result = rules.listing(self.db)[0]
        self.assertEqual(result["state"], "unproven")
        self.assertIn("A", result["lastRun"]["reason"])
        self.assertIn("B", result["lastRun"]["reason"])
        self.write({"job.py": JOB.replace("return varying", "return 1 / (value - 2)")})
        self.record("--rule", rule["id"], exit_code=4)
        result = rules.listing(self.db)[0]
        self.assertEqual(result["state"], "error")
        self.assertIn("B", result["lastRun"]["reason"])
        self.assertIn("ZeroDivisionError", result["lastRun"]["reason"])
        self.assertEqual(self.db.load_run(result["lastRun"]["runs"][1])["status"], "failed")

    def test_gaps_cannot_establish_either_relation(self):
        rule = self.add()
        self.assertNotIn("outputs", rule)
        self.assertEqual(rule["lastRun"]["status"], "fail")
        for expect in ("same", "differs"):
            selected = dict(rule, expect=expect, outputs=["fixed", "gone"])
            result = rules.evaluate(selected, self.a, self.b)
            self.assertEqual(result["status"], "not-comparable")
            self.assertIn("gone", result["reason"])
        self.b["observations"][0]["outputs"]["varying"] = {}
        result = rules.evaluate(rule, self.a, self.b)
        self.assertEqual(result["status"], "not-comparable")
        self.assertIn("no digest", result["reason"])
        self.b["observations"][0]["unknownNode"] = True
        result = rules.evaluate(rule, self.a, self.b)
        self.assertEqual(result["status"], "unproven")
        self.assertIn("B", result["reason"])
        rules.note_result(self.db, rule["id"], None)
        self.assertEqual(rules.listing(self.db)[0]["state"], "not-run")

    def test_partial_evidence_in_batch_does_not_hide_a_known_difference(self):
        self.write({"job.py": JOB.replace("len(calls)", "object()")})
        self.add("differs", outputs=["fixed"])
        self.add("differs")
        proc = self.record("--rule", "all", exit_code=4)
        saved = rules.listing(self.db)
        self.assertEqual([r["state"] for r in saved], ["not-comparable", "pass"])
        self.assertIn(saved[0]["lastRun"]["reason"], proc.stdout)
        self.assertIn("later execution", saved[1]["lastRun"]["reason"])
        self.assertEqual(len(self.db.list_runs()), 6)
        self.assertEqual(json.loads(self.record("--check", "all").stderr.splitlines()[-1])["checks"], [])
        self.assertEqual(len(self.db.list_runs()), 6)

    def test_script_calls(self):
        self.write({"script.py": "import sys\nword = sys.argv[1]\nprint(word)\n"})
        for rid in ("one", "two"):
            self.record("--entry", "script.py", "--run-id", rid, "--import", "--", rid)
        step = starts(self.db.current_snapshot("script.py"), "word =")["id"]
        item = rules.add(self.db, "script.py", step, "one", "two", "differs",
                         "Word depends on argv.", "human:ann", human=True)
        self.assertEqual(item["differs"], [{"kind": "param", "name": "argv", "a": ["one"], "b": ["two"]}])
        self.assertEqual(rules.listing(self.db, JOB_ENTRY), [])
        proc = self.record("--rule", item["id"])
        self.assertEqual(len(proc.stdout.splitlines()), 1)
        self.assertEqual(rules.listing(self.db, "script.py")[0]["state"], "pass")
