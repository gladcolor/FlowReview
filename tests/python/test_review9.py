"""Cross-check the CLI, saved evidence and scenario plans in scratch projects."""
import json
import os
import subprocess
import sys
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from unittest import mock

from helpers import ProjectCase
from test_scenarios import ENTRY, SOURCE
from test_scenarios_review import LAUNCHER, Review, Started
from flowreview import query, runs, scenarios
from flowreview.model import FlowReviewError


class Plans(Review):
    def click(self, *args, **fields):
        # Simulate the extension on a fixture person's click, as in test_plan_scenario.
        return self.cli("--stdin", *args, stdin=dict(human=True, by="fixture", **fields))

    def ask(self, sid, node=None, **fields):
        return self.click("request", "add", "--entry", ENTRY, "--scenario", sid,
                          target="node:" + (node or self.step), content="change", **fields)["request"]["id"]

    def plan(self, rid):
        return self.cli("request", "show", rid)["plan"]

    def test_shared_plan_two_edits_and_drops(self):
        sid = self.keep()["id"]
        one = self.ask(sid)
        two = self.ask(sid, self.first)
        self.write({"trial.py": SOURCE.replace("+ 1", "+ 2").replace("data.txt').read_text()",
                                                                      "data.txt').read_text().strip()")})
        self.recorder("--scenario", sid, "--run-id", "edited", status=5)
        self.click("request", "handoff", one, "--to", "fixture")
        self.assertEqual(len(self.plan(one)["items"][-1]["notKnown"]), 2)
        self.click("scenario", "step", sid, "--accept", self.first)
        self.assertEqual(len(self.plan(two)["items"][-1]["notKnown"]), 1)
        self.click("scenario", "step", sid, "--drop", self.step)
        self.assertTrue(self.plan(one)["settled"])
        self.click("review", "update", one, "--status", "resolved")
        self.click("scenario", "step", sid, "--drop", self.first)
        self.assertEqual(self.plan(two)["items"][-1]["steps"], 0)
        self.assertTrue(self.plan(two)["settled"])
        self.assertIsNone(self.plan(one))
        self.click("scenario", "remove", sid)
        self.click("scenario", "add", run="edited", title="Trial")
        self.assertEqual(self.plan(two)["items"][-1]["state"], "removed")

    def test_independent_calls_and_entry(self):
        self.recorder("--entry", ENTRY, "--cwd", str(self.folder), "--import", "--run-id", "other")
        sid = self.click("scenario", "add", run="other", title="Other", reach=self.first)["scenario"]["id"]
        rid = self.ask(sid, before="basis")
        self.write({"trial.py": SOURCE.replace("+ 1", "+ 2")})
        self.recorder("--scenario", sid, "--run-id", "replayed")
        self.assertEqual([i["state"] for i in self.plan(rid)["items"]], ["changed", "kept", "none", "ok"])
        self.recorder("--like", "basis")
        self.assertTrue(self.plan(rid)["settled"])
        self.write({"other.py": "def main(): return 1\n"})
        self.recorder("--entry", "other.py::main", "--import", "--run-id", "another")
        wrong = self.click("scenario", "add", run="another", title="another")["scenario"]["id"]
        bad = self.cli("--stdin", "request", "plan", rid, "--scenario", wrong,
                       stdin=dict(human=True, by="fixture"), expect_ok=False)
        self.assertEqual(bad["error"]["code"], "plan-invalid")
        self.assertEqual(self.plan(rid)["scenario"], sid)

    def test_last_run_screened_at_the_cli(self):
        sid = self.keep()["id"]
        rid = self.ask(sid)
        def choose(scenario):
            return self.click("request", "plan", rid, "--scenario", scenario)["plan"]["beforeRun"]
        self.recorder("--scenario", sid, "--changed-inputs")
        self.assertIsNone(choose(sid))
        self.assertEqual(self.plan(rid)["items"][-1]["state"], "waived")
        self.recorder("--scenario", sid, "--run-id", "good")
        self.assertEqual(choose(sid), "good")
        self.write({"copy.json": json.dumps(self.handed_in())})
        self.cli("run", "import", str(Path(self.root, "copy.json")))
        imported = self.click("scenario", "add", run="handed", title="copy")["scenario"]["id"]
        self.assertIsNone(choose(imported))
        self.assertTrue(self.plan(rid)["items"][-1]["imported"])
        self.write({"trial.py": SOURCE + "# later\n"})
        self.cli("analyze", "--entry", ENTRY)
        self.assertIsNone(self.plan(self.ask(sid))["beforeRun"])
        self.write({"trial.py": SOURCE + "\np = Path(__file__)\np.write_text(p.read_text() + '# edit')\n"})
        self.recorder("--scenario", sid, status=5)
        self.assertIsNone(choose(sid))
        self.assertTrue(self.plan(rid)["items"][-1]["sourceMoved"])

    def test_relink_to_same_id_cannot_reset_the_planned_change(self):
        rid = self.ask(self.keep()["id"])
        self.write({"trial.py": SOURCE.replace("+ 1", "+ 2")})
        self.cli("analyze", "--entry", ENTRY)
        self.assertTrue(self.plan(rid)["items"][0]["ok"])
        result = self.cli("review", "relink", rid, "--node", self.step, "--author", "ai:fixture", expect_ok=False)
        self.assertEqual(result["error"]["code"], "human-required")
        self.assertTrue(self.plan(rid)["items"][0]["ok"])

    def test_damage_does_not_crash_or_settle_the_plan(self):
        sc = self.keep()
        rid = self.ask(sc["id"])
        for edit in [dict(runId=""), dict(waived=[]), dict(changedInputs=[dict(kind=[])])]:
            with self.subTest(edit=edit):
                self.by_hand([dict(sc, lastRun=dict(sc["lastRun"], **edit))])
                self.assertEqual(self.plan(rid)["items"][-1]["state"], "damaged")

    def test_silence_is_not_a_scenario_miss(self):
        sc = self.keep()
        run = dict(self.basis, coverage={"mode": "partial"}, observations=[])
        last = scenarios.evaluate(sc, run, self.graph)
        self.assertEqual([u["why"] for u in last["notKnown"]], ["unproven"] * 2)
        self.assertFalse(last["notReached"])

    def test_imported_result_cannot_become_local_through_a_merged_last_run(self):
        sc = self.keep()
        rid = self.ask(sc["id"])
        self.write({"copy.json": json.dumps(self.handed_in())})
        self.cli("run", "import", str(Path(self.root, "copy.json")))
        self.by_hand([dict(sc, lastRun=dict(sc["lastRun"], runId="handed"))])
        self.assertFalse(self.plan(rid)["items"][-1]["ok"])

    def test_listing_and_status_keep_the_same_gaps_as_the_task(self):
        rid = self.ask(self.keep()["id"])
        self.write({"trial.py": SOURCE.replace("+ 1", "+ 2")})
        self.recorder("--like", "basis", "--run-id", "after")
        run = self.db.load_run("after")
        for name, coverage in [("unprovenIn", {"mode": "partial"}), ("notReachedIn", run["coverage"])]:
            self.db.save_run(dict(run, observations=[], coverage=coverage))
            self.assertEqual(self.cli("bundle")["bundle"]["requests"][rid][name], ["after"])
            self.assertEqual(self.cli("request", "list")["requests"][0].get(name), ["after"])
            self.assertEqual(self.cli("status")["entries"][0]["requests"][0].get(name), ["after"])


