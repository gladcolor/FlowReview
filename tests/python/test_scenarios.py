"""Saved ways to run an entry. Only the scratch projects here are executed."""

import json
import os
import subprocess
import sys
from pathlib import Path

from helpers import ProjectCase, REPO
from flowreview import plan, query, recorder, reviews, runs, scenarios
from flowreview.model import FlowReviewError

ENTRY = "trial.py::run"
LAUNCHER = str(Path(REPO, "python", "flowreview_record.py"))
PERSON = "human:fixture"
SOURCE = """\
from pathlib import Path
Path('marker').write_text('loaded')

def run(**options):
    data = Path('data.txt').read_text()
    limit = int(Path('limit.txt').read_text())
    if len(data) > limit:
        answer = len(data) + 1
        return answer, list(options)
    return None
"""


class Trial(ProjectCase):
    def setUp(self):
        super().setUp()
        self.db = self.store()
        self.folder = Path(self.root, "work")
        self.marker = self.folder / "marker"
        self.write({"trial.py": SOURCE, "work/data.txt": "abc", "work/limit.txt": "2"})
        self.addCleanup(sys.modules.pop, "trial", None)
        raw, self.graph = recorder.record(
            self.root, ENTRY, run_id="basis", cwd=str(self.folder), inputs={"sample": "data.txt"},
            call_kwargs={"z": 1, "a": 2}, config={"maxDepth": 1})
        self.assertEqual(raw["status"], "ok", raw.get("error"))
        self.marker.unlink()
        self.db.save_snapshot(self.graph)
        self.basis = runs.import_run(self.db, raw, origin="recorder")
        self.step = self.node("answer =")
        self.first = self.node("data =")

    def node(self, code):
        return next(n["id"] for n in self.graph["nodes"] if n["code"].startswith(code))

    def keep(self):
        return scenarios.add(self.db, "basis", "Trial", PERSON, human=True, reach=[self.first, self.step])

    def invoke(self, *args):
        return subprocess.run([sys.executable, "-I", "-B", LAUNCHER, "--root", self.root, *args],
                              cwd=self._base, capture_output=True, encoding="utf-8")


