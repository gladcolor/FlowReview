"""A plan names a kept way to run. Only answers in the store count."""
from test_scenarios_review import Review
from test_scenarios import ENTRY, PERSON, SOURCE
from flowreview import changereq, query, reviews, runs, scenarios


class Planned(Review):
    def setUp(self):
        super().setUp()
        self.sc = self.keep()
        self.sid = self.sc["id"]
        self.rid = reviews.add(self.db, ENTRY, "node", self.step, "request", "Increase", "ai:fixture")["id"]

    def say(self, action="plan", ok=True, **fields):
        # As sent by the host on a person's press.
        target = [self.rid] if action == "plan" else []
        payload = dict(human=True, by="fixture", scenario=self.sid)
        if not target:
            payload.update(content="Another", target="node:" + self.step)
        return self.cli("--stdin", "request", action, *target, stdin=dict(payload, **fields), expect_ok=ok)

    def state(self):
        return query.bundle(self.db, ENTRY)["requests"][self.rid]["plan"]

    def item(self):
        return next(i for i in self.state()["items"] if i["kind"] == "scenario")

    def test_edited_statement_needs_the_person_then_the_same_run_counts(self):
        result = self.say()
        self.assertEqual(result["plan"]["scenario"], self.sid)
        self.assertEqual(result["plan"]["beforeRun"], "basis")
        self.assertTrue(self.item()["ok"])
        self.assertFalse(self.state()["settled"])
        self.write({"trial.py": SOURCE.replace("+ 1", "+ 2")})
        self.save(ENTRY)
        self.assertEqual(self.item()["state"], "stale")
        self.launch(self.sc, "--run-id", "again", status=5)
        self.assertEqual(self.item()["state"], "not-known")
        self.assertEqual(self.item()["notKnown"], scenarios.get(self.db, self.sid)["lastRun"]["notKnown"])
        brief = changereq.brief(self.db, self.rid)
        self.assertEqual(brief["plan"]["open"], 1)
        self.assertIn("It is this step", brief["text"])
        self.assertIn("--scenario " + self.sid, brief["text"])
        self.assertNotIn("--like ", brief["text"])
        self.assertEqual(changereq.listing(self.db)[0]["plan"], self.state())
        self.marker.unlink()
        scenarios.accept_step(self.db, self.sid, self.step, PERSON, human=True)
        self.assertTrue(self.state()["settled"])
        self.assertTrue(query.bundle(self.db, ENTRY, self.graph["graphVersion"])["requests"][self.rid]["plan"]["settled"])
        self.assertEqual(self.item()["run"], "again")
        self.assertFalse(self.marker.exists())
        self.assertEqual(self.db.load_reviews()[0]["status"], "open")

    def test_add_is_atomic_and_person_only(self):
        for fields, code in [({"scenario": "missing"}, "plan-invalid"),
                             ({"scenario": [self.sid]}, "plan-invalid"),
                             ({"human": False, "author": "ai:fixture"}, "human-required")]:
            with self.subTest(fields=fields):
                self.assertEqual(self.say("add", False, **fields)["error"]["code"], code)
        self.assertEqual(len(self.db.load_reviews()), 1)
        result = self.say("add")
        self.assertEqual(result["request"]["request"]["verification"], result["plan"])
        self.assertEqual(result["plan"]["scenario"], self.sid)
        self.assertEqual(result["plan"]["beforeRun"], "basis")

    def test_repeated_scenario_option_is_refused(self):
        repeated = self.cli("--stdin", "request", "plan", self.rid, "--scenario", self.sid,
                            "--scenario", self.sid, stdin={"human": True, "by": "fixture"}, expect_ok=False)
        self.assertEqual(repeated["error"]["code"], "plan-invalid")

    def test_closed_request(self):
        records = self.db.load_reviews()
        records[0]["status"] = "resolved"
        self.db.save_reviews(records)
        self.assertEqual(self.say(ok=False)["error"]["code"], "request-invalid")

    def test_id_must_be_whole_and_of_this_entry(self):
        self.write({"second.py": "def run(): return 1\n"})
        self.recorder("--entry", "second.py::run", "--import", "--run-id", "second")
        other = scenarios.add(self.db, "second", "Other", PERSON, human=True)
        for sid in (other["id"], "missing", self.sid + "," + self.sid):
            with self.subTest(sid=sid):
                self.assertEqual(self.say(ok=False, scenario=sid)["error"]["code"], "plan-invalid")
        self.by_hand([self.sc, self.sc])
        self.assertEqual(self.say(ok=False)["error"]["code"], "plan-invalid")

    def test_removed_and_damaged_do_not_disappear_from_the_plan(self):
        self.say()
        for saved, state in [([dict(self.sc, reads=[])], "damaged"), ([], "removed")]:
            self.by_hand(saved)
            with self.subTest(state=state):
                self.assertFalse(self.item()["ok"])
                self.assertEqual(self.item()["state"], state)
                text = changereq.brief(self.db, self.rid)["text"]
                self.assertNotIn("--scenario ", text)
                self.assertNotIn("--like ", text)

    def test_last_only_then_an_explicit_choice_then_no_fit(self):
        self.launch(self.sc, "--run-id", "latest")
        self.assertEqual(self.say()["plan"]["beforeRun"], "latest")
        self.assertEqual(self.say(before="basis")["plan"]["beforeRun"], "basis")
        self.write({"trial.py": SOURCE + "# different text\n"})
        self.launch(self.sc, "--run-id", "different")
        result = self.say()["plan"]
        self.assertIsNone(result["beforeRun"])
        self.assertEqual([i["kind"] for i in self.state()["items"]], ["change", "scenario"])
        self.assertIn("No run from before", changereq.brief(self.db, self.rid)["text"])
        self.assertEqual(self.say(before="basis")["plan"]["beforeRun"], "basis")

    def test_readiness_is_distinct_from_a_waived_result(self):
        self.say()
        self.write({"work/data.txt": "abcd"})
        self.assertTrue(self.item()["ok"])
        self.assertEqual(self.item()["problems"][0]["kind"], "input-changed")
        self.launch(self.sc, "--changed-inputs", "--run-id", "waived")
        self.write({"work/data.txt": "abc"})
        self.assertIsNone(self.say()["plan"]["beforeRun"])
        self.assertEqual(self.item()["state"], "other-files")
        self.assertTrue(self.item()["changedInputs"])
        self.assertNotIn("--changed-inputs", changereq.brief(self.db, self.rid)["text"])
        self.assertEqual(self.say(ok=False, before="waived")["error"]["code"], "plan-invalid")

    def test_imported_basis_is_a_recipe_only(self):
        runs.import_run(self.db, self.handed_in(), origin="import")
        other = scenarios.add(self.db, "handed", "Elsewhere", PERSON, human=True)
        self.assertIsNone(self.say(scenario=other["id"])["plan"]["beforeRun"])
        self.assertEqual(self.item()["state"], "not-run")
        self.assertTrue(self.item()["imported"])
        self.assertEqual(self.say(ok=False, before="handed")["error"]["code"], "plan-invalid")

    def test_moved_source_and_failed_runs_cannot_supply_the_before(self):
        for fields, flag in [({"sourceMoved": True}, "stale"), ({"status": "failed"}, "failed")]:
            with self.subTest(state=flag):
                self.db.save_run(dict(self.basis, **fields))
                self.by_hand([dict(self.sc, lastRun=dict(self.sc["lastRun"], **fields))])
                self.assertIsNone(self.say()["plan"]["beforeRun"])
                self.assertEqual(self.item()["state"], flag)
                if flag == "stale":
                    self.assertTrue(self.item()["sourceMoved"])

    def test_a_waiver_even_when_files_match_cannot_settle(self):
        self.launch(self.sc, "--changed-inputs", "--run-id", "waived")
        self.assertNotEqual(scenarios.listing(self.db)[0]["state"], "ok")
        self.assertIsNone(self.say()["plan"]["beforeRun"])
        self.assertTrue(self.item()["waived"])
