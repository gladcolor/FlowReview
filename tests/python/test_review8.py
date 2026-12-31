"""A trace can leave entry unknown. A historical result can be stale at birth."""
import io
import json
import sys
from unittest import mock

from test_review5_plan import Scenario
from flowreview import changereq, checks, effect, recorder, rules, scenarios
from test_run_files import FLOW, Kept, PERSON


class Evidence(Scenario):
    def test_trace_and_partial_record(self):
        self.ask()
        graph = self.change()
        run = self.record("after")
        step = {"node": {"id": self.node}}
        for partial in (False, True):
            if partial:
                run["coverage"] = {"mode": "partial"}
                run["observations"] = []
            else:
                next(o for o in run["observations"] if o["node"] == self.node)["unproven"] = True
            self.db.save_run(run)
            for name, state in [
                ("check", checks.evaluate(step, run, graph)["status"]),
                ("rule", rules.evaluate(step, run, run, graph)["status"]),
                ("after", self.item("after")["state"]),
            ]:
                with self.subTest(partial=partial, reader=name):
                    self.assertEqual(state, "unproven")
            st = self.state()
            with self.subTest(partial=partial, reader="request"):
                self.assertNotIn("notReachedIn", st)
                self.assertEqual(st["unprovenIn"], ["after"])
                self.assertNotIn("reached", st["since"]["steps"][0])
            with self.subTest(partial=partial, reader="effect"):
                self.assertTrue(st["effect"]["target"]["unproven"])
                self.assertNotIn("not reached", effect.text(st["effect"]))
            with self.subTest(partial=partial, reader="brief"):
                text = changereq.brief(self.db, self.rid)["text"]
                self.assertIn("does not show whether", text)
                self.assertNotIn("not reached", text)
        run["coverage"] = {"mode": "line-trace", "files": ["job5.py"]}
        self.db.save_run(run)
        self.assertEqual(self.item("after")["state"], "not-reached")
        self.assertEqual(self.state()["notReachedIn"], ["after"])

    def test_a_saved_miss_is_rechecked_without_rewriting_history(self):
        self.ask()
        run = self.before
        next(o for o in run["observations"] if o["node"] == self.node)["unproven"] = True
        self.db.save_run(run)
        last = dict(status="not-reached", graphVersion=run["graphVersion"],
                    contentDigest=run["codeVersion"]["contentDigest"])
        for module, key, read in ((checks, "checks", checks.for_entry), (rules, "rules", rules.listing)):
            with self.subTest(kind=key):
                result = dict(last, runId="before") if module is checks else dict(last, runs=["before"] * 2)
                item = dict(id="old", entry="job5.py::run", node={"id": self.node}, lastRun=result)
                self.db.write_json(self.db.path(module.FILE), {"schema": "flowreview." + key + "/1", key: [item]})
                self.assertEqual(read(self.db)[0]["state"], "unproven")
                self.assertEqual(module.get(self.db, "old"), item)

    def test_moving_source_on_the_second_call_keeps_the_rule_comparison(self):
        self.ask("""\
            from pathlib import Path
            def run(x=1):
                y = 1
                if x == 2 and Path('save').exists():
                    p = Path(__file__)
                    p.write_text(p.read_text() + '# saved')
                return y
        """)
        self.record("two", call_args=[2])
        rule = rules.add(self.db, "job5.py::run", self.node, "before", "two", "same", "same", PERSON, human=True)
        self.write({"save": "yes"})
        p = self.invoke("--rule", rule["id"])
        self.assertIn("PASS", p.stdout)
        self.assertEqual(p.returncode, 5, p.stderr)
        self.assertIn("source changed", p.stdout.splitlines()[-1])
        self.assertTrue(json.loads(p.stderr.splitlines()[-1])["sourceMoved"])
        self.assertEqual(rules.listing(self.db)[0]["state"], "stale")


class Replay(Kept):
    def test_folder_override_is_a_usage_error_even_before_lookup(self):
        for flag in ("--check", "--rule"):
            with self.subTest(flag=flag):
                _, result = self.record(flag, "absent", "--cwd", ".", status=1)
                self.assertEqual(result["error"]["code"], "usage")

    def test_moved_results_warn_even_when_a_miss_takes_precedence(self):
        check = checks.add(self.db, FLOW, self.step, "basis", "same", PERSON, human=True)
        scenario = self.keep()
        for flag, item, status, line in [
                ("--check", check, 5, "PASS"), ("--scenario", scenario, 5, "REACHED"),
                ("--scenario", scenario, 4, "NOT REACHED")]:
            with self.subTest(flag=flag, status=status):
                if status == 4:
                    self.write({"work/data.txt": "a"})
                out, summary = self.record(flag, item["id"], *(["--changed-inputs"] if status == 4 else []),
                                           status=status, mode="comment")
                self.assertTrue(summary["sourceMoved"])
                self.assertIn(line, out)
                self.assertIn("source changed", out.splitlines()[-1])

    def test_remove_between_execution_and_note(self):
        item = self.keep()
        real = recorder.record

        def remove(*args, **kwargs):
            result = real(*args, **kwargs)
            scenarios.remove(self.db, item["id"], PERSON, human=True)
            return result

        self.addCleanup(sys.modules.pop, "flow", None)
        with mock.patch.object(recorder, "record", remove), mock.patch.object(sys, "stderr", io.StringIO()) as err:
            code = recorder.main(["--root", self.root, "--scenario", item["id"], "--run-id", "during"])
        self.assertEqual(code, 1)
        self.assertEqual(self.db.load_run("during")["status"], "ok")
        self.assertEqual(scenarios.listing(self.db), [])
        error = json.loads(err.getvalue().splitlines()[-1])["error"]
        self.assertEqual(error["code"], "scenario-removed")
        self.assertEqual(error["message"], "the entry ran and its run during is in the store; "
                         "the scenario was removed meanwhile and nothing was noted")
