"""What was asked for, held against what changed."""

import json
import subprocess
import sys

from helpers import CLI
from test_changecheck import ChangeCase


class TaskCase(ChangeCase):
    def asked(self, task):
        return [(f["level"], f["kind"], f["text"]) for f in self.check(asked=task)["findings"] if f["kind"].startswith("asked-")]

    def kinds_of(self, task):
        return sorted({(level, kind) for level, kind, _ in self.asked(task)})


class WhatMustStay(TaskCase):
    def setUp(self):
        super().setUp()
        self.edit("app/stats.py", ("return sum(values) / len(values)", "return round(sum(values) / len(values), 3)"))

    def test_a_thing_that_was_to_stay_and_changed(self):
        for task in ("Speed up `load`. Do not change `mean`.", "Speed up load(); don't touch app/stats.py", "Never modify the function `mean`.",
                     "Make `load` faster without changing `mean`.", "Leave `mean` as it is.", "Keep `mean` unchanged, please.",
                     "Do not change anything in `mean`.", "Do not change `mean` in app/stats.py.", "`mean` must stay as it is.",
                     "Faster, but you must not change mean().", "不要改 app/stats.py 里的 `mean`。", "- Leave mean() alone",
                     "加快 `load`，不要改 `mean`。", "请勿修改 app/stats.py。", "`mean` 保持不变。", "Don’t change `load` or `mean`."):
            with self.subTest(task=task):
                self.assertIn(("wrong", "asked-not-to"), self.kinds_of(task))

    def test_a_thing_that_was_to_stay_and_did(self):
        for task in ("Round `mean`. Do not change `load`.", "Round the result of `mean`, but leave app/main.py alone.",
                     "把 `mean` 的结果保留三位小数，不要改 `load`。", "Do not forget to round `mean`.", "Why not change `mean`?",
                     "If you change `mean`, do not break `load`.", "`mean` must not return more than three digits.", "`mean` 不能返回超过三位小数。",
                     "Don't forget to update `mean`.", "Do not remove `mean`.", "`load` must not change `mean`.", "不要删除 `mean`。",
                     "Do not change `mean` in app/main.py.", "Do not only change `mean`.", "No need to change `mean`.",
                     "Do not change how `mean` treats an empty list.", "If possible, do not change `mean`.", "`mean` 的签名保持不变。",
                     "不要改 app/main.py 里的 `mean`。", "Do not change the signature of `mean`.", "不要忘了修改 `mean`。",
                     "I did this:\n```\ndo not change `mean`\n```"):
            with self.subTest(task=task):
                self.assertNotIn("wrong", [level for level, _, _ in self.asked(task)], self.asked(task))

    def test_a_sentence_with_more_to_it_is_quoted(self):
        for task in ("Do not change how `mean` treats an empty list.", "If possible, do not change `mean`.", "No need to change `mean`.", "不用改 `mean`。"):
            with self.subTest(task=task):
                found = [f for f in self.asked(task) if f[1] == "asked-not-to"]
                self.assertEqual([level for level, _, _ in found], ["look"])
                self.assertIn("the task says “", found[0][2])

    def test_what_was_not_to_go(self):
        self.edit("app/stats.py", ("def mean(values", "def average(values"))
        self.edit("app/main.py", ("import load, mean", "import average, load"), ("return mean(", "return average("))
        self.edit("tests/test_stats.py", ("import mean", "import average as mean"))
        self.assertIn(("wrong", "asked-not-to"), self.kinds_of("Round it. Do not rename `mean`."))
        self.assertIn(("wrong", "asked-not-to"), self.kinds_of("取三位小数，不要删除 `mean`。"))

    def test_the_arguments_were_to_stay(self):
        self.edit("app/stats.py", ("skip=0", "skip=0, digits=3"))
        for task in ("Round `mean`, do not change its signature.", "Round `mean`. Do not change the public API.", "不要改变 `mean` 的参数。"):
            with self.subTest(task=task):
                self.assertIn(("look", "asked-not-to"), self.kinds_of(task))
        self.assertNotIn("asked-not-to", [k for _, k in self.kinds_of("Do not change the parameters of `load`.")])

    def test_a_value_that_was_to_stay(self):
        self.edit("app/stats.py", ("LIMIT = 10", "LIMIT = 12"))
        self.assertIn(("wrong", "asked-not-to"), self.kinds_of("Round `mean`. Do not change `LIMIT`."))
        self.assertIn(("wrong", "asked-not-to"), self.kinds_of("`LIMIT` 不变。"))

    def test_words_only_are_no_change_of_a_function(self):
        self.commit("rounded")
        self.edit("app/stats.py", ('"""The mean of the values."""', '"""The mean of some values."""'))
        self.assertEqual(self.asked("Explain `mean` better, do not change `load`."), [])

    def test_the_tests(self):
        self.edit("tests/test_stats.py", ("assert mean([1, 3]) == 2", "assert mean([1, 3]) > 1"))
        for task in ("Round `mean`. Do not change the tests.", "Round `mean` without modifying existing tests.", "给 `mean` 取三位小数，不要改测试。"):
            with self.subTest(task=task):
                self.assertIn(("wrong", "asked-not-to"), self.kinds_of(task))
        self.assertEqual(self.asked("Round `mean` and change its tests."), [])

    def test_new_tests_are_no_change_of_the_tests(self):
        self.append("tests/test_stats.py", "def test_round():\n    assert mean([1, 1, 2]) == 1.333")
        self.assertEqual(self.asked("Round `mean`. Do not change the existing tests."), [])

    def test_no_new_library(self):
        self.edit("app/stats.py", ("import csv", "import csv\nimport requests"))
        for task in ("Round `mean`, no new dependencies.", "Round `mean`. Do not add third-party packages.", "`mean` 取三位小数，不要引入新的依赖。"):
            with self.subTest(task=task):
                self.assertIn(("wrong", "asked-not-to"), self.kinds_of(task))

    def test_the_same_results(self):
        self.edit("app/stats.py", ("skip=0", "skip=1"))
        for task in ("Refactor `mean` without changing its behaviour.", "Clean up `mean`; the results must stay the same.", "重构 `mean`，不要改变结果。"):
            with self.subTest(task=task):
                self.assertIn(("look", "asked-same"), self.kinds_of(task))


