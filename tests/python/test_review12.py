"""Review 12. A word in the task is not necessarily an instruction."""

import os
import subprocess
import sys
from unittest.mock import patch

from helpers import CLI, PYDIR
from test_changecheck import ChangeCase
from flowreview import changecheck, taskcheck


class Review12(ChangeCase):
    def read(self, *tasks, want=None):
        # Give each wording exactly the same Git change.
        change = changecheck._Check(self.root, "HEAD", None, None)
        result = change.result()
        for task in tasks:
            with self.subTest(task=task):
                rows = taskcheck.check(task, result, change.before, change.after, change.scan)
                self.assertEqual([(r["level"], r["kind"]) for r in rows], want or [], rows)

    def changed_mean(self):
        self.edit("app/stats.py", ("skip=0", "skip=2"))

    def test_conditions_and_examples(self):
        self.changed_mean()
        self.read("If no rows are skipped, don't change `mean`.", "When disabled don't touch `mean`.",
                  "如果还支持旧版，别改 `mean`。", "If time permits, add `save_report()`.",
                  "Add `save_report()`, if needed.", "For example, add `save_report()`.",
                  "例如，新增 `save_report`。", "除非必要，否则别动 `mean`。", "Don't touch `mean`, except for skip.",
                  "Examples:\n- Add `save_report()`", "Only if needed:\n  - Do not change `mean`.")

    def test_whose_instruction(self):
        self.changed_mean()
        self.read("`load` should never change `mean`.", "The wrapper must work without modifying `mean`.",
                  "程序运行时不要改 `mean`。", "I didn't say don't change `mean`.",
                  "不是说别动 `mean`。", 'Last time I said "do not change `mean`".',
                  "上次你说“不要改 `mean`”。", 'print("do not change `mean`")', "[ERROR] Don't touch `mean`.")

    def test_context_before_a_break(self):
        self.changed_mean()
        self.read("文案写成“为了兼容，请不要修改 `mean`”，函数本身按上面说的改。",
                  'The customer wrote: "In general, don\'t change `mean`."',
                  "`load` should validate first and never change `mean`.", "用户点保存时，别改 `mean`。",
                  "Do not change `mean`, only its default argument.",
                  "Don't change `mean`, but it's OK to change its defaults.", "If possible, add `save_report()`.",
                  "`load` should stay unchanged and `mean` must take a different default.")

    def test_comma_in_call(self):
        self.changed_mean()
        self.read("Add `save_report(path, rows)` to app/stats.py.", want=[("wrong", "asked-missing")])

    def test_alternative_files(self):
        self.changed_mean()
        self.read("Create app/quick.py, or use the existing helpers.", "新建 app/quick.py，或者复用现有函数。")

    def test_what_stays(self):
        self.changed_mean()
        self.read("Do not leave `mean` unchanged.", "Don't keep `mean` as it is.", "不要保持 `mean` 不变。",
                  "Keep `load` as it is and change `mean`.", "Keep `mean` intact apart from skip.",
                  "`mean` 保持不变的部分请写注释。", "`mean` 不要改名。", "`mean` 不要改变返回类型。")

    def test_not_a_definition(self):
        self.changed_mean()
        self.read("The app should create tmp/cache.py on startup.", "运行时创建 tmp/cache.py。",
                  "建议新增 `save_report`。", "可以新增 `save_report`，也可以复用现有函数。",
                  "Add `save_report()` to the README as an example.", "新增 `save_report` 的说明。",
                  "Create summary.xlsx at runtime.", "Create summary.xlsx.", "Add `CodeExample` to docs/api.md.")

    def test_non_python_names(self):
        self.write({"web/panel.js": "function showPanel() { return 2 }\n"})
        self.read("Add `showPanel()` in web/panel.js.", "在 web/panel.js 新增 `showPanel`。", "Add `showPanel()`.")

    def test_qualified_tests(self):
        self.edit("tests/test_stats.py", ("]) == 2", "]) >= 2"))
        self.read("Do not change tests just to make them pass.", "If only docs changed, do not update tests.",
                  "不要改测试，除非预期值过时。")

    def test_qualified_libraries(self):
        self.edit("app/stats.py", ("import csv", "import csv\nimport requests"))
        self.read("No new dependencies, except requests.", "No new packages in production builds.",
                  "The last patch added no new dependencies.", "不要引入新依赖，requests 除外。",
                  "Don't add new dependencies, other than requests.")

    def test_database_is_not_a_library(self):
        self.edit("app/stats.py", ("import csv", "import csv\nimport requests"))
        self.read("不要使用数据库。", "不要引入 numpy 依赖。")

    def test_existing_dependency(self):
        self.write({"requirements.txt": "requests\n"})
        self.commit("already required")
        self.edit("app/stats.py", ("import csv", "import csv\nimport requests"))
        self.read("Use requests. No new dependencies.", "不要添加新的依赖。")
        self.edit("app/stats.py", ("import requests", "import requests\nimport rich"))
        self.read("No new dependencies.", want=[("look", "asked-not-to")])      # in no list; it can have another name there
        self.edit("app/stats.py", ("\nimport rich", ""))
        self.read("Standard library only.", want=[("wrong", "asked-not-to")])

    def test_namesakes(self):
        self.write({"a/io.py": "def parse_line(): return 1", "ba/io.py": "def parse_line(): return 2",
                    "grid.py": "class Grid:\n    def render(self): return 1\nclass Tree:\n    def render(self): return 2"})
        self.commit("two parsers and two methods")
        self.edit("ba/io.py", ("return 2", "return 30"))
        self.edit("grid.py", ("return 1", "return 40"))
        self.read("Do not touch `parse_line` in a/io.py.", "不要改 a/io.py 里的 `parse_line`。",
                  "不要动 `Tree.render`。")
        # which of them is meant is for a person to say
        self.read("Don't touch io.py.", "Don't touch `parse_line`.", "Do not edit `render`.", want=[("look", "asked-not-to")])
        self.read("不要改 ba/io.py 中的 `parse_line`。", "Never change `Grid.render`.", want=[("wrong", "asked-not-to")])
        # The other edit to parse_line really is beyond this task.
        self.read("`Tree.render` 的逻辑不变，改 `Grid.render` 即可。", want=[("look", "asked-beyond")])

    def test_file_survives_a_rename_inside(self):
        self.edit("app/stats.py", ("def mean", "def average"))
        self.read("Do not delete app/stats.py.", "不要删除 app/stats.py。")

    def test_local_is_not_the_constant(self):
        self.edit("app/stats.py", ("values = values[skip:]", "LIMIT = 3\n    values = values[LIMIT:]"))
        self.read("Don't change `LIMIT`.")
        self.commit("a local")
        self.append("app/main.py", "for LIMIT in range(3):\n    LIMIT = LIMIT + 1")
        self.edit("app/main.py", ("skip=1", "skip=3"))
        self.assertEqual([f for f in self.check(asked="Don't change `LIMIT` in app/stats.py.")["findings"] if f["kind"].startswith("asked-not")], [])

    def test_negative_values(self):
        self.edit("app/stats.py", ("LIMIT = 10", "LIMIT = 23"))
        self.read("Don't set LIMIT to 24.", "LIMIT 不要设为 24。", "设为 23，别设为 24。")

    def test_other_edits_are_not_renames_or_the_given_value(self):
        self.changed_mean()
        self.read("Don't change `mean`'s public name.", "No need to change `mean` to 30.")

    def test_named_constant(self):
        self.edit("app/stats.py", ("LIMIT = 10", "LIMIT = 23"))
        self.read("Don't change LIMIT.", "不要改 LIMIT。", want=[("wrong", "asked-not-to")])

    def test_file_named_api(self):
        self.write({"docs/api.md": "start"})
        self.commit("docs")
        self.write({"docs/api.md": "more"})
        self.read("Don't touch docs/api.md.", "不要改 docs/api.md。", want=[("wrong", "asked-not-to")])

    def test_lists_and_postfix(self):
        self.changed_mean()
        self.read("Do not change `load`, `mean` or `run`.", "只调文档，`mean` 别动。", "保持 `mean` 不变。",
                  want=[("wrong", "asked-not-to")])

    def test_move_file(self):
        os.rename(os.path.join(self.root, "app/stats.py"), os.path.join(self.root, "stats_new.py"))
        self.read("不要移动 app/stats.py。", "Don't move app/stats.py.", want=[("wrong", "asked-not-to")])

    def test_task_is_not_a_report(self):
        result = self.check(asked="Create app/report.py.")
        self.assertEqual(result["verdict"], "fails")
        self.assertNotIn("the report was read", result["summary"])

    def test_stdin_has_one_reader(self):
        for args, data in [(("--stdin", "check-change"), b'{"task": []}'),
                           (("--stdin", "check-change", "--asked", "-"), b'{"task":"Create x.py."}'),
                           (("check-change", "--asked", "-", "--report", "-"), b"Create x.py.")]:
            with self.subTest(args=args):
                proc = subprocess.run([sys.executable, "-I", CLI, "--root", self.root, *args], input=data, capture_output=True)
                self.assertEqual(proc.returncode, 1, proc.stdout)
                self.assertIn(b"payload-invalid", proc.stdout)

    def test_task_limits(self):
        # Don't let an unbounded pattern hang the suite if the guard goes missing.
        with patch.object(taskcheck, "sentences", side_effect=AssertionError("unbounded task")):
            for task in ("change " + " " * 100000 + "x", "Add `missing_fn()`.\n" * 60000):
                found = taskcheck.check(task, {"functions": []}, None, None, None)
                self.assertEqual([(f["level"], f["kind"]) for f in found], [("unseen", "asked-unread")])     # not read, and said so

    def test_the_way_prompts_are_written(self):
        self.changed_mean()
        self.read("**Do not** change `mean`.", "Do **not** change `mean`.", "- [ ] Do NOT change `mean`", "IMPORTANT: do not change `mean`!",
                  "千万不要改 `mean`。", "注意：不要改 `mean`。", "另外，请不要动 `mean`。", "And finally, don't touch `mean`.",
                  "Tidy `run`, only change `load`; don't touch `mean`.", "重要：绝对不能改 `mean`！",
                  want=[("wrong", "asked-not-to")])
        self.assertTrue(all(("wrong", "asked-not-to") in [(f["level"], f["kind"]) for f in self.check(asked=task)["findings"]] for task in (
            "I would like you to tidy `load` without changing `mean`.", "Please speed up `load` without touching `mean`.", "Add logging to `load` without changing `mean`.")))

    def test_the_ways_a_new_function_is_asked_for(self):
        self.changed_mean()
        self.read("Add a function `save_report(path)` that writes the numbers.", "Create a new helper called `save_report()`.", "Implement `save_report(path)`: one line for each group.",
                  "Add `save_report()` next to `mean`.", "新增一个函数 `save_report()`，返回路径。", "新增 `save_report()` 函数，用来保存结果。",
                  "Add `save_report()` and `mean` to app/stats.py.", "Add the class `ReportWriter` for this.", want=[("wrong", "asked-missing")])
        self.read("Add `save_report()` to the docs.", "Add a test for `save_report()`.", "Add `save_report()` to the list in the README.", "新增 `save_report()` 函数的说明。",
                  "Add a comment that names `save_report()`.", "Add support for `save_report()`.", "Add a function that does what `save_report()` did.")

    def test_a_document_that_changed_hides_nothing(self):
        self.changed_mean()
        self.write({"README.md": "How to run it."})
        self.read("Add `save_report()`.", want=[("wrong", "asked-missing")])
        self.write({"README.md": "Call save_report from the shell."})
        self.read("Add `save_report()`.")

    def test_a_function_that_went_to_another_file(self):
        self.write({"app/more.py": "def helper(x):\n    return [x, x + 1, x * 2]\n"})
        self.commit("a helper")
        os.remove(os.path.join(self.root, "app/more.py"))
        self.write({"app/other.py": "def helper(x):\n    return [x, x + 1, x * 2]\n"})
        self.read("Do not touch `helper`.", want=[("wrong", "asked-not-to")])

    def test_repeated_contents(self):
        # A short non-match used to try two readings of every final s.
        code = ("import sys; sys.path.insert(0, sys.argv[1]); from flowreview.taskcheck import _WORDS_BEFORE; "
                "assert _WORDS_BEFORE.fullmatch('the contents of '); "
                "assert not _WORDS_BEFORE.fullmatch('contents ' * 90 + 'bad')")
        subprocess.run([sys.executable, "-I", "-c", code, PYDIR], check=True, timeout=5)
