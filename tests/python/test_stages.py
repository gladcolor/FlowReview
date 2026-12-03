"""Stages: steps grouped into a higher level of the graph, by the analyzer
(paragraphs), by a person, or by an assistant, without touching the graph."""

import hashlib
import os
import unittest

from helpers import ProjectCase, by_label

LONG = '''
def prep(x):
    return x + 1


def measure(x):
    return x * 2


def fit(a, b):
    return a + b


def report(v):
    print(v)


def pipeline(path, scale=2):
    raw = open(path).read()
    rows = raw.split()
    a = prep(len(rows))
    b = measure(a)

    c = fit(a, b)
    d = c * scale
    e = d + 1

    for i in range(3):
        e = e + i
    report(e)
    out = {"e": e}
    return out
'''

SHORT = '''
def tiny(x):
    a = x + 1
    b = a * 2
    c = b - 3
    d = c / 4
    return d
'''


def groups(snap, flow=None):
    return [n for n in snap["nodes"] if n["kind"] == "group" and (flow is None or n["flow"] == flow)]


def tree(snap, node_id):
    """The display tree under a node as nested labels."""
    nodes = {n["id"]: n for n in snap["nodes"]}

    def walk(nid):
        n = nodes[nid]
        kids = n.get("children") or []
        return [n["label"], [walk(k) for k in kids]] if kids else n["label"]

    return [walk(k) for k in nodes[node_id]["children"]]


class ParagraphStages(ProjectCase):
    def test_long_block_is_grouped_by_its_paragraphs(self):
        self.write({"p.py": LONG})
        snap = self.save("p.py::pipeline")
        loaded = self.store().load_snapshot(snap["graphVersion"])
        entry = loaded["entry"]
        got = groups(loaded, entry["flow"])
        self.assertEqual([g["label"] for g in got], ["prep, measure", "fit", "report"])
        self.assertTrue(all(g["basis"] == "paragraph" and "interpretation" in g["flags"] for g in got))
        self.assertEqual([g["stage"]["steps"] for g in got], [4, 3, 4])
        self.assertEqual([g["stage"]["author"] for g in got], ["analyzer"] * 3)
        # what a stage takes in and hands on, taken from the data edges that cross its border
        first, second, third = got
        self.assertEqual(first["reads"], ["path"])
        self.assertEqual(first["writes"], ["a", "b"])
        self.assertEqual(sorted(second["reads"]), ["a", "b", "scale"])
        self.assertEqual(second["writes"], ["e"])
        self.assertEqual(third["reads"], ["e"])
        self.assertEqual(third["writes"], [])
        self.assertEqual(first["source"][0]["line"], 18)
        self.assertEqual(first["source"][0]["endLine"], 21)

    def test_short_block_is_left_alone(self):
        self.write({"p.py": SHORT.replace("    c = b - 3\n", "\n    c = b - 3\n")})
        snap = self.save("p.py::tiny")
        self.assertEqual(groups(snap), [])

    def test_paragraphs_do_not_make_a_new_graph_version(self):
        self.write({"p.py": LONG})
        with_blank = self.analyze("p.py::pipeline")
        self.write({"p.py": LONG.replace("    b = measure(a)\n\n", "    b = measure(a)\n")
                                .replace("    e = d + 1\n\n", "    e = d + 1\n")})
        without = self.analyze("p.py::pipeline")
        self.assertEqual(groups(without), [])
        self.assertEqual(len(groups(with_blank)), 3)
        self.assertEqual(with_blank["graphVersion"], without["graphVersion"])
        plain = lambda s: sorted(n["id"] for n in s["nodes"] if n["kind"] != "group")
        self.assertEqual(plain(with_blank), plain(without))

    def test_no_groups_switch_covers_paragraphs(self):
        self.write({"p.py": LONG})
        snap = self.analyze("p.py::pipeline", {"groupByComments": False})
        self.assertEqual(groups(snap), [])