class Reading(Started, ProjectCase):
    def test_evidence_never_summarizes_an_ambiguous_hit_as_execution(self):
        self.write({"f.py": "def f(x=False):\n    if x: y = 1\n    return x\n"})
        self.recorder("--entry", "f.py::f", "--import", "--run-id", "ambiguous")
        snap = self.store().current_snapshot("f.py::f")
        node = next(n["id"] for n in snap["nodes"] if n["kind"] == "step")
        self.assertEqual(self.cli("evidence", node)["runs"]["state"], "unobserved")

    def test_reservation_is_per_store_and_released_even_when_file_survives(self):
        from flowreview.store import Store
        first = self.store()
        other = Store(self.root, os.path.join(self._base, "elsewhere"))
        with first.reserve_run("trial"), other.reserve_run("trial"):
            with self.assertRaises(FlowReviewError) as caught:
                with self.store().reserve_run("trial"):
                    self.fail("reserved twice")
            self.assertEqual(caught.exception.code, "run-exists")
        with first.reserve_run("trial"):
            self.assertTrue(Path(first.path("cache", "run-trial.lock")).exists())

    def test_writer_reentry_is_for_the_thread_that_holds_it(self):
        def compete():
            with self.store().reviews_locked(wait=0):
                return "entered"
        with self.store().reviews_locked(), ThreadPoolExecutor(1) as pool:
            with self.assertRaises(FlowReviewError) as caught:
                pool.submit(compete).result()
            self.assertEqual(caught.exception.code, "store-busy")


