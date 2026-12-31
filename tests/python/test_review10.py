"""Independent review of the plan, its evidence, and the script workflow."""
import json
from pathlib import Path

from helpers import ProjectCase, starts
from test_scenarios import ENTRY, PERSON, SOURCE
from test_scenarios_review import Review, Started
from flowreview import changereq, checks, plan, query, reviews, rules, scenarios


class Plans(Review):
    def setUp(self):
        super().setUp()
        self.one = self.keep()["id"]
        self.db.save_run(dict(self.basis, runId="two", call={"args": [2]}))
        self.two = scenarios.add(self.db, "two", "Second", PERSON, human=True)["id"]
        self.rid = reviews.add(self.db, ENTRY, "node", self.step, "request", "test", "ai:test")["id"]
        self.replace(self.one, self.two)

    def replace(self, *ids, **opts):
        return plan.set_plan(self.db, self.rid, PERSON, human=True, scenario=list(ids), **opts)

    def brief(self):
        return changereq.brief(self.db, self.rid)

    def test_auto_source_is_visible_and_replacement_does_not_pin_it(self):
        self.db.save_run(dict(self.basis, waived=True))
        saved = plan.of(self.replace(self.one, self.two))
        self.assertEqual(saved["beforeRun"], "two")
        self.assertEqual(saved.get("beforeScenario"), self.two)
        self.assertIn("from scenario " + self.two, self.brief()["text"])
        self.assertIsNone(plan.of(self.replace(self.one))["beforeRun"])
        self.assertNotIn("beforeScenario", plan.of(self.replace(self.one, before="two")))

    def test_conflicting_or_malformed_saved_choices_cannot_be_tickable(self):
        for ids, single in [([self.one], self.two), ([self.one, self.two], self.one),
                            ([self.one, self.one], None), ([{}], None), (self.one, None)]:
            with self.subTest(ids=ids):
                records = self.db.load_reviews()
                v = records[0]["request"]["verification"]
                v["scenarios"] = ids
                v["scenario"] = single
                self.db.save_reviews(records)
                items = self.brief()["plan"]["items"]
                self.assertTrue(any(i["state"] == "damaged" for i in items))
                self.assertFalse(any(i["kind"] == "scenario" and i["ok"] for i in items))
                self.assertNotIn("Scenario item ", self.brief()["text"])

    def test_present_run_that_no_longer_fits_is_not_missing(self):
        self.db.save_run(dict(self.basis, madeFor={"kind": "check", "id": "ck"}))
        found = self.brief()["plan"]
        self.assertEqual(found["items"][1]["state"], "unfit")
        reviews.update(self.db, self.rid, PERSON, status="resolved", human=True)
        self.assertEqual(self.db.load_reviews()[0]["history"][-1]["openAtAcceptance"],
                         [i for i in found["items"] if not i["ok"]])

    def test_other_entry_in_saved_plan_is_not_reported_as_deleted(self):
        self.write({"other.py": "def run(): pass\n"})
        self.save("other.py::run")
        a, b = self.stored()
        self.by_hand([a, dict(b, entry="other.py::run")])
        self.assertEqual(self.brief()["plan"]["items"][-1]["state"], "damaged")
        self.assertEqual(scenarios.show(self.db, self.two)["requests"], [])

    def test_after_distinguishes_replay_route_from_actual_record(self):
        self.write({"trial.py": SOURCE.replace("+ 1", "+ 2")})
        self.recorder("--like", "basis", "--run-id", "ordinary")
        after = self.brief()["plan"]["items"][2]
        self.assertEqual(after["run"], "ordinary")
        self.assertNotIn("scenario", after)
        self.assertEqual(after.get("replayScenario"), self.one)
        self.assertIn("and the comparison pair", self.brief()["text"])

    def test_multiple_failed_matches_are_not_the_only_run(self):
        self.write({"trial.py": SOURCE.replace("+ 1", "+ 2")})
        self.recorder("--like", "basis", "--run-id", "ordinary")
        run = self.db.load_run("ordinary")
        for rid in ("ordinary", "another"):
            self.db.save_run(dict(run, runId=rid, status="failed"))
        self.assertNotIn("the only such run", self.brief()["text"])

    def test_leading_dash_before_id_works_in_standalone_task(self):
        self.db.save_run(dict(self.basis, runId="-base", cwd=None))
        self.replace(self.one, self.two, before="-base")
        self.assertIn("--like=-base", self.brief()["text"])

    def test_saved_historical_flag_cannot_hide_the_run(self):
        self.by_hand([dict(s, historical=True) for s in self.stored()])
        self.assertFalse(scenarios.show(self.db, self.one)["scenario"].get("historical"))
        self.assertNotIn("historical", self.brief()["plan"]["items"][3])

    def test_null_is_a_present_broken_record(self):
        self.db.write_json(self.db.run_path("basis"), None)
        row = scenarios.listing(self.db)[0]
        self.assertNotEqual(row["state"], "ok")
        self.assertFalse(row.get("historical"))

    def test_partial_evidence_also_matters_to_mixed_answers(self):
        a, b = self.stored()
        a["lastRun"].update(reached=[self.first], notReached=[self.step])
        self.by_hand([a, b])
        self.db.save_run(dict(self.basis, coverage={"mode": "partial"}, observations=[]))
        item = self.brief()["plan"]["items"][3]
        self.assertEqual(item["state"], "not-known")
        self.assertEqual({u["id"] for u in item["notKnown"]}, {self.first, self.step})

    def test_loaded_source_in_run_cannot_be_hidden_by_summary(self):
        tracked = dict(self.basis["files"], code={"missing.py": [40, 5, "hash"]})
        self.db.save_run(dict(self.basis, files=tracked))
        self.assertEqual(self.brief()["plan"]["items"][3]["state"], "stale")

    def test_conflicting_summaries_do_not_turn_a_reached_step_into_a_miss(self):
        a, b = self.stored()
        a["lastRun"].update(reached=[], notReached=[self.first, self.step])
        self.by_hand([a, b])
        self.assertNotIn(self.step, self.brief()["plan"]["items"][3].get("notReached", []))

    def test_shared_scenario_gets_one_command_in_multi_request_cli_task(self):
        other = reviews.add(self.db, ENTRY, "node", self.first, "request", "another", "ai:test")["id"]
        plan.set_plan(self.db, other, PERSON, human=True, scenario=self.one)
        brief = changereq.briefs(self.db, [self.rid, other])
        self.assertEqual(brief["text"].count("--scenario " + self.one), 1)
        self.assertEqual(brief["text"].count("Scenario item " + self.one), 2)

    def test_historical_rule_in_an_unplanned_brief(self):
        self.comparisons()
        self.replace()
        Path(self.db.run_path("two")).unlink()
        brief = self.brief()
        self.assertIn("historical", brief["text"].split("## Rules a person")[1])
        self.assertTrue(brief["rules"][0]["historical"])

    def test_a_different_call_cannot_replace_the_pinned_scenario_run(self):
        self.db.save_run(dict(self.basis, call={"args": [2]}))
        self.assertEqual(self.brief()["plan"]["items"][1]["state"], "unfit")
        self.write({"trial.py": SOURCE.replace("+ 1", "+ 2")})
        self.save(ENTRY)
        answer = self.cli("request", "effect", self.rid)
        self.assertIn("cannot be used", answer["text"])
        self.assertTrue(answer["effect"]["unfit"])

    def test_malformed_run_never_takes_the_whole_plan_down(self):
        self.db.write_json(self.db.run_path("basis"), ["invalid"])
        self.assertEqual(self.brief()["plan"]["items"][1]["state"], "unfit")

    def test_scenario_cannot_claim_another_scenarios_replay(self):
        self.db.save_run(dict(self.basis, runId="foreign", scenario=self.two))
        a, b = self.stored()
        a["lastRun"]["runId"] = "foreign"
        self.by_hand([a, b])
        self.assertEqual(self.brief()["plan"]["items"][3]["state"], "not-run")
        self.assertEqual(plan.of(self.replace(self.one, self.two))["beforeRun"], "two")

    def test_not_a_historical_pass_when_the_other_side_is_a_changed_record(self):
        self.comparisons()
        Path(self.db.run_path("two")).unlink()
        run = self.db.load_run("basis")
        obs = next(o for o in run["observations"] if o["node"] == self.step)
        obs["outputs"]["answer"]["digest"] = "sha256/2:" + "0" * 32
        self.db.save_run(run)
        self.assertEqual(rules.listing(self.db)[0]["state"], "not-comparable")

    def test_duplicate_scenario_fields_do_not_select_a_different_scenario(self):
        result = self.cli("--stdin", "request", "plan", self.rid, stdin={
            "scenario": self.one, "scenarios": [self.two], "human": True}, expect_ok=False)
        self.assertEqual(result["error"]["code"], "plan-invalid")
        self.assertEqual(self.brief()["plan"]["scenarios"], [self.one, self.two])

    def comparisons(self):
        c = checks.add(self.db, ENTRY, self.step, "basis", "keep", PERSON, human=True)
        checks.note_result(self.db, c["id"], checks.evaluate(c, self.basis, self.graph))
        rule = rules.add(self.db, ENTRY, self.step, "basis", "two", "same", "same", PERSON, human=True)
        self.replace(self.one, checks=[c["id"]], rules=[rule["id"]])
        self.assertEqual([i["state"] for i in self.brief()["plan"]["items"][-2:]], ["pass"] * 2)

    def test_present_side_of_historical_rule_still_counts(self):
        self.comparisons()
        Path(self.db.run_path("two")).unlink()
        self.assertTrue(rules.listing(self.db)[0]["historical"])
        self.db.save_run(dict(self.basis, observations=[], coverage={"mode": "partial"}))
        result = query.bundle(self.db, ENTRY)["requests"][self.rid]["plan"]
        self.assertEqual([i["state"] for i in result["items"][-2:]], ["not-comparable"] * 2)

    def test_summary_cannot_replace_recorded_values(self):
        self.comparisons()
        changed = self.db.load_run("basis")
        obs = next(o for o in changed["observations"] if o["node"] == self.step)
        obs["outputs"]["answer"]["digest"] = "sha256/2:" + "0" * 32
        self.db.save_run(changed)
        self.assertEqual([i["state"] for i in self.brief()["plan"]["items"][-2:]], ["not-comparable"] * 2)

    def test_historical_is_derived_for_checks_and_rules(self):
        self.comparisons()
        for module, key, listing in [(checks, "checks", checks.for_entry), (rules, "rules", rules.listing)]:
            data = module.load(self.db)
            data[key][0]["historical"] = True
            self.db.write_json(self.db.path(module.FILE), data)
            with self.subTest(key=key):
                self.assertFalse(listing(self.db)[0].get("historical"))

    def test_duplicate_call_fields_do_not_silently_replace_a_call(self):
        p = self.invoke("--entry", ENTRY, "--cwd", str(self.folder), "--call-json", '{"args":1,"args":[]}')
        self.assertEqual(p.returncode, 1, p.stderr)
        self.assertEqual(json.loads(p.stderr)["error"]["code"], "usage")
        self.assertFalse(self.marker.exists())


