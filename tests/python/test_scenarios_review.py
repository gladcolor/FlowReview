"""Scenarios, after a review of them (2026-12-12): a scenario says only what its record shows.

What the review found had one thing in common: a scenario said more than the record of its
run supported. A kept step whose statement was renamed read "not reached", one whose id
another statement had taken read "reached", a file that appeared or a folder that grew was
not seen, code outside the graph could change and the tick stayed, and a damaged record in
scenarios.json ended every listing. These are the cases, each as the reviewers ran it.
Only the scratch projects here are executed.
"""

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

from helpers import REPO, ProjectCase, by_label, starts
from flowreview import checks, files, plan, query, recorder, reviews, rules, runs, scenarios, stages
from flowreview.model import FlowReviewError
from test_scenarios import ENTRY, PERSON, SOURCE, Trial

LAUNCHER = str(Path(REPO, "python", "flowreview_record.py"))
BOOKKEEPING = ("link", "importedAt", "importedFrom", "importSummary", "origin", "recordDigest")


class Started:
    """The recorder as a person starts it: (what it printed, the summary on its last line)."""

    def recorder(self, *args, status=0):
        proc = subprocess.run([sys.executable, "-I", "-B", LAUNCHER, "--root", self.root, *args],
                              cwd=self._base, capture_output=True, encoding="utf-8")
        self.assertEqual(proc.returncode, status, proc.stderr)
        return proc.stdout, json.loads(proc.stderr.splitlines()[-1])

    def launch(self, item, *args, status=0):
        return self.recorder("--scenario", item["id"], *args, status=status)

    def refused(self, code, call, *args, **kwargs):
        with self.assertRaises(FlowReviewError) as caught:
            call(*args, **kwargs)
        self.assertEqual(caught.exception.code, code)
        return caught.exception


class Review(Started, Trial):
    def handed_in(self, run_id="handed", **changes):
        """A copy of the basis record as somebody would hand it in from a file."""
        record = json.loads(json.dumps({k: v for k, v in self.basis.items() if k not in BOOKKEEPING}))
        record.update(changes, runId=run_id)
        return record

    def stored(self):
        return self.db.read_json(self.db.path("scenarios.json"))["scenarios"]

    def by_hand(self, records):
        """scenarios.json as a hand, a merge or another tool leaves it."""
        with open(self.db.path("scenarios.json"), "w", encoding="utf-8") as f:
            json.dump({"schema": "flowreview.scenarios/1", "scenarios": records}, f)


# -- S8: scenarios.json is read with care ------------------------------------------------

