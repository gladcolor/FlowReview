"""Second pass over the scenario contract. Only the scratch entries here are run."""

import json
import os
import py_compile
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock

from helpers import ProjectCase, by_label, starts
from flowreview import checks, files, plan, query, recorder, reviews, rules, runs, scenarios, stages
from test_run_files import Kept
from test_scenarios import ENTRY, PERSON, SOURCE
from test_scenarios_review import FLOW, INHERIT, Review, Started, STAGED


class Again(Review):
    def test_putting_the_statement_back_restores_reach_without_keeping_it_again(self):
        item = self.keep()
        self.write({"trial.py": SOURCE.replace("+ 1", "+ 2")})
        self.launch(item, status=5)
        self.write({"trial.py": SOURCE})
        _, summary = self.launch(item, "--changed-inputs", "--run-id", "back")
        self.assertEqual(summary["scenario"]["reached"], [self.first, self.step])
        self.assertNotIn("changedInputs", self.db.load_run("back"))
        # Even an unused waiver leaves the plan waiting for a run as kept.
        self.assertEqual(scenarios.listing(self.db)[0]["state"], "waived")
        self.launch(item)
        self.assertEqual(scenarios.listing(self.db)[0]["state"], "ok")

    def test_two_recorders_keep_both_results_and_leave_the_damaged_record_alone(self):
        one = self.keep()
        two = scenarios.add(self.db, "basis", "Other", PERSON, human=True)
        damaged = {"id": one["id"], "title": "broken", "other": [None, 1]}
        self.by_hand([damaged, one, two])
        with ThreadPoolExecutor(2) as pool:
            jobs = [pool.submit(self.launch, item, "--run-id", rid) for item, rid in ((one, "one"), (two, "two"))]
            for job in jobs:
                job.result()
        bad, first, second = self.stored()
        self.assertEqual(bad, damaged)
        self.assertEqual([s["lastRun"]["runId"] for s in (first, second)], ["one", "two"])

    def test_a_damaged_answer_does_not_say_the_run_ended_well_or_cover_a_missing_step(self):
        good = self.keep()
        last = good["lastRun"]
        for damage in (dict(good, id=good["id"] + "\n"), dict(good, folders=None),
                       dict(good, lastRun=dict(last, status="cancelled")),
                       dict(good, lastRun=dict(last, reached=[self.first])),
                       dict(good, lastRun=dict(last, notReached=[self.step])),
                       dict(good, lastRun=dict(last, reached=[self.first, {}]))):
            with self.subTest(record=damage.get("id")):
                self.by_hand([damage, good])
                self.assertEqual(len(scenarios.damaged(self.db)), 1)
                self.assertEqual(len(scenarios.listing(self.db)), 1)

    def test_a_touched_large_input_is_left_to_the_thorough_look(self):
        data = self.folder / "data.txt"
        data.write_bytes(b"x" * (files.HASH_BYTES + 1))
        self.recorder("--entry", ENTRY, "--cwd", str(self.folder), "--input", "sample=data.txt",
                      "--import", "--run-id", "large")
        item = scenarios.add(self.db, "large", "Large", PERSON, human=True)
        info = data.stat()
        os.utime(data, ns=(info.st_atime_ns, info.st_mtime_ns + 2000000000))
        args = ("scenario", "show", item["id"])
        with self.subTest("quick"):
            self.assertEqual(self.cli(*args)["scenario"]["readiness"],
                             {"ready": True, "problems": [], "bySize": ["sample"]})
        self.assertEqual(self.cli(*args, "--thorough")["scenario"]["readiness"], {"ready": True, "problems": []})
        self.launch(item)
        data.write_bytes(b"y" * info.st_size)
        self.assertEqual(self.cli(*args, "--thorough")["scenario"]["readiness"]["problems"][0]["kind"],
                         "input-changed")
        self.launch(item, status=1)

    def test_the_last_results_say_how_many_code_files_were_left_out(self):
        run = self.db.load_run("basis")
        run["files"]["moreCode"] = 3
        self.db.save_run(run)
        item = self.keep()
        check = checks.add(self.db, ENTRY, self.step, "basis", "Answer", PERSON, human=True)
        rule = {"node": {"id": self.step}, "expect": "same"}
        other = dict(run, files={})
        for result in (item["lastRun"], checks.evaluate(check, run), rules.evaluate(rule, run, other),
                       rules.evaluate(rule, other, run)):
            with self.subTest(keys=list(result)):
                self.assertEqual(result.get("moreCode"), 3)
        self.assertIn("3 code files", scenarios.show(self.db, item["id"])["text"])


