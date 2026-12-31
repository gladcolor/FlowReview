"""Review 5. Regressions for evidence on requests. Only scratch projects are run.

Written by GPT-6.3 Astra as failing tests, one for each thing it found (2026-12-12). Two were
changed when the fixes were made, and say so where they stand: the historical view (its
fixture settled the current plan too, so it failed for another reason than the one meant)
and the edit after the last analysis (not taken as asked: see the test).
"""
import json
import os
import py_compile
import subprocess
import sys
from pathlib import Path

from helpers import ProjectCase, REPO
from flowreview import checks, plan, query, recorder, reviews, rules, runs
from flowreview.model import FlowReviewError

ENTRY = "job5.py::run"
OLD = "def run(x=1):\n    y = x + 1\n    return y\n"
NEW = OLD.replace("+ 1", "+ 2")
LAUNCHER = str(Path(REPO, "python", "flowreview_record.py"))


class Scenario(ProjectCase):
    def setUp(self):
        super().setUp()
        self.db = self.store()
        self.src = Path(self.root, "job5.py")
        self.addCleanup(sys.modules.pop, "job5", None)

    def record(self, rid, **opts):
        sys.modules.pop("job5", None)
        raw, snap = recorder.record(self.root, ENTRY, run_id=rid, **opts)
        self.assertEqual(raw["status"], "ok", raw.get("error"))
        self.db.save_snapshot(snap)
        reviews.reassociate(self.db, ENTRY, snap)
        return runs.import_run(self.db, raw)

    def ask(self, code=OLD, **opts):
        self.write({"job5.py": code})
        self.before = self.record("before", **opts)
        snap = self.db.current_snapshot(ENTRY)
        self.node = next(n["id"] for n in snap["nodes"] if n["code"].startswith("y ="))
        rec = reviews.add(self.db, ENTRY, "node", self.node, "request", "Change y", "ai:fixture")
        self.rid = rec["id"]
        # Pre-existing plan fixture. Never ask the CLI to act as a person.
        self.fixture()

    def fixture(self, before="before", rule=None, check=None):
        records = self.db.load_reviews()
        rec = next(r for r in records if r["id"] == self.rid)
        rec["request"]["verification"] = {
            "beforeRun": before, "rules": [rule] if rule else [], "checks": [check] if check else [],
            "at": rec["createdAt"], "by": "human:fixture"}
        self.db.save_reviews(records)

    def change(self, code=NEW, config=None):
        self.write({"job5.py": code})
        snap = self.save(ENTRY, config)
        self.assertNotEqual(snap["graphVersion"], self.before["graphVersion"])
        return snap

    def invoke(self, *args):
        return subprocess.run([sys.executable, "-I", "-B", LAUNCHER, "--root", self.root, *args],
                              capture_output=True, encoding="utf-8", cwd=self._base)

    def like(self, rid="after", *args):
        p = self.invoke("--like", "before", "--run-id", rid, *args)
        self.assertEqual(p.returncode, 0, p.stderr)
        return self.db.load_run(rid)

    def state(self, version=None, key=ENTRY):
        return query.bundle(self.db, key, version)["requests"][self.rid]

    def item(self, kind):
        return next(i for i in self.state()["plan"]["items"] if i["kind"] == kind)

    def assert_open(self):
        found = self.state()["plan"]
        self.assertFalse(found["settled"], found["items"])

    def candidate(self, snap, **fields):
        data = dict(runId="external", graphVersion=snap["graphVersion"], entry=self.before["entry"],
                    call=self.before["call"], codeVersion=snap["codeVersion"],
                    observations=[{"node": self.node}])
        data.update(fields)
        return runs.import_run(self.db, data)


