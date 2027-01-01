"""A report held against the change it speaks of, and its numbers against the results."""

import json
import os
import subprocess
import sys
import unittest

from helpers import CLI
from test_changecheck import ChangeCase


class ReportCase(ChangeCase):
    def told(self, report, **kwargs):
        result = self.check(report=report, **kwargs)
        return [f for f in result["findings"] if f["kind"].startswith("report-")], result

    def texts(self, report, kind=None, level=None):
        return [f["text"] for f in self.told(report)[0]
                if kind in (None, f["kind"]) and level in (None, f["level"])]


class SaidAndDone(ReportCase):
    def setUp(self):
        super().setUp()
        self.edit("app/stats.py", ("LIMIT = 10", "LIMIT = 20"), ("sum(values) / len(values)", "sum(values) / (len(values) + 1)"))

    def test_a_true_report_has_nothing_against_it(self):
        self.assertEqual(self.texts("I changed `mean()` in `app/stats.py`: it divides by one more, and `LIMIT` is 20 now."), [])

    def test_changed_and_not_said(self):
        found, result = self.told("I tidied up `app/main.py` a little.")
        unsaid = [f for f in found if f["kind"] == "report-unsaid"]
        self.assertEqual(len(unsaid), 1)
        self.assertEqual(unsaid[0]["file"], "app/stats.py")
        self.assertIn("mean", unsaid[0]["text"])
        self.assertIn("LIMIT = 20", unsaid[0]["text"])

    def test_the_file_is_named_and_what_stands_out_is_not(self):
        self.assertIn("LIMIT = 20", self.texts("Changed `mean` in app/stats.py.", "report-unsaid")[0])

    def test_said_and_not_done(self):
        texts = self.texts("I updated `mean` and `LIMIT`. I also fixed `load()`, and updated app/main.py.", "report-claim")
        self.assertEqual(len(texts), 2, texts)
        self.assertIn("`load`", "".join(texts))
        self.assertIn("app/main.py", "".join(texts))

    def test_things_that_are_not_there(self):
        report = "I changed `mean` and `LIMIT`.\n\n- Added `trimmed_mean()` for outliers.\n- Added tests in `tests/test_trim.py`.\n"
        found, result = self.told(report)
        self.assertEqual(sorted((f["kind"], f["level"], f["report"]["line"]) for f in found),
                         [("report-name", "wrong", 3), ("report-path", "wrong", 4)])
        self.assertEqual(result["verdict"], "fails")

    def test_a_place_past_the_end_of_a_file(self):
        self.assertIn("400", self.texts("Changed `mean` and `LIMIT`, see app/stats.py:400.", "report-path")[0])

    def test_plans_and_denials_claim_nothing(self):
        report = ("I changed `mean` and `LIMIT`. I did not change `load`. You could add `weighted_mean` next. "
                  "没有修改 `load`。建议新增 `robust_mean()`。")
        self.assertEqual([f for f in self.told(report)[0] if f["level"] == "wrong"], [])
        self.assertEqual(self.texts(report, "report-claim"), [])

    def test_chinese(self):
        texts = self.texts("修改了 `mean` 和 `LIMIT`，新增了 `trimmed_mean()`，修复了 `load`。所有测试通过。")
        self.assertEqual(len(texts), 3, texts)

    def test_removed_and_still_there(self):
        self.assertIn("still defined", self.texts("Changed `mean` and `LIMIT`; removed `load`.", "report-claim")[0])

    def test_tests_that_pass_are_not_taken_on_trust(self):
        found, _ = self.told("Changed `mean` and `LIMIT`. All 12 tests pass.")
        self.assertEqual([(f["kind"], f["level"]) for f in found], [("report-tests", "unseen")])

    def test_the_same_behaviour_it_says(self):
        text = self.texts("Pure refactor of `mean` and `LIMIT`, no functional changes.", "report-same")[0]
        self.assertIn("LIMIT = 10", text)

    def test_ways_to_say_that_nothing_changed(self):
        from flowreview.reportcheck import _SAME
        for said in ("The output is unchanged.", "Results stay exactly the same.", "It gives the same results as before.", "No behavioural changes", "a pure refactor",
                     "计算结果不变", "输出完全一致", "结果和之前一样", "行为没有变化", "数值保持不变", "只是重构"):
            self.assertTrue(_SAME.search(said), said)
        for said in ("The results changed.", "结果变了", "结果更好", "the same file", "Results are in out.csv", "结果见表"):
            self.assertFalse(_SAME.search(said), said)

    def test_blocks_of_code_and_addresses_are_not_claims(self):
        report = "Changed `mean` and `LIMIT`.\n\n```python\nadded = nowhere.py\n```\nSee https://example.org/x/gone.py for more.\n"
        self.assertEqual(self.texts(report), [])

    def test_tests_made_weaker_without_a_word(self):
        self.edit("tests/test_stats.py", ("== 2\n    assert mean([5]) == 5", "== 3"))
        self.assertTrue([t for t in self.texts("Changed `mean` and `LIMIT`.", "report-unsaid") if "less" in t])


class NoTests(ReportCase):
    def test_a_project_without_tests_cannot_pass_them(self):
        self.git("rm", "-q", "-r", "tests")
        self.commit("no tests")
        self.edit("app/stats.py", ("LIMIT = 10", "LIMIT = 20"))
        found, _ = self.told("Set `LIMIT` to 20 in app/stats.py. All tests pass.")
        self.assertEqual([(f["kind"], f["level"]) for f in found], [("report-tests", "wrong")])


