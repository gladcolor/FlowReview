"""What the fixes after the fourth review must keep doing, beside the review's own
counterexamples (test_review4_evidence.py). All stores and programs are disposable."""

import builtins
import json
import os
import subprocess
import sys
import unittest
from unittest.mock import patch

from helpers import ProjectCase, REPO
from flowreview import checks, effect, query, recorder, reviews, rules, runs, store as stores
from flowreview.model import FlowReviewError

ENTRY = "fix4.py::run"
CODE = "def run(x):\n    y = x + 1\n    return y\n"


def digest(value):
    return recorder.summarize(value)["digest"]


class Digests(unittest.TestCase):
    def test_two_values_of_two_types_that_print_alike_are_two_values(self):
        self.assertNotEqual(digest(b"ab"), digest(bytearray(b"ab")))
        self.assertNotEqual(digest({1, 2}), digest(frozenset({1, 2})))
        self.assertNotEqual(digest({"1"}), digest({1}))

    def test_a_set_is_its_members_in_whatever_order_it_was_built(self):
        self.assertEqual(digest({"b", "a", ("x", 1)}), digest({("x", 1), "a", "b"}))
        self.assertNotEqual(digest({"a", "b"}), digest({"a", "c"}))
        # a member without a stable digest leaves the set without one: what it prints as is not it
        self.assertIsNone(digest({object()}))

    def test_a_table_is_also_what_its_columns_are_called_and_hold(self):
        try:
            import pandas
        except ImportError:
            self.skipTest("pandas is not installed here")
        table = pandas.DataFrame({"x": [1, 2], "y": [3, 4]})
        self.assertEqual(digest(table), digest(table.copy()))
        self.assertNotEqual(digest(table), digest(table.rename(columns={"y": "z"})))
        self.assertNotEqual(digest(table), digest(table.astype({"y": "uint64"})))