class WhatWasWanted(TaskCase):
    def test_what_was_to_be_added(self):
        self.append("app/stats.py", "def median(values):\n    return sorted(values)[len(values) // 2]")
        self.assertEqual(self.asked("Add `median(values)` to app/stats.py."), [])
        for task in ("Add `median` and `spread_of(values)` to app/stats.py.", "Create app/report.py.", "新增 `spread_of()` 函数。"):
            with self.subTest(task=task):
                self.assertIn(("wrong", "asked-missing"), self.kinds_of(task))
        for task in ("Add `median`. Perhaps add `spread_of(values)` too, if it is easy.", "Add `median`; it writes `out/result.csv`.",
                     "Add `median` to app/stats.py, and create `medians.csv` with it.", "Do not add `spread_of(values)`."):
            with self.subTest(task=task):
                self.assertNotIn("asked-missing", [k for _, k in self.kinds_of(task)])

    def test_what_was_to_go(self):
        self.append("app/stats.py", "OTHER = 1")
        self.assertEqual([k for k in self.kinds_of("Remove `load`.") if k[1] == "asked-missing"], [("look", "asked-missing")])

    def test_a_value(self):
        self.edit("app/stats.py", ("LIMIT = 10", "LIMIT = 25"))
        self.assertEqual(self.asked("Set LIMIT to 25."), [])
        self.assertEqual(self.asked("把 LIMIT 改为 25。"), [])
        self.assertIn(("look", "asked-value"), self.kinds_of("Raise `LIMIT` to 20."))
        self.assertIn(("look", "asked-value"), self.kinds_of("把 `LIMIT` 改为 20。"))
        for task in ("Raise `LIMIT`. See section 3 of issue 20 and Python 3.12.", "Set `LIMIT` to 5 minutes.", "Change LIMIT from 10 to 25.",
                     "Set `LIMIT` to 25, or to 30.", "Make `LIMIT` start at 1 or be 0."):
            with self.subTest(task=task):
                self.assertEqual(self.asked(task), [])
        self.edit("app/stats.py", ("LIMIT = 25", "LIMIT = 0.05"))
        self.assertEqual(self.asked("Set `LIMIT` to 5%."), [])

    def test_a_value_in_a_file_that_is_not_read(self):
        self.write({"config.yml": "limit: 20\n"})
        self.assertNotIn(("look", "asked-value"), self.kinds_of("Set the limit to 20 in config.yml."))