class More(Review):
    def test_old_failure_needs_actual_entry_too(self):
        from flowreview import rules
        raw = dict(self.basis, observations=[], coverage={"mode": "partial"})
        self.db.save_run(raw)
        last = dict(runs=["basis", "basis"], status="fail", graphVersion=raw["graphVersion"],
                    contentDigest=runs.content_of(raw))
        rule = dict(id="old", entry=ENTRY, node={"id": self.step}, lastRun=last)
        self.db.write_json(self.db.path(rules.FILE), dict(schema="flowreview.rules/1", rules=[rule]))
        self.assertEqual(self.cli("rule", "list")["rules"][0]["state"], "not-comparable")
        self.assertEqual(rules.get(self.db, "old"), rule)

    def test_a_bundle_does_not_mix_an_old_index_and_a_new_scenario(self):
        self.keep()
        before = self.db.list_runs
        def interleave():
            records = before()
            if not getattr(interleave, "done", False):
                interleave.done = True
                self.write({"trial.py": SOURCE.replace("+ 1", "+ 2")})
                self.recorder("--scenario", self.stored()[0]["id"], "--run-id", "new", status=5)
            return records
        with mock.patch.object(self.db, "list_runs", side_effect=interleave):
            bundle = query.bundle(self.db, ENTRY)
        last = bundle["scenarios"][0]["lastRun"]
        self.assertIn(last["runId"], [r["runId"] for r in bundle["runs"]])
        self.assertEqual(last["graphVersion"], bundle["graphVersion"])

    def test_two_identical_requests_can_be_accepted_independently(self):
        from flowreview import reviews
        with mock.patch.object(reviews, "now_iso", return_value="2026-01-01T00:00:00+00:00"):
            ids = [reviews.add(self.db, ENTRY, "node", self.step, "request", "same", "ai:fixture")["id"]
                   for _ in range(2)]
        self.assertNotEqual(*ids)

    def test_author_text_is_not_a_persons_click(self):
        for cmd in [("overview", "note", "--section", "about", "--content", "mine"),
                    ("stage", "add", "--nodes", self.first + "," + self.node("limit ="))]:
            with self.subTest(cmd=cmd):
                result = self.cli(*cmd, "--author", "human:fixture", expect_ok=False)
                self.assertEqual(result["error"]["code"], "human-required")

    def test_run_id_is_reserved_before_both_calls_in_one_process(self):
        from flowreview import recorder
        import io
        sc = self.keep()
        args = ["--root", self.root, "--scenario", sc["id"], "--run-id", "same"]
        with mock.patch.object(sys, "stderr", io.StringIO()) as err, mock.patch.object(sys, "stdout", io.StringIO()), \
                mock.patch.object(recorder, "record", wraps=recorder.record) as calls:
            self.assertEqual(recorder.main(args), 0)
            self.assertEqual(recorder.main(args), 1)
            self.assertEqual(json.loads(err.getvalue().splitlines()[-1])["error"]["code"], "run-exists")
            self.assertEqual(calls.call_count, 1)

    def test_an_old_lock_file_is_not_a_license_to_break_a_live_lock(self):
        def compete():
            with self.store().reviews_locked(wait=0):
                return "entered"
        with self.db.reviews_locked(), ThreadPoolExecutor(1) as pool:
            os.utime(self.db.path("reviews.lock"), (1, 1))
            with self.assertRaises(FlowReviewError) as caught:
                pool.submit(compete).result()
            self.assertEqual(caught.exception.code, "store-busy")

    def test_scenario_result_cannot_hide_the_run_waiver_or_another_call(self):
        item = self.keep()
        for field in [dict(waived=True), dict(sourceMoved=True), dict(call={"args": ["other"]}),
                      dict(observations=[], coverage={"mode": "partial"})]:
            with self.subTest(field=field):
                self.db.save_run(dict(self.basis, **field))
                self.assertNotEqual(scenarios.listing(self.db)[0]["state"], "ok")

    def test_missing_cwd_is_a_recorder_refusal(self):
        proc = subprocess.run([sys.executable, "-I", "-B", LAUNCHER, "--root", self.root, "--entry",
                               ENTRY, "--import", "--cwd", str(self.folder / "absent")], capture_output=True)
        self.assertEqual(proc.returncode, 1)
        self.assertNotIn(b"Traceback", proc.stderr)
        self.assertFalse(json.loads(proc.stderr.splitlines()[-1])["ok"])

    def test_same_line_early_return_does_not_prove_the_next_statement(self):
        self.write({"suite.py": "def f():\n    return 1; never = 2\n"})
        self.recorder("--entry", "suite.py::f", "--import", "--run-id", "suite")
        graph = self.db.current_snapshot("suite.py::f")
        never = next(n["id"] for n in graph["nodes"] if n["kind"] == "step")
        self.assertNotIn(never, runs.reached_nodes(self.db.load_run("suite"), graph))

    def test_argument_envelope_order_is_not_part_of_a_call_on_reimport(self):
        copy = dict(self.basis, call=dict(reversed(list(self.basis["call"].items()))))
        self.assertEqual(runs.import_run(self.db, copy, origin="import")["origin"], "recorder")


