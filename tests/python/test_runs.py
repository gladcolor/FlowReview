import json
import os
import unittest

from helpers import ProjectCase, by_label, starts
from flowreview import runs
from flowreview.model import FlowReviewError

SRC = """
    def load(n):
        return list(range(n))

    def scale(xs, k):
        return [x * k for x in xs]

    def run(n, k=2):
        xs = load(n)
        ys = scale(xs, k)
        if sum(ys) > 100:
            ys = ys[:3]
        return sum(ys)
"""


def summary(value):
    return {"type": type(value).__name__, "repr": repr(value), "digest": "d" + repr(value)}


class RunTests(ProjectCase):
    def setUp(self):
        super().setUp()
        self.write({"m.py": SRC})
        self.snap = self.save("m.py::run")
        self.g = self.snap["graphVersion"]
        self.load = by_label(self.snap, "load")["id"]
        self.scale = by_label(self.snap, "scale")["id"]
        self.ret = starts(self.snap, "return sum(ys)", flow=self.snap["entry"]["flow"])["id"]
        self.trunc = starts(self.snap, "ys = ys[:3]")["id"]

    def record(self, run_id, k, graph=True, **extra):
        xs = list(range(4))
        ys = [x * k for x in xs]
        rec = {"schema": "flowreview.run/1", "runId": run_id, "label": "k=%d" % k,
               "inputs": {"n": 4}, "params": {"k": k}, "environment": {"python": "3.11"},
               "status": "ok", "result": summary(sum(ys)),
               "observations": [
                   {"node": self.load, "firstSeq": 1, "outputs": {"xs": summary(xs)}},
                   {"node": self.scale, "firstSeq": 2, "outputs": {"ys": summary(ys)}},
                   {"node": self.ret, "firstSeq": 3, "outputs": {"<return>": summary(sum(ys))}},
               ]}
        if graph:
            rec["graphVersion"] = self.g
        rec.update(extra)
        return rec

    def test_overlay_distinguishes_unobserved_from_not_executed(self):
        store = self.store()
        rec = runs.import_run(store, self.record("r_1", 2))
        ov = runs.overlay(rec, self.snap)
        self.assertTrue(ov["applies"])
        self.assertEqual(ov["nodes"][self.load]["state"], "observed")
        self.assertEqual(ov["nodes"][self.trunc]["state"], "unobserved")
        self.assertIn("does not mean it did not run", ov["nodes"][self.trunc]["note"])
        traced = runs.import_run(store, self.record(
            "r_2", 2, coverage={"mode": "line-trace", "files": ["m.py"]}))
        ov = runs.overlay(traced, self.snap)
        self.assertEqual(ov["nodes"][self.trunc]["state"], "not-executed")
        self.assertEqual(ov["summary"]["observed"], 3)

    def test_unlinked_run_not_overlaid(self):
        store = self.store()
        rec = runs.import_run(store, self.record("r_x", 2, graph=False))
        self.assertEqual(rec["link"]["state"], "unlinked")
        ov = runs.overlay(rec, self.snap)
        self.assertFalse(ov["applies"])
        self.assertEqual(ov["nodes"], {})
        self.assertIn("not tied to any graph version", ov["reason"])
        other = runs.import_run(store, dict(self.record("r_y", 2), graphVersion="g_000000000000"))
        self.assertEqual(other["link"]["state"], "unlinked")
        # a run of an older version stays with its own graph
        self.write({"m.py": SRC.replace("x * k", "x * k + 1")})
        new = self.save("m.py::run")
        old_run = runs.import_run(store, self.record("r_old", 2))
        ov = runs.overlay(old_run, new)
        self.assertFalse(ov["applies"])
        self.assertIn(self.g, ov["reason"])
        self.assertTrue(runs.overlay(old_run, store.load_snapshot(self.g))["applies"])

    def test_run_linked_by_code_digest_and_locator(self):
        store = self.store()
        rec = self.record("r_c", 2, graph=False,
                          codeVersion={"contentDigest": self.snap["codeVersion"]["contentDigest"]})
        rec["observations"] = [{"locator": {"file": "m.py", "line": 9},
                                "outputs": {"ys": summary([0, 2])}},
                               {"locator": {"file": "m.py", "function": "scale"}}]
        out = runs.import_run(store, rec)
        self.assertEqual(out["link"]["state"], "by-code")
        self.assertEqual(out["observations"][0]["node"], self.scale)
        self.assertEqual(out["observations"][0]["resolvedBy"], "locator")
        flow = next(f for f in self.snap["flows"] if f["qualname"] == "scale")
        self.assertEqual(out["observations"][1]["node"], flow["root"])

    def test_compare_finds_earliest_observed_difference(self):
        store = self.store()
        runs.import_run(store, self.record("r_a", 2))
        runs.import_run(store, self.record("r_b", 3, environment={"python": "3.12"}))
        cmp = runs.compare(store, "r_a", "r_b")
        self.assertTrue(cmp["sameGraph"])
        self.assertEqual([r["state"] for r in cmp["nodes"]], ["same", "different", "different"])
        self.assertEqual(cmp["earliestDifference"]["node"], self.scale)
        self.assertEqual(cmp["earliestDifference"]["outputs"], ["ys"])
        self.assertIn("not ruled out", cmp["earliestDifference"]["note"])
        kinds = {(i["kind"], i["name"]) for i in cmp["inconsistencies"]}
        self.assertEqual(kinds, {("param", "k"), ("environment", "python")})
        self.assertEqual(cmp["result"]["state"], "different")
        self.assertIn("not a proof for all inputs", cmp["scope"])

    def test_compare_identical_runs_and_partial_overlap(self):
        store = self.store()
        runs.import_run(store, self.record("r_a", 2))
        b = self.record("r_b", 2)
        b["observations"] = b["observations"][:1] + [{"node": self.trunc, "firstSeq": 9}]
        runs.import_run(store, b)
        cmp = runs.compare(store, "r_a", "r_b")
        self.assertIsNone(cmp["earliestDifference"])
        states = {r["node"]: r["state"] for r in cmp["nodes"]}
        self.assertEqual(states[self.load], "same")
        self.assertEqual(states[self.scale], "only-a")
        self.assertEqual(states[self.trunc], "only-b")
        self.assertEqual(cmp["inconsistencies"], [])

    def test_invalid_records_are_rejected_with_a_reason(self):
        store = self.store()
        for bad, text in (([], "JSON object"),
                          ({"schema": "something/1"}, "not a run record"),
                          ({"schema": "flowreview.run/9"}, "unsupported run schema"),
                          ({"observations": [{}]}, "neither a node id nor a source locator"),
                          ({"runId": "../x"}, "runId may only contain")):
            with self.assertRaises(FlowReviewError) as ctx:
                runs.import_run(store, bad)
            self.assertIn(text, ctx.exception.message)
        self.assertEqual(store.list_runs(), [])

    def test_cli_import_missing_artifact_and_unknown_nodes(self):
        rec = self.record("r_cli", 2)
        rec["artifacts"] = [{"name": "out.csv", "path": "missing/out.csv"}]
        rec["observations"].append({"node": "n_notinthisgraph"})
        path = os.path.join(self._base, "run.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(rec, f)
        out = self.cli("run", "import", path)["imported"][0]
        self.assertEqual(out["importSummary"], {"observations": 4, "unresolvedObservations": 1})
        self.assertFalse(out["artifacts"][0]["available"])
        shown = self.cli("run", "show", "r_cli")["run"]
        self.assertTrue(shown["observations"][3]["unknownNode"])
        listed = self.cli("run", "list")["runs"]
        self.assertEqual([r["runId"] for r in listed], ["r_cli"])
        bad = os.path.join(self._base, "bad.json")
        with open(bad, "w", encoding="utf-8") as f:
            f.write("{not json")
        self.assertEqual(self.cli("run", "import", bad, expect_ok=False)["error"]["code"], "run-invalid")
        self.assertEqual(self.cli("run", "show", "r_none", expect_ok=False)["error"]["code"],
                         "run-missing")


if __name__ == "__main__":
    unittest.main()
