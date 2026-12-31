"""Second reading and plan regressions."""
import json
import os
from pathlib import Path
from unittest import mock

from helpers import ProjectCase
from test_scenarios_review import Review
from test_scenarios import ENTRY, PERSON, SOURCE
from flowreview import checks, query, rules, runs, scenarios
from flowreview.model import FlowReviewError


class Reading(ProjectCase):
    def test_comparison_keeps_folder_even_without_calls(self):
        self.assertEqual(runs._inconsistencies({}, {"cwd": "data"}),
                         [dict(kind="folder", name="cwd", a=".", b="data")])

    def test_lock_files_cannot_redirect_writes(self):
        db = self.store().ensure()
        real = os.path.realpath
        for name, lock in [("reviews.guard", db.reviews_locked()), ("run-a.lock", db.reserve_run("a"))]:
            target = db.path("cache", name)
            def redirect(path, *args, **kwargs):
                return self.root if path == target else real(path, *args, **kwargs)
            with self.subTest(name=name), mock.patch.object(os.path, "realpath", redirect):
                with self.assertRaises(FlowReviewError) as caught, lock:
                    pass
                self.assertEqual(caught.exception.code, "store-corrupt")


class Decisions(Review):
    def click(self, *args, **fields):
        return self.cli("--stdin", *args, stdin=dict(human=True, by="fixture", **fields))

    def ask(self, sid, **fields):
        return self.click("request", "add", "--entry", ENTRY, "--scenario", sid,
                          target="node:" + self.step, content="change", **fields)["request"]["id"]

    def test_two_commands_by_call_or_folder_and_one_otherwise(self):
        sid = self.keep()["id"]
        for name, changes in [("other", dict(call={"args": []})), ("folder", dict(cwd=None)), ("same", {})]:
            with self.subTest(name=name):
                self.db.save_run(dict(self.basis, runId=name, **changes))
                brief = self.cli("request", "show", self.ask(sid, before=name))
                plan = brief["plan"]
                after = plan["items"][2]
                self.assertEqual(after.get("scenario"), sid if name == "same" else None)
                self.assertEqual(plan.get("separate", False), name != "same")
                self.assertIn("Scenario item", brief["text"])
                self.assertEqual("--like " + name in brief["text"], name != "same")
                self.assertIn("--scenario " + sid, brief["text"])

    def test_shared_drop_removal_and_acceptance_history(self):
        sid = self.keep()["id"]
        one, two = self.ask(sid), self.ask(sid)
        self.assertEqual(self.click("scenario", "step", sid, "--drop", self.step)["requests"], [one, two])
        self.click("review", "update", one, "--status", "resolved")
        event = next(r for r in self.db.load_reviews() if r["id"] == one)["history"][-1]
        self.assertEqual([(i["kind"], i["state"]) for i in event["openAtAcceptance"]],
                         [("change", "asked"), ("after", "waiting")])
        self.assertEqual(self.click("scenario", "remove", sid)["requests"], [two])

    def test_history_survives_missing_file_but_existing_contradiction_counts(self):
        sid = self.keep()["id"]
        self.recorder("--entry", ENTRY, "--cwd", str(self.folder), "--import", "--run-id", "other")
        ck = checks.add(self.db, ENTRY, self.step, "basis", "stay", PERSON, human=True)
        rl = rules.add(self.db, ENTRY, self.step, "basis", "other", "same", "stay", PERSON, human=True)
        last = checks.evaluate(ck, self.basis, self.graph)
        last.pop("reachVerified", None)
        checks.note_result(self.db, ck["id"], last)
        rid = self.ask(sid, checks=ck["id"], rules=rl["id"])
        Path(self.db.run_path("basis")).unlink()
        b = query.bundle(self.db, ENTRY)
        for row in [b["checks"][0], b["rules"][0], b["scenarios"][0], *b["requests"][rid]["plan"]["items"][3:]]:
            self.assertTrue(row["historical"])
            self.assertIn(row["state"], ("ok", "pass"))
        self.db.save_run(dict(self.basis, observations=[], coverage={"mode": "partial"}))
        self.assertEqual(checks.for_entry(self.db)[0]["state"], "not-comparable")
        self.assertEqual(scenarios.listing(self.db)[0]["state"], "not-known")

    def test_bad_calls_are_usage_errors_before_import(self):
        for raw in ["{", "", "@missing", "null", "false", '{"args":1}', '{"kwargs":[]}',
                    '{"argv":[]}', '{"other":0}', '{"args":[NaN]}']:
            with self.subTest(raw=raw):
                p = self.invoke("--entry", ENTRY, "--cwd", str(self.folder), "--call-json", raw)
                self.assertEqual(p.returncode, 1, p.stderr)
                self.assertNotIn("Traceback", p.stderr)
                self.assertEqual(json.loads(p.stderr)["error"]["code"], "usage")
                self.assertFalse(self.marker.exists())

    def test_script_words_and_list(self):
        self.write({"words.py": "import sys\nprint(repr(sys.argv[1:]))\ndef main(x): return x\n"})
        self.recorder("--entry", "words.py::main", "--call-json", "[1]")
        self.recorder("--entry", "words.py", "--call-json", '{"argv":[4]}', status=1)
        words = ["--", "hello world", "--", "--root", "", "--"]
        stdout, _ = self.recorder("--entry", "words.py", "--", *words)
        self.assertEqual(stdout.strip(), repr(words))

    def test_multiple_scenarios_each_have_a_command_and_an_answer(self):
        one = self.keep()["id"]
        self.recorder("--entry", ENTRY, "--cwd", str(self.folder), "--import", "--run-id", "other")
        two = scenarios.add(self.db, "other", "Other", PERSON, human=True, reach=[self.first])["id"]
        rid = self.click("request", "add", "--entry", ENTRY, "--scenario", one, "--scenario", two,
                         target="node:" + self.step, content="change")["request"]["id"]
        def show():
            return self.cli("request", "show", rid)
        plan = show()["plan"]
        self.assertEqual(plan["scenarios"], [one, two])
        self.assertEqual(plan["beforeRun"], "basis")
        self.assertEqual(plan["items"][2]["scenario"], one)
        for sid in (one, two):
            self.assertEqual(show()["text"].count("--scenario " + sid), 1)
        self.assertNotIn("--like ", show()["text"])
        self.assertEqual(self.click("request", "plan", rid, "--scenario", two, "--scenario", one)
                         ["plan"]["beforeRun"], "other")
        self.recorder("--scenario", two, "--changed-inputs")
        self.assertEqual(self.click("request", "plan", rid, scenarios=[two, one])["plan"]["beforeRun"], "basis")
        self.write({"trial.py": SOURCE.replace("+ 1", "+ 2")})
        self.recorder("--scenario", one, "--run-id", "edited", status=5)
        self.recorder("--scenario", two)
        plan = show()["plan"]
        self.assertEqual([(i["scenario"], i["state"]) for i in plan["items"][3:]], [(two, "ok"), (one, "not-known")])
        self.assertEqual(plan["open"], 1)
        self.assertEqual(self.click("scenario", "step", one, "--drop", self.step)["requests"], [rid])
        self.assertTrue(show()["plan"]["settled"])
        self.assertEqual(self.click("scenario", "remove", two)["requests"], [rid])
        self.assertEqual(show()["plan"]["open"], 1)

    def test_legacy_singular_plan_and_multiple_unmatched(self):
        one = self.keep()["id"]
        rid = self.ask(one)
        records = self.db.load_reviews()
        spec = records[0]["request"]["verification"]
        spec.pop("scenarios", None)
        spec["scenario"] = one
        self.db.save_reviews(records)
        self.assertEqual(self.cli("request", "show", rid)["plan"]["scenarios"], [one])
        two = scenarios.add(self.db, "basis", "Other", PERSON, human=True, reach=[])["id"]
        self.db.save_run(dict(self.basis, runId="another", cwd=None))
        self.click("request", "plan", rid, scenarios=[one, two], before="another")
        brief = self.cli("request", "show", rid)
        self.assertEqual(brief["text"].count("--scenario "), 2)
        self.assertEqual(brief["text"].count("--like another"), 1)
        self.assertTrue(brief["plan"]["separate"])
        for value in [[one, "invalid"], [{}], "invalid"]:
            err = self.cli("--stdin", "request", "plan", rid, expect_ok=False,
                           stdin=dict(human=True, by="fixture", scenarios=value))
            self.assertEqual(err["error"]["code"], "plan-invalid")
        self.assertEqual(self.cli("request", "show", rid)["plan"]["scenarios"], [one, two])