class Boundaries(Review):
    def test_failed_import_does_not_run_the_module_twice(self):
        self.write({"once.py": """
            from pathlib import Path
            marker = Path("attempted")
            if not marker.exists():
                marker.write_text("once")
                raise RuntimeError("initialization failed")
            def main():
                return "second attempt"
        """})
        _, result = self.recorder("--entry", "once.py::main", "--import", status=3)
        self.assertIn("initialization failed", result["error"])

    def test_changed_loaded_module_does_not_exit_successfully(self):
        self.write({"helper.py": "VALUE = 5\n", "dynamic.py": """
            import importlib
            from pathlib import Path
            def main():
                module = importlib.import_module('helper')
                if Path('save').exists():
                    Path('helper.py').write_text('VALUE = 100')
                return module.VALUE
        """})
        self.recorder("--entry", "dynamic.py::main", "--import", "--run-id", "dynamic")
        saved = self.cli("--stdin", "scenario", "add",
                         stdin=dict(human=True, by="fixture", title="dynamic", run="dynamic"))["scenario"]
        self.write({"save": "yes"})
        out, result = self.launch(saved, status=5)
        self.assertTrue(result["sourceMoved"])
        self.assertIn("source changed", out)

    def test_compare_respects_call_order_and_folder_like_a_plan(self):
        second = dict(self.basis, runId="other", cwd=None, call={"kwargs": {"a": 2, "z": 1}, "args": []})
        delta = runs.compare(self.db, self.basis, second)["inconsistencies"]
        self.assertEqual({d["name"] for d in delta}, {"kwargs order", "cwd"})

    def test_record_keeps_a_request_on_a_manual_stage(self):
        ids = ",".join([self.first, self.node("limit =")])
        stage = self.cli("stage", "add", "--nodes", ids, "--author", "ai:test")["stage"]
        req = self.cli("request", "add", "--target", "node:" + stage["id"],
                       "--content", "change", "--author", "ai:test")["request"]
        self.recorder("--like", "basis")
        self.assertEqual(self.cli("request", "show", req["id"])["request"]["link"]["state"], "attached")

    def test_store_readme_cannot_overwrite_another_file_through_a_hard_link(self):
        target = Path(self.root, "notes.md")
        target.write_text("mine")
        os.link(target, self.db.path("README.md"))
        self.cli("analyze", "--entry", ENTRY)
        self.assertEqual(target.read_bytes(), b"mine")

    def test_subdirectory_link_cannot_redirect_a_store_write(self):
        # Exercise path resolution without requiring Windows symlink privileges.
        actual = os.path.realpath
        outside = Path(self.root, "outside")
        def resolve(path, *args, **kwargs):
            return actual(path, *args, **kwargs).replace(self.db.path("snapshots"), str(outside))
        with mock.patch.object(os.path, "realpath", resolve):
            with self.assertRaises(FlowReviewError) as raised:
                self.db.save_snapshot(self.graph)
        self.assertEqual(raised.exception.code, "store-corrupt")

    def test_snapshot_owner_is_checked_on_a_planned_request(self):
        self.write({"more.py": "def run():\n    x = 2\n    return x\n"})
        other = self.save("more.py::run")
        result = self.cli("--stdin", "request", "add", "--entry", ENTRY, "--version", other["graphVersion"],
                          stdin=dict(target="node:" + other["entry"]["root"], human=True, by="fixture",
                                     scenario=self.keep()["id"], content="test"), expect_ok=False)
        self.assertEqual(result["error"]["code"], "review-invalid")

    def test_explicit_run_id_recovered_after_process_death(self):
        from helpers import PYDIR
        script = ("import sys, os\nsys.path.insert(0, sys.argv[1])\nfrom flowreview.store import Store\n"
                  "db = Store(sys.argv[2])\nwith db.reserve_run('aborted'), db.reviews_locked(): os._exit(17)")
        child = subprocess.run([sys.executable, "-I", "-B", "-c", script, PYDIR, self.root])
        self.assertEqual(child.returncode, 17)
        with self.db.reviews_locked(wait=0), self.db.reserve_run("aborted"):
            pass


