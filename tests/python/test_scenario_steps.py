"""One person's decisions on a kept step. Only scratch entries run here."""
import json
from pathlib import Path
from unittest import mock

from helpers import ProjectCase, by_label, starts
from flowreview import checks, plan, recorder, rules, runs, scenarios, stages
from test_scenarios import ENTRY, PERSON, SOURCE
from test_scenarios_review import Review, Started, STAGED

PERSON_PRESS = {"human": True, "author": PERSON}


class Steps(Review):
    def test_replay_finishing_after_a_drop_uses_the_steps_still_kept(self):
        before = self.keep()
        after = dict(before, mustReach=before["mustReach"][:1],
                     lastRun=dict(before["lastRun"], reached=[self.first]))
        self.by_hand([after])
        with mock.patch.object(recorder, "report"):
            result = recorder._note_scenario(self.db, before, self.basis, [])
        self.assertEqual(result["reached"], [self.first])
        self.assertEqual(scenarios.damaged(self.db), [])

    def edited(self, **files):
        item = self.keep()
        self.write({"trial.py": "\n".join(["# moved", SOURCE.replace("+ 1", "+ 2")]), **files})
        self.launch(item, *(["--changed-inputs"] if files else []), status=5)
        self.marker.unlink()
        return scenarios.get(self.db, item["id"])

    def test_press_accept_then_drop_matches_show_without_running(self):
        item = self.edited()
        sid = item["id"]
        self.by_hand([None, {"id": sid}, item])
        for action in ("accept", "drop"):
            result = self.cli("--stdin", "scenario", "step", sid, "--" + action, self.step, stdin=PERSON_PRESS)
            self.assertEqual(result, self.cli("scenario", "show", sid))
            row = result["scenario"]
            self.assertEqual(row["state"], "ok")
            self.assertEqual(row["lastRun"]["runId"], item["lastRun"]["runId"])
            self.assertEqual(row["lastRun"]["notKnown"], [])
            self.assertEqual(row["lastRun"]["reached"], [self.first, self.step] if action == "accept" else [self.first])
            if action == "accept":
                node = starts(self.db.current_snapshot(ENTRY), "answer =")
                self.assertEqual(row["mustReach"][1], dict(id=self.step, label=node["label"], file="trial.py",
                                                          line=9, code=node["digest"]["code"]))
            self.assertFalse(self.marker.exists())
            self.assertEqual(self.stored()[:2], [None, {"id": sid}])
        self.assertEqual(len(self.db.list_runs()), 2)

    def test_exactly_one_action_and_only_the_person(self):
        sid = self.keep()["id"]
        args = ("--stdin", "scenario", "step", sid)
        before = self.stored()
        for options in ([], ["--accept", self.step, "--drop", self.first]):
            with self.subTest(options=options):
                self.assertEqual(self.cli(*args, *options, stdin=PERSON_PRESS, expect_ok=False)["error"]["code"], "usage")
        for op in ("accept", "drop"):
            with self.subTest(action=op):
                self.assertEqual(self.cli(*args, "--" + op, self.step, stdin={"by": "ai:fixture"},
                                          expect_ok=False)["error"]["code"], "human-required")
                fn = getattr(scenarios, op + "_step")
                self.refused("human-required", fn, self.db, sid, self.step, PERSON)
                self.refused("human-required", fn, self.db, sid, self.step, "ai:fixture", human=True)
                self.refused("scenario-invalid", fn, self.db, sid, self.node("return None"), PERSON, human=True)
        self.assertEqual(self.stored(), before)

    def test_step_options_cannot_accidentally_request_a_different_write(self):
        sid = self.keep()["id"]
        for args in (["step", sid, "--accept", self.step, "--accept", self.first],
                     ["remove", sid, "--drop", self.first]):
            with self.subTest(args=args):
                error = self.cli("--stdin", "scenario", *args, stdin=PERSON_PRESS, expect_ok=False)["error"]
                self.assertEqual(error["code"], "usage")
        self.assertEqual(len(self.stored()[0]["mustReach"]), 2)

    def test_lost_step_can_only_be_forgotten_and_last_drop_leaves_recipe(self):
        item = self.keep()
        sid = item["id"]
        self.write({"trial.py": SOURCE.replace("answer", "result")})
        self.launch(item, status=5)
        self.refused("scenario-invalid", scenarios.accept_step, self.db, sid, self.step, PERSON, human=True)
        for step in (self.step, self.first):
            scenarios.drop_step(self.db, sid, step, PERSON, human=True)
        row = scenarios.listing(self.db)[0]
        self.assertEqual((row["mustReach"], row["state"], row["lastRun"]["reached"]), ([], "ok", []))
        self.assertEqual(self.launch(item)[0], "")

    def test_last_run_graph_is_independent_of_current_and_can_show_a_miss(self):
        item = self.keep()
        self.write({"trial.py": SOURCE.replace("+ 1", "+ 2").replace("> limit", "< limit")})
        self.save(ENTRY)
        scenarios.accept_step(self.db, item["id"], self.step, PERSON, human=True)
        old = scenarios.listing(self.db)[0]
        self.assertEqual(old["state"], "stale")
        self.assertEqual(old["lastRun"]["notKnown"][0]["why"], "changed")
        self.write({"trial.py": SOURCE.replace("+ 1", "+ 3").replace("> limit", "< limit")})
        self.launch(item, status=5)
        scenarios.accept_step(self.db, item["id"], self.step, PERSON, human=True)
        self.assertEqual(scenarios.listing(self.db)[0]["state"], "not-reached")

    def test_changed_files_and_code_and_date_survive_both_actions(self):
        item = self.edited(**{"work/data.txt": "abcdef"})
        last = item["lastRun"]
        last["code"] = {"work/data.txt": self.db.load_run(last["runId"])["files"]["state"]["work/data.txt"]}
        last["at"] = "2026-01-01T00:00:00Z"
        self.by_hand([item])
        for fn, step in ((scenarios.accept_step, self.step), (scenarios.drop_step, self.first)):
            fn(self.db, item["id"], step, PERSON, human=True)
            row = scenarios.listing(self.db)[0]
            self.assertEqual(row["state"], "other-files")
            for key in ("at", "changedInputs", "code"):
                self.assertEqual(row["lastRun"][key], last[key])

    def test_absent_run_or_graph_and_imported_replacement_cannot_create_a_tick(self):
        item = self.edited()
        sid, last = item["id"], item["lastRun"]
        path = Path(self.db.run_path(last["runId"]))
        run = self.db.load_run(last["runId"])
        for case in ("missing", "import", "missing graph"):
            with self.subTest(case=case):
                self.by_hand([item])
                if case == "missing":
                    path.unlink()
                elif case == "import":
                    self.db.save_run(dict(run, origin="import"))
                else:
                    self.db.save_run(run)
                    self.write({"trial.py": SOURCE.replace("+ 1", "+ 3")})
                    self.save(ENTRY)
                    Path(self.db.snapshot_path(last["graphVersion"])).unlink()
                scenarios.accept_step(self.db, sid, self.step, PERSON, human=True)
                self.assertEqual(scenarios.get(self.db, sid)["lastRun"], last)
                scenarios.drop_step(self.db, sid, self.step, PERSON, human=True)
                self.assertEqual(scenarios.get(self.db, sid)["lastRun"], dict(last, notKnown=[]))

    def test_no_run_stays_no_run(self):
        item = self.keep()
        self.by_hand([dict(item, lastRun=None)])
        scenarios.accept_step(self.db, item["id"], self.step, PERSON, human=True)
        scenarios.drop_step(self.db, item["id"], self.first, PERSON, human=True)
        self.assertEqual(scenarios.listing(self.db)[0]["state"], "not-run")

    def test_damaged_unknown_answers_and_duplicate_steps_are_left_alone(self):
        item = self.keep()
        last = dict(item["lastRun"], reached=[self.first])
        step = dict(item["mustReach"][1], why="changed", reached=True)
        bad = [dict(item, lastRun=dict(last, notKnown=[u])) for u in
               ({"id": self.step}, dict(step, why="other"), dict(step, reached=1), dict(step, line=None),
                dict(step, file=[]), dict(step, label=None), {"id": self.step, "why": "unproven"})]
        bad.append(dict(item, mustReach=item["mustReach"] * 2,
                        lastRun=dict(last, reached=[self.first, self.step] * 2)))
        self.by_hand(bad + [item])
        self.assertEqual(len(scenarios.damaged(self.db)), len(bad))
        scenarios.drop_step(self.db, item["id"], self.first, PERSON, human=True)
        self.assertEqual(self.stored()[:-1], bad)

    def test_unwatched_does_not_claim_a_successful_read(self):
        self.by_hand([dict(self.keep(), unwatched=1)])
        self.assertIn("1 file path is not watched.", scenarios.text(scenarios.listing(self.db)[0]))

    def test_unregistered_entry_is_visible_and_refused_before_import_even_with_waiver(self):
        item = dict(self.keep(), entry="other.py::run")
        self.by_hand([item])
        self.write({"other.py": SOURCE})
        proc = self.invoke("--scenario", item["id"], "--changed-inputs")
        self.assertFalse(self.marker.exists())
        self.assertEqual(proc.returncode, 1)
        err = json.loads(proc.stderr.splitlines()[-1])["error"]
        self.assertEqual((err["code"], err["message"]),
                         ("scenario-invalid", "the scenario names an entry this store does not know"))
        bundle = self.cli("bundle", "--entry", ENTRY)["bundle"]
        self.assertEqual(bundle["scenarios"], [])
        self.assertIn("entry this store does not know", bundle["scenariosDamaged"][0]["problem"])

    def test_unregistered_script_is_refused_even_if_the_call_still_names_function_arguments(self):
        item = dict(self.keep(), entry="other.py")
        self.by_hand([item])
        self.write({"other.py": SOURCE})
        proc = self.invoke("--scenario", item["id"])
        self.assertFalse(self.marker.exists())
        self.assertEqual(json.loads(proc.stderr.splitlines()[-1])["error"]["code"], "scenario-invalid")


