"""The sentences of the quick check in Chinese (flowreview/chinese.py)."""

import inspect
import json
import re
import subprocess
import sys
import unittest

from helpers import CLI
from test_changecheck import ChangeCase
from flowreview import changecheck
from flowreview.chinese import HEADINGS, TABLE, chinese, sentences


class Table(unittest.TestCase):
    def test_every_hole_of_a_chinese_sentence_is_one_of_the_english_one(self):
        for en, zh in TABLE:
            with self.subTest(en=en):
                holes = set(re.findall(r"\{(\w+)[#!]?\}", en))
                self.assertLessEqual(set(re.findall(r"\{(\w+)\}", zh)), holes)
                self.assertTrue(re.search(r"[\u4e00-\u9fff]", zh))

    def test_what_is_named_stays_as_it_is(self):
        self.assertEqual(chinese("`gone` is imported from app/a.py, which does not define it"), "从 app/a.py 导入 `gone`，但那里没有定义它")
        self.assertEqual(chinese("another value: 1 → 2, 3 → 4 and 2 more"), "值变了：1 → 2, 3 → 4 等，另有 2 个")
        self.assertEqual(chinese("deletes: `os.remove(x)`, and 3 more like it"), "删除：`os.remove(x)`，类似的还有 3 处")
        self.assertEqual(chinese("a.py changed and nothing in the report names it: the code outside functions, mean"), "a.py 变了，但报告里没有提到它：函数之外的代码, mean")

    def test_a_sentence_in_another_one(self):
        self.assertEqual(chinese("the task says to add no library: `rich` was not used in this project before"), "任务要求不要增加新的库：项目以前没有用过 `rich`")
        self.assertEqual(chinese("the report says that the behaviour stays the same: “No change.”. Against it: `a = 1` → `a = 2`; the condition is another one"),
                         "报告说行为没有变：“No change.”。与此不符的有：`a = 1` → `a = 2`；条件变了")

    def test_what_is_not_in_the_table_is_left_to_the_english(self):
        self.assertIsNone(chinese("a sentence nobody wrote down"))
        self.assertIsNone(sentences("Nothing changed. A sentence nobody wrote down."))
        self.assertEqual(sentences("Nothing changed."), "没有任何改动。")


class Headings(unittest.TestCase):
    def test_everything_the_text_is_put_together_from(self):
        said = inspect.getsource(changecheck.text)
        found = set(re.findall(r'say\("([^"]+)"', said)) | set(re.findall(r'"(%d \w+)"', said)) | set(changecheck.HEADS.values())
        self.assertGreater(len(found), 15)
        self.assertEqual({en for en in found if en not in HEADINGS}, set())
        for en, zh in HEADINGS.items():
            self.assertEqual(re.findall(r"%[sd]", en), re.findall(r"%[sd]", zh), en)


class Command(ChangeCase):
    def test_the_text_and_the_hook(self):
        self.edit("app/stats.py", ("LIMIT = 10", "LIMIT = 12"))
        ask = [sys.executable, "-I", CLI, "--root", self.root, "check-change", "--lang", "zh"]
        out = subprocess.run(ask + ["--text"], capture_output=True).stdout.decode("utf-8")
        for part in ("无法判断", "HEAD → 当前文件夹，1 个文件", "值得看（1）", "值变了：10 → 12", "改动（1）"):
            self.assertIn(part, out)
        told = subprocess.run(ask + ["--hook"], input=b'{"hook_event_name": "Stop"}', capture_output=True).stdout
        self.assertIn("无法判断", json.loads(told)["systemMessage"])

    def test_the_chinese_stands_beside_the_english_when_it_is_asked_for(self):
        self.edit("app/stats.py", ("LIMIT = 10", "LIMIT = 12"))

        def ask(*more):
            done = subprocess.run([sys.executable, "-I", CLI, "--root", self.root, "check-change"] + list(more), capture_output=True)
            return json.loads(done.stdout.decode("utf-8"))
        out = ask("--lang", "zh")
        value = self.one(out, "value")
        self.assertEqual((value["text"], value["shown"]), ("another value: 10 → 12", "值变了：10 → 12"))
        self.assertIn("没有发现错误", out["summaryShown"])
        self.assertIn("another value", out["told"])                 # what goes to an assistant stays as it was
        self.assertNotIn("shown", self.one(ask(), "value"))


if __name__ == "__main__":
    unittest.main()