class Damaged(Review):
    def test_a_record_that_is_not_whole_is_left_where_it_is_and_the_others_work(self):
        good = self.keep()
        held = [{"title": "no id"}, good, {"id": "sc_bad", "title": "half"}, "a word",
                dict(good, id="sc_0123456789", reads={"../outside.txt": [1, 2, None]})]
        self.by_hand(held)
        listed = self.cli("scenario", "list")
        self.assertEqual([s["id"] for s in listed["scenarios"]], [good["id"]])
        said = listed["scenariosDamaged"]
        self.assertEqual([(d["index"], d["id"]) for d in said],
                         [(0, None), (2, "sc_bad"), (3, None), (4, "sc_0123456789")])
        for item in said:
            self.assertEqual(sorted(item), ["id", "index", "problem"])
            self.assertTrue(item["problem"].strip())
        self.assertIn("../outside.txt", said[3]["problem"])
        bundle = self.cli("bundle", "--entry", ENTRY)["bundle"]
        self.assertEqual([s["id"] for s in bundle["scenarios"]], [good["id"]])
        self.assertEqual(bundle["scenariosDamaged"], said)
        # the good one is shown, and one that is damaged is not there to be asked for
        self.assertEqual(self.cli("scenario", "show", good["id"])["scenario"]["id"], good["id"])
        for sid in ("sc_bad", "sc_0123456789"):
            self.assertEqual(self.cli("scenario", "show", sid, expect_ok=False)["error"]["code"], "scenario-missing")
            error = self.cli("--stdin", "scenario", "remove", sid, stdin={"human": True, "author": PERSON},
                             expect_ok=False)["error"]
            self.assertEqual(error["code"], "scenario-missing")
        # the recorder runs the good one behind a record with no id, and refuses a damaged one
        self.launch(good, "--run-id", "again")
        self.assertEqual(scenarios.get(self.db, good["id"])["lastRun"]["runId"], "again")
        proc = self.invoke("--scenario", "sc_0123456789")
        self.assertEqual(proc.returncode, 1)
        self.assertNotIn("Traceback", proc.stderr)
        self.assertEqual(json.loads(proc.stderr.splitlines()[-1])["error"]["code"], "scenario-missing")
        # what was written kept every damaged record as it was, in its place
        now = self.stored()
        self.assertEqual([now[i] for i in (0, 2, 3, 4)], [held[i] for i in (0, 2, 3, 4)])
        # one more is kept and the good one removed: the damaged ones stay
        more = scenarios.add(self.db, "again", "Once more", PERSON, human=True)
        self.cli("--stdin", "scenario", "remove", good["id"], stdin={"human": True, "author": PERSON})
        self.assertEqual(self.stored(), [held[i] for i in (0, 2, 3, 4)] + [scenarios.get(self.db, more["id"])])

    def test_what_a_hand_can_write_into_the_file_is_left_out_with_a_sentence_and_never_an_internal_error(self):
        good = self.keep()

        def without(key):
            return {k: v for k, v in good.items() if k != key}

        step = good["mustReach"][0]
        cases = {
            "not an object": 5,
            "a list": [good],
            "an id that carries an option": dict(good, id="sc_840d761523 --changed-inputs"),
            "an id that carries a command": dict(good, id="sc_x; echo PWNED > pwned.txt"),
            "an id in capitals": dict(good, id="sc_0123456ABC"),
            "an id that is a number": dict(good, id=7),
            "no id": without("id"),
            "no title": dict(good, title=None),
            "an entry that is a list": dict(good, entry=["trial.py"]),
            "no entry": without("entry"),
            "a call that is text": dict(good, call="run()"),
            "no call": without("call"),
            # the recorder makes the call as it stands: one it cannot make is not one that was kept
            "a call whose arguments are a number": dict(good, call={"args": 5}),
            "a call whose arguments are text": dict(good, call={"args": "abc"}),
            "a call whose keyword arguments are a list": dict(good, call={"kwargs": [1]}),
            "a call with the words of a script, for a function": dict(good, call={"argv": ["x"]}),
            "a call that says it cannot be made again": dict(good, call={"unrepeatable": True}),
            "inputs that are a list": dict(good, inputs=[]),
            "an input whose path is a number": dict(good, inputs={"sample": {"path": 5}}),
            "no reads": without("reads"),
            "reads that are a list": dict(good, reads=[]),
            "a read above the project": dict(good, reads={"../x.txt": None}),
            "a read that climbs out": dict(good, reads={"work/../../x.txt": None}),
            "a read on a drive": dict(good, reads={"C:/x.txt": None}),
            "a read from the root": dict(good, reads={"/x.txt": None}),
            "a read from a share": dict(good, reads={"\\\\server\\share\\x.txt": None}),
            "a read with no name": dict(good, reads={"": None}),
            "a state of two parts": dict(good, reads={"work/data.txt": [1, 2]}),
            "a state of four parts": dict(good, reads={"work/data.txt": [1, 2, None, 4]}),
            "a state that is text": dict(good, reads={"work/data.txt": "abc"}),
            "a size that is text": dict(good, reads={"work/data.txt": ["1", 2, None]}),
            "a digest that is a number": dict(good, reads={"work/data.txt": [1, 2, 5]}),
            "steps that are an object": dict(good, mustReach={}),
            "a step that is a number": dict(good, mustReach=[5]),
            "a step with no label": dict(good, mustReach=[{k: v for k, v in step.items() if k != "label"}]),
            "a step with no line": dict(good, mustReach=[{k: v for k, v in step.items() if k != "line"}]),
            "a step whose id is a number": dict(good, mustReach=[dict(step, id=3)]),
            "folders that are a list": dict(good, folders=[]),
            "a folder above the project": dict(good, folders={"../up": {"names": 1, "digest": "0" * 16, "wrote": []}}),
            "a folder that is a number": dict(good, folders={"work": 5}),
            "a folder with no digest": dict(good, folders={"work": {"names": 2, "wrote": []}}),
            "a folder that wrote a number": dict(good, folders={"work": {"names": 2, "digest": "0" * 16, "wrote": [1]}}),
            "a folder to start in that is a number": dict(good, cwd=5),
            "a last run that is a word": dict(good, lastRun="yes"),
            "a last run with no lists": dict(good, lastRun={"runId": "basis", "status": "ok"}),
            "a last run whose status is a number": dict(good, lastRun=dict(good["lastRun"], status=0)),
        }
        for name, record in cases.items():
            with self.subTest(name):
                self.by_hand([record])
                self.assertEqual(scenarios.listing(self.db), [])
                found, = scenarios.damaged(self.db)
                self.assertEqual(found["index"], 0)
                self.assertTrue(found["problem"].strip())
                self.assertEqual(query.bundle(self.db, ENTRY)["scenarios"], [])
                self.refused("scenario-missing", scenarios.get, self.db, good["id"])
        # and all of them at once, beside one that is whole, as the commands answer
        self.by_hand(list(cases.values()) + [good])
        listed = self.cli("scenario", "list", "--entry", ENTRY)
        self.assertEqual([s["id"] for s in listed["scenarios"]], [good["id"]])
        self.assertEqual([d["index"] for d in listed["scenariosDamaged"]], list(range(len(cases))))
        self.assertEqual(len(self.cli("bundle", "--entry", ENTRY)["bundle"]["scenariosDamaged"]), len(cases))
        request = reviews.add(self.db, ENTRY, "node", self.step, "request", "Change the answer", "ai:fixture")
        self.assertEqual([s["id"] for s in self.cli("request", "show", request["id"])["scenarios"]], [good["id"]])
        self.assertFalse(self.marker.exists())

    def test_a_store_whose_records_are_whole_says_so(self):
        self.assertEqual(self.cli("scenario", "list"), {"ok": True, "scenarios": [], "scenariosDamaged": []})
        good = self.keep()
        self.assertEqual(self.cli("scenario", "list")["scenariosDamaged"], [])
        self.assertNotIn("scenariosDamaged", query.bundle(self.db, ENTRY))
        # a record kept before steps had their code, with a file it looked for in vain, is whole
        old = dict(good, id="sc_00000000aa", reads={"work/data.txt": good["reads"]["work/data.txt"], "work/none.txt": None},
                   mustReach=[{k: v for k, v in s.items() if k != "code"} for s in good["mustReach"]], lastRun=None)
        for key in ("folders", "cwd"):
            old.pop(key, None)
        self.by_hand([good, old])
        self.assertEqual(scenarios.damaged(self.db), [])
        self.assertEqual([s["id"] for s in scenarios.listing(self.db)], [good["id"], "sc_00000000aa"])

    def test_a_handed_in_record_is_kept_with_only_what_is_inside_the_project_and_well_formed(self):
        opened = self.handed_in()["files"]
        opened["read"] += ["../../outside.txt", "C:/Windows/win.ini", "work/odd.txt"]
        opened["state"].update({"../../outside.txt": [1, 2, None], "C:/Windows/win.ini": [1, 2, None],
                                "work/odd.txt": [1, 2]})
        opened["absent"] = ["../gone.txt", "work/none.txt"]
        opened["listed"] = {"../up": {"names": 1, "digest": "0" * 16, "wrote": []}, "work": {"names": "many"},
                            "work/in": {"names": 1, "digest": "1" * 16, "wrote": ["out.log"]}}
        runs.import_run(self.db, self.handed_in(files=opened), origin="import")
        item = scenarios.add(self.db, "handed", "Handed in", PERSON, human=True, reach=[self.step])
        self.assertEqual(sorted(item["reads"]), ["work/data.txt", "work/limit.txt", "work/none.txt"])
        self.assertIsNone(item["reads"]["work/none.txt"])
        self.assertEqual(item["folders"], {"work/in": {"names": 1, "digest": "1" * 16, "wrote": ["out.log"]}})
        # and what it names and cannot be watched is counted, not passed over
        self.assertEqual((item["unwatched"], item["unwatchedFolders"]), (4, 2))
        self.assertEqual(scenarios.damaged(self.db), [])
        self.assertEqual(self.cli("bundle", "--entry", ENTRY)["bundle"]["scenarios"][0]["id"], item["id"])

    def test_a_run_that_cannot_be_kept_whole_is_refused_and_nothing_is_written(self):
        runs.import_run(self.db, self.handed_in(inputs={"sample": {"path": 5}}), origin="import")
        error = self.refused("scenario-invalid", scenarios.add, self.db, "handed", "Handed in", PERSON, human=True)
        self.assertIn("handed", error.message)
        self.assertFalse(Path(self.db.path("scenarios.json")).exists())


# -- S1, S2, S6: three answers for a kept step ---------------------------------------------