class During(Kept):
    def test_a_moved_run_says_so_in_the_output_file_as_well_as_in_the_store(self):
        path = self.db.path("cache", "copy.json")
        self.record("--scenario", self.keep()["id"], "--run-id", "during", "--out", path, mode="comment", status=5)
        copy = self.db.read_json(path)
        self.assertTrue(copy.get("sourceMoved"))
        self.assertTrue(runs.header(self.db.load_run("during")).get("sourceMoved"))

    def test_a_save_during_a_run_is_stale_even_before_the_next_analysis(self):
        item = self.keep()
        self.record("--scenario", item["id"], "--run-id", "during", mode="comment", status=5)
        run = self.db.load_run("during")
        with self.subTest("listing"):
            self.assertEqual(scenarios.listing(self.db)[0]["state"], "stale")
        self.assertEqual(plan.after_run([run], self.db.load_run("basis"), self.current(),
                                        self.step, self.content())[1], "stale")

    def test_a_late_save_does_not_replace_newer_text_under_the_same_graph_version(self):
        self.write({"flow.py": Path(self.root, "flow.py").read_text() + "# new comment\n"})
        newer = self.save("flow.py::run")
        self.assertEqual(newer["graphVersion"], self.graph["graphVersion"])
        self.db.save_snapshot(self.graph, current=False)
        self.assertEqual(self.db.current_snapshot("flow.py::run")["codeVersion"]["contentDigest"], self.content())


class Folders(Started, ProjectCase):
    def test_a_numbered_output_does_not_hide_a_waived_change_to_the_basis_folder(self):
        self.write({"job.py": """
            import os
            def run():
                names = os.listdir("data")
                open("data/out_%d" % len(names), "w").close()
                return len(names)
        """, "data/one": "1"})
        self.recorder("--entry", "job.py::run", "--import", "--run-id", "basis")
        db = self.store()
        item = scenarios.add(db, "basis", "Listing", PERSON, human=True)
        self.launch(item, "--run-id", "again")
        self.write({"data/two": "2"})
        self.launch(item, "--changed-inputs", "--run-id", "after")
        basis, again, after = (db.load_run(i) for i in ("basis", "again", "after"))
        self.assertEqual(plan.started_differently(basis, again), [])
        self.assertEqual(plan.after_run([after], basis, after["graphVersion"])[1], "other-input")
        self.assertEqual(plan.started_differently(after, basis)[0]["name"], "data")

    def test_a_run_on_a_larger_input_folder_cannot_settle_a_plan_for_the_original_call(self):
        self.write({"job.py": """
            import os
            def run():
                return len(os.listdir("data"))
        """, "data/one": "1"})
        self.recorder("--entry", "job.py::run", "--import", "--run-id", "basis")
        db = self.store()
        item = scenarios.add(db, "basis", "Listing", PERSON, human=True)
        self.write({"data/two": "2"})
        self.launch(item, "--changed-inputs", "--run-id", "after")
        after = db.load_run("after")
        self.assertEqual(plan.after_run([after], db.load_run("basis"), after["graphVersion"])[1], "other-input")
        # No waiver to give it away here. Only the two listings tell the calls apart.
        self.recorder("--like", "basis", "--run-id", "like")
        like = db.load_run("like")
        self.assertEqual(plan.after_run([like], db.load_run("basis"), like["graphVersion"])[1], "other-input")

    def test_a_name_added_by_someone_else_during_a_listing_is_not_an_output(self):
        watch = recorder.FileWatch()
        watch.start(self.root)
        try:
            os.listdir(self.root)
        finally:
            watch.stop()
        self.write({"other.txt": "outside the recording"})
        self.assertEqual(watch.summary(self.root)["listed"]["."]["wrote"], [])

    def test_each_run_can_add_an_output_without_hiding_a_new_input(self):
        self.write({"job.py": """
            import os
            from pathlib import Path

            def run():
                os.listdir(".")
                out = Path("out")
                out.mkdir(exist_ok=True)
                names = os.listdir(out)
                (out / ("%s.log" % len(names))).write_text("done")
        """})
        db = self.store()
        self.recorder("--entry", "job.py::run", "--import", "--run-id", "basis")
        item = scenarios.add(db, "basis", "Outputs", PERSON, human=True)
        self.assertIn(".", item["folders"])
        for _ in range(2):
            self.launch(item)
            self.assertTrue(scenarios.listing(db)[0]["readiness"]["ready"])
        self.assertFalse(Path(self.root, "__pycache__").exists())
        self.write({"out/external.txt": "new"})
        self.launch(item, status=1)
        self.launch(item, "--changed-inputs")
        self.assertEqual(scenarios.listing(db)[0]["readiness"]["problems"][0]["kind"], "folder-changed")
        Path(self.root, "out/external.txt").unlink()
        self.launch(item)

    def test_opening_for_append_without_writing_does_not_hide_a_folder_member(self):
        self.write({"data.txt": "kept"})
        watch = recorder.FileWatch()
        watch.start(self.root)
        try:
            os.listdir(self.root)
            with open(Path(self.root, "data.txt"), "a"):
                pass
        finally:
            watch.stop()
        self.assertEqual(watch.summary(self.root)["listed"]["."]["wrote"], [])

    def test_the_watch_does_not_list_a_folder_again_inside_its_hook(self):
        watch = recorder.FileWatch()
        calls = []
        real = os.listdir

        def counted(path):
            calls.append(path)
            return real(path)

        watch.start(self.root)
        try:
            with mock.patch.object(os, "listdir", counted):
                real(self.root)
        finally:
            watch.stop()
        self.assertEqual(len(calls), 1)

    def test_thousands_of_names_are_not_searched_one_list_at_a_time(self):
        class Names(list):
            def __contains__(self, name):
                raise AssertionError("a linear search per name")

        names = Names(str(i) for i in range(5000))
        watch = recorder.FileWatch()
        watch.listed["."] = (self.root, names)
        with mock.patch.object(os, "listdir", return_value=names):
            self.assertEqual(watch.summary(self.root)["listed"]["."]["names"], 5000)

    def test_a_name_that_is_not_text_can_be_listed_and_saved(self):
        # A byte returned by surrogateescape on Unix, or a lone UTF-16 surrogate on Windows.
        for name in ("\udcff", "\ud800"):
            with self.subTest(name=ascii(name)):
                state = recorder.folder_state(self.root, names=[name])
                self.assertEqual(state["names"], 1)
                db = self.store()
                db.write_json(db.path("names.json"), {"wrote": [name]})
                self.assertEqual(db.read_json(db.path("names.json"))["wrote"], [name])


