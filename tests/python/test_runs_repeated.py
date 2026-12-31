"""A repeated step must agree on every execution to pass a value check."""

import hashlib
import shutil
import subprocess
import sys
from pathlib import Path

from helpers import ProjectCase, REPO, starts
from flowreview import checks, recorder, runs
from flowreview.store import Store


class RepeatedSteps(ProjectCase):
    def test_second_column_leaks_test_data(self):
        demo = Path(REPO, "examples", "imputation-demo", "project")
        shutil.copytree(demo, self.root, dirs_exist_ok=True,
                        ignore=shutil.ignore_patterns(".flowreview", "__pycache__", "outputs"))
        store_dir = str(Path(self._base, "store"))
        store = Store(self.root, store_dir)
        entry = "run_analysis.py::main"

        def record(name):
            # A fresh interpreter for each version so imports cannot reuse the old code.
            cmd = [sys.executable, "-I", "-B", str(Path(REPO, "python", "flowreview_record.py")),
                   "--root", self.root, "--store", store_dir, "--entry", entry,
                   "--run-id", name, "--import"]
            proc = subprocess.run(cmd, capture_output=True)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            return store.load_run(name)

        good = record("r_good")
        snap = store.load_snapshot(good["graphVersion"])
        nid = next(n["id"] for n in snap["nodes"] if n["code"].startswith("medians[column] ="))
        check = checks.add(store, entry, nid, "r_good", "Fit on training rows only.",
                           "human:ann", human=True)
        path = Path(self.root, "analysis", "impute.py")
        path.write_text(path.read_text(encoding="utf-8").replace(
            "column_median(train, column)",
            'column_median(train if column == "dose" else train + test, column)'), encoding="utf-8")
        leak = record("r_leak")
        a, b = (runs.observed_nodes(r)[nid] for r in (good, leak))
        self.assertEqual((a["count"], b["count"]), (2, 2))
        self.assertEqual(a["outputs"], b["outputs"])
        self.assertIn("20.1", a["lastOutputs"]["medians"]["repr"])
        self.assertIn("21.0", b["lastOutputs"]["medians"]["repr"])
        row = next(n for n in runs.compare(store, good, leak)["nodes"] if n["node"] == nid)
        result = checks.evaluate(check, leak)
        self.assertEqual((row["state"], result["status"]), ("different", "fail"))
        self.assertIn("later execution", result["reason"])
        self.assertEqual(checks.get(store, check["id"])["expect"]["outputEvidence"], a["outputEvidence"])
        self.assertEqual(checks.evaluate(check, good)["status"], "pass")

    def test_recorder_explains_and_saves_incomplete_check(self):
        self.write({"opaque.py": """
            def run():
                handle = object()
                return 1
        """})
        entry = "opaque.py::run"
        rec, snap = recorder.record(self.root, entry)
        store = self.store()
        store.save_snapshot(snap)
        runs.import_run(store, rec)
        step = starts(snap, "handle =")["id"]
        check = checks.add(store, entry, step, rec["runId"], "Same handle.", "human:ann", human=True)
        cmd = [sys.executable, "-I", "-B", str(Path(REPO, "python", "flowreview_record.py")),
               "--root", self.root, "--check", check["id"]]
        proc = subprocess.run(cmd, capture_output=True)
        self.assertEqual(proc.returncode, 4, proc.stderr)
        self.assertIn(b"NOT-COMPARABLE", proc.stdout)
        saved = checks.for_entry(store, entry)[0]
        self.assertEqual(saved["state"], "not-comparable")
        self.assertIn("no digest", saved["lastRun"]["reason"])
        self.assertIn(saved["lastRun"]["reason"].encode(), proc.stdout)

    def loop(self, values, limit=3):
        self.write({"series_job.py": """
            def echo(value):
                return value

            def run(values):
                for value in values:
                    x, fixed = echo(value), 1
                    if fixed:
                        pass
                return x
        """})
        rec, snap = recorder.record(self.root, "series_job.py::run", call_args=[values],
                                    max_captures=limit)
        self.assertEqual(rec["status"], "ok", rec.get("error"))
        nodes = runs.observed_nodes(rec)
        entry = next(f["root"] for f in snap["flows"] if f["qualname"] == "echo")
        return (nodes[starts(snap, "x, fixed")["id"]], nodes[entry],
                nodes[starts(snap, "return value")["id"]], nodes[starts(snap, "if fixed")["id"]])

    def evaluate(self, a, b):
        check = {"node": {"id": a["node"]}, "expect": a}
        return checks.evaluate(check, {"observations": [b]})

    def test_middle_beyond_capture_limit_including_call_and_return(self):
        values = list(range(200))
        original = self.loop(values)
        changed = self.loop(values[:100] + [-1] + values[101:])
        hidden = self.loop(values, limit=0)
        expected = hashlib.sha256()
        for v in values:
            expected.update(recorder.summarize(v)["digest"].encode("ascii"))
        for a, b, c, name in zip(original, changed, hidden, ("x", "<return>", "<return>")):
            with self.subTest(output=name, node=a["node"]):
                self.assertTrue(a["outputsTruncated"])
                self.assertEqual(a["outputs"], b["outputs"])
                self.assertEqual(a["lastOutputs"], b["lastOutputs"])
                self.assertEqual(a["lastOutputs"][name]["repr"], "2")
                self.assertEqual(c["outputs"], {})
                self.assertEqual(c["outputEvidence"], a["outputEvidence"])
                evidence = a["outputEvidence"][name]
                self.assertEqual((evidence["count"], evidence["missing"]), (200, 0))
                self.assertEqual(evidence["digest"], recorder.DIGEST + expected.hexdigest())
                self.assertEqual(self.evaluate(a, c)["status"], "pass")
                diff = runs.compare_observations(a, b)
                self.assertEqual(diff["state"], "different")
                self.assertEqual([(d["name"], d["kind"]) for d in diff["diffs"]], [(name, "later")])
                self.assertEqual(self.evaluate(a, b)["status"], "fail")

    def test_order_and_execution_count(self):
        a = self.loop([1, 2, 3, 4, 5, 6])[0]
        swapped = self.loop([1, 2, 3, 5, 4, 6])[0]
        self.assertEqual(self.evaluate(a, swapped)["status"], "fail")
        shorter = self.loop([1, 2, 3, 4, 5])[0]
        out = self.evaluate(a, shorter)
        self.assertEqual(out["status"], "fail")
        self.assertEqual(out["diffs"], [{"name": "<times executed>", "expected": "6", "got": "5"}])
        self.assertIn("execution count", runs.compare_observations(a, shorter)["reason"])

    def test_missing_digest_even_when_another_output_matches(self):
        for i in (0, 5):
            values = list(range(10))
            values[i] = object()
            a = self.loop(values)[0]
            b = self.loop(list(range(10)))[0]
            ev = a["outputEvidence"]["x"]
            # the chain is kept with the gap in it: it can show a difference, not agreement
            self.assertEqual((ev["count"], ev["missing"]), (9, 1))
            self.assertTrue(ev["digest"])
            self.assertIn("1 of 10", ev["note"])
            for other in (a, b):
                self.assertEqual(runs.compare_observations(other, a)["state"], "not-comparable")
                out = self.evaluate(other, a)
                self.assertEqual(out["status"], "not-comparable")
                self.assertIn("x on B", out["reason"])

    def test_no_outputs_is_not_a_value_match(self):
        a = self.loop([1, 2])[-1]
        self.assertEqual((a["outputs"], a["outputEvidence"]), ({}, {}))
        self.assertEqual(runs.compare_observations(a, a)["state"], "not-comparable")
        out = self.evaluate(a, a)
        self.assertEqual(out["status"], "not-comparable")
        self.assertIn("no outputs", out["reason"])

    def test_incomplete_evidence_and_a_label_alone_cannot_pass(self):
        a = self.loop([1, 2, 3, 4])[0]
        b = self.loop([1, 2, 3, 4])[0]
        b["outputEvidence"]["x"]["count"] = 3
        self.assertEqual(self.evaluate(a, b)["status"], "not-comparable")
        single = self.loop([1])[0]
        check = {"node": {"id": single["node"], "label": "x"}, "expect": dict(single)}
        del check["expect"]["count"]
        self.assertEqual(checks.evaluate(check, {"observations": [single]})["status"], "not-comparable")
        check["expect"]["count"] = 1
        other = dict(single, node="another_step", label="x")
        self.assertEqual(checks.evaluate(check, {"observations": [other]})["status"], "unproven")

    def test_legacy_run_and_check_report_their_limits(self):
        current = self.loop([1, 2, 3, 4])[0]
        old = dict(current)
        del old["outputEvidence"]
        store = self.store()
        runs.import_run(store, {"runId": "old", "observations": [old]})
        runs.import_run(store, {"runId": "new", "observations": [current]})
        check = {"node": {"id": old["node"]},
                 "expect": {"outputs": checks._brief(old["outputs"]), "count": 4, "result": None}}
        for other in ("old", "new"):
            row = runs.compare(store, "old", other)["nodes"][0]
            self.assertEqual(row["state"], "not-comparable")
            self.assertIn("first execution only", row["reason"])
            out = checks.evaluate(check, store.load_run(other))
            self.assertEqual(out["status"], "not-comparable")
            self.assertIn("first execution only", out["reason"])
        # A known difference still counts. A single execution has complete evidence.
        changed = self.loop([8, 2, 3, 4])[0]
        out = checks.evaluate(check, {"observations": [changed]})
        self.assertEqual(out["status"], "fail")
        self.assertIn("differs on the first execution", out["reason"])
        self.assertEqual(self.evaluate(old, self.loop([1, 2, 3])[0])["status"], "fail")
        single = self.loop([1])[0]
        check["expect"]["count"] = 1
        self.assertEqual(checks.evaluate(check, {"observations": [single]})["status"], "pass")