class Answers(Review):
    def test_a_step_whose_statement_was_renamed_is_not_known_and_that_is_not_a_miss(self):
        item = self.keep()
        first, kept = item["mustReach"]
        self.write({"trial.py": SOURCE.replace("answer", "result")})
        out, summary = self.launch(item, status=5)
        self.assertEqual(out.splitlines(), [
            "REACHED      %s (trial.py:5)" % first["label"],
            "NOT KNOWN    %s (trial.py:8): this step is not in the graph of this run" % kept["label"]])
        gone = [{"id": self.step, "why": "gone"}]
        self.assertEqual(summary["scenario"], {"id": item["id"], "reached": [self.first], "notReached": [],
                                               "notKnown": gone, "changedInputs": []})
        listed, = scenarios.listing(self.db)
        self.assertEqual(listed["state"], "not-known")
        self.assertEqual((listed["lastRun"]["reached"], listed["lastRun"]["notReached"], listed["lastRun"]["notKnown"]),
                         ([self.first], [], gone))
        self.assertTrue(listed["mustReach"][1]["lost"])
        self.assertNotIn("lost", listed["mustReach"][0])
        text = scenarios.text(listed)
        self.assertIn("Must reach `%s` (trial.py:8). Not known: this step is not in the graph of that run. "
                      "This step is no longer in the graph." % kept["label"], text)
        self.assertIn("Must reach `%s` (trial.py:5). The last run reached it." % first["label"], text)
        self.assertNotIn("It was not reached", text)

    def test_a_condition_that_gained_a_name_does_not_make_the_step_under_it_a_miss(self):
        item = self.keep()
        self.write({"trial.py": SOURCE.replace("len(data) > limit", "len(data) > limit + min(0, 0)")})
        out, summary = self.launch(item, status=5)
        self.assertNotIn("NOT REACHED", out)
        self.assertEqual(summary["scenario"]["notKnown"], [{"id": self.step, "why": "gone"}])

    def test_a_step_missed_goes_before_one_that_cannot_be_judged(self):
        item = self.keep()
        # the first step reads otherwise under the same id, and the second is there as it was and not entered
        self.write({"trial.py": SOURCE.replace("Path('data.txt').read_text()", "Path('data.txt').read_text().strip()")
                    .replace("int(Path('limit.txt').read_text())", "int(Path('limit.txt').read_text()) + 5")})
        out, summary = self.launch(item, status=4)
        first, kept = item["mustReach"]
        now = next(n for n in self.db.current_snapshot(ENTRY)["nodes"] if n["id"] == self.first)
        self.assertEqual(out.splitlines(), [
            "NOT KNOWN    %s (trial.py:5): the statement there is now `%s` (trial.py:5), which the run reached"
            % (first["label"], now["label"]),
            "NOT REACHED  %s (trial.py:8)" % kept["label"]])
        self.assertEqual(summary["scenario"]["notReached"], [self.step])
        self.assertEqual(summary["scenario"]["notKnown"], [{"id": self.first, "why": "changed", "label": now["label"],
                                                            "file": "trial.py", "line": 5, "reached": True}])
        listed, = scenarios.listing(self.db)
        self.assertEqual(listed["state"], "not-reached")

    def test_a_step_that_moved_is_printed_where_the_run_found_it(self):
        item = self.keep()
        self.write({"trial.py": "# one\n# two\n# three\n" + SOURCE})
        out, summary = self.launch(item)
        self.assertEqual(out.splitlines(), ["REACHED      %s (trial.py:8)" % item["mustReach"][0]["label"],
                                            "REACHED      %s (trial.py:11)" % item["mustReach"][1]["label"]])
        self.assertEqual(summary["scenario"]["notKnown"], [])
        self.assertEqual(scenarios.listing(self.db)[0]["state"], "ok")

    def test_the_last_run_is_dated_when_it_ran_and_names_what_it_could_not_judge(self):
        item = self.keep()
        last = item["lastRun"]
        self.assertEqual(last["at"], self.basis["startedAt"])
        self.assertEqual(last["notKnown"], [])
        self.assertNotIn("changedInputs", last)
        self.assertNotIn("code", last)
        self.assertEqual([s["code"] for s in item["mustReach"]],
                         [next(n for n in self.graph["nodes"] if n["id"] == s["id"])["digest"]["code"]
                          for s in item["mustReach"]])
        self.launch(item, "--run-id", "again")
        self.assertEqual(scenarios.get(self.db, item["id"])["lastRun"]["at"], self.db.load_run("again")["startedAt"])

    def test_the_states_come_in_one_order(self):
        item = self.keep()
        base = dict(item["lastRun"], reached=[], notReached=[], notKnown=[])
        problem = [{"kind": "file-changed", "name": "work/data.txt", "was": "3 bytes", "now": "6 bytes"}]
        missed, unknown = [self.step], [{"id": self.first, "why": "gone"}]
        # The basis reached both steps. Give the miss its own supporting record.
        self.db.save_run(dict(self.basis, runId="miss", observations=[
            o for o in self.basis["observations"] if o["node"] != self.step]))
        for last, state in ((None, "not-run"),
                            (dict(base, graphVersion="g_other", status="failed", changedInputs=problem), "stale"),
                            (dict(base, status="failed", changedInputs=problem, notReached=missed), "failed"),
                            (dict(base, changedInputs=problem, notReached=missed, notKnown=unknown), "other-files"),
                            (dict(base, runId="miss", notReached=missed, notKnown=unknown), "not-reached"),
                            (dict(base, notKnown=unknown), "not-known"),
                            (base, "ok")):
            with self.subTest(state):
                # Even when another state takes precedence, every step has an answer.
                if last is not None:
                    unknown_ids = [u["id"] for u in last.get("notKnown", [])]
                    last["reached"] = [i for i in (self.first, self.step)
                                       if i not in last["notReached"] and i not in unknown_ids]
                scenarios.note_result(self.db, item["id"], last)
                self.assertEqual(scenarios.listing(self.db)[0]["state"], state)
        # a last run noted before there was a third answer reads as it did
        old = {k: v for k, v in base.items() if k != "notKnown"}
        scenarios.note_result(self.db, item["id"], dict(old, reached=[self.first, self.step]))
        listed, = scenarios.listing(self.db)
        self.assertEqual(listed["state"], "ok")
        self.assertIn("The last run reached it.", scenarios.text(listed))


ORD = """\
def load():
    return [3, 1, 2]


def clean(x):
    return sorted(x)


def other(x):
    return x[::-1]


def run(stop=False):
    x = load()
    if stop:
        return x
    x = clean(x)
    x = other(x)
    return x
"""
DELETED = ORD.replace("    x = clean(x)\n", "")
NOT_ENTERED = DELETED.replace("if stop:", "if not stop:")


