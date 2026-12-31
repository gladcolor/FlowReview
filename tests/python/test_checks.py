"""Checks: behaviour a person accepted, kept so that it can be run again."""

import json
import os
import subprocess
import sys
import unittest

from helpers import ProjectCase, REPO

RECORDER = os.path.join(REPO, "python", "flowreview_record.py")

FILES = {
    "job.py": '''
        def fit(rows, extra):
            """Median of the rows."""
            values = sorted(rows)
            middle = values[len(values) // 2]
            return middle


        def run(scale=2, deep=False):
            rows = [3.0, 1.0, 2.0]
            extra = [9.0, 9.0]
            centre = fit(rows, extra)
            if deep:
                centre = centre + 100
            return centre * scale
    ''',
}

ENTRY = "job.py::run"


class Checks(ProjectCase):
    def setUp(self):
        super().setUp()
        self.write(FILES)
        self.cli("analyze", "--entry", ENTRY)

    def record(self, *extra, expect=0):
        cmd = [sys.executable, RECORDER, "--root", self.root] + list(extra)
        proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(proc.returncode, expect, proc.stdout + proc.stderr)
        return proc

    def run_once(self, label, call=None):
        args = ["--entry", ENTRY, "--import", "--label", label, "--run-id", "r_" + label]
        if call is not None:
            path = os.path.join(self._base, "call.json")
            with open(path, "w", encoding="utf-8") as f:
                json.dump(call, f)
            args += ["--call-json", "@" + path]
        self.record(*args)
        return "r_" + label

    def node(self, label):
        snap = self.cli("graph", "--entry", ENTRY)["snapshot"]
        return next(n for n in snap["nodes"] if n["label"].startswith(label))

    def test_accepted_behaviour_is_kept_and_run_again(self):
        run = self.run_once("first", {"kwargs": {"scale": 3}})
        stored = self.cli("run", "show", run)["run"]
        self.assertEqual(stored["call"], {"args": [], "kwargs": {"scale": 3}}, "the call is kept with the run")
        step = self.node("fit")  # the step that calls `fit` and keeps its result as `centre`
        # only a person makes a check, and only from a run that saw the step
        bad = self.cli("check", "add", "--entry", ENTRY, "--node", step["id"], "--run", run,
                       "--statement", "x", "--author", "ai:codex", expect_ok=False)
        self.assertEqual(bad["error"]["code"], "human-required")
        unseen = self.node("centre = centre + 100")
        bad = self.cli("check", "add", "--entry", ENTRY, "--node", unseen["id"], "--run", run,
                       "--statement", "x", "--human", "--by", "ann", expect_ok=False)
        self.assertEqual(bad["error"]["code"], "not-observed")
        check = self.cli("check", "add", "--entry", ENTRY, "--node", step["id"], "--run", run,
                         "--statement", "The centre is the median  of the rows only.",
                         "--human", "--by", "ann", "--request", "rv_x")["check"]
        self.assertEqual(check["statement"], "The centre is the median of the rows only.")
        self.assertEqual(check["call"], {"args": [], "kwargs": {"scale": 3}})
        self.assertEqual(check["expect"]["outputs"]["centre"]["repr"], "2.0")
        self.assertEqual(check["basis"]["confirmedBy"], "human:ann")
        self.assertEqual(check["basis"]["request"], "rv_x")
        listed = self.cli("check", "list", "--entry", ENTRY)["checks"]
        self.assertEqual([(c["id"], c["state"]) for c in listed], [(check["id"], "not-run")])

        # run again, nothing changed: the same call, the same value
        proc = self.record("--check", check["id"])
        self.assertIn("PASS", proc.stdout)
        got = self.cli("check", "list", "--entry", ENTRY)["checks"][0]
        self.assertEqual((got["state"], got["lastRun"]["diffs"]), ("pass", []))
        # the canvas and a new session see it
        self.assertEqual(self.cli("bundle", "--entry", ENTRY)["bundle"]["checks"][0]["state"], "pass")
        self.assertEqual(self.cli("status", "--entry", ENTRY)["entries"][0]["checks"][0]["state"], "pass")

        # the code changes under it: the last result is about other code, and says so
        self.write({"job.py": FILES["job.py"].replace("sorted(rows)", "sorted(rows + extra)")})
        self.cli("analyze", "--entry", ENTRY)
        self.assertEqual(self.cli("check", "list", "--entry", ENTRY)["checks"][0]["state"], "stale")
        # and running it finds the step no longer does what was accepted
        proc = self.record("--check", "all", expect=4)
        self.assertIn("FAIL", proc.stdout)
        self.assertIn("centre: accepted 2.0, now 3.0", proc.stdout)
        got = self.cli("check", "list", "--entry", ENTRY)["checks"][0]
        self.assertEqual(got["state"], "fail")
        self.assertEqual(got["lastRun"]["diffs"], [{"name": "centre", "expected": "2.0", "got": "3.0"}])
        # the run that showed it is on record, tied to the new graph
        runs = self.cli("run", "list")["runs"]
        self.assertTrue(any(r["label"].startswith("check: ") and r["runId"] == got["lastRun"]["runId"] for r in runs))

        # an assistant cannot take the check away; the person can
        self.assertEqual(self.cli("check", "remove", check["id"], "--author", "ai:codex",
                                  expect_ok=False)["error"]["code"], "human-required")
        self.cli("check", "remove", check["id"], "--human", "--by", "ann")
        self.assertEqual(self.cli("check", "list")["checks"], [])

    def test_a_step_that_is_not_reached_and_a_run_that_fails(self):
        run = self.run_once("deep", {"kwargs": {"deep": True}})
        step = self.node("centre = centre + 100")
        check = self.cli("check", "add", "--entry", ENTRY, "--node", step["id"], "--run", run,
                         "--statement", "Deep runs add a hundred.", "--human", "--by", "ann")["check"]
        self.record("--check", check["id"])
        # Keep the step id (including the names of the guard) and miss it on a traced line.
        self.write({"job.py": FILES["job.py"].replace("if deep:", "if deep and False:")})
        proc = self.record("--check", check["id"], expect=4)
        self.assertIn("NOT-REACHED", proc.stdout)
        self.assertEqual(self.cli("check", "list")["checks"][0]["state"], "not-reached")
        # the code fails: that is said, not passed off as a difference
        self.write({"job.py": FILES["job.py"].replace("rows = [3.0, 1.0, 2.0]", "rows = [3.0, 1.0, 2.0]\n            raise ValueError('no data')")})
        proc = self.record("--check", check["id"], expect=4)
        self.assertIn("ERROR", proc.stdout)
        self.assertIn("ValueError: no data", proc.stdout)
        # a failed run is not something to accept
        failed = [r for r in self.cli("run", "list")["runs"] if r["status"] == "failed"][0]
        bad = self.cli("check", "add", "--entry", ENTRY, "--node", step["id"], "--run", failed["runId"],
                       "--statement", "x", "--human", "--by", "ann", expect_ok=False)
        self.assertIn(bad["error"]["code"], ("run-failed", "not-observed", "target-missing"))
        # a check that is not there
        self.record("--check", "ck_nope", expect=1)


if __name__ == "__main__":
    unittest.main()
