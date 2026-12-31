"""A step is its text and what the names in it mean.

`from statistics import mean as median` leaves every step's text as it was and
changes what the program does. The graph has to notice: found by a second
assistant asked where a wrong change could pass (2026-12-12).
"""

import sys
import unittest

from helpers import ProjectCase

from flowreview import analyzer, changereq, diffing, recorder, reviews, runs

ENTRY = "case.py::run"
BEFORE = "from statistics import median\n\ndef run(xs=(1, 2, 9)):\n    m = median(xs)\n    return m\n"
AFTER = BEFORE.replace("import median", "import mean as median")


class Bound(ProjectCase):
    def graph(self, source, name="case.py"):
        self.write({name: source})
        return analyzer.analyze(self.root, ENTRY)

    def step(self, graph, code):
        return next(n for n in graph["nodes"] if n["kind"] != "entry" and n["code"].startswith(code))

    def test_a_name_bound_to_something_else_is_a_change_of_the_step_that_uses_it(self):
        a, b = self.graph(BEFORE), self.graph(AFTER)
        self.assertNotEqual(a["graphVersion"], b["graphVersion"])
        sa, sb = self.step(a, "m = median"), self.step(b, "m = median")
        self.assertEqual(sa["id"], sb["id"])
        self.assertEqual(sa["digest"]["code"], sb["digest"]["code"])
        self.assertEqual(sa["imports"], {"median": "statistics.median"})
        self.assertEqual(sb["imports"], {"median": "statistics.mean"})
        d = diffing.diff_snapshots(a, b)
        item = d["nodes"][sa["id"]]
        self.assertEqual((item["status"], item["reasons"]), ("changed", ["imports"]))
        self.assertEqual(item["importChanges"],
                         [{"name": "median", "before": "statistics.median", "after": "statistics.mean"}])
        self.assertNotIn("codeBefore", item)
        # the function that holds the step holds a change
        self.assertEqual(d["nodes"][a["entry"]["root"]]["status"], "contains-change")
        self.assertEqual(d["summary"]["nodesChanged"], 1)

    def test_the_same_import_written_again_is_no_change(self):
        a = self.graph(BEFORE)
        b = self.graph("import os\n" + BEFORE.replace("\n\ndef", "\n\n\n# a comment\ndef"))
        self.assertEqual(a["graphVersion"], b["graphVersion"])
        self.assertEqual(diffing.diff_snapshots(a, b)["nodes"], {})

    def test_a_local_variable_of_that_name_is_not_the_import(self):
        src = "from statistics import median\n\ndef run(xs=(1, 2, 9)):\n    median = max\n    m = median(xs)\n    return m\n"
        a = self.graph(src)
        b = self.graph(src.replace("import median", "import mean as median"))
        self.assertNotIn("imports", self.step(a, "m = median"))
        self.assertEqual(a["graphVersion"], b["graphVersion"])

    def test_an_import_inside_the_function_and_a_module_under_another_name(self):
        src = "import statistics as st\n\ndef run(xs=(1, 2, 9)):\n    from math import floor\n    m = floor(st.median(xs))\n    return m\n"
        a = self.graph(src)
        self.assertEqual(self.step(a, "m = floor")["imports"], {"floor": "math.floor", "st": "statistics"})
        b = self.graph(src.replace("from math import floor", "from math import ceil as floor"))
        c = self.graph(src.replace("import statistics as st", "import numpy as st"))
        for other in (b, c):
            self.assertNotEqual(a["graphVersion"], other["graphVersion"])
            sid = self.step(a, "m = floor")["id"]
            self.assertEqual(diffing.diff_snapshots(a, other)["nodes"][sid]["reasons"], ["imports"])

    def test_a_step_that_calls_a_function_whose_names_changed_holds_a_change(self):
        src = ("from statistics import median\n\ndef centre(xs):\n    return median(xs)\n\n"
               "def run(xs=(1, 2, 9)):\n    m = centre(xs)\n    return m\n")
        a = self.graph(src)
        b = self.graph(src.replace("import median", "import mean as median"))
        d = diffing.diff_snapshots(a, b)
        self.assertEqual(d["nodes"][self.step(a, "return median")["id"]]["reasons"], ["imports"])
        self.assertEqual(d["nodes"][self.step(a, "m = centre")["id"]]["status"], "contains-change")
        self.assertTrue(any(f["status"] == "changed" for f in d["flows"].values()))

    def test_a_graph_from_before_this_was_noted_is_not_all_change(self):
        a, b = self.graph(BEFORE), self.graph(BEFORE)
        for n in a["nodes"]:
            n["digest"].pop("imports", None)
            n["digest"].pop("importsAll", None)
            n.pop("imports", None)
        for f in a["flows"]:
            f.pop("imports", None)
        d = diffing.diff_snapshots(a, b)
        self.assertEqual((d["nodes"], d["flows"]), ({}, {}))

    def test_a_run_from_before_does_not_count_for_the_step_now(self):
        self.write({"case.py": BEFORE})
        sys.modules.pop("case", None)
        rec, graph = recorder.record(self.root, ENTRY, run_id="before")
        store = self.store()
        store.save_snapshot(graph)
        runs.import_run(store, rec)
        node = self.step(graph, "m = median")
        req = reviews.add(store, ENTRY, "node", node["id"], "request", "Use the mean.", "human:ann", human=True)
        now = self.graph(AFTER)
        store.save_snapshot(now)
        reviews.reassociate(store, ENTRY, now)
        rec2 = next(r for r in store.load_reviews() if r["id"] == req["id"])
        st = changereq.state(rec2, now, observed={})
        self.assertTrue(st["changed"])
        self.assertNotEqual(rec["graphVersion"], now["graphVersion"])


if __name__ == "__main__":
    unittest.main()
