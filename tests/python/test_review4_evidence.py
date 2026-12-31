"""Review 4 counterexamples. All stores and recorded programs are disposable."""

import json
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

from helpers import ProjectCase, REPO
from flowreview import changereq, checks, effect, query, recorder, reviews, rules, runs
from flowreview.model import FlowReviewError

ENTRY = "sample4.py::run"
BASE = "def run(x):\n    y = x + 1\n    return y\n"
LAUNCHER = str(Path(REPO, "python", "flowreview_record.py"))


def pair(a, b, expect="same"):
    rule = {"expect": expect, "node": {"id": "step"}}
    def run(obs):
        return {"graphVersion": "g", "observations": [dict(obs, node="step")]}
    return rules.evaluate(rule, run(a), run(b))["status"]


def series(*values):
    chain = recorder._OutputSeries()
    for value in values:
        chain.add(recorder.summarize(value)["digest"])
    return {"count": len(values), "outputs": {"x": recorder.summarize(values[0])},
            "outputEvidence": {"x": chain.evidence(len(values))}}


class Evidence(ProjectCase):
    def test_gap_positions(self):
        # Only the first execution has comparable evidence on both sides.
        a, b = series(0, object(), 2), series(0, 1, object())
        self.assertEqual(pair(a, b, "differs"), "not-comparable")

    def test_sequence_format(self):
        a, b = series(0, 1), series(0, 1)
        b["outputEvidence"]["x"]["digest"] = "other:abc"
        self.assertEqual(pair(a, b, "differs"), "not-comparable")

    def test_set_repr(self):
        class Sample:
            def __init__(self, value):
                self.value = value

            def __repr__(self):
                return "Sample(...)"
        self.assertEqual(pair(series({Sample(1)}), series({Sample(2)})), "not-comparable")

    def test_result_without_digest(self):
        def run(i):
            # Real summaries with the same truncated display but different content.
            return runs.normalize({"result": recorder.summarize(["a" * 500, i, object()])})
        a, b = run(1), run(2)
        self.assertEqual(a["result"]["digest"], None)
        self.assertEqual(runs.compare(self.store(), a, b)["result"]["state"], "not-comparable")

    def test_duplicate_observations(self):
        def obs(i):
            return dict(series(i), node="step")
        # The recorder aggregates repeats. A partial importer may send them separately.
        with self.assertRaises(FlowReviewError):
            runs.import_run(self.store(), {"observations": [obs(1), obs(2)]})

    def test_non_call_params(self):
        # A note on a run is not evidence that this keyword argument was passed.
        with self.assertRaises(FlowReviewError):
            rules._call({"runId": "external", "params": {"batch_label": "blue"}},
                        {"key": ENTRY, "qualname": "run"})

    def test_ordered_call(self):
        self.write({"sample4.py": "def run(x):\n    return list(x)\n"})
        db = self.store()
        rec, graph = self.record("a", [{"z": 0, "a": 1}])
        self.assertEqual(rec["result"]["repr"], "['z', 'a']")
        self.assertEqual(list(db.load_run("a")["call"]["args"][0]), ["z", "a"])

    def record(self, rid, args, **kw):
        sys.modules.pop("sample4", None)
        self.addCleanup(sys.modules.pop, "sample4", None)
        rec, graph = recorder.record(self.root, ENTRY, run_id=rid, call_args=args, **kw)
        self.assertEqual(rec["status"], "ok", rec.get("error"))
        db = self.store()
        db.save_snapshot(graph)
        reviews.reassociate(db, ENTRY, graph)
        return runs.import_run(db, rec), graph

    def test_run_id(self):
        self.write({"sample4.py": BASE})
        with patch.object(recorder, "now_iso", return_value="2026-12-12T00:00:00+00:00"), \
                patch.object(recorder.time, "strftime", return_value="20261212-000000"):
            a, _ = self.record(None, [1])
            b, _ = self.record(None, [2])
        self.assertNotEqual(a["runId"], b["runId"])

    def test_default_import(self):
        code = "from statistics import median\ndef run(x, f=median):\n    return f(x)\n"
        self.write({"sample4.py": code})
        a, old = self.record("a", [[1, 2, 9]])
        self.write({"sample4.py": code.replace("import median", "import mean as median")})
        b, new = self.record("b", [[1, 2, 9]])
        self.assertNotEqual(a["result"]["digest"], b["result"]["digest"])
        self.assertNotEqual(old["graphVersion"], new["graphVersion"])

    def test_failed_analysis(self):
        self.write({"sample4.py": BASE})
        graph = self.save(ENTRY)
        self.write({"sample4.py": "def run(:\n"})
        self.cli("analyze", "--entry", ENTRY, expect_ok=False)
        db = self.store()
        self.assertTrue(db.entry(ENTRY)["lastError"])
        saved = {"entry": ENTRY, "lastRun": {"status": "pass", "graphVersion": graph["graphVersion"]}}
        with patch.object(rules, "load", return_value={"rules": [saved]}), \
                patch.object(checks, "load", return_value={"checks": [saved]}):
            self.assertEqual([rules.listing(db)[0]["state"], checks.for_entry(db)[0]["state"]],
                             ["stale", "stale"])

    def test_disappearing_output(self):
        source = ("def mutate(x):\n    x.append(1)\n    return 0\n"
                  "def run(x):\n    out = mutate(x)\n    return out\n")
        self.write({"sample4.py": source})
        a, graph = self.record("a", [[1]])
        b, _ = self.record("b", [[2]])
        nid = next(n["id"] for n in graph["nodes"] if n["code"] == "out = mutate(x)")
        rule = {"node": {"id": nid}, "expect": "same",
                "basis": {"runs": ["a", "b"], "graphVersion": graph["graphVersion"]}}
        rule["lastRun"] = rules.evaluate(rule, a, b)
        self.assertEqual(rule["lastRun"]["status"], "fail")
        self.assertEqual(rule["lastRun"]["diffs"][0]["name"], "x")
        self.write({"sample4.py": source.replace("x.append(1)", "pass")})
        c, _ = self.record("c", [[1]])
        d, _ = self.record("d", [[2]])
        self.assertEqual(set(runs.observed_nodes(c)[nid]["outputs"]), {"out"})
        self.assertEqual(rules.evaluate(rule, c, d)["status"], "not-comparable")

    def test_check_batch(self):
        # Both calls, when made separately, start from an empty list.
        self.write({"sample4.py": "calls = []\ndef run(x):\n    calls.append(x)\n    return len(calls)\n"})
        db = self.store()
        items = []
        for i in (1, 2):
            rec, graph = self.record("base%d" % i, [i])
            nid = graph["entry"]["root"]
            items.append({"id": "ck_%d" % i, "entry": ENTRY, "call": rec["call"],
                          "node": {"id": nid}, "expect": runs.observed_nodes(rec)[nid]})
        db.write_json(db.path(checks.FILE), {"schema": checks.CHECKS_SCHEMA, "checks": items})
        proc = subprocess.run([sys.executable, "-I", "-B", LAUNCHER, "--root", self.root,
                               "--check", "all"], capture_output=True)
        report = json.loads(proc.stderr.splitlines()[-1])
        self.assertEqual([c["status"] for c in report["checks"]], ["pass", "pass"], proc.stdout)

    def test_replay_effect(self):
        def run(rid, graph, made=None):
            return {"runId": rid, "link": {"graphVersion": graph}, "call": {"args": [1]},
                    "observations": [{"node": "step"}], "madeFor": made, "startedAt": rid}
        before, normal = run("1", "old"), run("2", "new")
        check = run("3", "new", {"kind": "check", "id": "ck"})
        a = run("4", "new", {"kind": "rule", "side": "A", "id": "rl"})
        b = run("5", "new", {"kind": "rule", "side": "B", "id": "rl"})
        chosen = [effect.pick([before, normal, r], "old", "new", "step")[1]["runId"]
                  for r in [check, a]]
        chosen.append((effect.pick([before, b], "old", "new", "step")[1] or {}).get("runId"))
        self.assertEqual(chosen, ["2", "2", None])

    def changed(self, **kw):
        self.write({"sample4.py": BASE})
        _, graph = self.record("before", [1])
        nid = next(n["id"] for n in graph["nodes"] if n["code"] == "y = x + 1")
        req = reviews.add(self.store(), ENTRY, "node", nid, "request", "Add two.", "ai:fixture")
        self.write({"sample4.py": BASE.replace("+ 1", "+ 2")})
        self.record("after", [1], **kw)
        return req["id"]

    def test_replay_observed(self):
        key = self.changed(made_for={"kind": "rule", "side": "B", "id": "rl"})
        state = query.bundle(self.store(), ENTRY)["requests"][key]
        self.assertEqual((state["state"], state["observedIn"]), ("changed", []))

    def test_listing_failed(self):
        key = self.changed()
        db = self.store()
        self.write({"sample4.py": BASE.replace("+ 1", "+ 2").replace("return y", "raise ValueError()")})
        sys.modules.pop("sample4", None)
        rec, graph = recorder.record(self.root, ENTRY, run_id="failed", call_args=[1])
        db.save_snapshot(graph)
        reviews.reassociate(db, ENTRY, graph)
        runs.import_run(db, rec)
        state = query.bundle(db, ENTRY)["requests"][key]
        self.assertEqual(state["observedFailed"], ["failed"])
        self.assertEqual(changereq.listing(db, ENTRY)[0].get("observedFailed"), ["failed"])

    def test_later_samples(self):
        self.write({"sample4.py": "def run(xs):\n    for v in xs:\n        y = v\n    return y\n"})
        a, graph = self.record("a", [[0, 1, 2, 3]], max_captures=2)
        b, _ = self.record("b", [[0, 1, 2, 4]], max_captures=3)
        nid = next(n["id"] for n in graph["nodes"] if n["code"] == "y = v")
        result = rules.evaluate({"node": {"id": nid}, "expect": "same"}, a, b)
        self.assertEqual(result["status"], "fail")
        diff = result["diffs"][0]
        self.assertEqual(diff["kind"], "later")
        # Neither run kept the fourth value, the only one that changed.
        self.assertEqual((diff["a"], diff["b"]), (None, None))

    def test_positional_input(self):
        self.write({"sample4.py": BASE})
        a, _ = self.record("a", [1])
        b, _ = self.record("b", [2])
        changes = runs.compare(self.store(), a, b)["inconsistencies"]
        self.assertTrue(any(d["kind"] == "param" for d in changes), changes)

    def test_mixed_source(self):
        # Rebinding through a module variable changes the file but not the graph.
        code = "from statistics import median\nop = median\ndef run(x):\n    return op(x)\n"
        self.write({"sample4.py": code})
        a, graph = self.record("a", [[1, 2, 9]])
        self.write({"sample4.py": code.replace("import median", "import mean as median")})
        b, _ = self.record("b", [[0, 2, 10]])
        self.assertNotEqual(a["codeVersion"]["contentDigest"], b["codeVersion"]["contentDigest"])
        # On either implementation alone both calls agree (medians 2, means 4).
        rule = {"node": {"id": graph["entry"]["root"]}, "expect": "differs"}
        self.assertEqual(rules.evaluate(rule, a, b)["status"], "not-comparable")