class ManualStages(ProjectCase):
    def setUp(self):
        super().setUp()
        self.write({"p.py": SHORT})
        self.snap = self.save("p.py::tiny")
        self.ids = {name: by_label(self.snap, label)["id"] for name, label in
                    (("a", "a = x + 1"), ("b", "b = a * 2"), ("c", "c = b - 3"),
                     ("d", "d = c / 4"), ("ret", "return d"))}

    def load(self):
        return self.store().load_snapshot(self.snap["graphVersion"])

    def snapshot_file(self):
        path = self.store().snapshot_path(self.snap["graphVersion"])
        with open(path, "rb") as f:
            return hashlib.sha256(f.read()).hexdigest()

    def test_group_steps_from_the_command_line(self):
        before = self.snapshot_file()
        out = self.cli("stage", "add", "--nodes", "%s,%s" % (self.ids["a"], self.ids["b"]),
                       "--title", "Scale the input", "--note", "x to b", "--author", "ai:tester")
        stage = out["stage"]
        self.assertEqual(stage["basis"], "ai")
        self.assertEqual(stage["author"], "ai:tester")
        loaded = self.load()
        root = loaded["entry"]["root"]
        self.assertEqual(tree(loaded, root),
                         [["Scale the input", ["a = x + 1", "b = a * 2"]], "c = b - 3", "d = c / 4", "return d"])
        g = groups(loaded)[0]
        self.assertEqual(g["id"], stage["id"])
        self.assertEqual((g["title"], g["author"], g["basis"]), ("x to b", "ai:tester", "ai"))
        self.assertEqual((g["reads"], g["writes"]), (["x"], ["b"]))
        self.assertEqual(g["stage"]["edited"], True)
        nodes = {n["id"]: n for n in loaded["nodes"]}
        self.assertEqual(nodes[self.ids["a"]]["parent"], g["id"])
        self.assertEqual([nodes[k]["order"] for k in nodes[root]["children"]], [0, 1, 2, 3])
        # the graph itself is as it was: same version, same file, same edges
        self.assertEqual(loaded["graphVersion"], self.snap["graphVersion"])
        self.assertEqual(self.snapshot_file(), before)
        self.assertEqual(sorted(e["id"] for e in loaded["edges"]), sorted(e["id"] for e in self.snap["edges"]))
        self.assertTrue(os.path.isfile(os.path.join(self.root, ".flowreview", "stages.json")))
        # and a query sees the same level
        outline = self.cli("graph", "--outline")["tree"]
        self.assertEqual(outline["children"][0]["label"], "Scale the input")
        self.assertEqual(outline["children"][0]["kind"], "group")
        self.assertEqual(self.cli("bundle")["bundle"]["snapshot"]["stages"]["edited"].keys(), {root: 1}.keys())

    def test_default_name_and_two_step_minimum(self):
        out = self.cli("stage", "add", "--nodes", self.ids["c"] + "," + self.ids["d"], "--author", "ai:t")
        self.assertEqual(out["stage"]["title"], "c = b - 3 …")
        err = self.cli("stage", "add", "--nodes", self.ids["a"], "--author", "ai:t", expect_ok=False)
        self.assertEqual(err["error"]["code"], "stage-invalid")
        err = self.cli("stage", "add", "--nodes", self.ids["a"] + "," + self.ids["b"], expect_ok=False)
        self.assertEqual(err["error"]["code"], "author-invalid")

    def test_stages_nest_but_do_not_overlap(self):
        from flowreview import stages
        store = self.store()
        inner = stages.add(store, self.load(), [self.ids["a"], self.ids["b"]], "human:ann", "inner")
        # a stage and the step after it: one level up
        outer = stages.add(store, self.load(), [inner["id"], self.ids["c"]], "human:ann", "outer")
        loaded = self.load()
        self.assertEqual(tree(loaded, loaded["entry"]["root"]),
                         [["outer", [["inner", ["a = x + 1", "b = a * 2"]], "c = b - 3"]], "d = c / 4", "return d"])
        nodes = {n["id"]: n for n in loaded["nodes"]}
        self.assertEqual(nodes[inner["id"]]["parent"], outer["id"])
        self.assertEqual(nodes[outer["id"]]["writes"], ["c"])
        with self.assertRaises(Exception) as ctx:
            stages.add(store, self.load(), [self.ids["b"], self.ids["c"]], "human:ann", "half")
        self.assertEqual(ctx.exception.code, "stage-overlap")
        with self.assertRaises(Exception) as ctx:
            stages.add(store, self.load(), [self.ids["a"], self.ids["b"]], "human:ann", "again")
        self.assertEqual(ctx.exception.code, "stage-exists")
        # selecting the two ends is enough: the stage is the run between them
        wide = stages.add(store, self.load(), [self.ids["a"], self.ids["d"]], "human:ann", "wide")
        self.assertEqual(len(wide["members"]), 4)

    def test_rename_remove_and_who_may(self):
        from flowreview import stages
        store = self.store()
        mine = stages.add(store, self.load(), [self.ids["a"], self.ids["b"]], "human:ann", "by hand")
        theirs = stages.add(store, self.load(), [self.ids["c"], self.ids["d"]], "ai:bot", "by a bot")
        # an assistant does not undo what a person grouped
        for action in (["stage", "rename", mine["id"], "--title", "x"], ["stage", "remove", mine["id"]],
                       ["stage", "reset", "--block", self.snap["entry"]["root"]],
                       ["stage", "set", "--block", self.snap["entry"]["root"], "--stages", "[]"]):
            err = self.cli(*action, "--author", "ai:bot", expect_ok=False)
            self.assertEqual(err["error"]["code"], "human-required", action)
        # a person adopts the assistant's stage by renaming it
        out = self.cli("stage", "rename", theirs["id"], "--title", "Tail", "--human", "--by", "ann")
        self.assertEqual((out["stage"]["author"], out["stage"]["basis"]), ("human:ann", "manual"))
        loaded = self.load()
        self.assertEqual([g["label"] for g in groups(loaded)], ["by hand", "Tail"])
        self.cli("stage", "remove", mine["id"], "--human", "--by", "ann")
        self.assertEqual([g["label"] for g in groups(self.load())], ["Tail"])
        self.assertTrue(self.cli("stage", "reset", "--block", self.snap["entry"]["root"], "--human")["reset"])
        self.assertEqual(groups(self.load()), [])

    def test_set_replaces_a_block_and_validates(self):
        root = self.snap["entry"]["root"]
        specs = [{"first": self.ids["a"], "last": self.ids["b"], "title": "one"},
                 {"first": self.ids["c"], "last": self.ids["d"], "title": "two", "note": "why"}]
        out = self.cli("--stdin", "stage", "set", "--block", root, "--author", "ai:bot", stdin={"stages": specs})
        self.assertEqual([s["title"] for s in out["stages"]], ["one", "two"])
        listed = self.cli("stage", "list")["stages"]
        block = listed["blocks"][0]
        self.assertEqual(block["block"], root)
        self.assertTrue(block["edited"])
        self.assertEqual([s["label"] for s in block["steps"]],
                         ["a = x + 1", "b = a * 2", "c = b - 3", "d = c / 4", "return d"])
        self.assertEqual([(s["title"], s["author"], s["basis"]) for s in block["stages"]],
                         [("one", "ai:bot", "ai"), ("two", "ai:bot", "ai")])
        bad = [{"first": self.ids["a"], "last": self.ids["c"]}, {"first": self.ids["b"], "last": self.ids["d"]}]
        err = self.cli("--stdin", "stage", "set", "--block", root, "--author", "ai:bot", stdin={"stages": bad}, expect_ok=False)
        self.assertEqual(err["error"]["code"], "stage-overlap")
        err = self.cli("--stdin", "stage", "set", "--block", root, "--author", "ai:bot",
                       stdin={"stages": [{"first": "n_nope", "last": self.ids["b"]}]}, expect_ok=False)
        self.assertEqual(err["error"]["code"], "stage-invalid")

    def test_stage_follows_the_code(self):
        from flowreview import stages
        store = self.store()
        stages.add(store, self.load(), [self.ids["a"], self.ids["c"]], "human:ann", "head")
        # code moved and reformatted: ids are the same, so is the stage
        self.write({"p.py": "import os\n\n\n" + SHORT.replace("a = x + 1", "a = (x +\n         1)")})
        snap = self.save("p.py::tiny")
        loaded = self.store().load_snapshot(snap["graphVersion"])
        self.assertEqual([g["label"] for g in groups(loaded)], ["head"])
        self.assertEqual(groups(loaded)[0]["stage"]["steps"], 3)
        # its first step is renamed (a new id): the stage keeps the steps it still finds
        self.write({"p.py": SHORT.replace("a = x + 1", "a0 = x + 1").replace("b = a * 2", "b = a0 * 2")})
        snap = self.save("p.py::tiny")
        loaded = self.store().load_snapshot(snap["graphVersion"])
        self.assertEqual(tree(loaded, loaded["entry"]["root"])[1], ["head", ["b = a0 * 2", "c = b - 3"]])
        self.assertEqual(loaded["stages"]["detached"], [])
        # none of its steps is left: reported, and kept in the file
        self.write({"p.py": "def tiny(x):\n    y = x\n    z = y\n    return z\n"})
        snap = self.save("p.py::tiny")
        loaded = self.store().load_snapshot(snap["graphVersion"])
        self.assertEqual(groups(loaded), [])
        self.assertEqual([d["title"] for d in loaded["stages"]["detached"]], ["head"])
        self.assertEqual(len(stages.load(store)["blocks"][loaded["entry"]["root"]]["stages"]), 1)

    def test_review_on_a_stage_survives_reanalysis(self):
        from flowreview import stages
        stage = stages.add(self.store(), self.load(), [self.ids["a"], self.ids["b"]], "human:ann", "head")
        self.cli("review", "add", "--target", "node:" + stage["id"], "--kind", "question",
                 "--content", "why two steps?", "--author", "ai:bot")
        out = self.cli("analyze", "--entry", "p.py::tiny")
        self.assertEqual(out["reassociation"]["attached"], 1)
        self.assertEqual(out["reassociation"]["orphaned"], [])