class Staged(Started, ProjectCase):
    def setUp(self):
        super().setUp()
        self.entry = "staged.py::run"
        self.write({"staged.py": STAGED})
        self.db = self.store()
        for i in (1, 2):
            self.recorder("--entry", self.entry, "--call-json", json.dumps({"args": [i]}),
                          "--import", "--run-id", "r%d" % i)
        graph = self.db.current_snapshot(self.entry)
        first, last = starts(graph, "data = ["), starts(graph, "more = answer")
        stages.set_block(self.db, graph, first["block"],
                         [{"first": first["id"], "last": last["id"], "title": "Both"}], "ai:fixture")
        self.graph = self.db.current_snapshot(self.entry)
        self.stage = by_label(self.graph, "Both")["id"]

    def test_removing_a_stage_cannot_leave_a_current_tick_on_it(self):
        item = scenarios.add(self.db, "r1", "Stage", PERSON, human=True, reach=[self.stage])
        stages.set_block(self.db, self.graph, starts(self.graph, "data = [")["block"], [], "ai:fixture")
        listed = scenarios.show(self.db, item["id"])["scenario"]
        self.assertTrue(listed["mustReach"][0]["lost"])
        self.assertEqual(listed["state"], "stale")
        self.launch(item, status=5)
        self.assertEqual(scenarios.listing(self.db)[0]["state"], "not-known")

    def test_a_stage_with_another_statement_in_the_middle_is_not_the_step_kept(self):
        item = scenarios.add(self.db, "r1", "Stage", PERSON, human=True, reach=[self.stage])
        self.write({"staged.py": STAGED.replace("size + 1", "size + 2")})
        self.save(self.entry)
        self.assertEqual(by_label(self.db.current_snapshot(self.entry), "Both")["id"], self.stage)
        with self.subTest("before recording"):
            self.assertTrue(scenarios.listing(self.db)[0]["mustReach"][0].get("changed"))
        self.launch(item, status=5)
        self.write({"staged.py": STAGED})
        self.launch(item)

    def test_a_request_can_count_a_run_that_reached_a_stage(self):
        before, after = (self.db.load_run(r) for r in ("r1", "r2"))
        after["call"] = before["call"]
        version = self.graph["graphVersion"]
        with self.subTest("query"):
            self.assertEqual(query.observed_by_node([after], version, self.graph)[self.stage], ["r2"])
        self.assertIsNone(plan.after_run([after], before, version, self.stage, snapshot=self.graph)[1])
        self.assertIn(self.stage, [r["node"] for r in runs.compare(self.db, "r1", "r2")["nodes"]])

    def test_a_check_on_a_stage_sees_the_reach_but_has_no_values_to_compare(self):
        check = checks.add(self.db, self.entry, self.stage, "r1", "Both", PERSON, human=True)
        self.recorder("--check", check["id"], status=4)
        self.assertEqual(checks.get(self.db, check["id"])["lastRun"]["status"], "not-comparable")

    def test_a_rule_on_a_stage_sees_the_reach_but_has_no_values_to_compare(self):
        rule = rules.add(self.db, self.entry, self.stage, "r1", "r2", "same", "Both", PERSON, human=True)
        self.assertEqual(rule["lastRun"]["status"], "not-comparable")
        self.recorder("--rule", rule["id"], status=4)
        self.assertEqual(rules.get(self.db, rule["id"])["lastRun"]["status"], "not-comparable")


