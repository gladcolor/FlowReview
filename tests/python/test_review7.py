"""Regression cases for merged scenario evidence, using disposable projects only."""
import json
import subprocess
import sys
import time
from pathlib import Path

from helpers import ProjectCase, PYDIR, by_label
from flowreview import checks, effect, plan, query, reviews, rules, runs, scenarios
from test_scenarios import ENTRY, PERSON, SOURCE, LAUNCHER
from test_scenarios_review import Review, Started


class Trace(Started, ProjectCase):
    def setUp(self):
        super().setUp()
        self.write({"trace7.py": """
            def run(n=0):
                if n < 0:
                    a = 0
                elif n > 3:
                    a = 1
                else:
                    a = 2
                for x in []: b = 3
                while n < 0: c = 4
                if (
                    n > 1): d = 5
                if (
                    n == 0
                ):
                    ordinary = 6
                if n > 8: e = 7
                return a
        """})
        self.entry = "trace7.py::run"
        self.recorder("--entry", self.entry, "--run-id", "trace", "--import")
        self.db = self.store()
        self.g = self.db.current_snapshot(self.entry)
        self.rec = self.db.load_run("trace")

    def assert_body_evidence(self):
        seen, unsure = runs.reach_evidence(self.rec, self.g)
        self.assertIn(by_label(self.g, "ordinary = 6")["id"], seen)
        count = 0
        for n in self.g["nodes"]:
            if n["kind"] == "step" and n["source"][0]["line"] in (8, 9, 11):
                count += 1
                with self.subTest(step=n["code"]):
                    self.assertIn(n["id"], unsure)
                    self.assertNotIn(n["id"], seen)
        self.assertEqual(count, 3)

    def test_loops_and_continued_tests_do_not_prove_body_entry(self):
        self.assert_body_evidence()

    def test_continued_suite_in_a_graph_from_before_the_marker(self):
        for n in self.g["nodes"]:
            n.pop("bodySharesLine", None)
        for o in self.rec["observations"]:
            o.pop("unproven", None)
        self.assert_body_evidence()

    def test_an_edit_does_not_turn_a_shared_line_into_a_definite_miss(self):
        nid = next(n["id"] for n in self.g["nodes"] if n["kind"] == "step" and "e = 7" in n["code"])
        result = scenarios.evaluate({"mustReach": [dict(id=nid, code="old")]}, self.rec, self.g)
        self.assertEqual(result["notKnown"][0]["why"], "unproven")

    def test_legacy_header_hit_is_not_a_body_hit_in_any_reader(self):
        nid = by_label(self.g, "elif n > 3")["id"]
        old = self.rec
        header = next(o for o in old["observations"] if o["node"] == nid)
        header["count"] = header.pop("tested")
        self.db.save_run(old)
        item = scenarios.add(self.db, "trace", "Old", PERSON, human=True)
        item["mustReach"] = [dict(id=nid, label="elif", file="trace7.py", line=4)]
        item["lastRun"].pop("notKnown")
        item["lastRun"]["reached"] = [nid]
        self.db.write_json(self.db.path(scenarios.FILE), dict(schema=scenarios.SCENARIOS_SCHEMA, scenarios=[item]))
        self.assertEqual(scenarios.listing(self.db)[0]["state"], "not-reached")
        self.assertNotIn(nid, runs.reached_nodes(old, self.g))
        self.assertEqual(runs.overlay(old, self.g)["nodes"][nid]["state"], "not-executed")
        self.assertEqual(plan.after_run([old], dict(old, runId="other"), self.g["graphVersion"],
                                        nid, snapshot=self.g)[1], "not-reached")
        self.refused("not-observed", checks.add, self.db, self.entry, nid, "trace", "test", PERSON, human=True)
        self.assertEqual(scenarios.get(self.db, item["id"]), item)

    def test_ai_context_cannot_assert_execution_of_a_shared_line(self):
        nid = next(n["id"] for n in self.g["nodes"] if n["kind"] == "step" and "e = 7" in n["code"])
        md = self.cli("context", "--select", nid, "--run", "trace")["markdown"]
        self.assertNotIn("executed 1 time", md)
        self.assertIn("only tested", md)

    def test_cached_legacy_pass_cannot_settle_a_plan_on_a_test_alone(self):
        nid = next(n["id"] for n in self.g["nodes"] if n["kind"] == "step" and "e = 7" in n["code"])
        for o in self.rec["observations"]:
            o.pop("unproven", None)
        self.db.save_run(self.rec)
        last = dict(status="pass", graphVersion=self.g["graphVersion"], contentDigest=runs.content_of(self.rec))
        item = dict(id="old", entry=self.entry, node={"id": nid})
        for module, key, read in ((checks, "checks", checks.for_entry), (rules, "rules", rules.listing)):
            with self.subTest(kind=key):
                result = dict(last, runId="trace") if module is checks else dict(last, runs=["trace", "trace"])
                saved = dict(item, lastRun=result)
                self.db.write_json(self.db.path(module.FILE), {"schema": "flowreview." + key + "/1", key: [saved]})
                self.assertEqual(read(self.db)[0]["state"], "not-comparable")
                self.assertEqual(module.get(self.db, "old"), saved)