class Script(Started, ProjectCase):
    def test_effect_warns_if_dynamic_module_changed_since_the_run(self):
        self.write({"app.py": "import importlib\nf = importlib.import_module('rates').f\nscore = f(1)\n",
                    "rates.py": "def f(x): return x\n"})
        self.recorder("--entry", "app.py", "--import", "--run-id", "low")
        n = starts(self.store().current_snapshot("app.py"), "score =")["id"]
        rid = self.cli("request", "add", "--target", "node:" + n, "--content", "double",
                       "--before", "low", "--human")["request"]["id"]
        self.write({"app.py": "import importlib\nf = importlib.import_module('rates').f\nscore = f(2)\n"})
        self.recorder("--like", "low")
        self.write({"rates.py": "def f(x): return 100 + x\n"})
        answer = self.cli("request", "effect", rid)
        self.assertIn("earlier source", answer["text"])
        self.assertTrue(answer["effect"]["stale"])

    def test_equal_script_exit_codes_do_not_claim_the_output_is_the_same(self):
        self.write({"app.py": "score = 64\nopen('out', 'w').write(str(score))\n"})
        self.recorder("--entry", "app.py", "--import", "--run-id", "low")
        node = starts(self.store().current_snapshot("app.py"), "score =")["id"]
        req = self.cli("request", "add", "--target", "node:" + node, "--content", "ignore negatives",
                       "--before", "low", "--human")["request"]
        self.write({"app.py": "score = 57\nopen('out', 'w').write(str(score))\n"})
        self.recorder("--like", "low")
        effect = self.cli("request", "effect", req["id"])
        self.assertEqual(Path(self.root, "out").read_text(), "57")
        self.assertIn("exit code", effect["text"])
        self.assertEqual(effect["effect"]["result"]["kind"], "exit")