class Evidence(Scenario):
    def test_effect_uses_the_after_run_the_plan_picked(self):
        self.ask()
        self.change()
        good = self.record("a")
        self.write({"job5.py": NEW + "# another revision\n"})
        stale = self.record("z")
        self.assertEqual(good["graphVersion"], stale["graphVersion"])
        # Make order deterministic even where the clock ticks only once a second.
        stale["startedAt"] = "2099-01-01T00:00:00+00:00"
        self.db.save_run(stale)
        self.change()
        self.assertEqual(self.item("after")["run"], "a")
        self.assertEqual(self.state()["effect"]["after"]["runId"], "a")

    def test_failed_analysis_invalidates_a_run_only_plan(self):
        self.ask()
        self.change()
        self.record("after")
        self.assertTrue(self.state()["plan"]["settled"])
        self.write({"job5.py": "def run(:\n"})
        self.cli("analyze", "--entry", ENTRY, expect_ok=False)
        self.assertTrue(self.db.entry(ENTRY)["lastError"])
        self.assert_open()

    def test_named_input_changed(self):
        code = "from pathlib import Path\n" + OLD.replace("x +", "int(Path('data.txt').read_text()) +")
        self.write({"data.txt": "1"})
        self.ask(code, inputs={"data": "data.txt"})
        self.change(code.replace("+ 1", "+ 2"))
        self.write({"data.txt": "9"})
        after = self.like()
        self.assertNotEqual(self.before["inputs"]["data"]["digest"], after["inputs"]["data"]["digest"])
        self.assert_open()

    def test_matching_params_are_not_a_call(self):
        self.ask()
        graph = self.change()
        run = self.candidate(graph, call=None)
        self.assertIsNone(run["call"])
        self.assertIsNotNone(plan.after_run([run], self.before, graph["graphVersion"], self.node)[1])

    def test_missing_source_digest_is_not_fresh(self):
        self.ask()
        graph = self.change()
        run = self.candidate(graph, codeVersion={})
        _, flaw = plan.after_run([run], self.before, graph["graphVersion"], self.node,
                                 graph["codeVersion"]["contentDigest"])
        self.assertIsNotNone(flaw)

    def test_different_entry_cannot_claim_the_right_graph(self):
        self.ask()
        graph = self.change()
        self.candidate(graph, entry={"key": "other.py::run"})
        self.assert_open()

    def test_partial_coverage_does_not_establish_nonexecution(self):
        self.ask()
        graph = self.change()
        self.candidate(graph, coverage={"mode": "line-trace", "files": ["other.py"]}, observations=[])
        self.assertNotEqual(self.item("after")["state"], "not-reached")

    def test_handwritten_record_alone_cannot_settle(self):
        self.ask()
        graph = self.change()
        path = Path(self._base, "external.json")
        # All these fields can be copied from graph and run queries. No execution of NEW.
        path.write_text(json.dumps(dict(self.before, runId="claim", like="before",
                                       graphVersion=graph["graphVersion"], codeVersion=graph["codeVersion"])))
        self.cli("run", "import", str(path))
        self.assert_open()

    def test_tuple_and_list_are_different_calls(self):
        code = OLD.replace("x +", "int(isinstance(x, tuple)) +")
        self.ask(code, call_args=[(1, 2)])
        self.change(code.replace("+ 1", "+ 2"))
        self.record("after", call_args=[[1, 2]])
        self.assert_open()

    def test_wrong_call_kind_refused_as_a_basis(self):
        self.ask()
        bad = self.candidate(self.db.current_snapshot(ENTRY), call={"argv": ["5"]})
        with self.assertRaises(FlowReviewError):
            plan._before(self.db, self.db.load_reviews()[0], bad["runId"])

    def test_header_distinguishes_a_run_with_no_replayable_call(self):
        self.ask()
        rec = dict(self.before)
        del rec["call"]
        self.assertNotEqual(runs.header(self.before), runs.header(rec))

    def test_before_must_match_source_when_asked(self):
        code = "OFFSET = 1\n" + OLD.replace("x + 1", "x + globals()['OFFSET']")
        self.ask(code)
        self.write({"job5.py": code.replace("OFFSET = 1", "OFFSET = 9")})
        other = self.record("other")
        self.assertEqual(self.before["graphVersion"], other["graphVersion"])
        self.assertNotEqual(self.before["result"]["repr"], other["result"]["repr"])
        with self.assertRaises(FlowReviewError):
            plan._before(self.db, self.db.load_reviews()[0], "other")

    def test_effect_explains_that_it_is_the_matching_run_that_is_missing(self):
        self.ask()
        self.change()
        self.record("different", call_args=[8])
        response = self.cli("request", "effect", self.rid)
        self.assertEqual(response["effect"]["missing"], "after")
        self.assertNotIn("No run of the current graph is on record", response["text"])

    def test_zero_executions_do_not_establish_reach(self):
        self.ask()
        graph = self.change()
        self.candidate(graph, observations=[{"node": self.node, "count": 0}])
        self.assert_open()

    def test_unrelated_edit_does_not_complete_the_after_item(self):
        self.ask()
        self.change(OLD.replace("return y", "return y * 3"))
        self.record("after")
        self.assertFalse(self.item("change")["ok"])
        self.assertFalse(self.item("after")["ok"])

    def test_call_envelope_order_does_not_break_like(self):
        self.ask()
        before = dict(self.before, call={"kwargs": {}, "args": []})
        self.db.save_run(before)
        self.change()
        self.like()
        self.assertTrue(self.state()["plan"]["settled"], self.item("after"))

    def test_no_stale_bytecode_in_like(self):
        self.ask()
        stamp = 1700000000
        os.utime(self.src, (stamp, stamp))
        py_compile.compile(str(self.src), doraise=True,
                           invalidation_mode=py_compile.PycInvalidationMode.TIMESTAMP)
        self.change()
        os.utime(self.src, (stamp, stamp))
        result = self.like()
        self.assertTrue(self.state()["plan"]["settled"])
        self.assertEqual(result["result"]["repr"], "3")

    def test_historical_view_cannot_mix_a_current_check_with_an_old_run(self):
        self.ask()
        graph = self.change()
        self.record("after")
        self.change(OLD.replace("+ 1", "+ 3"))
        # Called another way than `before` was (as first written it was called the same way,
        # which is a run after the change of the current graph: that plan was settled, rightly).
        newest = self.record("current", call_args=[5])
        ck = checks.add(self.db, ENTRY, self.node, "current", "Keep eight", "human:fixture", human=True)
        checks.note_result(self.db, ck["id"], checks.evaluate(ck, newest))
        self.fixture(check=ck["id"])
        now = self.state()["plan"]
        self.assertEqual([(i["kind"], i["state"]) for i in now["items"][2:]],
                         [("after", "none"), ("check", "pass")])
        self.assertFalse(now["settled"])
        # the earlier graph has a run called as `before` was: with the check of the current
        # program beside it, that read as settled
        then = self.state(graph["graphVersion"])["plan"]
        self.assertFalse(then["settled"])
        self.assertEqual(then["items"], now["items"])
        self.assertEqual(then["of"]["graphVersion"], self.db.entry(ENTRY)["current"])

    def test_shared_step_does_not_lose_its_plan_in_the_other_entry(self):
        code = OLD + "\ndef wrapper():\n    return run()\n"
        self.ask(code)
        wrapper = "job5.py::wrapper"
        self.save(wrapper)
        self.assertTrue(self.item("before")["ok"])
        shared = self.state(key=wrapper)["plan"]
        self.assertNotIn("missing", [i["state"] for i in shared["items"]])

    def test_missing_digest_cannot_certify_a_rule_on_new_text(self):
        self.ask()
        self.change()
        for x in (1, 2):
            rec = self.record("run%d" % x, call_args=[x])
            rec.pop("codeVersion")
            self.db.save_run(rec)
        rule = rules.add(self.db, ENTRY, self.node, "run1", "run2", "differs", "Tracks x",
                         "human:fixture", human=True)
        self.fixture(before=None, rule=rule["id"])
        self.change(NEW + "# edited again\n")
        self.assert_open()


