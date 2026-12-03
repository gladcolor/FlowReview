import os
import subprocess
import unittest

from helpers import ProjectCase, by_label, starts
from flowreview import diffing, query, runs
from flowreview.model import FlowReviewError

V1 = """
    from settings import LIMIT

    def prep(xs):
        return [x for x in xs if x is not None]

    def fill(train, test):
        ref = sorted(train)[len(train) // 2]
        return [ref if t is None else t for t in test]

    def run(xs):
        clean = prep(xs)
        train, test = clean[:LIMIT], xs[LIMIT:]
        filled = fill(train, test)
        return filled
"""


class StoreTests(ProjectCase):
    def test_non_git_and_odd_paths(self):
        self.write({"settings.py": "LIMIT = 3\n", "m.py": V1})
        snap = self.save("m.py::run")
        self.assertEqual(snap["codeVersion"]["kind"], "content")
        store = self.store()
        self.assertTrue(os.path.isfile(os.path.join(self.root, ".flowreview", "index.json")))
        self.assertEqual(store.resolve_entry(None), "m.py::run")
        self.assertEqual(store.resolve_entry("run"), "m.py::run")
        again = store.load_snapshot(snap["graphVersion"])
        self.assertEqual(again["nodes"], snap["nodes"])
        with open(os.path.join(self.root, ".flowreview", ".gitignore")) as f:
            self.assertIn("cache/", f.read())

    def test_only_the_store_directory_is_written(self):
        self.write({"settings.py": "LIMIT = 3\n", "m.py": V1})
        before = {}
        for name in ("settings.py", "m.py"):
            with open(os.path.join(self.root, name), "rb") as f:
                before[name] = f.read()
        self.save("m.py::run")
        self.cli("status")
        self.assertEqual(sorted(os.listdir(self.root)), [".flowreview", "m.py", "settings.py"])
        for name, data in before.items():
            with open(os.path.join(self.root, name), "rb") as f:
                self.assertEqual(f.read(), data)

    def test_store_can_live_outside_the_project(self):
        self.write({"settings.py": "LIMIT = 3\n", "m.py": V1})
        outside = os.path.join(self._base, "elsewhere")
        out = self.cli("--store", outside, "analyze", "--entry", "m.py::run")
        self.assertTrue(out["saved"])
        self.assertEqual(sorted(os.listdir(self.root)), ["m.py", "settings.py"])
        self.assertTrue(os.path.isfile(os.path.join(outside, "index.json")))

    def test_failed_reanalysis_keeps_last_good_graph(self):
        self.write({"settings.py": "LIMIT = 3\n", "m.py": V1})
        first = self.cli("analyze", "--entry", "m.py::run")
        self.write({"m.py": "def run(xs):\n    return (xs\n"})
        out = self.cli("analyze", "--entry", "m.py::run", expect_ok=False)
        self.assertEqual(out["error"]["code"], "parse-error")
        self.assertEqual(out["error"]["lastGoodGraph"], first["graphVersion"])
        self.assertEqual(out["error"]["file"], "m.py")
        status = self.cli("status")["entries"][0]
        self.assertEqual(status["currentGraph"], first["graphVersion"])
        self.assertEqual(status["lastError"]["code"], "parse-error")

    def test_git_code_version_reads_without_touching_the_repo(self):
        self.write({"settings.py": "LIMIT = 3\n", "m.py": V1})
        env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.invalid",
                   GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.invalid")

        def git(*args):
            return subprocess.run(["git", "-C", self.root] + list(args), capture_output=True,
                                  text=True, env=env, check=True).stdout

        try:
            git("init", "-q")
        except (OSError, subprocess.CalledProcessError):
            self.skipTest("git not available")
        git("add", "-A")
        git("commit", "-q", "-m", "v1")
        head = git("rev-parse", "HEAD").strip()
        index = os.path.join(self.root, ".git", "index")
        stamp = os.stat(index).st_mtime_ns
        snap = self.analyze("m.py::run")
        self.assertEqual(snap["codeVersion"]["kind"], "git")
        self.assertEqual(snap["codeVersion"]["commit"], head)
        self.assertFalse(snap["codeVersion"]["dirty"])
        self.write({"m.py": V1.replace("len(train) // 2", "0")})
        dirty = self.analyze("m.py::run")
        self.assertTrue(dirty["codeVersion"]["dirty"])
        self.assertEqual(dirty["codeVersion"]["dirtyFiles"], ["m.py"])
        self.assertNotEqual(dirty["codeVersion"]["contentDigest"], snap["codeVersion"]["contentDigest"])
        self.assertEqual(os.stat(index).st_mtime_ns, stamp, "the git index must not be rewritten")
        self.assertEqual(git("rev-parse", "HEAD").strip(), head)