class Places(Started, ProjectCase):
    """A node id is a place (the second assignment to `x` in this block), not a statement."""

    def setUp(self):
        super().setUp()
        self.write({"ord.py": ORD})
        self.addCleanup(sys.modules.pop, "ord", None)
        self.db = self.store()
        raw, self.graph = recorder.record(self.root, "ord.py::run", run_id="basis")
        self.db.save_snapshot(self.graph)
        runs.import_run(self.db, raw, origin="recorder")
        self.kept = by_label(self.graph, "clean")
        self.item = scenarios.add(self.db, "basis", "In order", PERSON, human=True, reach=[self.kept["id"]])

    def now(self):
        return next(n for n in self.db.current_snapshot("ord.py::run")["nodes"] if n["id"] == self.kept["id"])

    def test_a_statement_that_took_the_place_of_the_kept_one_is_not_the_kept_one(self):
        self.write({"ord.py": DELETED})
        out, summary = self.launch(self.item, status=5)
        there = self.now()
        self.assertEqual(there["label"], "other")
        line = there["source"][0]["line"]
        self.assertEqual(out.splitlines(), [
            "NOT KNOWN    clean (ord.py:%d): the statement there is now `other` (ord.py:%d), which the run reached"
            % (self.kept["source"][0]["line"], line)])
        unknown = [{"id": self.kept["id"], "why": "changed", "label": "other", "file": "ord.py", "line": line,
                    "reached": True}]
        self.assertEqual(summary["scenario"], {"id": self.item["id"], "reached": [], "notReached": [],
                                               "notKnown": unknown, "changedInputs": []})
        listed, = scenarios.listing(self.db)
        self.assertEqual((listed["state"], listed["lastRun"]["notKnown"]), ("not-known", unknown))
        step, = listed["mustReach"]
        self.assertIs(step["changed"], True)
        self.assertEqual(step["now"], {"label": "other", "file": "ord.py", "line": line})
        self.assertNotIn("lost", step)
        self.assertEqual(step["label"], "clean")
        self.assertIn("Must reach `clean` (ord.py:%d). Not known: the statement there is now `other` (ord.py:%d), "
                      "which the run reached. The statement there is no longer the one that was kept."
                      % (self.kept["source"][0]["line"], line), scenarios.text(listed))
        # what is kept in the file is the step as it was kept
        self.assertEqual(scenarios.get(self.db, self.item["id"])["mustReach"], self.item["mustReach"])

    def test_and_whether_the_run_reached_what_is_there_now_is_said_with_it(self):
        self.write({"ord.py": NOT_ENTERED})
        out, summary = self.launch(self.item, status=5)
        line = self.now()["source"][0]["line"]
        self.assertEqual(out.splitlines(), [
            "NOT KNOWN    clean (ord.py:%d): the statement there is now `other` (ord.py:%d), which the run did not reach"
            % (self.kept["source"][0]["line"], line)])
        self.assertIs(summary["scenario"]["notKnown"][0]["reached"], False)
        listed, = scenarios.listing(self.db)
        self.assertIn("which the run did not reach. The statement there is no longer the one that was kept.",
                      scenarios.text(listed))

    def test_a_step_kept_before_its_code_was_kept_is_known_by_its_id_alone_as_before(self):
        saved = self.db.read_json(self.db.path("scenarios.json"))
        for step in saved["scenarios"][0]["mustReach"]:
            del step["code"]
        self.db.write_json(self.db.path("scenarios.json"), saved)
        self.write({"ord.py": DELETED})
        out, summary = self.launch(self.item)
        # and the line says what the run found under that id, where it is
        self.assertEqual(out.splitlines(), ["REACHED      other (ord.py:%d)" % self.now()["source"][0]["line"]])
        self.assertEqual(summary["scenario"]["reached"], [self.kept["id"]])
        listed, = scenarios.listing(self.db)
        self.assertEqual(listed["state"], "ok")
        self.assertNotIn("changed", listed["mustReach"][0])

    def test_an_edit_that_was_read_and_not_run_marks_the_step_against_the_graph_as_it_is(self):
        self.write({"ord.py": DELETED})
        self.save("ord.py::run")
        listed, = scenarios.listing(self.db)
        self.assertEqual(listed["state"], "stale")
        self.assertIs(listed["mustReach"][0]["changed"], True)
        self.assertEqual(listed["mustReach"][0]["now"]["label"], "other")
        # the last run is the one it was kept from, and that one reached the step
        self.assertIn("The last run reached it. The statement there is no longer the one that was kept.",
                      scenarios.text(listed))


STAGED = """
    def run(n):
        # read the input
        data = [n, n + 1]
        size = len(data)

        # work out the answer
        answer = size + 1
        more = answer * 2
        return more
"""


class Groups(Started, ProjectCase):
    def test_a_group_no_longer_in_the_graph_is_not_a_miss_and_a_stage_somebody_made_is_reached(self):
        self.write({"staged.py": STAGED})
        self.addCleanup(sys.modules.pop, "staged", None)
        db = self.store()
        raw, snap = recorder.record(self.root, "staged.py::run", call_args=[1], run_id="basis")
        db.save_snapshot(snap)
        runs.import_run(db, raw, origin="recorder")
        group = by_label(snap, "work out the answer")
        line = group["source"][0]["line"]
        item = scenarios.add(db, "basis", "Staged", PERSON, human=True, reach=[group["id"]])
        out, _ = self.launch(item)
        self.assertEqual(out.splitlines(), ["REACHED      work out the answer (staged.py:%d)" % line])
        # an assistant regroups the block: no line of source changes, the graph version stays
        first, last = starts(snap, "data = ["), starts(snap, "more = answer")
        stages.set_block(db, db.load_snapshot(snap["graphVersion"]), first["block"],
                         [{"first": first["id"], "last": last["id"], "title": "All of it"}], "ai:fixture")
        out, summary = self.launch(item, "--run-id", "regrouped", status=5)
        self.assertEqual(out.splitlines(), ["NOT KNOWN    work out the answer (staged.py:%d): this step is not in the "
                                            "graph of this run" % line])
        self.assertEqual(summary["graphVersion"], snap["graphVersion"])
        listed, = scenarios.listing(db)
        self.assertEqual((listed["state"], listed["mustReach"][0].get("lost")), ("not-known", True))
        # the stage has no observation of its own in any record: it is reached because its steps were
        now = db.load_snapshot(snap["graphVersion"])
        stage = by_label(now, "All of it")
        run = db.load_run("regrouped")
        self.assertNotIn(stage["id"], runs.observed_nodes(run))
        shown = runs.overlay(run, now)["nodes"][stage["id"]]
        self.assertEqual((shown["state"], shown["derived"], shown["count"], shown["status"]), ("observed", True, 1, "ok"))
        # a run that a scenario made can be kept, and the stage is a step it reached
        kept = scenarios.add(db, "regrouped", "The stage", PERSON, human=True, reach=[stage["id"]])
        self.assertEqual(kept["lastRun"]["reached"], [stage["id"]])
        out, _ = self.launch(kept)
        self.assertEqual(out.splitlines(), ["REACHED      All of it (staged.py:%d)" % stage["source"][0]["line"]])

    def test_a_group_is_reached_through_a_member_at_any_depth_and_not_through_an_arm_that_was_only_tested(self):
        def node(nid, kind, children=()):
            return {"id": nid, "kind": kind, "children": list(children), "label": nid,
                    "source": [{"file": "f.py", "line": 1, "endLine": 1}]}

        snap = {"graphVersion": "g_x", "nodes": [
            node("outer", "group", ["inner", "loose"]), node("inner", "group", ["branch"]),
            node("branch", "branch", ["arm"]), node("arm", "arm", ["deep"]), node("deep", "step"),
            node("loose", "step"), node("idle", "group", ["quiet"]), node("quiet", "step"),
            node("tested", "group", ["elif"]), node("elif", "arm", ["body"]), node("body", "step")]}
        rec = {"runId": "r", "link": {"graphVersion": "g_x"}, "observations": [
            {"node": "deep", "count": 3, "firstSeq": 4, "doneSeq": 5, "durationMs": 1.5, "status": "ok", "outputs": {}},
            {"node": "elif", "count": 0, "tested": 2, "firstSeq": 6, "doneSeq": 6, "durationMs": 0, "status": "ok",
             "outputs": {}}]}
        found = runs.reached_nodes(rec, snap)
        self.assertEqual(sorted(found), ["deep", "inner", "outer"])
        for nid in ("inner", "outer"):
            self.assertEqual({k: found[nid][k] for k in ("node", "derived", "count", "firstSeq", "doneSeq", "status")},
                             {"node": nid, "derived": True, "count": 3, "firstSeq": 4, "doneSeq": 5, "status": "ok"})
        shown = runs.overlay(rec, snap)["nodes"]
        self.assertEqual({nid: item["state"] for nid, item in shown.items()},
                         {"outer": "observed", "inner": "observed", "branch": "unobserved", "arm": "unobserved",
                          "deep": "observed", "loose": "unobserved", "idle": "unobserved", "quiet": "unobserved",
                          "tested": "unobserved", "elif": "not-executed", "body": "unobserved"})
        self.assertEqual((shown["outer"]["derived"], shown["outer"]["count"]), (True, 3))
        # with no graph to read the groups off, it is what the run observed
        self.assertEqual(sorted(runs.reached_nodes(rec, None)), ["deep"])


ARMS = """
    from pathlib import Path


    def run():
        n = int(Path('n.txt').read_text())
        if n < 0:
            kind = 'negative'
        elif n > 10:
            kind = 'large'
        else:
            kind = 'small'
        try:
            value = {'a': 1}['zz']
        except ValueError:
            value = -1
        except KeyError:
            value = 0
        return kind, value
"""