class Allowance(ProjectCase):
    """Past the capture limit the recorder still digests every execution, within an allowance
    that is counted in what is hashed. Each output of each step has its own."""

    SOURCE = """
        def run(rows={rows}, twist=-1, wide=1):
            kept = []
            for i in range(rows):
                small = i * 2 if i != twist else -1
                pad = [0] * wide
                kept.append([i] * 20)
            return len(kept)
    """

    def observe(self, tag, **call):
        self.write({"grow.py": self.SOURCE.format(rows=call.pop("rows", 400))})
        sys.modules.pop("grow", None)
        rec, snap = recorder.record(self.root, "grow.py::run", run_id=tag, call_kwargs=call or None)
        self.assertEqual(rec["status"], "ok", rec.get("error"))
        obs = runs.observed_nodes(rec)
        find = lambda code: obs[next(n["id"] for n in snap["nodes"] if n["code"].startswith(code))]
        return find("small ="), find("kept.append")

    def test_a_growing_value_is_covered_as_far_as_the_allowance_goes_and_says_so(self):
        from unittest import mock
        with mock.patch.object(recorder, "SERIES_ITEMS", 20000):
            small, kept = self.observe("a")
            again_small, again_kept = self.observe("b")
            early_small, early_kept = self.observe("c", twist=5)
            wide_small, _ = self.observe("d", wide=3000)
        # a small value on every one of 400 executions is covered in full
        self.assertEqual(small["outputEvidence"]["small"]["missing"], 0)
        self.assertEqual(runs.compare_observations(small, again_small)["state"], "same")
        # the growing list is not: its digests stop, the evidence says how many are missing and why
        ev = kept["outputEvidence"]["kept"]
        self.assertGreater(ev["missing"], 0)
        self.assertLess(ev["missing"], 400)
        self.assertIn("the allowance for digests past the capture limit was spent", ev["note"])
        self.assertEqual(ev, again_kept["outputEvidence"]["kept"])   # the same program, the same evidence
        # agreement cannot be claimed on it
        out = runs.compare_observations(kept, again_kept)
        self.assertEqual(out["state"], "not-comparable")
        self.assertIn("executions had no value digest", out["reason"])
        # a difference inside what was covered still shows
        self.assertEqual(runs.compare_observations(small, early_small)["state"], "different")
        # and what another step spends does not change how far this one is covered
        self.assertEqual(small["outputEvidence"], wide_small["outputEvidence"])