class DiffTests(ProjectCase):
    def setUp(self):
        super().setUp()
        self.write({"settings.py": "LIMIT = 3\n", "m.py": V1})
        self.base = self.save("m.py::run")
        self.store().confirm_baseline("m.py::run", None, "human:tester", "initial")

    def test_formatting_only_is_not_a_change(self):
        self.write({"m.py": V1.replace("clean = prep(xs)", "clean = prep( xs )  # same thing")})
        snap = self.save("m.py::run")
        self.assertEqual(snap["graphVersion"], self.base["graphVersion"])
        diff = query.baseline_diff(self.store(), "m.py::run")
        self.assertTrue(diff["summary"]["identical"])
        self.assertEqual(diff["nodes"], {})

    def test_implementation_change_with_same_topology(self):
        self.write({"m.py": V1.replace("ref = sorted(train)[len(train) // 2]",
                                       "ref = sorted(train + test)[len(train) // 2]")})
        snap = self.save("m.py::run")
        diff = query.baseline_diff(self.store(), "m.py::run")
        self.assertFalse(diff["summary"]["topologyChanged"])
        self.assertEqual(diff["summary"]["nodesChanged"], 1)
        changed = [nid for nid, d in diff["nodes"].items() if d["status"] == "changed"]
        node = starts(snap, "ref = sorted")
        self.assertEqual(changed, [node["id"]])
        self.assertEqual(diff["nodes"][node["id"]]["reasons"], ["code"])
        self.assertIn("len(train) // 2", diff["nodes"][node["id"]]["codeBefore"])
        # the call site and the entry are marked as containing a change, not as changed
        site = by_label(snap, "fill")
        self.assertEqual(diff["nodes"][site["id"]]["status"], "contains-change")
        ver = diff["verification"][node["id"]]
        self.assertEqual(ver["state"], "pending")
        self.assertEqual(ver["textZh"], "实现已变，行为待验证")
        # no node or edge was added, but the data edge into the estimate now also carries `test`
        self.assertEqual(diff["summary"]["edgesAdded"], 0)
        edge = [e for e in diff["edges"].values() if e["status"] == "changed"]
        self.assertEqual([(e["before"], e["after"]) for e in edge], [(["train"], ["train", "test"])])

    def test_effective_parameter_change_without_code_change(self):
        self.write({"settings.py": "LIMIT = 5\n"})
        snap = self.save("m.py::run")
        diff = query.baseline_diff(self.store(), "m.py::run")
        node = starts(snap, "train, test = ")
        self.assertEqual(diff["nodes"][node["id"]]["reasons"], ["params"])
        self.assertEqual(diff["nodes"][node["id"]]["paramChanges"],
                         [{"name": "LIMIT", "before": 3, "after": 5,
                           "inBefore": True, "inAfter": True}])
        self.assertEqual(node["code"], "train, test = clean[:LIMIT], xs[LIMIT:]")

    def test_added_and_removed_nodes_and_edges(self):
        self.write({"m.py": V1.replace("        filled = fill(train, test)\n",
                                       "        filled = fill(train, test)\n        print(len(filled))\n")
                    .replace("        clean = prep(xs)\n", "        clean = xs\n")})
        snap = self.save("m.py::run")
        diff = diffing.diff_snapshots(self.base, snap)
        self.assertTrue(diff["summary"]["topologyChanged"])
        statuses = {}
        for d in diff["nodes"].values():
            label = (d.get("after") or d.get("before"))["label"]
            statuses[label] = d["status"]
        self.assertEqual(statuses["print(len(filled))"], "added")
        # same assignment target, different right-hand side: the node keeps its identity
        self.assertEqual(statuses["clean = xs"], "changed")
        self.assertEqual(statuses["prep(xs)"], "removed")
        self.assertEqual(diff["flows"], {
            by_flow(self.base, "prep"): {"status": "removed", "key": "m.py::prep"},
            by_flow(self.base, "run"): {"status": "changed", "key": "m.py::run"}})

    def test_verification_becomes_observed_only_with_a_run_of_the_new_version(self):
        self.write({"m.py": V1.replace("len(train) // 2", "0")})
        snap = self.save("m.py::run")
        node = starts(snap, "ref = sorted")
        store = self.store()
        old_run = runs.import_run(store, {"schema": "flowreview.run/1", "runId": "r_old",
                                          "graphVersion": self.base["graphVersion"],
                                          "observations": [{"node": node["id"]}]})
        self.assertEqual(old_run["link"]["state"], "exact")
        diff = query.baseline_diff(store, "m.py::run")
        self.assertEqual(diff["verification"][node["id"]]["state"], "pending")
        runs.import_run(store, {"schema": "flowreview.run/1", "runId": "r_new",
                                "graphVersion": snap["graphVersion"],
                                "observations": [{"node": node["id"]}]})
        diff = query.baseline_diff(store, "m.py::run")
        self.assertEqual(diff["verification"][node["id"]],
                         {"state": "observed", "runs": ["r_new"],
                          "text": "Implementation changed; observed in 1 run(s) of this version "
                                  "(recorded scenario only)"})

    def test_baseline_requires_a_person(self):
        out = self.cli("baseline", "confirm", expect_ok=False)
        self.assertEqual(out["error"]["code"], "human-required")
        out = self.cli("baseline", "confirm", "--human", "--by", "ana", "--note", "ok")
        self.assertEqual(out["baseline"]["confirmedBy"], "human:ana")
        shown = self.cli("baseline", "show")
        self.assertEqual(len(shown["history"]), 1)
        with self.assertRaises(FlowReviewError):
            self.store().confirm_baseline("m.py::run", "g_doesnotexist", "human:x")


def by_flow(snapshot, qualname):
    return next(f["id"] for f in snapshot["flows"] if f["qualname"] == qualname)


if __name__ == "__main__":
    unittest.main()