class Arms(Started, ProjectCase):
    def test_an_arm_whose_test_ran_and_whose_body_did_not_is_neither_kept_nor_reached(self):
        self.write({"arms.py": ARMS, "n.txt": "50"})
        self.addCleanup(sys.modules.pop, "arms", None)
        db = self.store()
        raw, snap = recorder.record(self.root, "arms.py::run", run_id="basis")
        self.assertEqual(raw["result"]["repr"], "('large', 0)")
        db.save_snapshot(snap)
        runs.import_run(db, raw, origin="recorder")
        large, wrong, right = (by_label(snap, label) for label in ("elif n > 10", "except ValueError", "except KeyError"))
        # a KeyError was raised: the other `except` was looked at and not entered
        error = self.refused("scenario-invalid", scenarios.add, db, "basis", "Arms", PERSON, human=True,
                             reach=[wrong["id"]])
        self.assertIn("did not reach", error.message)
        item = scenarios.add(db, "basis", "Arms", PERSON, human=True, reach=[large["id"], right["id"]])
        self.write({"n.txt": "5"})
        out, summary = self.launch(item, "--changed-inputs", status=4)
        self.assertEqual(out.splitlines(), ["NOT REACHED  elif n > 10 (arms.py:%d)" % large["source"][0]["line"],
                                            "REACHED      except KeyError (arms.py:%d)" % right["source"][0]["line"]])
        self.assertEqual(db.load_run(summary["runId"])["result"]["repr"], "('small', 0)")
        # and a check is not kept on what an arm did when it was only tested
        self.refused("not-observed", checks.add, db, "arms.py::run", wrong["id"], "basis", "as accepted", PERSON,
                     human=True)
        check = checks.add(db, "arms.py::run", large["id"], "basis", "as accepted", PERSON, human=True)
        self.assertEqual(check["expect"]["tested"], 1)
        self.assertEqual(checks.evaluate(check, db.load_run(summary["runId"]))["status"], "not-reached")
        self.assertEqual(checks.evaluate(check, db.load_run("basis"))["status"], "not-comparable")


# -- S2: a record handed in from a file, and a run on files that were not as kept -----------

class Evidence(Review):
    def test_a_scenario_kept_from_a_record_handed_in_from_a_file_starts_as_not_run(self):
        seen = self.handed_in()
        seen["observations"].append({"node": self.node("return None"), "count": 1})
        runs.import_run(self.db, seen, origin="import")
        item = scenarios.add(self.db, "handed", "Handed in", PERSON, human=True, reach=[self.node("return None")])
        self.assertIsNone(item["lastRun"])
        listed, = scenarios.listing(self.db)
        self.assertEqual(listed["state"], "not-run")
        self.assertIn("No run is on record.", scenarios.text(listed))
        self.assertIn("No run yet.", scenarios.text(listed))
        self.assertFalse(self.marker.exists())
        # it is a way to bring a call from elsewhere: the recorder makes it, and then it says
        out, _ = self.launch(item, status=4)
        self.assertIn("NOT REACHED  return None", out)
        self.assertEqual(scenarios.listing(self.db)[0]["state"], "not-reached")

    def test_a_run_on_files_that_were_not_as_kept_is_said_and_is_not_the_state_of_the_scenario(self):
        item = self.keep()
        self.write({"work/data.txt": "abcdef"})
        problems = scenarios.readiness(self.db, item)["problems"]
        _, summary = self.launch(item, "--changed-inputs", "--run-id", "changed")
        last = scenarios.get(self.db, item["id"])["lastRun"]
        self.assertEqual(last["changedInputs"], problems)
        self.assertEqual(last["changedInputs"], self.db.load_run("changed")["changedInputs"])
        self.assertEqual((last["reached"], last["notReached"]), ([self.first, self.step], []))
        # the file is put back: the scenario is as kept again, and its last run was not
        self.write({"work/data.txt": "abc"})
        listed, = scenarios.listing(self.db)
        self.assertEqual((listed["state"], listed["readiness"]["ready"]), ("other-files", True))
        text = scenarios.text(listed)
        self.assertIn("Last run `changed` ended well.\nThat run was made on files that were not as kept "
                      "(`--changed-inputs`): it does not speak for the scenario as kept.", text)
        self.assertEqual(query.bundle(self.db, ENTRY)["scenarios"][0]["state"], "other-files")
        # run as kept, it says of itself what it reached
        self.launch(item, "--run-id", "as-kept")
        listed, = scenarios.listing(self.db)
        self.assertEqual(listed["state"], "ok")
        self.assertNotIn("changedInputs", listed["lastRun"])
        self.assertNotIn("not as kept", scenarios.text(listed))


# -- S3, S4: what a scenario watches ------------------------------------------------------

OPTIONAL = """
    from pathlib import Path


    def run():
        data = Path('data.txt').read_text()
        try:
            limit = int(Path('override.txt').read_text())
        except FileNotFoundError:
            limit = 2
        if len(data) > limit:
            answer = len(data) + 1
            return answer
        return None
"""
EACH = """
    from pathlib import Path


    def run():
        total = 0
        for path in sorted(Path('captures').glob('*.txt')):
            total += int(path.read_text())
        answer = total
        return answer
"""
MANY = """
    from pathlib import Path


    def run():
        total = 0
        for i in range(250):
            total += int(Path('many/f%03d.txt' % i).read_text())
        answer = total
        return answer
"""


class Job(Started, ProjectCase):
    """A scratch project whose basis run is made by the recorder as a person starts it, in work/."""

    def start(self, source, files_, *args):
        self.write(dict(files_, **{"job.py": source}))
        self.db = self.store()
        self.recorder("--entry", "job.py::run", "--import", "--run-id", "basis",
                      "--cwd", os.path.join(self.root, "work"), *args)
        self.graph = self.db.current_snapshot("job.py::run")
        self.step = starts(self.graph, "answer =")["id"]
        return scenarios.add(self.db, "basis", "Job", PERSON, human=True, reach=[self.step])

    def problems(self, item, **options):
        return [(p["kind"], p["name"], p["was"], p["now"])
                for p in scenarios.readiness(self.db, item, **options)["problems"]]

    def run_ids(self):
        return sorted(r["runId"] for r in self.db.list_runs())