class Numbers(ReportCase):
    def setUp(self):
        super().setUp()
        self.write({"out/scores.csv": "model,f1,recall,n\na,0.87312,0.9141,12503\nb,-3.217,0.5,48\n",
                    "out/more.json": '{"share": 0.4215, "big": 1234567}'})

    def look(self, text):
        from flowreview.reportcheck import numbers
        got = numbers(text, [os.path.join(self.root, "out")], self.root)
        return {k: [r["text"] for r in got[k]] for k in ("found", "missing", "short")}, got

    def test_rounding_percent_and_thousands(self):
        kinds, got = self.look("F1 was 0.873 and recall 91.4%, on 12,503 images; the share is 42.15 %, 1.23 million in all. It fell by 3.22.")
        self.assertEqual(kinds, {"found": ["0.873", "91.4%", "12,503", "42.15 %", "1.23 million", "3.22"], "missing": [], "short": []})
        self.assertEqual((got["found"][0]["file"], got["found"][0]["at"]), ("out/scores.csv", 2))

    def test_a_number_no_file_has(self):
        kinds, got = self.look("The model reached an F1 of 0.912.\nRecall was 91.4%.")
        self.assertEqual(kinds["missing"], ["0.912"])
        self.assertEqual(got["missing"][0]["line"], 1)

    def test_what_is_not_a_result(self):
        kinds, _ = self.look("# 3.2 Results\n\n1. As Table 4 and Fig. 12 show (Smith et al., 2021), on 2026-12-29 with version 1.4.2 [17], "
                             "see app/stats.py:123 and `conv1d_64`.")
        self.assertEqual(kinds, {"found": [], "missing": [], "short": []})

    def test_small_numbers_say_little(self):
        kinds, _ = self.look("We ran 3 models and 48 cities.")
        self.assertEqual(kinds, {"found": [], "missing": [], "short": ["3", "48"]})


class AtTheCommandLine(ReportCase):
    def cli(self, *args, stdin=""):
        return subprocess.run([sys.executable, "-I", CLI, "--root", self.root] + list(args),
                              input=stdin.encode("utf-8"), capture_output=True)

    def test_a_report_on_stdin_with_the_change(self):
        self.edit("app/stats.py", ("LIMIT = 10", "LIMIT = 20"))
        done = self.cli("check-change", "--report", "-", "--text", stdin="Added `nothing_like_it()`.")
        text = done.stdout.decode("utf-8")
        self.assertTrue(text.startswith("DOES NOT HOLD"), text)
        self.assertIn("report line 1", text)

    def test_a_report_alone_with_its_numbers(self):
        self.write({"out/scores.csv": "a,0.87312\n", "report.md": "F1 is 0.912, see `app/gone.py`.\n"})
        done = json.loads(self.cli("check-report", "report.md", "--against", "out").stdout)
        self.assertTrue(done["ok"], done)
        self.assertEqual(done["verdict"], "unknown")
        self.assertEqual([n["text"] for n in done["numbers"]["missing"]], ["0.912"])
        self.assertEqual([f["kind"] for f in done["findings"]], ["report-path", "report-number"])
        text = self.cli("check-report", "report.md", "--against", "out", "--text").stdout.decode("utf-8")
        self.assertIn("0.912", text)

    def test_numbers_a_notebook_printed(self):
        self.write({"out/fit.ipynb": '{\n "cells": [\n  {"outputs": [{"text": ["R2 = 0.8731"]},\n   {"data": {\n'
                                     '    "image/png": "iVBOR+5512/x"\n   }}]}]}\n',
                    "report.md": "R2 is 0.873 with 5512 rows."})
        done = json.loads(self.cli("check-report", "report.md", "--against", "out").stdout)["numbers"]
        self.assertEqual(([n["text"] for n in done["found"]], [n["text"] for n in done["missing"]]), (["0.873"], ["5512"]))

    def test_a_report_that_is_not_there(self):
        done = json.loads(self.cli("check-report", "nowhere.md").stdout)
        self.assertEqual(done["error"]["code"], "report-missing")

    def test_the_hook_reads_the_last_message(self):
        self.edit("app/stats.py", ("LIMIT = 10", "LIMIT = 20"))
        event = {"hook_event_name": "Stop", "cwd": self.root, "last_assistant_message": "Added `nothing_like_it()`."}
        done = self.cli("check-change", "--hook", stdin=json.dumps(event))
        self.assertEqual(done.returncode, 0)
        self.assertIn("nothing_like_it", json.loads(done.stdout)["systemMessage"])

    def test_the_hook_says_nothing_when_nothing_changed_and_never_fails(self):
        self.assertEqual(self.cli("check-change", "--hook", stdin="{}").stdout, b"")
        done = subprocess.run([sys.executable, "-I", CLI, "--root", self._base, "check-change", "--hook"], input=b"not json", capture_output=True)
        self.assertEqual((done.returncode, done.stdout), (0, b""))

    def test_the_hook_says_once_that_there_is_nothing_to_compare_with(self):
        import tempfile
        with tempfile.TemporaryDirectory(dir=self._base) as folder:
            def hook():
                return subprocess.run([sys.executable, "-I", CLI, "--root", folder, "check-change", "--hook"],
                                      input=b"{}", capture_output=True).stdout
            self.assertIn("NOT CHECKED", json.loads(hook())["systemMessage"])
            self.assertEqual(hook(), b"")

    def test_the_commits_it_can_start_from(self):
        first = self.git("rev-parse", "HEAD")
        self.git("branch", "-M", "main")
        self.git("checkout", "-q", "-b", "work")
        self.edit("app/stats.py", ("LIMIT = 10", "LIMIT = 20"))
        self.commit("raise the limit | twice")
        done = json.loads(self.cli("check-change", "--commits").stdout)
        self.assertEqual([c["subject"] for c in done["commits"]], ["raise the limit | twice", "start"])
        self.assertEqual(done["branch"], {"commit": first, "name": "main"})


if __name__ == "__main__":
    unittest.main()