class LastPass(Review):
    def test_cannot_confirm_another_entry_as_this_entries_baseline(self):
        self.write({"other.py": "def run(): return 42\n"})
        other = self.save("other.py::run")
        result = self.cli("--stdin", "baseline", "confirm", "--entry", ENTRY, "--version",
                          other["graphVersion"], stdin=dict(human=True, by="fixture"), expect_ok=False)
        self.assertEqual(result["error"]["code"], "snapshot-missing")
        self.assertIsNone(self.db.entry(ENTRY).get("baseline"))

    def test_cache_alias_cannot_redirect_a_replay_call(self):
        actual = os.path.realpath
        def resolve(path, *args, **kwargs):
            return actual(path, *args, **kwargs).replace(self.db.path("cache"), self.root)
        with mock.patch.object(os.path, "realpath", resolve):
            with self.assertRaises(FlowReviewError) as raised:
                self.db.write_json(self.db.path("cache", "call.json"), {"args": []}, as_given=True)
        self.assertEqual(raised.exception.code, "store-corrupt")

    def test_a_failed_parent_import_cannot_be_bypassed(self):
        self.write({"pkg/__init__.py": "raise ValueError('broken package')\n",
                    "pkg/flow.py": "def run(): return 4\n"})
        _, result = self.recorder("--entry", "pkg/flow.py::run", "--import", status=3)
        self.assertIn("broken package", result["error"])


    def test_a_copy_in_the_runs_folder_cannot_override_the_named_run_in_a_bundle(self):
        self.keep()
        self.db.write_json(self.db.path("runs", "zcopy.json"), dict(self.basis, origin="import"))
        self.assertEqual([run["runId"] for run in self.db.list_runs()], ["basis"])
        self.assertEqual(scenarios.listing(self.db)[0]["state"], "ok")
        self.assertEqual(query.bundle(self.db, ENTRY)["scenarios"][0]["state"], "ok")