class Watched(Job):
    def test_a_file_that_was_looked_for_in_vain_is_watched_and_said_when_it_is_there(self):
        item = self.start(OPTIONAL, {"work/data.txt": "abc"})
        self.assertEqual(sorted(item["reads"]), ["work/data.txt", "work/override.txt"])
        self.assertIsNone(item["reads"]["work/override.txt"])
        self.assertEqual(scenarios.readiness(self.db, item), {"ready": True, "problems": []})
        self.write({"work/override.txt": "100"})
        appeared = ("file-appeared", "work/override.txt", "not there", "3 bytes")
        self.assertEqual(self.problems(item), [appeared])
        self.assertEqual(self.problems(item, thorough=False), [appeared])
        listed, = scenarios.listing(self.db)
        self.assertFalse(listed["readiness"]["ready"])
        self.assertIn("Not ready to run.\n- file-appeared `work/override.txt` was not there, now 3 bytes.",
                      scenarios.text(listed))
        # the recorder refuses before anything runs, and runs when it is told to
        _, summary = self.launch(item, status=1)
        self.assertEqual(summary["error"]["code"], "scenario-not-ready")
        self.assertEqual(self.run_ids(), ["basis"])
        out, summary = self.launch(item, "--changed-inputs", "--run-id", "with", status=4)
        self.assertIn("NOT REACHED", out)
        self.assertEqual([(p["kind"], p["name"]) for p in self.db.load_run("with")["changedInputs"]],
                         [("file-appeared", "work/override.txt")])
        # a folder of that name is not the file it looked for
        os.remove(os.path.join(self.root, "work", "override.txt"))
        os.mkdir(os.path.join(self.root, "work", "override.txt"))
        self.assertEqual(self.problems(item), [])

    def test_a_folder_the_run_listed_is_watched_by_its_names(self):
        item = self.start(EACH, {"work/captures/a.txt": "1", "work/captures/b.txt": "2"})
        kept = self.db.load_run("basis")["files"]["listed"]["work/captures"]
        self.assertEqual(item["folders"], {"work/captures": kept})
        self.assertEqual((kept["names"], kept["wrote"]), (2, []))
        self.assertNotIn("unwatchedFolders", item)
        self.assertEqual(scenarios.readiness(self.db, item), {"ready": True, "problems": []})
        self.write({"work/captures/c.txt": "1000"})
        grew = ("folder-changed", "work/captures", "2 names", "3 names")
        self.assertEqual(self.problems(item), [grew])
        self.assertEqual(self.problems(item, thorough=False), [grew])
        _, summary = self.launch(item, status=1)
        self.assertEqual(summary["error"]["code"], "scenario-not-ready")
        self.assertEqual(self.run_ids(), ["basis"])
        _, summary = self.launch(item, "--changed-inputs", "--run-id", "grown")
        self.assertEqual(self.db.load_run("grown")["result"]["repr"], "1003")
        self.assertEqual(summary["scenario"]["changedInputs"], [dict(zip(("kind", "name", "was", "now"), grew))])
        # as many names, and not the same ones
        os.remove(os.path.join(self.root, "work", "captures", "c.txt"))
        os.rename(os.path.join(self.root, "work", "captures", "b.txt"), os.path.join(self.root, "work", "captures", "d.txt"))
        self.assertIn(("folder-changed", "work/captures", "2 names", "2 names, not the same ones"), self.problems(item))
        # what a run leaves in the folder beside the source is not a name of the folder
        os.rename(os.path.join(self.root, "work", "captures", "d.txt"), os.path.join(self.root, "work", "captures", "b.txt"))
        os.mkdir(os.path.join(self.root, "work", "captures", "__pycache__"))
        self.assertEqual(self.problems(item), [])
        # a folder that is gone is missing, and that is never let through
        os.rename(os.path.join(self.root, "work", "captures"), os.path.join(self.root, "work", "elsewhere"))
        self.assertIn(("folder-missing", "work/captures", "2 names", "missing"), self.problems(item))
        _, summary = self.launch(item, "--changed-inputs", status=1)
        self.assertEqual(summary["error"]["code"], "scenario-not-ready")
        self.assertEqual(self.run_ids(), ["basis", "grown"])

    def test_every_file_the_run_read_is_watched_and_not_only_the_first_two_hundred(self):
        item = self.start(MANY, {"work/many/f%03d.txt" % i: "1" for i in range(250)})
        self.assertEqual(len(item["reads"]), 250)
        self.assertNotIn("unwatched", item)
        self.write({"work/many/f230.txt": "7"})
        self.assertEqual([p[:2] for p in self.problems(item)], [("file-changed", "work/many/f230.txt")])
        _, summary = self.launch(item, status=1)
        self.assertEqual(summary["error"]["code"], "scenario-not-ready")

    def test_a_folder_named_as_an_input_is_looked_for_as_a_folder_and_no_further(self):
        item = self.start(OPTIONAL, {"work/data.txt": "abc", "work/captures/a.txt": "1"},
                          "--input", "captures=captures", "--input", "sample=data.txt")
        self.assertEqual(item["inputs"]["captures"], {"path": "captures", "folder": True})
        self.assertEqual(scenarios.readiness(self.db, item), {"ready": True, "problems": []})
        self.launch(item)
        listed, = scenarios.listing(self.db)
        self.assertIn("Input `captures` is the folder `captures`.\n", scenarios.text(listed))
        self.assertIn("Input `sample` is `data.txt`.\n", scenarios.text(listed))
        # a record made before a folder was noted as one: it could not be read, and it is there
        old = dict(item, inputs=dict(item["inputs"], captures={"path": "captures", "missing": True,
                                                               "error": "[Errno 13] Permission denied"}))
        self.assertEqual(scenarios.readiness(self.db, old), {"ready": True, "problems": []})
        os.rename(os.path.join(self.root, "work", "captures"), os.path.join(self.root, "work", "elsewhere"))
        self.assertEqual(self.problems(item), [("input-missing", "captures", "folder", "missing")])
        self.assertEqual(self.problems(old), [("input-missing", "captures", "unknown", "missing")])
        # a file of that name is not the folder
        self.write({"work/captures": "a file"})
        self.assertEqual(self.problems(item), [("input-missing", "captures", "folder", "missing")])
        self.assertEqual(self.problems(old), [])


class Counted(Review):
    def test_what_the_run_read_and_is_not_watched_is_counted_and_said(self):
        opened = self.basis["files"]
        opened["unwatched"] = 7
        opened["listed"] = {"work": {"names": 9000}, "work/in": {"names": 1, "digest": "1" * 16, "wrote": []}}
        opened["moreListed"] = 2
        self.db.save_run(self.basis)
        item = self.keep()
        self.assertEqual((item["unwatched"], item["unwatchedFolders"], sorted(item["folders"])), (7, 3, ["work/in"]))
        self.assertNotIn("listened", item)
        listed, = scenarios.listing(self.db)
        self.assertEqual((listed["unwatched"], listed["unwatchedFolders"]), (7, 3))
        # the folder that is watched is not there, so it is not ready: the counts are said all the same
        self.assertTrue(scenarios.text(listed).endswith(
            "Not ready to run.\n- folder-missing `work/in` was 1 name, now missing.\n"
            "- 7 file paths are not watched.\n- 3 folders the run listed are not watched."))

    def test_one_of_each_is_said_as_one(self):
        opened = self.basis["files"]
        opened.update(unwatched=1, listed={"work": {"names": 9000}})
        self.db.save_run(self.basis)
        listed, = scenarios._items(self.db, [self.keep()])
        self.assertTrue(scenarios.text(listed).endswith(
            "Ready to run.\n- 1 file path is not watched.\n- 1 folder the run listed is not watched."))

    def test_a_record_made_before_reads_were_counted_says_how_many_names_it_left_out(self):
        opened = self.basis["files"]
        del opened["absent"]
        opened["more"] = 50
        self.db.save_run(self.basis)
        self.assertEqual(self.keep()["unwatched"], 50)

    def test_a_run_that_was_not_listened_to_says_that_no_file_is_watched(self):
        del self.basis["files"]
        self.db.save_run(self.basis)
        item = self.keep()
        self.assertIs(item["listened"], False)
        self.assertEqual((item["reads"], item["folders"]), ({}, {}))
        listed, = scenarios.listing(self.db)
        self.assertTrue(scenarios.text(listed).endswith(
            "Ready to run.\n- the run it was kept from was not listened to: no file is watched."))

    def test_an_input_whose_digest_is_the_one_kept_is_not_refused_for_its_time(self):
        item = self.keep()
        # as for a file over 1 MB: under `reads` it has a size and a time and no digest
        item["reads"]["work/data.txt"][2] = None
        data = self.folder / "data.txt"
        info = data.stat()
        os.utime(data, ns=(info.st_atime_ns, info.st_mtime_ns + 2000000000))
        self.assertEqual(scenarios.readiness(self.db, item), {"ready": True, "problems": []})
        # the quick look leaves a large named input to the thorough one
        with mock.patch.object(files, "HASH_BYTES", 1):
            quick = scenarios.readiness(self.db, item, thorough=False)
        self.assertEqual(quick, {"ready": True, "bySize": ["sample"], "problems": []})
        # and a file that is not a named input is still held to its size and time
        item["reads"]["work/limit.txt"][2] = None
        limit = self.folder / "limit.txt"
        os.utime(limit, ns=(info.st_atime_ns, limit.stat().st_mtime_ns + 2000000000))
        self.assertEqual([(p["kind"], p["name"]) for p in scenarios.readiness(self.db, item)["problems"]],
                         [("file-changed", "work/limit.txt")])


