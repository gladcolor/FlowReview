"""The whole project as one graph: the entries a scan finds, under one root,
with the functions they share merged."""

import unittest

from helpers import ProjectCase
from test_scan import FILES

KEY = ":project"


class ProjectGraph(ProjectCase):
    def setUp(self):
        super().setUp()
        self.write(FILES)

    def build(self):
        from flowreview import projectgraph
        return projectgraph.build(self.root)

    def test_entries_under_one_root(self):
        snap = self.build()
        nodes = {n["id"]: n for n in snap["nodes"]}
        self.assertEqual(len(nodes), len(snap["nodes"]), "no node twice")
        self.assertEqual(snap["entry"]["kind"], "project")
        self.assertEqual(snap["entry"]["key"], KEY)
        root = nodes[snap["entry"]["root"]]
        self.assertEqual(root["kind"], "entry")
        self.assertIn("project", root["flags"])
        self.assertTrue(root["title"].startswith("A toy pipeline that loads rows"))
        kids = [nodes[k] for k in root["children"]]
        # `main` says nothing: the file it is in tells it from the `main` of another script
        self.assertEqual([k["label"] for k in kids], ["cli · main", "boom.py", "orphan"])
        main = kids[0]
        self.assertEqual(main["kind"], "step")
        self.assertIn("entry-point", main["flags"])
        self.assertEqual(main["title"], "Command line of the toy.")
        self.assertEqual(main["entry"]["key"], "pkg/cli.py::main")
        self.assertEqual(main["source"][0]["file"], "pkg/cli.py")
        # each entry is a call to its function, and that function's flow is in the graph
        flows = {f["id"]: f for f in snap["flows"]}
        self.assertEqual(flows[main["calls"][0]["flow"]]["key"], "pkg/cli.py::main")
        self.assertEqual(flows[snap["entry"]["flow"]]["kind"], "project")
        self.assertEqual(sorted(snap["contains"]), ["boom.py", "pkg/cli.py::main", "pkg/core.py::orphan"])
        # a function without a docstring says where it is instead
        self.assertEqual(kids[2]["title"], "in pkg/core.py")
        # the functions behind the entries are there once each
        keys = [f["key"] for f in snap["flows"]]
        self.assertEqual(len(keys), len(set(keys)))
        self.assertIn("pkg/core.py::run", keys)

    def test_same_source_same_version(self):
        a, b = self.build(), self.build()
        self.assertEqual(a["graphVersion"], b["graphVersion"])
        self.write({"pkg/core.py": FILES["pkg/core.py"].replace('return [r for r in rows if r]',
                                                                'return [r for r in rows if r is not None]')})
        c = self.build()
        self.assertNotEqual(c["graphVersion"], a["graphVersion"])
        self.assertNotEqual(c["contains"]["pkg/cli.py::main"], a["contains"]["pkg/cli.py::main"])
        self.assertEqual(c["contains"]["boom.py"], a["contains"]["boom.py"], "an entry the change does not reach")

    def test_through_the_command_line(self):
        out = self.cli("analyze", "--entry", KEY)
        self.assertEqual(out["entry"], KEY)
        self.assertEqual(out["stats"]["entries"], 3)
        tree = self.cli("graph", "--outline", "--entry", KEY)["tree"]
        self.assertEqual([c["label"] for c in tree["children"]], ["cli · main", "boom.py", "orphan"])
        bundle = self.cli("bundle", "--entry", KEY)["bundle"]
        self.assertEqual(bundle["snapshot"]["entry"]["kind"], "project")
        self.assertEqual(bundle["entry"]["key"], KEY)
        entries = {e["key"]: e for e in self.cli("entries")["entries"]}
        self.assertEqual(entries[KEY]["kind"], "project")
        # again, unchanged
        self.assertEqual(self.cli("analyze", "--entry", KEY)["changed"], False)

    def test_what_is_said_about_a_step_is_seen_on_every_graph_that_has_it(self):
        self.cli("analyze", "--entry", "pkg/cli.py::main")
        self.cli("analyze", "--entry", KEY)
        snap = self.cli("graph", "--entry", "pkg/cli.py::main")["snapshot"]
        step = next(n for n in snap["nodes"] if n["label"] == "clean")       # in `run`, a function `main` calls
        self.cli("review", "add", "--entry", "pkg/cli.py::main", "--target", "node:" + step["id"],
                 "--kind", "question", "--content", "what counts as empty?", "--author", "ai:bot")
        whole = self.cli("bundle", "--entry", KEY)["bundle"]
        self.assertEqual([r["content"] for r in whole["reviews"]], ["what counts as empty?"])
        # and the other way round: said on the project graph, seen on the entry's own
        run = next(n for n in whole["snapshot"]["nodes"] if n["label"].startswith("return run"))
        self.cli("review", "add", "--entry", KEY, "--target", "node:" + run["id"],
                 "--kind", "note", "--content", "the only caller of load", "--author", "ai:bot")
        own = self.cli("bundle", "--entry", "pkg/cli.py::main")["bundle"]
        self.assertEqual(sorted(r["content"] for r in own["reviews"]),
                         ["the only caller of load", "what counts as empty?"])
        # stages belong to the function's block, whichever graph shows it
        block = next(b for b in self.cli("stage", "list", "--entry", KEY, "--flow", "run")["stages"]["blocks"])
        ids = [s["id"] for s in block["steps"]]
        self.cli("stage", "add", "--entry", KEY, "--nodes", ids[0] + "," + ids[1], "--title", "Load and clean",
                 "--author", "ai:bot")
        for entry in (KEY, "pkg/cli.py::main"):
            nodes = self.cli("graph", "--entry", entry)["snapshot"]["nodes"]
            self.assertIn("Load and clean", [n["label"] for n in nodes if n["kind"] == "group"], entry)

    def test_a_run_of_one_entry_shows_on_the_project_graph(self):
        from flowreview import runs
        snap = self.build()
        own = self.analyze("pkg/cli.py::main")
        self.assertEqual(snap["contains"]["pkg/cli.py::main"], own["graphVersion"])
        node = next(n for n in own["nodes"] if n["label"] == "clean")
        rec = {"runId": "r1", "label": "one run", "link": {"graphVersion": own["graphVersion"]},
               "coverage": {}, "observations": [{"node": node["id"], "status": "ok", "count": 1, "outputs": {}}]}
        over = runs.overlay(rec, snap)
        self.assertTrue(over["applies"])
        self.assertEqual(over["nodes"][node["id"]]["state"], "observed")
        rec["link"]["graphVersion"] = "g_other"
        self.assertFalse(runs.overlay(rec, snap)["applies"])

    def test_small_unused_functions_are_put_aside_together(self):
        self.write({"pkg/extra.py": "def spare_one(x):\n    return x\n\n\ndef spare_two(x):\n    return x\n"})
        snap = self.build()
        nodes = {n["id"]: n for n in snap["nodes"]}
        root = nodes[snap["entry"]["root"]]
        last = nodes[root["children"][-1]]
        self.assertEqual((last["kind"], last["basis"]), ("group", "scan"))
        self.assertIn("minor", last["flags"])
        self.assertEqual(sorted(nodes[k]["label"] for k in last["children"]), ["orphan", "spare_one", "spare_two"])
        self.assertEqual([nodes[k]["label"] for k in root["children"][:-1]], ["cli · main", "boom.py"])


if __name__ == "__main__":
    unittest.main()