class Preview(ProjectCase):
    def test_scenario_question_and_answer(self):
        import make_preview_data as preview
        with mock.patch.object(preview, "OUT", self.root):
            preview.plan_scenario()
            self.assertEqual(os.environ["GIT_CEILING_DIRECTORIES"], self._base)
            for name in ("question", "settled"):
                data = json.loads(Path(self.root, "demo-plan-scenario-" + name + ".json").read_text(encoding="utf8"))
                self.assertEqual(set(data["runs"]), {"r_plan_before", "r_plan_after"})
                before = data["runs"]["r_plan_before"]["graphVersion"]
                self.assertTrue(data["versions"][before]["overlays"]["r_plan_before"]["applies"])
            multi = json.loads(Path(self.root, "demo-plan-scenarios.json").read_text(encoding="utf8"))
            plan = multi["bundle"]["requests"][multi["ids"]["request"]]["plan"]
            self.assertEqual([i["state"] for i in plan["items"] if i["kind"] == "scenario"], ["not-known", "ok"])
            self.assertEqual(plan["open"], 1)
            preview.write("order.json", {"call": {"kwargs": {"z": 2, "a": 1}}})
            self.assertEqual(list(json.loads(Path(self.root, "order.json").read_text())["call"]["kwargs"]), ["z", "a"])