class Loaded(Started, ProjectCase):
    def test_a_plan_cannot_stay_settled_after_a_change_to_code_only_the_run_saw(self):
        self.write(INHERIT)
        db = self.store()
        self.recorder("--entry", FLOW, "--import", "--run-id", "basis")
        step = starts(db.current_snapshot(FLOW), "answer =")["id"]
        request = reviews.add(db, FLOW, "node", step, "request", "Change the answer", "ai:fixture")
        plan.set_plan(db, request["id"], PERSON, human=True, before="basis")
        self.write({"rf_flow.py": INHERIT["rf_flow.py"].replace("len(data) + 1", "len(data) + 2")})
        self.recorder("--like", "basis", "--run-id", "after")

        def standing():
            return query.bundle(db, FLOW)["requests"][request["id"]]["plan"]

        self.assertTrue(standing()["settled"])
        self.write({"rf_base.py": "class Base:\n    def limit(self):\n        return 100\n"})
        self.save(FLOW)
        self.assertFalse(standing()["settled"])
        self.assertEqual(standing()["items"][-1]["state"], "stale")

    def test_a_module_with_only_bytecode_is_watched_until_it_is_deleted(self):
        self.write({"job.py": """
            import importlib
            def run():
                return importlib.import_module("only_bytecode").VALUE
        """, "only_bytecode.py": "VALUE = 5"})
        src = Path(self.root, "only_bytecode.py")
        pyc = src.with_suffix(".pyc")
        py_compile.compile(str(src), cfile=str(pyc), doraise=True)
        src.unlink()
        self.recorder("--entry", "job.py::run", "--import", "--run-id", "basis")
        db = self.store()
        scenarios.add(db, "basis", "Bytecode", PERSON, human=True)
        self.assertEqual(scenarios.listing(db)[0]["state"], "ok")
        pyc.unlink()
        self.assertEqual(scenarios.listing(db)[0]["state"], "stale")

    def test_a_rule_checks_the_code_loaded_only_on_either_side_of_a_namespace_package(self):
        self.write({"job.py": """
            import importlib
            def run(side):
                module = importlib.import_module("ns." + side)
                answer = module.VALUE
                return answer
        """, "ns/left.py": "VALUE = 1", "ns/right.py": "VALUE = 1"})
        db, entry = self.store(), "job.py::run"
        for side in ("left", "right"):
            self.recorder("--entry", entry, "--import", "--run-id", side, "--call-json", json.dumps([side]))
        step = starts(db.current_snapshot(entry), "answer =")["id"]
        rule = rules.add(db, entry, step, "left", "right", "same", "Answer", PERSON, human=True)
        self.recorder("--rule", rule["id"])
        for side in ("left", "right"):
            self.assertEqual(rules.listing(db)[0]["state"], "pass")
            name = "ns/%s.py" % side
            self.write({name: "VALUE = 2"})
            self.assertEqual(rules.listing(db)[0]["state"], "stale")
            self.write({name: "VALUE = 1"})

    def test_a_hand_written_module_entry_does_not_make_listening_run_its_code(self):
        class Proxy:
            @property
            def __dict__(self):
                accessed.append(True)
                return {}

        accessed = []
        with mock.patch.dict(sys.modules, {"proxy_for_test": Proxy()}):
            recorder.FileWatch().stop()
        self.assertEqual(accessed, [])

    def test_a_kept_loop_comprehension_nested_body_else_and_finally_can_be_replayed(self):
        self.write({"job.py": """
            def run():
                def nested(i):
                    value = i + 1
                    return value
                result = [nested(i) for i in range(2)]
                for n in result:
                    try:
                        if n < 0:
                            break
                        else:
                            result_size = len(result)
                    finally:
                        answer = n
                return answer
        """})
        db = self.store()
        self.recorder("--entry", "job.py::run", "--import", "--run-id", "basis")
        graph = db.current_snapshot("job.py::run")
        ids = [starts(graph, prefix)["id"] for prefix in ("value =", "result =", "result_size =", "else", "finally")]
        item = scenarios.add(db, "basis", "Nested", PERSON, human=True, reach=ids)
        self.assertEqual(self.launch(item)[1]["scenario"]["reached"], ids)
        self.assertEqual(scenarios.listing(db)[0]["state"], "ok")