class Recipes(Trial):
    def test_person_fixture_saves_the_call_in_order_and_what_it_reached(self):
        # The payload stands for the extension after a person pressed Save.
        item = self.cli("--stdin", "scenario", "add", stdin={
            "run": "basis", "title": " Trial data ", "human": True, "author": PERSON,
            "reach": self.first + ", " + self.step})["scenario"]
        self.assertRegex(item["id"], r"^sc_[0-9a-f]{10}$")
        self.assertEqual(item["title"], "Trial data")
        self.assertEqual(item["entry"], ENTRY)
        self.assertEqual(item["cwd"], "work")
        self.assertEqual(item["inputs"], self.basis["inputs"])
        self.assertEqual(item["call"], self.basis["call"])
        self.assertEqual(set(item["reads"]), {"work/limit.txt", "work/data.txt"})
        self.assertEqual(item["reads"]["work/data.txt"], self.basis["files"]["state"]["work/data.txt"])
        self.assertEqual([s["id"] for s in item["mustReach"]], [self.first, self.step])
        self.assertEqual(item["mustReach"][1]["line"], 8)
        self.assertEqual(item["mustReach"][1]["file"], "trial.py")
        self.assertEqual(item["basis"], {"run": "basis", "by": PERSON, "at": item["createdAt"],
                                         "graphVersion": self.graph["graphVersion"]})
        last = item["lastRun"]
        self.assertEqual(last["reached"], [self.first, self.step])
        self.assertEqual(last["notReached"], [])
        self.assertEqual(last["status"], "ok")
        self.assertEqual(last["runId"], "basis")
        self.assertEqual(last["contentDigest"], self.graph["codeVersion"]["contentDigest"])
        saved = self.db.read_json(self.db.path("scenarios.json"))
        self.assertEqual(saved, {"schema": "flowreview.scenarios/1", "scenarios": [item]})
        self.assertEqual(list(saved["scenarios"][0]["call"]["kwargs"]), ["z", "a"])

    def test_add_refuses_an_assistant_and_a_missing_run(self):
        args = ("scenario", "add", "--title", "Trial", "--run", "basis")
        error = self.cli(*args, "--author", "ai:fixture", expect_ok=False)["error"]
        self.assertEqual(error["code"], "human-required")
        # The fixture represents a person choosing a run that has since gone.
        error = self.cli("--stdin", *args, stdin={"human": True, "author": PERSON, "run": "gone"},
                         expect_ok=False)["error"]
        self.assertEqual(error["code"], "run-missing")

    def test_bad_basis_title_and_unobserved_steps_are_refused(self):
        def refused(code, **options):
            payload = dict(run_id="basis", title="Trial", human=True, by=PERSON)
            payload.update(options)
            with self.assertRaises(FlowReviewError) as caught:
                scenarios.add(self.db, **payload)
            self.assertEqual(caught.exception.code, code)

        refused("human-required", by="ai:fixture")
        refused("human-required", human=1)
        refused("human-required", human=False)
        refused("scenario-invalid", title="  ")
        refused("scenario-invalid", reach=["unknown"])
        refused("scenario-invalid", reach=[self.node("return None")])
        for changes in ({"status": "failed"}, {"madeFor": {"kind": "check"}},
                        {"madeFor": {"kind": "rule"}}, {"call": None}, {"call": {"argv": []}},
                        {"call": {"unrepeatable": "a tuple"}}):
            self.db.save_run(dict(self.basis, **changes))
            refused("scenario-invalid")
        self.db.save_run(dict(self.basis, link={}))
        refused("run-unlinked")
        self.db.save_run(dict(self.basis, entry={"key": "other.py::run"}))
        refused("run-unlinked")
        self.assertFalse(Path(self.db.path("scenarios.json")).exists())

    def test_wrong_run_under_the_requested_id_cannot_be_kept_as_the_basis(self):
        self.db.write_json(self.db.run_path("basis"), dict(self.basis, runId="other"))
        with self.assertRaises(FlowReviewError) as caught:
            self.keep()
        self.assertEqual(caught.exception.code, "run-missing")

    def test_only_a_person_can_remove_and_the_run_stays(self):
        sid = self.keep()["id"]
        for by, human in (("ai:fixture", True), (PERSON, False), (PERSON, "true")):
            with self.assertRaises(FlowReviewError) as caught:
                scenarios.remove(self.db, sid, by, human=human)
            self.assertEqual(caught.exception.code, "human-required")
        self.assertEqual(scenarios.get(self.db, sid)["title"], "Trial")
        # The fixture represents the person confirming removal in the extension.
        self.assertEqual(self.cli("--stdin", "scenario", "remove", sid,
                                  stdin={"human": True, "author": PERSON})["removed"], sid)
        self.assertEqual(self.db.load_run("basis"), self.basis)
        for action in ("get", "remove", "note_result"):
            with self.assertRaises(FlowReviewError) as caught:
                if action == "remove":
                    scenarios.remove(self.db, sid, PERSON, human=True)
                elif action == "note_result":
                    scenarios.note_result(self.db, sid, self.basis)
                else:
                    scenarios.get(self.db, sid)
            self.assertEqual(caught.exception.code, "scenario-missing")

    def test_a_read_that_was_written_or_has_no_state_is_left_out(self):
        files = self.basis["files"]
        files["written"].append("work/limit.txt")
        files["read"].append("missing.txt")
        self.db.save_run(self.basis)
        item = scenarios.add(self.db, "basis", "No steps", PERSON, human=True)
        self.assertEqual(list(item["reads"]), ["work/data.txt"])
        self.assertEqual(scenarios.get(self.db, item["id"])["mustReach"], [])