class WhereItWent(TaskCase):
    def test_named_and_not_touched(self):
        self.edit("app/stats.py", ("LIMIT = 10", "LIMIT = 12"))
        for task in ("Make `load` skip empty rows.", "`load` should skip empty rows.", "Fix the bug in `load`.", "让 `load` 跳过空行。"):
            with self.subTest(task=task):
                self.assertIn(("look", "asked-untouched"), self.kinds_of(task))
        # named to explain, or in what a program printed
        for task in ("The limit is too low, see `load` for why.", "It fails.\n  File \"app/stats.py\", line 3, in load\nValueError: fix `load`"):
            with self.subTest(task=task):
                self.assertNotIn(("look", "asked-untouched"), self.kinds_of(task))

    def test_changed_and_not_asked_for(self):
        self.write({"app/plot.py": "def draw(rows):\n    return len(rows)\n"})
        self.commit("a plot")
        self.edit("app/stats.py", ("float(row[0])", "float(row[-1])"))
        self.edit("app/plot.py", ("len(rows)", "len(rows) + 1"))
        found = self.asked("Let `load` read the last column.")
        self.assertEqual([(level, kind) for level, kind, _ in found], [("look", "asked-beyond")])
        self.assertIn("draw", found[0][2])
        self.assertEqual([k for _, k, _ in self.asked("Let `load` read the last column. Do not change `mean`. Keep it short.")], ["asked-beyond"])
        self.assertEqual([k for _, k, _ in self.asked("Updated README.md")], [])      # there is none
        # another sentence asks for something that has no name here: this can be it
        self.assertEqual(self.asked("Let `load` read the last column. The picture is one short."), [])
        self.assertEqual(self.asked("让 `load` 读最后一列。图上少了一个点。"), [])
        # named in plain words, or connected with what is named: nothing to say
        self.assertEqual(self.asked("Let `load` read the last column and draw one more."), [])

    def test_a_caller_and_a_helper_go_with_it(self):
        self.edit("app/stats.py", ("return [float(row[0]) for row in csv.reader(f)]", "return [first_of(row) for row in csv.reader(f)]"))
        self.append("app/stats.py", "def first_of(row):\n    return float(row[0])")
        self.edit("app/main.py", ("values = load(path)", "values = list(load(path))"))
        self.assertEqual(self.asked("Tidy `load`."), [])

    def test_only_this(self):
        self.edit("app/stats.py", ("float(row[0])", "float(row[-1])"))
        self.edit("app/main.py", ("skip=1", "skip=2"))
        for task in ("Only change `load`.", "Read the last column. Change only `load`.", "只修改 `load`。"):
            with self.subTest(task=task):
                self.assertEqual(self.kinds_of(task), [("look", "asked-beyond")])
        for task in ("Make `load` read the last column and change nothing else.", "Fix `load`; do not touch anything else.", "修复 `load`，不要改其他地方。",
                     "Fix `load` and leave everything else as it is."):
            with self.subTest(task=task):
                self.assertIn(("look", "asked-beyond"), self.kinds_of(task))
        self.assertEqual(self.asked("Only change app/stats.py and app/main.py."), [])
        self.assertEqual(self.asked("Not only change `load`, also `run`."), [])
        self.assertNotIn("change only", str(self.asked("Fixed `load`, nothing else changed.")))

    def test_a_task_in_plain_words_says_nothing(self):
        self.edit("app/stats.py", ("LIMIT = 10", "LIMIT = 12"))
        for task in ("", "Make it better.", "Fix the bug I told you of yesterday.", "把它改好一点。", "Use the `pandas` way."):
            with self.subTest(task=task):
                self.assertEqual(self.asked(task), [])


class AtTheCommandLine(TaskCase):
    def cli(self, *args, feed=b""):
        done = subprocess.run([sys.executable, "-I", CLI, "--root", self.root] + list(args), input=feed, capture_output=True)
        return done.returncode, done.stdout.decode("utf-8")

    def test_from_a_file_and_from_the_page(self):
        self.edit("app/stats.py", ("skip=0", "skip=1"))
        self.write({"task.md": "Do not change `mean`.\n"})
        self.commit("the task")
        self.edit("app/stats.py", ("skip=1", "skip=2"))
        code, out = self.cli("check-change", "--asked", "task.md", "--text", "--exit-code")
        self.assertEqual(code, 4)
        self.assertIn("the task says to leave `mean` as it is, and it changed", out)
        code, out = self.cli("--stdin", "check-change", feed=json.dumps({"task": "Do not change `mean`.", "said": "Changed `mean`."}).encode())
        self.assertEqual(json.loads(out)["verdict"], "fails")
        code, out = self.cli("check-change", "--asked", "gone.md")
        self.assertEqual((code, json.loads(out)["error"]["code"]), (1, "task-missing"))