class Fixes(ProjectCase):
    def record(self, rid, args, **kw):
        sys.modules.pop("fix4", None)
        self.addCleanup(sys.modules.pop, "fix4", None)
        rec, graph = recorder.record(self.root, ENTRY, run_id=rid, call_args=args, **kw)
        self.assertEqual(rec["status"], "ok", rec.get("error"))
        db = self.store()
        db.save_snapshot(graph)
        reviews.reassociate(db, ENTRY, graph)
        return runs.import_run(db, rec), graph

    def step(self, graph, code="y = x + 1"):
        return next(n["id"] for n in graph["nodes"] if n["code"] == code)

    def test_a_pass_is_stale_once_a_file_of_the_flow_reads_differently(self):
        self.write({"fix4.py": CODE})
        a, graph = self.record("a", [1])
        self.record("b", [2])
        db, nid = self.store(), self.step(graph)
        rule = rules.add(db, ENTRY, nid, "a", "b", "differs", "y follows x", "human:test", human=True)
        self.assertEqual(rule["basis"]["outputs"], ["y"])          # what the step wrote then is kept
        self.assertEqual(rule["lastRun"]["outputs"], ["y"])
        self.assertTrue(rule["lastRun"]["contentDigest"])
        check = checks.add(db, ENTRY, nid, "a", "as seen", "human:test", human=True)
        checks.note_result(db, check["id"], checks.evaluate(check, a))
        self.assertEqual([rules.listing(db)[0]["state"], checks.for_entry(db)[0]["state"]], ["pass", "pass"])
        # a comment: the graph is the one it was, the text is not
        self.write({"fix4.py": CODE + "# a note\n"})
        self.assertEqual(self.save(ENTRY)["graphVersion"], graph["graphVersion"])
        self.assertEqual([rules.listing(db)[0]["state"], checks.for_entry(db)[0]["state"]], ["stale", "stale"])

    def test_a_rule_is_not_stated_on_two_texts_of_one_graph(self):
        self.write({"fix4.py": CODE})
        _, graph = self.record("a", [1])
        self.write({"fix4.py": CODE + "# a note\n"})
        _, again = self.record("b", [2])
        self.assertEqual(graph["graphVersion"], again["graphVersion"])
        with self.assertRaises(FlowReviewError) as caught:
            rules.add(self.store(), ENTRY, self.step(graph), "a", "b", "differs", "y follows x",
                      "human:test", human=True)
        self.assertEqual(caught.exception.code, "rule-invalid")
        self.assertIn("different source text", caught.exception.message)

    def test_a_check_is_not_made_of_a_run_that_does_not_say_how_it_was_called(self):
        self.write({"fix4.py": CODE})
        rec, graph = self.record("a", [1])
        db = self.store()
        del rec["call"]                      # as another tool's record: a note under `params` at most
        rec["params"] = {"x": 1}
        db.save_run(rec)
        with self.assertRaises(FlowReviewError) as caught:
            checks.add(db, ENTRY, self.step(graph), "a", "as seen", "human:test", human=True)
        self.assertEqual(caught.exception.code, "check-invalid")
        self.assertEqual(checks.load(db)["checks"], [])

    def test_what_an_entry_is_called_with_keeps_its_order_and_the_rest_is_in_order(self):
        db = self.store()
        db.ensure()
        path = db.path("cache", "order.json")
        db.write_json(path, {"b": {"z": 1, "a": 2}, "call": {"kwargs": {"z": 1, "a": 2}},
                             "a": [{"calls": [{"y": 1, "x": 2}]}]})
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        self.assertEqual(list(data), ["a", "b", "call"])
        self.assertEqual(list(data["b"]), ["a", "z"])
        self.assertEqual(list(data["call"]["kwargs"]), ["z", "a"])       # a call: as it was given
        self.assertEqual(list(data["a"][0]["calls"][0]), ["x", "y"])     # what a step calls: a list, in order
        # and two calls that differ in that order alone are two calls
        one, other = {"args": [{"z": 0, "a": 1}], "kwargs": {}}, {"args": [{"a": 1, "z": 0}], "kwargs": {}}
        self.assertEqual([d["name"] for d in rules._differences(one, other)], ["args"])
        self.assertEqual(rules._differences(one, json.loads(json.dumps(one))), [])

    def test_a_call_is_made_again_in_the_order_it_was_given(self):
        # what the function returns depends on the order of the keys it was handed
        self.write({"fix4.py": "def run(x):\n    y = list(x)\n    return y\n"})
        rec, graph = self.record("a", [{"z": 0, "a": 1}])
        self.assertEqual(rec["result"]["repr"], "['z', 'a']")
        db = self.store()
        check = checks.add(db, ENTRY, self.step(graph, "y = list(x)"), "a", "as seen", "human:test", human=True)
        with open(db.path(checks.FILE), encoding="utf-8") as f:
            self.assertEqual(list(json.load(f)["checks"][0]["call"]["args"][0]), ["z", "a"])
        launcher = os.path.join(REPO, "python", "flowreview_record.py")
        proc = subprocess.run([sys.executable, "-I", "-B", launcher, "--root", self.root, "--check", check["id"]],
                              capture_output=True)
        report = json.loads(proc.stderr.splitlines()[-1])
        self.assertEqual([c["status"] for c in report["checks"]], ["pass"], proc.stdout)
        again = self.store().load_run(report["checks"][0]["runId"])
        self.assertEqual(again["madeFor"], {"kind": "check", "id": check["id"]})
        self.assertEqual(again["result"]["repr"], "['z', 'a']")

    def test_a_later_value_says_which_execution_it_is_of(self):
        self.write({"fix4.py": "def run(xs):\n    for v in xs:\n        y = v\n    return y\n"})
        rec, graph = self.record("a", [[5, 6, 7, 8]], max_captures=3)
        obs = runs.observed_nodes(rec)[self.step(graph, "y = v")]
        self.assertNotIn("execution", obs["outputs"]["y"])                # the first: no need to say
        self.assertEqual((obs["lastOutputs"]["y"]["repr"], obs["lastOutputs"]["y"]["execution"]), ("7", 3))
        check = checks.add(self.store(), ENTRY, obs["node"], "a", "as seen", "human:test", human=True)
        self.assertEqual(check["expect"]["lastOutputs"]["y"]["execution"], 3)

    def test_a_check_run_again_stays_a_run_and_is_not_what_a_request_is_seen_in(self):
        self.write({"fix4.py": CODE})
        _, graph = self.record("before", [1])
        nid = self.step(graph)
        req = reviews.add(self.store(), ENTRY, "node", nid, "request", "Add two.", "ai:fixture")
        self.write({"fix4.py": CODE.replace("+ 1", "+ 2")})
        self.record("again", [1], made_for={"kind": "check", "id": "ck_x"})
        bundle = query.bundle(self.store(), ENTRY)
        state = bundle["requests"][req["id"]]
        self.assertEqual((state["state"], state["observedIn"]), ("changed", []))
        self.assertNotIn("notReachedIn", state)
        self.assertEqual(state["effect"]["missing"], "after")
        made = {r["runId"]: r["madeFor"] for r in bundle["runs"]}
        self.assertEqual(made["again"], {"kind": "check", "id": "ck_x"})   # still in the list of runs
        # the run somebody set up is what it is seen in
        self.record("after", [1])
        state = query.bundle(self.store(), ENTRY)["requests"][req["id"]]
        self.assertEqual((state["state"], state["observedIn"]), ("observed", ["after"]))
        self.assertEqual(state["effect"]["after"]["runId"], "after")