class Readiness(Trial):
    def test_named_input_and_reads_use_their_own_paths_and_digests(self):
        item = self.keep()
        self.assertEqual(scenarios.readiness(self.db, item), {"ready": True, "problems": []})
        limit = self.folder / "limit.txt"
        old = limit.stat().st_mtime_ns
        os.utime(limit, ns=(old, old + 2000000000))
        self.assertTrue(scenarios.readiness(self.db, item)["ready"])
        self.write({"work/data.txt": "xyz", "work/limit.txt": "9"})
        os.utime(limit, ns=(old, old))
        result = scenarios.readiness(self.db, item)
        self.assertFalse(result["ready"])
        self.assertEqual({(p["kind"], p["name"]) for p in result["problems"]},
                         {("input-changed", "sample"), ("file-changed", "work/data.txt"),
                          ("file-changed", "work/limit.txt")})
        for problem in result["problems"]:
            self.assertIn("bytes", problem["was"])
            self.assertNotEqual(problem["was"], problem["now"])
        self.assertFalse(self.marker.exists())

    def test_without_a_digest_both_size_and_time_must_match(self):
        item = self.keep()
        state = item["reads"]["work/limit.txt"]
        state[2] = None
        self.assertTrue(scenarios.readiness(self.db, item)["ready"])
        for part in (0, 1):
            state[part] += 1
            problem, = scenarios.readiness(self.db, item)["problems"]
            self.assertEqual(problem["kind"], "file-changed")
            self.assertNotEqual(problem["was"], problem["now"])
            state[part] -= 1

    def test_missing_files_folder_and_entry_are_all_reported_without_running(self):
        item = self.keep()
        self.folder.rename(Path(self.root, "elsewhere"))
        Path(self.root, "trial.py").unlink()
        result = scenarios.readiness(self.db, item)
        self.assertEqual({p["kind"] for p in result["problems"]},
                         {"entry-missing", "cwd-missing", "input-missing", "file-missing"})
        self.assertFalse(result["ready"])
        self.assertFalse(self.folder.exists())

    def test_list_and_show_keep_results_apart_from_readiness(self):
        item = self.keep()
        self.write({"work/limit.txt": "6"})
        listed, = self.cli("scenario", "list", "--entry", ENTRY)["scenarios"]
        self.assertEqual(listed["state"], "ok")
        self.assertFalse(listed["readiness"]["ready"])
        shown = self.cli("scenario", "show", item["id"])
        self.assertEqual(shown["scenario"], listed)
        for word in ("Trial", "work", "sample", "data.txt", "limit.txt", "basis",
                     item["mustReach"][1]["label"], "reached", "z"):
            self.assertIn(word, shown["text"])
        self.assertFalse(self.marker.exists())
        self.assertEqual(self.cli("scenario", "show", "gone", expect_ok=False)["error"]["code"],
                         "scenario-missing")

    def test_lost_steps_failed_analysis_and_no_last_run(self):
        item = self.keep()
        self.write({"trial.py": "def run(**options):\n    return 0\n"})
        self.save(ENTRY)
        listed, = scenarios.listing(self.db)
        self.assertEqual(listed["state"], "stale")
        self.assertTrue(listed["mustReach"][1]["lost"])
        self.assertNotIn("lost", scenarios.get(self.db, item["id"])["mustReach"][1])
        self.write({"trial.py": SOURCE})
        self.save(ENTRY, {"maxDepth": 1})
        self.assertEqual(scenarios.listing(self.db)[0]["state"], "ok")
        self.write({"trial.py": "def run(:\n"})
        self.cli("analyze", "--entry", ENTRY, expect_ok=False)
        self.assertEqual(scenarios.listing(self.db)[0]["state"], "stale")
        scenarios.note_result(self.db, item["id"], None)
        self.assertEqual(scenarios.listing(self.db)[0]["state"], "not-run")