# -- S7: the text says what the row says ---------------------------------------------------

class Said(Review):
    def test_an_input_that_is_a_word_is_said_to_be_one(self):
        raw, _ = recorder.record(self.root, ENTRY, run_id="worded", cwd=str(self.folder),
                                 inputs={"sample": "data.txt", "mode": "fast"}, call_kwargs={"z": 1},
                                 config={"maxDepth": 1})
        runs.import_run(self.db, raw, origin="recorder")
        item, = scenarios._items(self.db, [scenarios.add(self.db, "worded", "With a word", PERSON, human=True)])
        text = scenarios.text(item)
        self.assertIn("Input `sample` is `data.txt`.\n", text)
        self.assertIn("Input `mode` is the word `fast`.\n", text)
        self.assertNotIn("unknown", text)

    def test_ready_says_what_it_rests_on_when_an_input_was_taken_by_its_size(self):
        self.keep()
        request = reviews.add(self.db, ENTRY, "node", self.step, "request", "Change the answer", "ai:fixture")
        line = ("Ready to run.\n- input `sample` is of the size it was and was not read again: the recorder reads it "
                "before it runs, and refuses if it is not what it was.")
        with mock.patch.object(files, "HASH_BYTES", 1):
            listed, = scenarios.listing(self.db)
            self.assertTrue(scenarios.text(listed).endswith(line))
            self.assertIn(line, scenarios.show(self.db, listed["id"])["text"])
            # and so does the task an assistant is given
            from flowreview import changereq
            self.assertIn(line, changereq.brief(self.db, request["id"])["text"])
        self.assertTrue(scenarios.text(scenarios.listing(self.db)[0]).endswith("Ready to run."))


# -- S9: kept twice -------------------------------------------------------------------------

class Twice(Review):
    def test_a_run_is_not_kept_twice_with_the_same_steps(self):
        first = self.keep()
        error = self.refused("scenario-invalid", scenarios.add, self.db, "basis", "Another name", PERSON, human=True,
                             reach=[self.step, self.first])
        self.assertIn(first["id"], error.message)
        self.assertIn("Trial", error.message)
        self.assertEqual(len(self.stored()), 1)
        # with other steps it is another thing to watch for, and without any a way to run
        scenarios.add(self.db, "basis", "One step", PERSON, human=True, reach=[self.step])
        scenarios.add(self.db, "basis", "A way to run", PERSON, human=True)
        self.refused("scenario-invalid", scenarios.add, self.db, "basis", "A way to run, again", PERSON, human=True)
        self.assertEqual(len(self.stored()), 3)
        # a run that a scenario made can be kept
        self.launch(first, "--run-id", "again")
        again = scenarios.add(self.db, "again", "From its own run", PERSON, human=True, reach=[self.first, self.step])
        self.assertEqual(again["basis"]["run"], "again")
        # and what the host sends when "Keep" is pressed twice is refused the second time
        payload = {"human": True, "by": "fixture", "run": "again", "title": "Pressed twice", "reach": self.step}
        self.cli("--stdin", "scenario", "add", stdin=payload)
        self.assertEqual(self.cli("--stdin", "scenario", "add", stdin=payload, expect_ok=False)["error"]["code"],
                         "scenario-invalid")

    def test_once_removed_it_can_be_kept_again_and_the_file_stays_with_an_empty_list(self):
        # a store in which nothing was ever kept has no such file; after the last one is removed
        # the file is there and its list is empty
        self.assertFalse(os.path.exists(self.db.path("scenarios.json")))
        first = self.keep()
        scenarios.remove(self.db, first["id"], PERSON, human=True)
        self.assertEqual(self.db.read_json(self.db.path("scenarios.json")),
                         {"schema": "flowreview.scenarios/1", "scenarios": []})
        self.assertEqual(self.cli("scenario", "list"), {"ok": True, "scenarios": [], "scenariosDamaged": []})
        self.assertNotEqual(self.keep()["id"], first["id"])


# -- F1: code the run loaded that its graph does not hold ----------------------------------

INHERIT = {
    "rf_flow.py": """
        from pathlib import Path

        import rf_model

        THING = rf_model.Thing()


        def run(pad=0):
            data = Path('data.txt').read_text()
            if len(data) + pad > THING.limit():
                answer = len(data) + 1
                return answer
            return None
    """,
    "rf_model.py": "import rf_base\n\n\nclass Thing(rf_base.Base):\n    pass\n",
    "rf_base.py": "class Base:\n    def limit(self):\n        return 2\n",
    "data.txt": "abc",
}
FLOW = "rf_flow.py::run"