class Authority(Scenario):
    def test_run_id_cannot_replace_the_before_run(self):
        self.ask()
        self.change()
        p = self.invoke("--like", "before", "--run-id", "before")
        self.assertEqual(self.db.load_run("before")["graphVersion"], self.before["graphVersion"], p.stderr)

    def test_stand_revalidates_a_restored_basis(self):
        self.ask()
        self.change()
        self.record("after")
        self.db.save_run(dict(self.before, status="failed"))
        self.assertFalse(self.item("before")["ok"])

    def test_stdin_string_false_is_not_human_authority(self):
        self.ask()
        # Probe with a nonexistent id so even a broken permission check cannot write a plan.
        out = self.cli("--stdin", "request", "plan", "absent", "--before", "before",
                       stdin={"human": "false", "by": "fixture"}, expect_ok=False)
        self.assertIn(out["error"]["code"], ("human-required", "author-invalid", "payload-invalid"))

    def test_agent_cannot_retarget_the_planned_request(self):
        self.ask()
        other = next(n["id"] for n in self.db.current_snapshot(ENTRY)["nodes"] if n["code"] == "return y")
        try:
            reviews.relink(self.db, self.rid, other, "ai:fixture")
        except FlowReviewError as error:
            self.assertEqual(error.code, "human-required")
        self.assertEqual(self.db.load_reviews()[0]["target"]["id"], self.node)


