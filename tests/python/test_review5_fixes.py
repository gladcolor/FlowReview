"""What the fixes after review 5 added beside what the reviewer's tests ask for.

The reviewer's own tests are in ``test_review5_plan.py``. These hold the parts of the fixes
that those do not reach: a run id is taken once, a record handed in from a file is told
from one recorded here, the project's helpers are compiled from their source as the entry
is, a check and a rule are run again in the folder of their run, and what a person may
still do where an assistant may not. Only scratch projects are run.
"""
import json
import os
import py_compile
from pathlib import Path

from test_review5_plan import ENTRY, NEW, OLD, Scenario
from flowreview import changereq, checks, plan, query, recorder, reviews, rules, runs
from flowreview.model import FlowReviewError

READS = "from pathlib import Path\n" + OLD.replace("x +", "int(Path('data.txt').read_text()) +")


class Records(Scenario):
    def test_a_run_id_is_taken_once(self):
        self.ask()
        held = self.db.load_run("before")
        raw = {k: v for k, v in held.items() if k not in runs._BOOKKEEPING}
        # the same record handed in again is the same record
        again = runs.import_run(self.db, raw)
        self.assertEqual(again["recordDigest"], held["recordDigest"])
        # another record under its id is refused, and the one that is there stays
        other = dict(raw, result={"type": "int", "repr": "99", "digest": "x"})
        with self.assertRaises(FlowReviewError) as caught:
            runs.import_run(self.db, other)
        self.assertEqual(caught.exception.code, "run-exists")
        path = Path(self._base, "other.json")
        path.write_text(json.dumps(other), encoding="utf-8")
        out = self.cli("run", "import", str(path), expect_ok=False)
        self.assertEqual(out["error"]["code"], "run-exists")
        self.assertEqual(self.db.load_run("before")["result"], held["result"])

    def test_the_recorder_refuses_a_taken_id_before_it_runs_anything(self):
        code = OLD.replace("    y = x + 1\n", "    with open('ran.txt', 'a') as f:\n        f.write('x')\n    y = x + 1\n")
        self.ask(code)
        marks = Path(self.root, "ran.txt").read_text()
        p = self.invoke("--entry", ENTRY, "--import", "--run-id", "before")
        self.assertEqual(p.returncode, 1, p.stderr)
        self.assertEqual(json.loads(p.stderr.strip().splitlines()[-1])["error"]["code"], "run-exists")
        self.assertEqual(Path(self.root, "ran.txt").read_text(), marks)      # the entry was not called
        self.assertEqual(self.db.load_run("before")["recordDigest"], self.before["recordDigest"])

    def test_a_record_from_a_file_is_shown_as_any_run_and_does_not_settle(self):
        self.ask()
        graph = self.change()
        path = Path(self._base, "claim.json")
        path.write_text(json.dumps(dict(
            {k: v for k, v in self.before.items() if k not in runs._BOOKKEEPING},
            runId="claim", graphVersion=graph["graphVersion"], codeVersion=graph["codeVersion"])), encoding="utf-8")
        self.cli("run", "import", str(path))
        self.assertEqual(self.db.load_run("claim")["origin"], "import")
        head = next(r for r in query.bundle(self.db, ENTRY)["runs"] if r["runId"] == "claim")
        self.assertEqual((head["origin"], head["applies"], head["replayable"]), ("import", True, True))
        after = self.item("after")
        self.assertEqual((after["state"], after["ok"], after["run"]), ("imported", False, "claim"))
        said = plan.text(self.state()["plan"])
        self.assertIn("came in from a file and was not recorded here", said)
        # the one the recorder makes here is told from it, and is taken before it
        made = self.like()
        self.assertEqual(made["origin"], "recorder")
        self.assertEqual(self.before.get("origin"), None)     # put in through the API: not said
        after = self.item("after")
        self.assertEqual((after["state"], after["ok"], after["run"]), ("recorded", True, "after"))

    def test_a_record_cannot_be_a_run_of_one_entry_on_the_graph_of_another(self):
        self.ask()
        bad = self.candidate(self.db.current_snapshot(ENTRY), entry={"key": "other.py::run"})
        self.assertEqual(bad["link"]["state"], "unlinked")
        self.assertIn("is a graph of `job5.py::run`, and says it is a run of `other.py::run`", bad["link"]["reason"])
        head = runs.header(bad)
        self.assertEqual(head["graphVersion"], None)

    def test_where_it_was_started_is_kept_when_it_was_not_the_project(self):
        self.write({"sub/data.txt": "1", "data.txt": "8"})
        self.ask(READS, cwd=str(Path(self.root, "sub")))
        self.assertEqual(self.before["cwd"], "sub")
        self.assertEqual(self.before["result"]["repr"], "2")
        plain = self.record("plain")
        self.assertNotIn("cwd", plain)
        self.assertEqual(plain["result"]["repr"], "9")

    def test_a_call_that_json_does_not_give_back_is_not_one_to_make_again(self):
        same = recorder._same_json
        for value in ([1, "a", None, True, 1.5, {"k": [1, {"z": 2}]}], {"b": 1, "a": 2}, float("nan")):
            self.assertTrue(same(json.loads(json.dumps(value)), value), value)
        for value in ((1, 2), [(1, 2)], {"k": (1,)}, {1: "a"}, [{2: 3}]):
            self.assertFalse(same(json.loads(json.dumps(value)), value), value)
        self.assertFalse(same(1, True))
        self.assertFalse(same(1, 1.0))
        self.write({"job5.py": OLD})
        raw, _ = recorder.record(self.root, ENTRY, call_kwargs={"x": (1, 2)}, run_id="t")
        self.assertIn("do not come back from JSON", raw["call"]["unrepeatable"])
        self.assertFalse(runs.header(raw)["replayable"])