class Outside(Started, ProjectCase):
    """The limit comes from a class in another file, which the graph of the entry does not hold."""

    def setUp(self):
        super().setUp()
        self.write(INHERIT)
        self.db = self.store()
        self.recorder("--entry", FLOW, "--import", "--run-id", "basis")
        self.graph = self.db.current_snapshot(FLOW)
        self.step = starts(self.graph, "answer =")["id"]
        self.code = self.db.load_run("basis")["files"]["code"]
        self.assertIn("rf_base.py", self.code)
        self.assertNotIn("rf_base.py", [f["path"] for f in self.graph["files"]])

    def edit(self):
        """The edit, and what the canvas does on a save: the source is read again."""
        self.write({"rf_base.py": "class Base:\n    def limit(self):\n        return 100\n"})
        snap = self.save(FLOW)
        self.assertEqual((snap["graphVersion"], snap["codeVersion"]["contentDigest"]),
                         (self.graph["graphVersion"], self.graph["codeVersion"]["contentDigest"]))

    def test_an_edit_to_it_makes_the_last_run_of_a_scenario_stale(self):
        item = scenarios.add(self.db, "basis", "Inherited", PERSON, human=True, reach=[self.step])
        self.assertEqual(item["lastRun"]["code"], self.code)
        self.assertEqual(scenarios.listing(self.db)[0]["state"], "ok")
        self.edit()
        listed, = scenarios.listing(self.db)
        self.assertEqual((listed["state"], listed["readiness"]["ready"]), ("stale", True))
        self.assertIn("This result is stale.", scenarios.text(listed))
        self.assertEqual(query.bundle(self.db, FLOW)["scenarios"][0]["state"], "stale")
        # and running it says what the edit did
        out, _ = self.launch(item, "--run-id", "after", status=4)
        self.assertIn("NOT REACHED", out)
        listed, = scenarios.listing(self.db)
        self.assertEqual(listed["state"], "not-reached")
        self.assertEqual(listed["lastRun"]["code"], self.db.load_run("after")["files"]["code"])

    def test_a_file_that_was_only_touched_or_is_gone(self):
        scenarios.add(self.db, "basis", "Inherited", PERSON, human=True, reach=[self.step])
        base = Path(self.root, "rf_base.py")
        info = base.stat()
        os.utime(base, ns=(info.st_atime_ns, info.st_mtime_ns + 2000000000))
        self.assertEqual(scenarios.listing(self.db)[0]["state"], "ok")
        base.unlink()
        self.assertEqual(scenarios.listing(self.db)[0]["state"], "stale")

    def test_a_check_and_a_rule_go_stale_with_it(self):
        check = checks.add(self.db, FLOW, self.step, "basis", "as accepted", PERSON, human=True)
        self.recorder("--check", check["id"])
        self.recorder("--entry", FLOW, "--import", "--run-id", "padded", "--call-json", '{"kwargs": {"pad": 1}}')
        rule = rules.add(self.db, FLOW, self.step, "basis", "padded", "same", "padding does not change the answer",
                         PERSON, human=True)
        self.assertEqual(checks.get(self.db, check["id"])["lastRun"]["code"], self.code)
        self.assertEqual(rule["lastRun"]["code"], self.code)
        self.assertEqual([c["state"] for c in checks.for_entry(self.db, FLOW)], ["pass"])
        self.assertEqual([r["state"] for r in rules.listing(self.db, FLOW)], ["pass"])
        self.edit()
        self.assertEqual([c["state"] for c in checks.for_entry(self.db, FLOW)], ["stale"])
        self.assertEqual([r["state"] for r in rules.listing(self.db, FLOW)], ["stale"])
        bundle = query.bundle(self.db, FLOW)
        self.assertEqual((bundle["checks"][0]["state"], bundle["rules"][0]["state"]), ("stale", "stale"))
        # run again, the rule keeps what both calls loaded
        self.recorder("--rule", rule["id"], status=4)
        last = rules.get(self.db, rule["id"])["lastRun"]
        self.assertEqual(last["status"], "not-reached")
        self.assertEqual(sorted(last["code"]), sorted(self.code))
        self.assertEqual(rules.listing(self.db, FLOW)[0]["state"], "not-reached")

    def test_two_calls_of_a_rule_that_loaded_other_code_are_not_set_side_by_side(self):
        a, b = self.db.load_run("basis"), json.loads(json.dumps(self.db.load_run("basis")))
        b["runId"] = "other"
        b["files"]["code"]["rf_base.py"] = [41, 1, "0" * 16]
        rule = {"node": {"id": self.step}, "expect": "same"}
        result = rules.evaluate(rule, a, b)
        self.assertEqual(result["status"], "not-comparable")
        self.assertIn("rf_base.py", result["reason"])
        self.assertEqual(rules.evaluate(rule, a, a)["status"], "pass")

    def test_freshness_reads_the_code_only_when_it_is_told_where_the_project_is(self):
        entry = self.db.entries()[FLOW]
        last = {"status": "pass", "graphVersion": entry["current"],
                "contentDigest": self.graph["codeVersion"]["contentDigest"], "code": dict(self.code)}
        self.assertEqual(checks.freshness(entry, last, self.db.root), "pass")
        self.edit()
        entry = self.db.entries()[FLOW]
        self.assertEqual(checks.freshness(entry, last, self.db.root), "stale")
        self.assertEqual(checks.freshness(entry, last), "pass")
        # with no digest, the size and the time are what is known
        info = Path(self.root, "rf_base.py").stat()
        last["code"] = {"rf_base.py": [info.st_size, info.st_mtime_ns, None]}
        self.assertEqual(checks.freshness(entry, last, self.db.root), "pass")
        last["code"] = {"rf_base.py": [info.st_size, info.st_mtime_ns + 1, None]}
        self.assertEqual(checks.freshness(entry, last, self.db.root), "stale")
        # a name that leads out of the project is not followed, and what cannot be read is not "as it was"
        for odd in ({"../outside.py": [1, 2, None]}, {"rf_base.py": [1, 2]}, {"rf_base.py": "abc"}, ["rf_base.py"]):
            last["code"] = odd
            self.assertEqual(checks.freshness(entry, last, self.db.root), "stale", odd)


# -- P1: two runs that were not started the same way ---------------------------------------

class StartedDifferently(Job):
    def test_a_run_started_in_another_folder_is_not_the_same_call_made_again(self):
        item = self.start(OPTIONAL, {"work/data.txt": "abc", "data.txt": "abcdefghij"})
        self.recorder("--entry", "job.py::run", "--import", "--run-id", "atroot")
        at_root, in_work = self.db.load_run("atroot"), self.db.load_run("basis")
        self.assertEqual(plan.started_differently(at_root, in_work),
                         [{"kind": "folder", "name": "cwd", "before": ".", "after": "work"}])
        self.assertEqual(plan.started_differently(in_work, at_root),
                         [{"kind": "folder", "name": "cwd", "before": "work", "after": "."}])
        # a run made like another, and a scenario run, start where theirs did
        self.recorder("--like", "basis", "--run-id", "like")
        self.launch(item, "--run-id", "scenario")
        for made in ("like", "scenario"):
            self.assertEqual(plan.started_differently(in_work, self.db.load_run(made)), [])
        # so a scenario kept in one folder does not settle a plan whose run from before was made in another
        request = reviews.add(self.db, "job.py::run", "node", self.step, "request", "Change the answer", "ai:fixture")
        plan.set_plan(self.db, request["id"], PERSON, human=True, before="atroot")
        self.write({"job.py": OPTIONAL.replace("len(data) + 1", "len(data) + 2")})
        # (the step it is kept to reach is the one that was changed: it cannot say for it)
        self.launch(item, "--run-id", "after", status=5)
        found = query.bundle(self.db, "job.py::run")["requests"][request["id"]]["plan"]
        after = next(i for i in found["items"] if i["kind"] == "after")
        self.assertEqual((after["state"], after["ok"], found["settled"]), ("other-input", False, False))
        self.assertEqual(after["differs"], [{"kind": "folder", "name": "cwd", "before": ".", "after": "work"}])

    def test_a_file_one_run_read_and_the_other_looked_for_in_vain_is_a_difference(self):
        self.start(OPTIONAL, {"work/data.txt": "abc"})
        self.write({"work/override.txt": "100"})
        self.recorder("--like", "basis", "--run-id", "second")
        first, second = self.db.load_run("basis"), self.db.load_run("second")
        state = second["files"]["state"]["work/override.txt"]
        there = "3 bytes, %s" % state[2]
        self.assertEqual(plan.started_differently(first, second),
                         [{"kind": "file", "name": "work/override.txt", "before": "not there", "after": there}])
        self.assertEqual(plan.started_differently(second, first),
                         [{"kind": "file", "name": "work/override.txt", "before": there, "after": "not there"}])
        # a record made before absent files were noted says nothing about it
        del first["files"]["absent"]
        self.assertEqual(plan.started_differently(first, second), [])


if __name__ == "__main__":
    unittest.main()