class Replay(Scenario):
    def test_like_only_reads_run_ids(self):
        self.ask()
        outside = Path(self._base, "outside.json")
        outside.write_text(json.dumps(self.before))
        p = self.invoke("--like", str(outside.with_suffix("")), "--run-id", "outside_call")
        self.assertNotEqual(p.returncode, 0, p.stderr)

    def test_like_validates_entry_against_linked_snapshot(self):
        self.ask()
        self.write({"other.py": "def run():\n    return 42\n"})
        bad = self.candidate(self.db.current_snapshot(ENTRY), entry={"key": "other.py::run"})
        p = self.invoke("--like", bad["runId"], "--run-id", "wrong")
        self.assertNotEqual(p.returncode, 0, p.stderr)

    def test_like_preserves_working_directory(self):
        code = "from pathlib import Path\n" + OLD.replace("x +", "int(Path('data.txt').read_text()) +")
        self.write({"sub/data.txt": "1", "data.txt": "8"})
        self.ask(code, cwd=str(Path(self.root, "sub")))
        self.change(code.replace("+ 1", "+ 2"))
        self.assertEqual(self.like()["result"]["repr"], "3")

    def test_like_does_not_override_named_inputs(self):
        self.write({"x": "1", "y": "2"})
        self.ask(inputs={"data": "x"})
        p = self.invoke("--like", "before", "--input", "data=y", "--run-id", "replacement")
        if p.returncode == 0:
            self.assertEqual(self.db.load_run("replacement")["inputs"], self.before["inputs"])
        else:
            self.assertEqual(p.returncode, 1)

    def test_like_preserves_analyzed_graph_configuration(self):
        self.ask(config={"maxDepth": 1})
        graph = self.change(config={"maxDepth": 1})
        self.assertEqual(self.like()["graphVersion"], graph["graphVersion"])

    def test_like_after_an_edit_is_a_run_of_the_graph_of_what_ran(self):
        # As written by the reviewer this asked for a refusal ("analyze the edited source
        # first"). Not taken: the recorder analyses the text it is about to run, statically,
        # and ties the run to that graph, which becomes the entry's current one. Nothing is
        # recorded under the graph somebody looked at before the edit, and the plan is read
        # off the graph of what ran. A refusal would stop the plain case of recording right
        # after an edit and protect nothing the record does not already say.
        self.ask()
        seen = self.change()
        self.write({"job5.py": OLD.replace("+ 1", "+ 9")})
        run = self.like("unexpected")
        self.assertEqual(run["result"]["repr"], "10")
        self.assertNotEqual(run["graphVersion"], seen["graphVersion"])
        self.assertEqual(self.db.entry(ENTRY)["current"], run["graphVersion"])
        self.assertEqual(run["codeVersion"], self.db.current_snapshot(ENTRY)["codeVersion"])
        after = self.item("after")
        self.assertEqual((after["run"], after["ok"]), ("unexpected", True))
        self.assertFalse([r for r in self.db.list_runs()
                          if (r.get("link") or {}).get("graphVersion") == seen["graphVersion"]])

    def test_like_does_not_import_a_same_named_package_first(self):
        self.ask()
        self.change()
        self.write({"job5/__init__.py": "print('wrong package initialized')\n"})
        p = self.invoke("--like", "before")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertNotIn("wrong package initialized", p.stdout)

    def test_like_does_not_leak_recorder_flags_into_function_argv(self):
        code = "import sys\n" + OLD.replace("x +", "int('--like' in sys.argv) +")
        self.ask(code)
        self.change(code.replace("+ 1", "+ 2"))
        self.assertEqual(self.like()["result"]["repr"], "2")

    def test_like_hashes_named_input_before_the_target_overwrites_it(self):
        code = ("from pathlib import Path\n"
                "def run():\n"
                "    y = int(Path('in.txt').read_text()) + 1\n"
                "    Path('in.txt').write_text('0')\n"
                "    return y\n")
        self.write({"in.txt": "5"})
        self.ask(code, inputs={"data": "in.txt"})
        self.change(code.replace("+ 1", "+ 2"))
        self.write({"in.txt": "7"})
        after = self.like()
        self.assertEqual((self.before["result"]["repr"], after["result"]["repr"]), ("6", "9"))
        self.assertNotEqual(self.before["inputs"]["data"]["digest"], after["inputs"]["data"]["digest"])


class Boundaries(Scenario):
    def test_cached_old_behavior_cannot_pass_a_planned_check(self):
        self.ask()
        ck = checks.add(self.db, ENTRY, self.node, "before", "Keep two", "human:fixture", human=True)
        self.fixture(before=None, check=ck["id"])
        stamp = 1700000000
        os.utime(self.src, (stamp, stamp))
        py_compile.compile(str(self.src), doraise=True,
                           invalidation_mode=py_compile.PycInvalidationMode.TIMESTAMP)
        self.change()
        os.utime(self.src, (stamp, stamp))
        p = self.invoke("--check", ck["id"])
        self.assertIn(p.returncode, (0, 4), p.stderr)
        self.assertFalse(self.state()["plan"]["settled"], p.stdout)

    def test_empty_verification_from_a_restored_store_is_not_settled(self):
        self.ask()
        self.change()
        # The normal setter deletes verification here. A partial store can still contain it.
        self.fixture(before=None)
        self.assertFalse((self.state().get("plan") or {}).get("settled"))

    def test_brief_does_not_prescribe_a_missing_run(self):
        self.ask()
        self.fixture(before="missing")
        brief = self.cli("request", "show", self.rid)
        self.assertEqual(brief["plan"]["items"][1]["state"], "missing")
        self.assertNotIn("--like missing", brief["text"])