class Groups(Started, ProjectCase):
    def test_accept_refreshes_the_digest_of_group_members(self):
        entry = "staged.py::run"
        self.write({"staged.py": STAGED})
        db = self.store()
        self.recorder("--entry", entry, "--call-json", '{"args":[1]}', "--import", "--run-id", "r1")
        graph = db.current_snapshot(entry)
        first, last = starts(graph, "data = ["), starts(graph, "more = answer")
        stages.set_block(db, graph, first["block"],
                         [{"first": first["id"], "last": last["id"], "title": "Both"}], "ai:fixture")
        nid = by_label(db.current_snapshot(entry), "Both")["id"]
        item = scenarios.add(db, "r1", "Stage", PERSON, human=True, reach=[nid])
        self.write({"staged.py": STAGED.replace("size + 1", "size + 2")})
        self.launch(item, status=5)
        scenarios.accept_step(db, item["id"], nid, PERSON, human=True)
        row = scenarios.listing(db)[0]
        self.assertNotEqual(row["mustReach"][0]["members"], item["mustReach"][0]["members"])
        self.assertEqual(row["state"], "ok")
        self.launch(item)


class Arms(Started, ProjectCase):
    def setUp(self):
        super().setUp()
        self.write({"arms.py": """
            def run(n=2):
                try:
                    raise KeyError()
                except ValueError: pass
                except KeyError:
                    a = n
                if n < 0: a = -1
                elif n > 10: a = 1
                else:
                    a = 2
                return a
        """})
        self.entry = "arms.py::run"
        self.db = self.store()
        self.recorder("--entry", self.entry, "--import", "--run-id", "arms")
        self.graph = self.db.current_snapshot(self.entry)
        self.run_record = self.db.load_run("arms")
        self.uncertain = [by_label(self.graph, label) for label in ("except ValueError", "then", "elif n > 10")]
        self.uncertain.extend(n for n in self.graph["nodes"] if n["kind"] == "step"
                              and n["source"][0]["line"] in (7, 8))
        self.assertEqual(len(self.uncertain), 5)

    def test_all_statements_sharing_one_header_and_an_empty_then_are_uncertain(self):
        self.write({"more.py": """
            def run(n=1):
                if n > 2: pass
                if n < 0: first = 1; second = 2
                return n
        """})
        self.recorder("--entry", "more.py::run", "--import", "--run-id", "more")
        graph, rec = self.db.current_snapshot("more.py::run"), self.db.load_run("more")
        steps = [n for n in graph["nodes"] if n["kind"] in ("step", "arm")]
        self.assertEqual(len(steps), 4)
        item = {"mustReach": [{"id": n["id"]} for n in steps]}
        result = scenarios.evaluate(item, rec, graph)
        self.assertEqual([u["why"] for u in result["notKnown"]], ["unproven"] * 4)
        overlay = runs.overlay(rec, graph)["nodes"]
        for n in steps:
            self.assertTrue(overlay[n["id"]]["unproven"])
            if n["kind"] == "arm":
                self.assertEqual(overlay[n["id"]]["tested"], 1)

    def test_old_cached_header_hits_are_not_listed_as_reached(self):
        item = scenarios.add(self.db, "arms", "Old", PERSON, human=True)
        item["mustReach"] = [dict(id=n["id"], label=n["label"], file="arms.py", line=n["source"][0]["line"])
                             for n in self.uncertain]
        item["lastRun"]["reached"] = [n["id"] for n in self.uncertain]
        item["lastRun"].pop("notKnown")
        self.db.write_json(self.db.path(scenarios.FILE), dict(schema=scenarios.SCENARIOS_SCHEMA, scenarios=[item]))
        row = scenarios.show(self.db, item["id"])["scenario"]
        self.assertEqual(row["state"], "not-known")
        self.assertEqual(row["lastRun"]["reached"], [])
        self.assertEqual([u["why"] for u in row["lastRun"]["notKnown"]], ["unproven"] * 5)
        self.assertEqual(scenarios.get(self.db, item["id"]), item)

    def test_legacy_scenario_cannot_claim_a_shared_line_or_empty_handler(self):
        item = scenarios.add(self.db, "arms", "Old", PERSON, human=True)
        item["lastRun"] = None
        item["mustReach"] = [dict(id=n["id"], label=n["label"], file="arms.py", line=n["source"][0]["line"],
                                  code=n["digest"]["code"]) for n in self.uncertain]
        self.db.write_json(self.db.path(scenarios.FILE), dict(schema=scenarios.SCENARIOS_SCHEMA, scenarios=[item]))
        out, summary = self.launch(item, status=5)
        unknown = [dict(id=s["id"], why="unproven", label=s["label"], file=s["file"], line=s["line"])
                   for s in item["mustReach"]]
        self.assertEqual(summary["scenario"]["notKnown"], unknown)
        self.assertEqual(out.splitlines(), ["NOT KNOWN    {label} ({file}:{line}): the record cannot tell whether "
                                           "this was entered or only tested".format(**s) for s in unknown])
        shown = scenarios.show(self.db, item["id"])
        self.assertEqual(shown["scenario"]["state"], "not-known")
        self.assertIn("only tested", shown["text"])
        self.assertIn("inside or after", shown["text"])
        scenarios.accept_step(self.db, item["id"], unknown[0]["id"], PERSON, human=True)
        self.assertEqual(scenarios.listing(self.db)[0]["state"], "not-known")
        scenarios.drop_step(self.db, item["id"], unknown[0]["id"], PERSON, human=True)
        self.assertEqual(scenarios.listing(self.db)[0]["lastRun"]["notKnown"], unknown[1:])

    def test_keep_check_rule_and_plan_have_no_positive_evidence(self):
        rec = self.run_record
        for node in self.uncertain:
            nid = node["id"]
            with self.subTest(node=node["label"]):
                self.refused("scenario-invalid", scenarios.add, self.db, "arms", "New", PERSON, human=True, reach=[nid])
                self.refused("not-observed", checks.add, self.db, self.entry, nid, "arms", "Test", PERSON, human=True)
                self.refused("not-observed", rules.add, self.db, self.entry, nid, "arms", "arms",
                             "same", "Test", PERSON, human=True)
                self.assertEqual(plan.after_run([rec], dict(rec, runId="other"), self.graph["graphVersion"],
                                                nid, snapshot=self.graph)[1], "unproven")

    def test_overlay_retains_observations_and_explains_the_limit_even_on_old_runs(self):
        rec = self.run_record
        for old in (False, True):
            if old:
                for obs in rec["observations"]:
                    obs.pop("unproven", None)
            seen = runs.reached_nodes(rec, self.graph)
            shown = runs.overlay(rec, self.graph)["nodes"]
            for node in self.uncertain:
                nid = node["id"]
                with self.subTest(node=node["label"], old=old):
                    self.assertNotIn(nid, seen)
                    self.assertEqual((shown[nid]["state"], shown[nid]["count"]), ("observed", 1))
                    self.assertTrue(shown[nid]["unproven"])
                    self.assertIn("only tested", shown[nid]["note"])
                    if node["kind"] == "arm":
                        self.assertEqual(shown[nid]["tested"], 1)
            for label in ("except KeyError", "else", "a = n", "a = 2", "return a"):
                nid = by_label(self.graph, label)["id"]
                self.assertIn(nid, seen)
                self.assertNotIn("unproven", shown[nid])
