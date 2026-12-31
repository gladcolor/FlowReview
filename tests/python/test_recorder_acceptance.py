import json
import os
import sys
import unittest

from helpers import REPO, ProjectCase, by_label, starts
from flowreview import recorder, runs

SRC = """
    def scale(xs, k):
        out = [x * k for x in xs]
        return out

    def run(n, k=2, fail=False):
        xs = list(range(n))
        ys = scale(xs, k)
        if fail:
            raise ValueError("boom")
        total = 0
        for y in ys:
            total += y
        if total > 1000:
            total = 1000
        return total
"""


class RecorderTests(ProjectCase):
    def setUp(self):
        super().setUp()
        self.write({"m.py": SRC})

    def test_summaries_are_small_comparable_and_never_raise(self):
        a = recorder.summarize([1, 2.5, "x", {"k": (1, 2)}])
        b = recorder.summarize([1, 2.5, "x", {"k": (1, 2)}])
        c = recorder.summarize([1, 2.5, "x", {"k": (1, 3)}])
        self.assertEqual(a["digest"], b["digest"])
        self.assertNotEqual(a["digest"], c["digest"])
        self.assertEqual((a["type"], a["len"]), ("list", 4))
        self.assertLessEqual(len(recorder.summarize("y" * 5000)["repr"]), recorder.MAX_REPR)
        obj = recorder.summarize(object())
        self.assertIsNone(obj["digest"])
        self.assertNotIn("0x", obj["repr"])

        class Bad:
            def __repr__(self):
                raise RuntimeError("no repr")

        self.assertIn("unrepresentable", recorder.summarize(Bad())["repr"])
        self.assertEqual(recorder.summarize({1, 2})["digest"], recorder.summarize({2, 1})["digest"])

    def test_a_run_says_which_files_it_read_and_wrote(self):
        self.write({"io_job.py": """
            import json
            import os
            import tempfile

            import helper_mod


            def run(out="out"):
                with open("data/in.csv", encoding="utf-8") as f:
                    rows = f.read().split()
                os.makedirs(out, exist_ok=True)
                with open(os.path.join(out, "result.json"), "w", encoding="utf-8") as f:
                    json.dump({"n": len(rows), "k": helper_mod.K}, f)
                with open(os.path.join(out, "log.txt"), "a", encoding="utf-8") as f:
                    f.write("done")
                fd = os.open(os.path.join(tempfile.gettempdir(), "flowreview-watch-test.tmp"), os.O_WRONLY | os.O_CREAT)
                os.close(fd)
                return len(rows)
        """, "helper_mod.py": "K = 3\n", "data/in.csv": "1\n2\n3\n"})
        try:
            rec, _snap = recorder.record(self.root, "io_job.py::run", cwd=self.root)
        finally:
            leftover = os.path.join(__import__("tempfile").gettempdir(), "flowreview-watch-test.tmp")
            if os.path.exists(leftover):
                os.remove(leftover)
        self.assertEqual(rec["status"], "ok", rec.get("error"))
        heard = rec["files"]
        # inside the project, by the path the project knows them by; the modules it imported are code, not data
        self.assertEqual(heard["read"], ["data/in.csv"])
        self.assertEqual(heard["written"], ["out/result.json", "out/log.txt"])
        # outside it: what was written is named, with the temp folder shortened; what was read is counted
        self.assertEqual(heard["outside"]["written"], ["<temp>/flowreview-watch-test.tmp"])
        self.assertIn("native code", heard["note"])
        # nothing is heard before or after the call: the analysis read the source, and that is not the program's doing
        self.assertFalse([p for p in heard["read"] + heard["written"] if p.endswith(".py") or ".flowreview" in p])
        # a second run in the same process starts from nothing
        rec2, _ = recorder.record(self.root, "m.py::run", call_args=[2])
        self.assertEqual((rec2["files"]["read"], rec2["files"]["written"]), ([], []))
        # the header a list of runs carries has them too
        self.assertEqual(runs.header(rec)["files"]["written"], heard["written"])

    def test_record_observes_steps_outputs_and_untaken_branches(self):
        rec, snap = recorder.record(self.root, "m.py::run", call_args=[4], call_kwargs={"k": 3},
                                    label="k=3")
        self.assertEqual(rec["status"], "ok")
        self.assertEqual(rec["graphVersion"], snap["graphVersion"])
        self.assertEqual(rec["result"]["repr"], "18")
        self.assertEqual(rec["params"], {"k": 3})
        self.assertEqual(rec["coverage"], {"mode": "line-trace", "files": ["m.py"],
                                           "note": "main thread only; values are summaries, not copies"})
        obs = {o["node"]: o for o in rec["observations"]}
        site = by_label(snap, "scale")
        self.assertEqual(obs[site["id"]]["outputs"]["ys"]["repr"], "[0, 3, 6, 9]")
        inner = starts(snap, "out = [x * k")
        self.assertEqual(obs[inner["id"]]["count"], 1)          # the comprehension is one step
        self.assertEqual(obs[inner["id"]]["outputs"]["out"]["len"], 4)
        # the call site's outputs become available after the steps inside the callee
        self.assertGreater(obs[site["id"]]["doneSeq"], obs[inner["id"]]["doneSeq"])
        self.assertLess(obs[site["id"]]["firstSeq"], obs[inner["id"]]["firstSeq"])
        acc = starts(snap, "total += y")
        self.assertEqual(obs[acc["id"]]["count"], 4)
        self.assertEqual(obs[acc["id"]]["outputs"]["total"]["repr"], "0")
        self.assertTrue(obs[acc["id"]]["outputsTruncated"])
        root = snap["entry"]["root"]
        self.assertEqual(obs[root]["outputs"]["<return>"]["repr"], "18")
        clamp = starts(snap, "total = 1000")
        raise_node = starts(snap, "raise ValueError")
        self.assertNotIn(clamp["id"], obs)
        store = self.store()
        store.save_snapshot(snap)
        stored = runs.import_run(store, rec)
        ov = runs.overlay(stored, snap)
        self.assertEqual(ov["nodes"][clamp["id"]]["state"], "not-executed")
        self.assertEqual(ov["nodes"][raise_node["id"]]["state"], "not-executed")
        self.assertEqual(ov["nodes"][acc["id"]]["state"], "observed")
        self.assertFalse(os.path.exists(os.path.join(self.root, "__pycache__")))
        with open(os.path.join(self.root, "m.py"), encoding="utf-8") as f:
            self.assertIn("def scale(xs, k):", f.read())

    def test_failed_run_is_a_result_with_the_failing_node(self):
        rec, snap = recorder.record(self.root, "m.py::run", call_args=[2], call_kwargs={"fail": True})
        self.assertEqual(rec["status"], "failed")
        self.assertIn("ValueError: boom", rec["error"])
        obs = {o["node"]: o for o in rec["observations"]}
        bad = starts(snap, "raise ValueError")
        self.assertEqual(obs[bad["id"]]["status"], "failed")
        self.assertEqual(obs[snap["entry"]["root"]]["status"], "failed")
        self.assertNotIn(starts(snap, "total = 0")["id"], obs)

    def test_two_recorded_runs_compare(self):
        store = self.store()
        ids = []
        for k in (2, 3):
            rec, snap = recorder.record(self.root, "m.py::run", call_args=[4], call_kwargs={"k": k},
                                        run_id="r_k%d" % k)
            store.save_snapshot(snap)
            runs.import_run(store, rec)
            ids.append(rec["runId"])
        cmp = runs.compare(store, ids[0], ids[1])
        self.assertEqual(cmp["earliestDifference"]["label"], "out = [x * k for x in xs]")
        self.assertIn(("param", "k"), {(i["kind"], i["name"]) for i in cmp["inconsistencies"]})
        first = cmp["nodes"][0]
        self.assertEqual((first["label"], first["state"]), ("xs = list(range(n))", "same"))

    def test_script_entry_and_command_line(self):
        self.write({"job.py": """
            import sys

            def double(v):
                return v * 2

            if __name__ == "__main__":
                value = int(sys.argv[1])
                print(double(value))
        """})
        out = os.path.join(self._base, "runs", "job.json")
        argv = ["--root", self.root, "--entry", "job.py", "--out", out, "--import",
                "--label", "cli", "--", "21"]
        old_out = sys.stdout
        sys.stdout = open(os.devnull, "w")
        try:
            code = recorder.main(argv)
        finally:
            sys.stdout.close()
            sys.stdout = old_out
        self.assertEqual(code, 0)
        listed = self.store().list_runs()
        self.assertEqual(len(listed), 1)
        rec = listed[0]
        self.assertEqual(rec["link"]["state"], "exact")
        self.assertEqual(rec["params"], {"argv": ["21"]})
        snap = self.store().current_snapshot("job.py")
        obs = {o["node"]: o for o in rec["observations"]}
        self.assertEqual(obs[starts(snap, "value = int")["id"]]["outputs"]["value"]["repr"], "21")
        flow = next(f for f in snap["flows"] if f["qualname"] == "double")
        self.assertEqual(obs[flow["root"]]["outputs"]["<return>"]["repr"], "42")

    def test_a_scripts_words_can_come_from_a_file(self):
        # What a person types for a script is kept off the command line: no two shells read
        # quotes, `$`, `%` and backslashes alike. The recorder takes the words from the file.
        self.write({"job.py": '''
            import sys

            if __name__ == "__main__":
                words = sys.argv[1:]
                print(len(words))
        '''})
        words = ["C:\\back\\slash", "$HOME", "%PATH%", "it's", 'say "hi"', "a,b", ""]
        call = os.path.join(self._base, "call.json")
        with open(call, "w", encoding="utf-8") as f:
            json.dump({"text": "as typed", "argv": words}, f)
        old_out = sys.stdout
        sys.stdout = open(os.devnull, "w")
        try:
            code = recorder.main(["--root", self.root, "--entry", "job.py", "--import", "--label", "file",
                                  "--call-json", "@" + call])
        finally:
            sys.stdout.close()
            sys.stdout = old_out
        self.assertEqual(code, 0)
        rec = self.store().list_runs()[0]
        self.assertEqual(rec["call"], {"argv": words})
        snap = self.store().current_snapshot("job.py")
        obs = {o["node"]: o for o in rec["observations"]}
        self.assertEqual(obs[starts(snap, "words = sys.argv")["id"]]["outputs"]["words"]["len"], len(words))


class AcceptanceTests(unittest.TestCase):
    def test_spec_section_8_chain(self):
        sys.path.insert(0, os.path.join(REPO, "tools"))
        try:
            import acceptance
        finally:
            sys.path.pop(0)
        results = acceptance.run(verbose=False)
        failed = ["%s -- %s" % (r["name"], r["detail"]) for r in results if not r["ok"]]
        self.assertEqual(failed, [])
        self.assertGreaterEqual(len(results), 30)


if __name__ == "__main__":
    unittest.main()