class TwoProcesses(ProjectCase):
    """The canvas reads the store while a recorder in a terminal writes it. On Windows a file
    cannot be opened in the instant it is replaced: that is not a damaged store."""

    def busy(self, times, name):
        real, left = builtins.open, [times]

        def opening(path, *args, **kw):
            if str(path).endswith(name) and left[0] > 0 and "r" in (args[0] if args else kw.get("mode", "r")):
                left[0] -= 1
                raise PermissionError(13, "Permission denied", str(path))
            return real(path, *args, **kw)
        return patch.object(builtins, "open", opening), left

    def test_a_file_that_is_being_replaced_is_read_a_moment_later(self):
        self.write({"fix4.py": CODE})
        graph = self.save(ENTRY)
        db = self.store()
        reviews.add(db, ENTRY, "node", graph["entry"]["root"], "question", "Why?", "ai:fixture")
        for name, read in (("reviews.jsonl", lambda: len(db.load_reviews())),
                           ("index.json", lambda: len(db.entries()))):
            held, left = self.busy(3, name)
            with held, patch.object(stores.time, "sleep", lambda s: None):
                self.assertEqual(read(), 1, name)
            self.assertEqual(left[0], 0, "it was tried again until the file could be had")

    def test_a_file_that_stays_out_of_reach_is_still_an_error(self):
        self.write({"fix4.py": CODE})
        self.save(ENTRY)
        db = self.store()
        held, _ = self.busy(10 ** 6, "index.json")
        with held, patch.object(stores.time, "sleep", lambda s: None):
            with self.assertRaises(FlowReviewError) as caught:
                db.entries()
        self.assertEqual(caught.exception.code, "store-corrupt")


class Words(unittest.TestCase):
    def effect(self, counts, target):
        head = {"runId": "r", "label": "", "graphVersion": "g"}
        base = {"same": 0, "different": 0, "onlyBefore": 0, "onlyAfter": 0, "notComparable": 0,
                "noValues": 0, "elsewhere": 0, "other": 0}
        return effect.text({"before": head, "after": head, "sameCall": True, "callDiffers": [],
                            "status": {"before": "ok", "after": "ok"}, "moved": [],
                            "counts": dict(base, **counts), "target": {"id": "s", "state": target},
                            "scope": effect.SCOPE})

    def test_agreement_is_not_said_of_steps_that_could_not_be_compared(self):
        text = self.effect({"same": 1, "notComparable": 1}, "not-comparable")
        self.assertNotIn("Every step", text)
        self.assertIn("1 more could not be compared", text)
        self.assertIn("They do not say that nothing changed", text)
        self.assertIn("What the step the request is about recorded cannot be compared", text)
        # and where everything could be compared it is still said plainly
        self.assertIn("Every step both runs observed recorded the same values (2)",
                      self.effect({"same": 2}, "same"))

    def test_a_result_that_cannot_be_compared_says_why(self):
        state = runs.result_state({"repr": "['aaa…", "digest": None}, {"repr": "['aaa…", "digest": None})
        self.assertEqual(state["state"], "not-comparable")
        self.assertIn("without a digest", state["reason"])


if __name__ == "__main__":
    unittest.main()