class Records(Review):
    def test_two_snapshot_writers_do_not_make_one_entry_unknown(self):
        self.write({"other.py": "def run(): return 1"})
        script = """
import sys, time
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from flowreview.store import Store
from flowreview.analyzer import analyze
store, key = Store(sys.argv[2]), sys.argv[3]
snap = analyze(store.root, key)
read = store.index
def pause_after_read():
    old = read()
    Path(store.dir, key.split('::')[0] + '.ready').touch()
    for _ in range(100):
        if len(list(Path(store.dir).glob('*.ready'))) == 2:
            break
        time.sleep(.01)
    return old
store.index = pause_after_read
store.save_snapshot(snap)
"""
        item = self.keep()
        self.write({"one.py": "def run(): return 1"})
        keys = ("one.py::run", "other.py::run")
        writers = [subprocess.Popen([sys.executable, "-I", "-B", "-c", script, PYDIR, self.root, key],
                                    cwd=self._base, stderr=subprocess.PIPE) for key in keys]
        for proc in writers:
            _, err = proc.communicate(timeout=20)
            self.assertEqual(proc.returncode, 0, err)
        self.assertEqual(set(self.db.entries()), {ENTRY, *keys})
        self.assertEqual(scenarios.get(self.db, item["id"]), item)

    def test_unplanned_effect_uses_the_same_call_defaults_as_a_plan(self):
        a = dict(self.basis, call={"kwargs": {"z": 1, "a": 2}}, link={"graphVersion": "old"})
        b = dict(self.basis, link={"graphVersion": "new"})
        self.assertTrue(effect.pick([a, b], "old", "new")[2])

    def test_only_a_person_closes_a_request_even_when_creating_it(self):
        for status in ("resolved", "superseded"):
            with self.subTest(status=status):
                self.refused("human-required", reviews.add, self.db, ENTRY, "node", self.step,
                             "request", "proposed", "ai:fixture", status=status)

    def test_a_confirmation_cannot_be_transferred_by_an_assistant(self):
        rec = reviews.add(self.db, ENTRY, "node", self.step, "note", "confirmed here", PERSON,
                          status="confirmed", human=True)
        self.refused("human-required", reviews.relink, self.db, rec["id"], self.first, "ai:fixture")

    def test_missing_check_returns_the_same_error_envelope_as_a_missing_rule(self):
        result = self.invoke("--check", "unknown")
        self.assertEqual(result.returncode, 1)
        self.assertNotIn("Traceback", result.stderr)
        self.assertEqual(json.loads(result.stderr)["error"]["code"], "check-missing")

    def test_the_entry_and_run_id_are_part_of_a_replay(self):
        with self.subTest("entry"):
            other = self.handed_in("basis", entry={"key": "other.py::run"})
            self.refused("run-exists", runs.import_run, self.db, other, origin="import")
        with self.subTest("id"):
            self.db.write_json(self.db.run_path("basis"), dict(self.basis, runId="wrong"))
            self.recorder("--like", "basis", status=1)
            self.assertFalse(self.marker.exists())

    def test_matching_call_envelopes_and_different_named_inputs(self):
        a = dict(self.basis, call={"kwargs": {"z": 1, "a": 2}})
        self.assertEqual(plan.started_differently(a, self.basis), [])
        for left, right in (({"value": "one"}, {"value": "two"}),
                            ({"path": "a", "folder": True}, {"path": "b", "folder": True})):
            with self.subTest(left=left):
                self.assertTrue(plan.started_differently(dict(a, inputs={"x": left}), dict(a, inputs={"x": right})))

    def test_a_contradictory_saved_positive_is_stale(self):
        item = self.keep()
        item["mustReach"][0]["code"] = "other"
        self.by_hand([item])
        self.assertEqual(scenarios.listing(self.db)[0]["state"], "stale")

    def test_keep_does_not_create_an_immediately_damaged_scenario(self):
        idx = self.db.index()
        del idx["entries"][ENTRY]
        self.db.save_index(idx)
        self.refused("scenario-invalid", self.keep)

    def test_discussion_record_cannot_choose_a_destination_outside_the_store(self):
        self.refused("store-corrupt", self.db.save_discussion, {"id": "../../outside-review7"})

    def test_legacy_import_does_not_count_as_a_local_execution(self):
        imported = runs.import_run(self.db, self.handed_in(), origin="import")
        item = scenarios.add(self.db, imported["runId"], "import", PERSON, human=True, reach=[self.step])
        item["lastRun"] = scenarios.evaluate(item, imported, self.graph)
        item["lastRun"].pop("notKnown")
        self.by_hand([item])
        self.assertEqual(scenarios.listing(self.db)[0]["state"], "not-run")
        self.assertEqual(self.stored(), [item])
        self.launch(item)
        self.assertEqual(scenarios.listing(self.db)[0]["state"], "ok")

    def test_a_replacement_call_or_failure_cannot_supply_a_tick_on_accept(self):
        item = self.keep()
        self.write({"trial.py": SOURCE.replace("+ 1", "+ 2")})
        self.launch(item, status=5)
        edited, = self.stored()
        real = self.db.load_run(edited["lastRun"]["runId"])
        for change in (dict(call={"args": [1]}), dict(status="failed"), dict(madeFor={"kind": "check"})):
            with self.subTest(change=change):
                self.by_hand([edited])
                self.db.save_run(dict(real, **change))
                updated = scenarios.accept_step(self.db, item["id"], self.step, PERSON, human=True)
                self.assertNotIn(self.step, updated["lastRun"]["reached"])

    def test_two_whole_records_with_one_id_cannot_select_the_wrong_call(self):
        good = self.keep()
        self.by_hand([good, dict(good, title="other", call={"kwargs": {"x": 2}})])
        self.assertEqual(len(scenarios.damaged(self.db)), 2)
        self.refused("scenario-missing", scenarios.get, self.db, good["id"])
        self.assertEqual(self.invoke("--scenario", good["id"]).returncode, 1)
        self.assertFalse(self.marker.exists())

    def test_a_broken_input_or_result_does_not_get_a_ready_row(self):
        item = self.keep()
        for change in (dict(inputs={"foo": {"path": None}}), dict(inputs={"foo": {}}),
                       dict(inputs={"foo": {"path": "missing", "folder": "false"}}),
                       dict(mustReach=[dict(item["mustReach"][0], line=[]), item["mustReach"][1]]),
                       dict(lastRun=dict(item["lastRun"], changedInputs=[None])),
                       dict(lastRun=dict(item["lastRun"], code=[]))):
            with self.subTest(change=change):
                self.by_hand([dict(item, **change)])
                self.assertEqual(len(scenarios.damaged(self.db)), 1)

    def test_zero_or_invalid_counts_are_not_positive_evidence(self):
        for count in (0, -1, "0", None, True):
            with self.subTest(count=count):
                obs = {"node": self.step, "count": count}
                self.assertNotIn(self.step, runs.reached_nodes({"observations": [obs]}, self.graph))

    def test_drop_during_real_recording_is_not_undone(self):
        item = self.keep()
        self.write({"trial.py": SOURCE.replace("    return answer", """    import time
        Path('waiting').touch()
        for _ in range(200):
            if Path('go').exists():
                break
            time.sleep(.05)
        return answer""")})
        with subprocess.Popen([sys.executable, "-I", "-B", LAUNCHER, "--root", self.root,
                               "--scenario", item["id"]], cwd=self._base, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, encoding="utf-8") as proc:
            try:
                for _ in range(200):
                    if (self.folder / "waiting").exists() or proc.poll() is not None:
                        break
                    time.sleep(.05)
                self.assertTrue((self.folder / "waiting").exists())
                scenarios.drop_step(self.db, item["id"], self.step, PERSON, human=True)
            finally:
                (self.folder / "go").touch()
                out, err = proc.communicate(timeout=20)
        self.assertEqual(proc.returncode, 0, err)
        self.assertEqual(json.loads(err.splitlines()[-1])["scenario"]["reached"], [self.first])
        self.assertEqual(self.stored()[0]["lastRun"]["reached"], [self.first])

    def test_an_in_flight_run_id_is_reserved_before_the_entry_runs(self):
        self.write({"race.py": """
            import os, time
            from pathlib import Path
            def run():
                Path(str(os.getpid()) + '.start').touch()
                if not Path('first').exists():
                    Path('first').touch()
                    for _ in range(400):
                        if Path('go').exists():
                            break
                        time.sleep(.05)
                return os.getpid()
        """})
        args = ("--entry", "race.py::run", "--import", "--run-id", "same")
        root = Path(self.root)
        with subprocess.Popen([sys.executable, "-I", "-B", LAUNCHER, "--root", self.root, *args],
                              cwd=self._base, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as proc:
            try:
                for _ in range(200):
                    if (root / "first").exists() or proc.poll() is not None:
                        break
                    time.sleep(.05)
                self.assertTrue((root / "first").exists())
                other = self.invoke(*args)
                self.assertEqual(len(list(root.glob("*.start"))), 1)
                self.assertEqual(other.returncode, 1)
                self.assertEqual(json.loads(other.stderr)["error"]["code"], "run-exists")
                self.refused("run-exists", runs.import_run, self.db, self.handed_in("same"), origin="import")
            finally:
                (root / "go").touch()
                _, err = proc.communicate(timeout=20)
        self.assertEqual(proc.returncode, 0, err)
        self.assertEqual(self.db.load_run("same")["result"]["repr"], str(proc.pid))

    def test_reimport_cannot_change_a_local_runs_origin_or_reorder_its_arguments(self):
        copy = self.handed_in("basis")
        with self.subTest("same"):
            runs.import_run(self.db, copy, origin="import")
            self.assertEqual(self.db.load_run("basis")["origin"], "recorder")
        with self.subTest("other order"):
            copy["call"]["kwargs"] = {"a": 2, "z": 1}
            self.refused("run-exists", runs.import_run, self.db, copy, origin="import")

    def test_a_code_digest_cannot_link_a_run_to_another_entry(self):
        raw = self.handed_in(graphVersion=None, entry={"key": "trial.py::somebody_else"})
        self.assertEqual(runs.link(self.db, raw)["state"], "unlinked")

    def test_a_check_needs_the_right_entry_and_a_replayable_call(self):
        self.write({"other.py": "def run(): return 1"})
        other = "other.py::run"
        self.save(other)
        for key, call in ((other, self.basis["call"]), (ENTRY, {"argv": []}),
                          (ENTRY, {"unrepeatable": "tuple"})):
            with self.subTest(key=key, call=call):
                self.db.save_run(dict(self.basis, call=call))
                self.refused("check-invalid", checks.add, self.db, key, self.step, "basis", "test", PERSON, human=True)

    def test_like_refuses_a_misshapen_call_before_running(self):
        self.db.save_run(dict(self.basis, call={"args": "wrong"}))
        p = self.invoke("--like", "basis")
        self.assertFalse(self.marker.exists())
        self.assertEqual(p.returncode, 1)
        self.assertEqual(json.loads(p.stderr.splitlines()[-1])["error"]["code"], "run-invalid")

    def test_a_rule_keeps_outputs_across_a_failed_pair(self):
        rule = {"node": {"id": self.step}, "basis": {"outputs": ["answer"]},
                "lastRun": {"outputs": ["answer", "extra"]}, "expect": "same"}
        rule["lastRun"] = rules.evaluate(rule, dict(self.basis, status="failed"), self.basis, self.graph)
        self.assertEqual(rule["lastRun"]["status"], "error")
        again = rules.evaluate(rule, self.basis, self.basis, self.graph)
        self.assertEqual(again["status"], "not-comparable")

    def test_order_of_keyword_arguments_counts_for_rules_and_effects(self):
        other = dict(self.basis, runId="other", call={"args": [], "kwargs": {"a": 2, "z": 1}})
        self.db.save_run(other)
        with self.subTest("effect"):
            self.assertTrue(plan.started_differently(self.basis, other))
        with self.subTest("rule"):
            rule = rules.add(self.db, ENTRY, self.step, "basis", "other", "same", "order", PERSON, human=True)
            self.assertTrue(rule["differs"])

    def test_a_touched_named_file_with_same_digest_is_the_same_input_for_a_plan(self):
        import os
        data = self.folder / "data.txt"
        data.write_bytes(b"x" * 1100000)
        self.recorder("--entry", ENTRY, "--run-id", "large", "--import", "--cwd", str(self.folder),
                      "--input", "sample=data.txt")
        before = self.db.load_run("large")
        os.utime(data, (1234567890, 1234567890))
        self.recorder("--like", "large", "--run-id", "after")
        self.assertEqual(plan.started_differently(before, self.db.load_run("after")), [])

    def test_a_run_cannot_lose_a_word_input_or_reinterpret_it_as_a_path(self):
        self.recorder("--entry", ENTRY, "--run-id", "word", "--import", "--cwd", str(self.folder),
                      "--input", "mode=fast")
        item = scenarios.add(self.db, "word", "test", PERSON, human=True)
        self.write({"work/fast": "unrelated"})
        for option, value in (("--like", "word"), ("--scenario", item["id"])):
            with self.subTest(option=option):
                _, summary = self.recorder(option, value)
                self.assertEqual(self.db.load_run(summary["runId"])["inputs"], {"mode": {"value": "fast"}})

    def test_a_read_through_an_update_handle_is_watched_if_the_file_was_not_written(self):
        self.write({"trial.py": SOURCE.replace("data = Path('data.txt').read_text()",
                    "with open('data.txt', 'r+') as f:\n        data = f.read()")})
        self.recorder("--entry", ENTRY, "--run-id", "read", "--import", "--cwd", str(self.folder))
        item = scenarios.add(self.db, "read", "test", PERSON, human=True)
        self.write({"work/data.txt": "changed"})
        self.assertFalse(scenarios.readiness(self.db, item)["ready"])

    def test_a_broken_source_during_check_replay_invalidates_the_old_pass(self):
        check = checks.add(self.db, ENTRY, self.step, "basis", "answer", PERSON, human=True)
        self.recorder("--check", check["id"])
        self.assertEqual(checks.for_entry(self.db)[0]["state"], "pass")
        self.write({"trial.py": "def run(:\n"})
        self.recorder("--check", check["id"], status=1)
        self.assertEqual(checks.for_entry(self.db)[0]["state"], "stale")

    def test_bundle_reads_each_graph_and_the_runs_once_even_with_an_effect_and_plan(self):
        from unittest.mock import patch
        self.keep()
        req = reviews.add(self.db, ENTRY, "node", self.step, "request", "change", PERSON, human=True)
        plan.set_plan(self.db, req["id"], PERSON, human=True, before="basis")
        self.write({"trial.py": SOURCE.replace("+ 1", "+ 2")})
        self.recorder("--like", "basis", "--run-id", "later")
        with patch.object(self.db, "load_snapshot", wraps=self.db.load_snapshot) as graphs, \
                patch.object(self.db, "list_runs", wraps=self.db.list_runs) as records:
            view = query.bundle(self.db, ENTRY)
        self.assertTrue(view["requests"][req["id"]]["plan"]["settled"])
        self.assertEqual((graphs.call_count, records.call_count), (2, 1))
        self.write({"work/data.txt": "changed"})
        self.assertFalse(query.bundle(self.db, ENTRY)["scenarios"][0]["readiness"]["ready"])