class Fresh(Scenario):
    def test_a_helper_of_the_project_is_compiled_from_its_source_too(self):
        # not only the entry: what it imports from the project is read as it is now
        helper = Path(self.root, "helper5.py")
        self.write({"helper5.py": "STEP = 1\n"})
        code = "import helper5\n" + OLD.replace("x + 1", "x + helper5.STEP")
        self.ask(code)
        stamp = 1700000000
        os.utime(helper, (stamp, stamp))
        py_compile.compile(str(helper), doraise=True, invalidation_mode=py_compile.PycInvalidationMode.TIMESTAMP)
        self.write({"helper5.py": "STEP = 5\n"})          # the same size, and then the same time
        os.utime(helper, (stamp, stamp))
        self.change(code.replace("return y", "return y + 0"))
        self.assertEqual(self.like()["result"]["repr"], "6")
        # and nothing was written beside the source
        self.assertEqual(sorted(p.name for p in Path(self.root, "__pycache__").iterdir()),
                         ["helper5.cpython-%d%d.pyc" % os.sys.version_info[:2]])

    def test_a_recording_keeps_the_settings_the_graph_was_made_with(self):
        # not only one made like another run: any recording into the store
        self.write({"job5.py": OLD})
        graph = self.save(ENTRY, {"maxDepth": 1})
        p = self.invoke("--entry", ENTRY, "--import", "--run-id", "plain")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(self.db.load_run("plain")["graphVersion"], graph["graphVersion"])
        self.assertEqual(self.db.entry(ENTRY)["current"], graph["graphVersion"])


class Kept(Scenario):
    def test_a_check_and_a_rule_are_run_again_in_the_folder_of_their_run(self):
        self.write({"sub/data.txt": "1", "data.txt": "8"})
        self.ask(READS.replace("def run(x=1):", "def run(x=1):\n    x = x"), cwd=str(Path(self.root, "sub")))
        ck = checks.add(self.db, ENTRY, self.node, "before", "Keep two", "human:fixture", human=True)
        self.assertEqual(ck["cwd"], "sub")
        p = self.invoke("--check", ck["id"])
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)       # from the project it would read 8
        self.assertIn("PASS", p.stdout)
        other = self.record("two", call_args=[2], cwd=str(Path(self.root, "sub")))
        first = next(n["id"] for n in self.db.current_snapshot(ENTRY)["nodes"] if n["code"] == "x = x")
        rule = rules.add(self.db, ENTRY, first, "before", other["runId"], "differs", "Tracks x",
                         "human:fixture", human=True)
        self.assertEqual(rule["cwds"], {"a": "sub", "b": "sub"})
        p = self.invoke("--rule", rule["id"])
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        made = [r for r in self.db.list_runs() if r.get("madeFor")]
        self.assertEqual({r["cwd"] for r in made}, {"sub"})
        self.assertEqual({r["status"] for r in made}, {"ok"})