class Later(ProjectCase):
    """A difference after the first execution is shown by the last value kept, not by a digest."""

    SRC = "def run(n=3):\n    out = []\n    for i in range(n):\n        v = i * %d\n        out.append(v)\n    return out\n"

    def record(self, factor, tag, **kw):
        self.write({"case.py": self.SRC % factor})
        sys.modules.pop("case", None)
        return recorder.record(self.root, "case.py::run", run_id=tag, **kw)

    def obs(self, rec, graph, code):
        node = next(n for n in graph["nodes"] if n["kind"] != "entry" and n["code"].startswith(code))
        return next(o for o in rec["observations"] if o["node"] == node["id"])

    def test_the_last_value_kept_is_shown_where_the_two_differ_in_it(self):
        (ra, ga), (rb, gb) = self.record(2, "a"), self.record(3, "b")
        cmp = runs.compare_observations(self.obs(ra, ga, "v = i"), self.obs(rb, gb, "v = i"))
        self.assertEqual(cmp["state"], "different")
        d = next(x for x in cmp["diffs"] if x["name"] == "v")
        self.assertEqual(d["kind"], "later")          # 0 * 2 == 0 * 3: the first time is the same
        self.assertEqual([s["repr"] for s in d["last"]], ["4", "6"])

    def test_without_a_kept_value_it_says_so_and_shows_no_digest(self):
        (ra, ga), (rb, gb) = self.record(2, "a", max_captures=1), self.record(3, "b", max_captures=1)
        cmp = runs.compare_observations(self.obs(ra, ga, "v = i"), self.obs(rb, gb, "v = i"))
        d = next(x for x in cmp["diffs"] if x["name"] == "v")
        self.assertEqual((cmp["state"], d["kind"]), ("different", "later"))
        self.assertNotIn("last", d)
