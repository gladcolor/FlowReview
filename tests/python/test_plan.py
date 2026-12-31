"""What will settle a change request: said by a person, and where it stands read off the store."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

from helpers import ProjectCase, REPO
from flowreview import plan as plans
from flowreview.store import Store

RECORDER = str(Path(REPO, "python", "flowreview_record.py"))
DEMO = Path(REPO, "examples", "imputation-demo")
ENTRY = "run_analysis.py::main"
CALL = {"kwargs": {"data_path": "data/measurements.csv"}}
OTHER = {"kwargs": {"data_path": "data/measurements_heldout.csv"}}
ANN = ("--human", "--by", "ann")


class PlanCase(ProjectCase):
    """The demo with the mistake in it (the median is fitted on all rows), one run of it,
    and a request to fit on the training rows."""

    def setUp(self):
        super().setUp()
        self.db = Store(self.root, str(Path(self._base, "store")))
        shutil.copytree(DEMO / "project", self.root, dirs_exist_ok=True,
                        ignore=shutil.ignore_patterns(".flowreview", "__pycache__", "outputs"))
        self.source = Path(self.root, "analysis", "impute.py")
        shutil.copyfile(DEMO / "versions/v2/analysis/impute.py", self.source)
        self.record("--entry", ENTRY, "--run-id", "before", "--import", "--label", "all rows",
                    "--input", "data=data/measurements.csv", "--call-json", json.dumps(CALL))
        self.snap = self.db.current_snapshot(ENTRY)
        self.node = next(n["id"] for n in self.snap["nodes"] if n["code"].startswith("medians[column] ="))
        self.rid = self.query("request", "add", "--entry", ENTRY, "--target", "node:" + self.node,
                              "--content", "Fit the median on the training rows only.", *ANN)["request"]["id"]

    def record(self, *args, exit_code=0):
        cmd = [sys.executable, "-I", "-B", RECORDER, "--root", self.root, "--store", self.db.dir, *args]
        proc = subprocess.run(cmd, capture_output=True, encoding="utf-8")
        self.assertEqual(proc.returncode, exit_code, proc.stdout + proc.stderr)
        return proc

    def query(self, *args, **opts):
        return self.cli("--store", self.db.dir, *args, **opts)

    def fix(self):
        """What the request asks for, made in the source, and the flow read again."""
        shutil.copyfile(DEMO / "versions/v1/analysis/impute.py", self.source)
        self.query("analyze", "--entry", ENTRY)

    def plan(self):
        """Where the plan stands, as the canvas is given it."""
        return self.query("bundle", "--entry", ENTRY)["bundle"]["requests"][self.rid].get("plan")

    def items(self):
        return {i["kind"] + ("" if i["kind"] not in ("rule", "check") else ":" + i["id"]): i
                for i in self.plan()["items"]}

    def rule(self):
        """Held-out rows must not change what is fitted: stated on two runs, and failing on this code."""
        self.record("--entry", ENTRY, "--run-id", "heldout", "--import", "--call-json", json.dumps(OTHER))
        return self.query("rule", "add", "--entry", ENTRY, "--target", "node:" + self.node,
                          "--runs", "before,heldout", "--expect", "same", "--outputs", "medians",
                          "--statement", "Rows held out never change what is fitted.", *ANN)["rule"]["id"]

    def check(self):
        """What the split gave is accepted as it is: the request is not about it."""
        node = next(n["id"] for n in self.snap["nodes"] if n["code"].startswith("train, test ="))
        return self.query("check", "add", "--entry", ENTRY, "--node", node, "--run", "before",
                          "--statement", "The split stays as it is.", *ANN)["check"]["id"]


class Saying(PlanCase):

    def test_only_a_person_says_what_settles_a_request(self):
        denied = self.query("request", "plan", self.rid, "--before", "before", "--author", "ai:codex",
                            expect_ok=False)
        self.assertEqual(denied["error"]["code"], "human-required")
        self.assertIsNone(self.plan())
        said = self.query("request", "plan", self.rid, "--before", "before", *ANN)
        self.assertEqual(said["plan"]["beforeRun"], "before")
        self.assertEqual(said["plan"]["by"], "human:ann")
        self.assertEqual(said["request"]["history"][-1]["action"], "planned")
        self.assertEqual(plans.of(self.db.load_reviews()[0]), said["plan"])

    def test_the_run_from_before_is_one_somebody_set_up_on_the_graph_that_was_asked_on(self):
        def refused(run):
            out = self.query("request", "plan", self.rid, "--before", run, *ANN, expect_ok=False)
            return out["error"]["code"], out["error"]["message"]

        self.assertEqual(refused("never")[0], "run-missing")
        # a check or a rule run again: made with a call kept for that
        self.record("--entry", ENTRY, "--run-id", "replay", "--import", "--made-for", "check:ck_x",
                    "--call-json", json.dumps(CALL))
        code, why = refused("replay")
        self.assertEqual(code, "plan-invalid")
        self.assertIn("run again", why)
        # a run that failed shows nothing of what the step did
        self.record("--entry", ENTRY, "--run-id", "broken", "--import",
                    "--call-json", json.dumps({"kwargs": {"data_path": "data/none.csv"}}), exit_code=3)
        self.assertIn("failed", refused("broken")[1])
        # a run of the graph after the change is not one from before it
        self.fix()
        self.record("--entry", ENTRY, "--run-id", "later", "--import", "--call-json", json.dumps(CALL))
        code, why = refused("later")
        self.assertEqual(code, "plan-invalid")
        self.assertIn("asked on graph " + self.snap["graphVersion"], why)
        self.assertIsNone(self.plan())
        # and what it names has to be there
        for flag in ("--rules", "--checks"):
            out = self.query("request", "plan", self.rid, flag, "nothing", *ANN, expect_ok=False)
            self.assertIn("missing", out["error"]["code"])

    def test_a_plan_is_taken_away_by_naming_nothing_and_not_set_on_a_closed_request(self):
        self.query("request", "plan", self.rid, "--before", "before", *ANN)
        self.assertEqual(len(self.plan()["items"]), 3)
        gone = self.query("request", "plan", self.rid, *ANN)
        self.assertIsNone(gone["plan"])
        self.assertEqual(gone["request"]["history"][-1]["action"], "unplanned")
        self.assertIsNone(self.plan())
        self.query("review", "update", self.rid, "--status", "resolved", *ANN)
        closed = self.query("request", "plan", self.rid, "--before", "before", *ANN, expect_ok=False)
        self.assertEqual(closed["error"]["code"], "request-invalid")


class Standing(PlanCase):

    def test_what_was_said_is_there_one_thing_after_the_other(self):
        rule, check = self.rule(), self.check()
        self.query("request", "plan", self.rid, "--before", "before", "--rules", rule, "--checks", check, *ANN)
        plan = self.plan()
        self.assertEqual([i["kind"] for i in plan["items"]], ["change", "before", "after", "rule", "check"])
        self.assertEqual((plan["settled"], plan["open"]), (False, 4))
        items = self.items()
        self.assertEqual((items["change"]["ok"], items["change"]["state"]), (False, "asked"))
        self.assertEqual((items["before"]["ok"], items["before"]["label"]), (True, "all rows"))
        self.assertEqual(items["before"]["call"], {"args": [], "kwargs": CALL["kwargs"]})
        # the graph is the one it was asked on: there is nothing to run yet, the run from before is not it
        self.assertEqual((items["after"]["ok"], items["after"]["state"]), (False, "waiting"))
        self.assertEqual((items["rule:" + rule]["ok"], items["rule:" + rule]["state"]), (False, "fail"))
        self.assertEqual((items["check:" + check]["ok"], items["check:" + check]["state"]), (False, "not-run"))
        listed = self.query("request", "list", "--entry", ENTRY)["requests"][0]["plan"]
        self.assertEqual(listed["items"], plan["items"])

        # the task for an assistant says it, and how the run after is made
        brief = self.query("request", "show", self.rid)
        self.assertEqual(brief["plan"]["rules"], [rule])
        self.assertIn("## What the person said will settle this request", brief["text"])
        self.assertIn("[ ] A run after the change, called as `before` was: to be recorded once the step has changed.",
                      brief["text"])
        self.assertIn("--like before", brief["text"])
        self.assertIn("(part of what settles this request)", brief["text"])
        self.assertIn("4 of 5 still open.", brief["text"])

        # the change is made: the step differs, and no run of the new graph was called that way
        self.fix()
        items = self.items()
        self.assertEqual((items["change"]["ok"], items["change"]["state"]), (True, "changed"))
        self.assertEqual(items["after"]["state"], "none")
        self.assertEqual(items["rule:" + rule]["state"], "stale")      # it ran once, on the old code
        self.assertEqual(items["check:" + check]["state"], "not-run")  # it never ran
        effect = self.query("request", "effect", self.rid)["effect"]
        self.assertEqual((effect["missing"], effect["planned"]), ("after", "before"))

        # a run of the new graph that was called differently is not set against it,
        # and neither is a check or a rule run again with that very call
        self.record("--entry", ENTRY, "--run-id", "other", "--import", "--call-json", json.dumps(OTHER))
        self.record("--entry", ENTRY, "--run-id", "again", "--import", "--made-for", "check:" + check,
                    "--call-json", json.dumps(CALL))
        self.assertEqual(self.items()["after"]["state"], "none")
        self.assertEqual(self.query("request", "effect", self.rid)["effect"]["missing"], "after")

        # the recorder makes the call of the run from before again, on the code as it is
        done = json.loads(self.record("--like", "before").stderr.splitlines()[-1])
        made = self.db.load_run(done["runId"])
        earlier = self.db.load_run("before")
        self.assertEqual(made["call"], earlier["call"])
        self.assertEqual(made["like"], "before")
        self.assertEqual(made["label"], "called as all rows")
        self.assertNotIn("madeFor", made)
        self.assertEqual({k: v["path"] for k, v in made["inputs"].items()}, {"data": "data/measurements.csv"})
        self.assertEqual(made["inputs"]["data"]["digest"], earlier["inputs"]["data"]["digest"])
        self.assertNotEqual(made["graphVersion"], earlier["graphVersion"])
        items = self.items()
        self.assertEqual((items["after"]["ok"], items["after"]["state"], items["after"]["run"]),
                         (True, "recorded", made["runId"]))
        effect = self.query("request", "effect", self.rid)["effect"]
        self.assertEqual((effect["before"]["runId"], effect["after"]["runId"]), ("before", made["runId"]))
        self.assertTrue(effect["sameCall"])
        self.assertEqual(effect["target"]["state"], "different")

        # the rule and the check, run on the code as it is
        self.record("--rule", rule)
        self.record("--check", check)
        plan = self.plan()
        self.assertEqual((plan["settled"], plan["open"]), (True, 0))
        self.assertIn("All of it is there.", self.query("request", "show", self.rid)["text"])
        # nothing was accepted by that: only a person closes a request
        self.assertEqual(self.query("request", "list", "--entry", ENTRY)["requests"][0]["state"], "observed")

        # an edit that leaves the graph as it is still makes it other text: nothing above speaks for it
        self.source.write_text(self.source.read_text(encoding="utf-8") + "\n# tidied\n", encoding="utf-8")
        self.query("analyze", "--entry", ENTRY)
        items = self.items()
        self.assertEqual(self.db.current_snapshot(ENTRY)["graphVersion"], made["graphVersion"])
        self.assertEqual((items["after"]["ok"], items["after"]["state"]), (False, "stale"))
        self.assertEqual(items["rule:" + rule]["state"], "stale")
        self.assertEqual(self.plan()["open"], 3)

    def test_a_run_that_failed_or_did_not_reach_the_step_does_not_settle_it(self):
        self.query("request", "plan", self.rid, "--before", "before", *ANN)
        # the change is made so that the call now fails before the step
        text = self.source.read_text(encoding="utf-8")
        shutil.copyfile(DEMO / "versions/v1/analysis/impute.py", self.source)
        fixed = self.source.read_text(encoding="utf-8")
        self.source.write_text(fixed.replace("    medians = {}\n", "    medians = {}\n    raise ValueError('no')\n", 1),
                               encoding="utf-8")
        self.assertNotEqual(self.source.read_text(encoding="utf-8"), fixed, "the demo's source changed: " + text[:80])
        self.query("analyze", "--entry", ENTRY)
        self.record("--like", "before", exit_code=3)
        after = self.items()["after"]
        self.assertEqual((after["ok"], after["state"]), (False, "failed"))
        self.assertIn("the only such run failed", self.query("request", "show", self.rid)["text"])

    def test_a_run_that_read_other_data_was_not_started_the_same_way(self):
        self.query("request", "plan", self.rid, "--before", "before", *ANN)
        self.fix()
        # the data is edited between the two runs: the same call, in another world
        data = Path(self.root, "data", "measurements.csv")
        kept = data.read_bytes()
        rows = kept.decode("utf-8").splitlines(True)
        data.write_bytes("".join(rows + [rows[-1] if rows[-1].endswith("\n") else "\n" + rows[-1]]).encode("utf-8"))
        self.record("--like", "before", "--run-id", "other-data")
        after = self.items()["after"]
        self.assertEqual((after["ok"], after["state"], after["run"]), (False, "other-input", "other-data"))
        self.assertIn(("file", "data/measurements.csv"), [(d["kind"], d["name"]) for d in after["differs"]])
        self.assertFalse(self.plan()["settled"])
        text = self.query("request", "show", self.rid)["text"]
        self.assertIn("[ ] A run after the change, called as `before` was: the only such run read other "
                      "input than `before` did (", text)
        self.assertIn("file `data/measurements.csv`", text)
        # the effect is read off the pair all the same, and says that the two were not started alike
        effect = self.query("bundle", "--entry", ENTRY)["bundle"]["requests"][self.rid]["effect"]
        self.assertEqual((effect["after"]["runId"], effect["sameCall"]), ("other-data", False))
        # with the data as it was, the run made again is the one that was asked for
        data.write_bytes(kept)
        self.record("--like", "before", "--run-id", "same-data")
        after = self.items()["after"]
        self.assertEqual((after["ok"], after["state"], after["run"]), (True, "recorded", "same-data"))
        self.assertNotIn("differs", after)

    def test_a_request_without_a_plan_is_as_it_was(self):
        self.fix()
        self.record("--entry", ENTRY, "--run-id", "other", "--import", "--call-json", json.dumps(OTHER))
        bundle = self.query("bundle", "--entry", ENTRY)["bundle"]
        st = bundle["requests"][self.rid]
        self.assertNotIn("plan", st)
        # with nothing named, the latest run of the new graph is taken, called differently or not
        self.assertEqual(st["effect"]["after"]["runId"], "other")
        self.assertNotIn("planned", st["effect"])
        self.assertFalse(st["effect"]["sameCall"])
        self.assertNotIn("What the person said will settle", self.query("request", "show", self.rid)["text"])


class Like(PlanCase):

    def test_the_call_is_the_earlier_runs_and_no_other(self):
        def refused(*args):
            return json.loads(self.record(*args, exit_code=1).stderr.splitlines()[-1])["error"]

        self.assertEqual(refused("--like", "never")["code"], "run-missing")
        self.assertEqual(refused("--like", "before", "--call-json", json.dumps(OTHER))["code"], "usage")
        self.assertEqual(refused("--like", "before", "--entry", "analysis/impute.py::impute_missing")["code"], "usage")
        self.record("--entry", ENTRY, "--run-id", "replay", "--import", "--made-for", "check:ck_x",
                    "--call-json", json.dumps(CALL))
        self.assertEqual(refused("--like", "replay")["code"], "run-invalid")
        self.assertEqual(len(self.db.list_runs()), 2)


if __name__ == "__main__":
    import unittest
    unittest.main()