class Person(Scenario):
    def test_the_person_may_move_a_planned_request_and_an_assistant_may_still_move_others(self):
        self.ask()
        other = next(n["id"] for n in self.db.current_snapshot(ENTRY)["nodes"] if n["code"] == "return y")
        with self.assertRaises(FlowReviewError) as caught:
            reviews.relink(self.db, self.rid, other, "ai:fixture")
        self.assertEqual(caught.exception.code, "human-required")
        # binding it again to the step it is on moves nothing
        reviews.relink(self.db, self.rid, self.node, "ai:fixture")
        moved = reviews.relink(self.db, self.rid, other, "human:ann", human=True)
        self.assertEqual(moved["target"]["id"], other)
        self.assertEqual(moved["request"]["verification"]["beforeRun"], "before")
        # a request that says nothing about what settles it is moved as before
        rec = reviews.add(self.db, ENTRY, "node", self.node, "request", "Another", "ai:fixture")
        self.assertEqual(reviews.relink(self.db, rec["id"], other, "ai:fixture")["target"]["id"], other)

    def test_a_request_knows_the_text_it_was_asked_on_and_an_older_one_is_not_held_to_it(self):
        self.ask()
        rec = self.db.load_reviews()[0]
        self.assertEqual(rec["request"]["contentDigest"],
                         self.db.current_snapshot(ENTRY)["codeVersion"]["contentDigest"])
        plan._fit(rec, self.before)
        # one made before the text was kept: the graph is all there is to go by
        del rec["request"]["contentDigest"]
        odd = dict(self.before, codeVersion={"contentDigest": "sha256:other"})
        plan._fit(rec, odd)
        rec["request"]["contentDigest"] = "sha256:asked"
        with self.assertRaises(FlowReviewError) as caught:
            plan._fit(rec, odd)
        self.assertIn("other source text", caught.exception.message)

    def test_a_before_run_that_is_no_longer_fit_says_why_and_nothing_is_made_like_it(self):
        self.ask()
        self.change()
        self.record("after")
        self.db.save_run(dict(self.before, status="failed"))
        found = self.state()["plan"]
        before, after = found["items"][1], found["items"][2]
        self.assertEqual((before["state"], before["ok"]), ("unfit", False))
        self.assertIn("failed", before["reason"])
        self.assertEqual(after["state"], "no-before")
        self.assertIn("`before` can no longer be set against (run `before` failed", plan.text(found))
        brief = self.cli("request", "show", self.rid)["text"]
        self.assertNotIn("--like before", brief)
        self.assertIn("cannot be used as it is, so no run can be made like it", brief)

    def test_what_is_said_of_a_plan_elsewhere_is_said_of_its_own_graph(self):
        code = OLD + "\ndef wrapper():\n    return run()\n"
        self.ask(code)
        self.save("job5.py::wrapper")
        own = self.state()["plan"]
        self.assertNotIn("of", own)
        shared = self.state(key="job5.py::wrapper")["plan"]
        self.assertEqual(shared["of"], {"entry": ENTRY, "graphVersion": self.db.entry(ENTRY)["current"]})
        self.assertEqual(shared["items"], own["items"])
        self.assertEqual(changereq.own_plan(self.db, self.db.load_reviews()[0])["items"], own["items"])

    def test_the_effect_says_which_run_is_missing_when_the_person_named_one(self):
        self.ask()
        self.change()
        said = self.cli("request", "effect", self.rid)["text"]
        self.assertIn("No run of the current graph that was called as `before` was is on record yet", said)
        os.remove(self.db.run_path("before"))
        said = self.cli("request", "effect", self.rid)["text"]
        self.assertIn("`before`, is not in the store", said)