class EditingAnalyzerStages(ProjectCase):
    def test_first_edit_keeps_the_paragraphs(self):
        from flowreview import stages
        self.write({"p.py": LONG})
        snap = self.save("p.py::pipeline")
        store = self.store()
        loaded = store.load_snapshot(snap["graphVersion"])
        first, second, third = groups(loaded, loaded["entry"]["flow"])
        # dissolving one paragraph leaves the other two as they were, same ids
        stages.remove(store, loaded, second["id"], "human:ann")
        after = store.load_snapshot(snap["graphVersion"])
        left = groups(after, after["entry"]["flow"])
        self.assertEqual([g["id"] for g in left], [first["id"], third["id"]])
        self.assertEqual([g["label"] for g in left], ["prep, measure", "report"])
        self.assertEqual([g["stage"]["author"] for g in left], ["analyzer", "analyzer"])
        self.assertTrue(all(g["stage"]["edited"] for g in left))
        self.assertEqual(left[0]["writes"], ["a", "b"])
        # two stages side by side can be put under one
        both = stages.add(store, after, [first["id"], by_label(after, "fit")["id"]], "human:ann", "Fit")
        again = store.load_snapshot(snap["graphVersion"])
        nodes = {n["id"]: n for n in again["nodes"]}
        self.assertEqual(nodes[first["id"]]["parent"], both["id"])
        self.assertEqual(len(nodes[both["id"]]["children"]), 2)
        # back to the paragraphs
        stages.reset(store, again, loaded["entry"]["root"], "human:ann")
        back = store.load_snapshot(snap["graphVersion"])
        self.assertEqual([g["label"] for g in groups(back, back["entry"]["flow"])], ["prep, measure", "fit", "report"])
        self.assertEqual(back["stages"]["edited"], {})


if __name__ == "__main__":
    unittest.main()