class Replay(Trial):
    def launch(self, item, *args, status=0):
        result = self.invoke("--scenario", item["id"], *args)
        self.assertEqual(result.returncode, status, result.stderr)
        return result.stdout, json.loads(result.stderr.splitlines()[-1])

    def test_replay_imports_the_same_call_folder_inputs_and_settings(self):
        item = self.keep()
        out, summary = self.launch(item, "--entry", ENTRY, "--run-id", "again")
        self.assertEqual(self.marker.read_text(), "loaded")
        run = self.db.load_run("again")
        self.assertEqual(run["scenario"], item["id"])
        self.assertEqual(run["origin"], "recorder")
        self.assertNotIn("madeFor", run)
        self.assertEqual(run["label"], "Trial")
        self.assertEqual(run["call"], self.basis["call"])
        self.assertEqual(run["result"]["repr"], "(4, ['z', 'a'])")
        self.assertEqual(run["cwd"], "work")
        self.assertEqual(run["inputs"], self.basis["inputs"])
        self.assertEqual(run["graphVersion"], self.basis["graphVersion"])
        self.assertEqual(summary["scenario"], {"id": item["id"], "reached": [self.first, self.step],
                                               "notReached": [], "notKnown": [], "changedInputs": []})
        self.assertEqual(out.splitlines(), ["REACHED      {label} ({file}:{line})".format(**step)
                                           for step in item["mustReach"]])
        saved = scenarios.get(self.db, item["id"])
        self.assertEqual(saved["lastRun"]["runId"], "again")
        self.assertEqual(saved["basis"]["run"], "basis")

    def test_changed_inputs_need_consent_and_the_recipe_stays_as_it_was(self):
        item = self.keep()
        self.write({"work/data.txt": "abcdef"})
        problems = scenarios.readiness(self.db, item)["problems"]
        _, refused = self.launch(item, status=1)
        self.assertEqual(refused["error"]["code"], "scenario-not-ready")
        self.assertEqual(refused["error"]["problems"], problems)
        self.assertFalse(self.marker.exists())
        self.assertEqual(scenarios.get(self.db, item["id"]), item)
        _, summary = self.launch(item, "--changed-inputs", "--label", "New sample")
        self.assertEqual(summary["scenario"]["changedInputs"], problems)
        run = self.db.load_run(summary["runId"])
        self.assertEqual(run["label"], "New sample")
        self.assertEqual(run["inputs"]["sample"]["bytes"], 6)
        self.assertEqual(scenarios.get(self.db, item["id"])["inputs"]["sample"]["bytes"], 3)

    def test_changed_inputs_never_waives_missing_files(self):
        item = self.keep()
        self.write({"work/data.txt": "other"})
        (self.folder / "limit.txt").unlink()
        _, summary = self.launch(item, "--changed-inputs", status=1)
        self.assertEqual(summary["error"]["code"], "scenario-not-ready")
        self.assertIn("file-missing", [p["kind"] for p in summary["error"]["problems"]])
        self.assertFalse(self.marker.exists())

    def test_changed_read_can_leave_a_step_unreached(self):
        item = self.keep()
        self.write({"work/limit.txt": "8"})
        _, refused = self.launch(item, status=1)
        self.assertEqual(refused["error"]["problems"][0]["kind"], "file-changed")
        self.assertFalse(self.marker.exists())
        out, summary = self.launch(item, "--changed-inputs", status=4)
        self.assertIn("NOT REACHED  " + item["mustReach"][1]["label"], out)
        self.assertEqual(summary["scenario"]["reached"], [self.first])
        self.assertEqual(summary["scenario"]["notReached"], [self.step])
        listed, = scenarios.listing(self.db)
        # a run on files that were not as kept is said to be that, whatever it reached
        self.assertEqual(listed["state"], "other-files")
        self.assertEqual(listed["lastRun"]["notReached"], [self.step])
        self.assertEqual(listed["lastRun"]["status"], "ok")
        self.assertIn("not reached", scenarios.text(listed))

    def test_failure_takes_precedence_over_a_missed_step(self):
        item = self.keep()
        self.write({"trial.py": SOURCE.replace("    if len", "    raise ValueError('bad')\n    if len")})
        out, summary = self.launch(item, status=3)
        self.assertIn("NOT REACHED", out)
        self.assertEqual(summary["status"], "failed")
        listed, = scenarios.listing(self.db)
        self.assertEqual(listed["state"], "failed")
        self.assertEqual(listed["lastRun"]["error"], "ValueError: bad")
        self.assertIn("ValueError: bad", scenarios.text(listed))

    def test_an_edit_even_on_the_same_graph_needs_another_run(self):
        item = self.keep()
        self.write({"trial.py": SOURCE + "# edited\n"})
        snap = self.save(ENTRY, {"maxDepth": 1})
        self.assertEqual(snap["graphVersion"], self.graph["graphVersion"])
        self.assertEqual(scenarios.listing(self.db)[0]["state"], "stale")
        self.launch(item)
        self.assertEqual(scenarios.listing(self.db)[0]["state"], "ok")

    def test_no_overrides_or_reused_run_id_can_start_the_entry(self):
        item = self.keep()
        for args in (("--entry", "other.py"), ("--call-json", "@missing"), ("--input", "sample=x"),
                     ("--cwd", "."), ("--", "another"), ("--made-for", "check:x")):
            with self.subTest(args=args):
                _, summary = self.launch(item, *args, status=1)
                self.assertEqual(summary["error"]["code"], "usage")
        _, summary = self.launch(item, "--run-id", "basis", status=1)
        self.assertEqual(summary["error"]["code"], "run-exists")
        for option in ("--check", "--rule", "--like"):
            proc = self.invoke("--scenario", item["id"], option, "basis")
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn("not allowed", proc.stderr)
        self.assertFalse(self.marker.exists())

    def test_a_script_keeps_its_words_and_needs_no_steps(self):
        self.write({"words.py": "import sys\nprint(sys.argv[1:])\n"})
        basis = self.invoke("--entry", "words.py", "--import", "--run-id", "script",
                            "--call-json", json.dumps({"argv": ["two words", "--", "tail"]}))
        self.assertEqual(basis.returncode, 0, basis.stderr)
        item = scenarios.add(self.db, "script", "Words", PERSON, human=True)
        self.assertIsNone(item["cwd"])
        out, summary = self.launch(item)
        self.assertEqual(out.strip(), "['two words', '--', 'tail']")
        self.assertEqual(summary["scenario"]["reached"], [])
        self.assertEqual(self.db.load_run(summary["runId"])["call"], {"argv": ["two words", "--", "tail"]})

    def test_scenario_run_in_the_bundle_settles_the_after_item(self):
        item = self.keep()
        request = reviews.add(self.db, ENTRY, "node", self.step, "request", "Change the answer", "ai:fixture")
        plan.set_plan(self.db, request["id"], PERSON, human=True, before="basis")
        self.write({"trial.py": SOURCE.replace("+ 1", "+ 2")})
        # the step it is kept to reach is the statement that was changed: the run cannot say
        # for it (status 5), and it is a run after the change all the same
        self.launch(item, "--run-id", "after", status=5)
        bundle = query.bundle(self.db, ENTRY)
        found = bundle["requests"][request["id"]]["plan"]
        after = next(i for i in found["items"] if i["kind"] == "after")
        self.assertTrue(after["ok"], after)
        self.assertEqual(after["run"], "after")
        self.assertTrue(found["settled"])
        self.assertEqual({r["runId"]: r["scenario"] for r in bundle["runs"]},
                         {"after": item["id"], "basis": None})
        self.assertEqual(bundle["scenarios"][0]["lastRun"]["runId"], "after")

    def test_bundle_and_request_show_only_ways_to_run_their_own_entry(self):
        item = self.keep()
        self.write({"another.py": "x = 1\n", "work/limit.txt": "7"})
        raw, graph = recorder.record(self.root, "another.py")
        self.db.save_snapshot(graph)
        runs.import_run(self.db, raw)
        scenarios.add(self.db, raw["runId"], "Other trial", PERSON, human=True)
        req = reviews.add(self.db, ENTRY, "node", self.step, "request", "Change the answer", "ai:fixture")
        shown = self.cli("request", "show", req["id"])
        self.assertEqual(len(self.cli("scenario", "list")["scenarios"]), 2)
        listed, = query.bundle(self.db, ENTRY)["scenarios"]
        self.assertEqual(listed["id"], item["id"])
        self.assertEqual(shown["scenarios"], [listed])
        for phrase in ("## Ways to run this flow that a person kept", item["id"], "Trial",
                       '"z":1', item["mustReach"][1]["label"], "basis", "reached", "limit.txt"):
            self.assertIn(phrase, shown["text"])
        self.assertNotIn("Other trial", shown["text"])
        self.assertNotIn("--scenario", shown["text"])
        self.assertFalse(self.marker.exists())

    def test_combined_request_lists_a_shared_scenario_once(self):
        item = self.keep()
        ids = [reviews.add(self.db, ENTRY, "node", node, "request", "Change this", "ai:fixture")["id"]
               for node in (self.first, self.step)]
        shown = self.cli("request", "show", ",".join(ids))
        self.assertEqual([s["id"] for s in shown["scenarios"]], [item["id"]])

    def test_non_ascii_step_locations_survive_a_redirected_terminal(self):
        self.write({"测量.py": "temperature = 2\n"})
        raw, snap = recorder.record(self.root, "测量.py")
        self.db.save_snapshot(snap)
        runs.import_run(self.db, raw)
        step = next(n["id"] for n in snap["nodes"] if n["code"].startswith("temperature =") and n["kind"] != "entry")
        item = scenarios.add(self.db, raw["runId"], "Sample", PERSON, human=True, reach=[step])
        out, _ = self.launch(item)
        self.assertIn("(测量.py:1)", out)

    def test_replay_that_cannot_analyze_the_entry_leaves_the_previous_result_stale(self):
        item = self.keep()
        self.write({"trial.py": "def run(:\n"})
        self.launch(item, status=1)
        listed, = scenarios.listing(self.db)
        self.assertEqual(listed["lastRun"]["runId"], "basis")
        self.assertEqual(listed["state"], "stale")
        self.assertFalse(self.marker.exists())
