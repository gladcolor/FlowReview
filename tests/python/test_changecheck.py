"""The quick check of a change: what a Git diff did to the program, told by rules."""

import json
import os
import subprocess
import sys
import unittest

from helpers import CLI, ProjectCase
from flowreview.model import FlowReviewError

BASE = {
    "app/__init__.py": "",
    "app/stats.py": '''
        """Small statistics."""
        import csv

        LIMIT = 10


        def mean(values, skip=0):
            """The mean of the values."""
            values = values[skip:]
            if not values:
                raise ValueError("no values")
            return sum(values) / len(values)


        def load(path):
            with open(path) as f:
                return [float(row[0]) for row in csv.reader(f)]
        ''',
    "app/main.py": '''
        from app.stats import load, mean


        def run(path):
            values = load(path)
            return mean(values, skip=1)


        if __name__ == "__main__":
            print(run("a.csv"))
        ''',
    "tests/test_stats.py": '''
        from app.stats import mean


        def test_mean():
            assert mean([1, 3]) == 2
            assert mean([5]) == 5


        def test_skip():
            assert mean([9, 1, 3], skip=1) == 2
        ''',
}


TOP = """
def tops(rows):
    total = len(rows)

    def top(counter, most=2):
        first = counter[:most]
        return [k / total for k in counter] + first
    return top(rows)


def top(values, key=None):
    global SEEN
    SEEN = values
    return sorted(values, key=key)[-1] + absent
"""


class ChangeCase(ProjectCase):
    def setUp(self):
        super().setUp()
        self.git("init", "-q")
        self.git("config", "core.autocrlf", "false")
        self.write(BASE)
        self.commit("start")

    def git(self, *args):
        done = subprocess.run(["git", "-C", self.root, "-c", "user.name=t", "-c", "user.email=t@example.com",
                               "-c", "commit.gpgsign=false"] + list(args), capture_output=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout.decode("utf-8").strip()

    def path(self, rel):
        return os.path.join(self.root, *rel.split("/"))

    def commit(self, message):
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message)
        return self.git("rev-parse", "HEAD")

    def edit(self, rel, *pairs):
        path = os.path.join(self.root, rel)
        with open(path, encoding="utf-8") as f:
            text = f.read()
        for old, new in pairs:
            self.assertEqual(text.count(old), 1, old)
            text = text.replace(old, new)
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)

    def append(self, rel, text):
        import textwrap
        with open(os.path.join(self.root, rel), "a", encoding="utf-8", newline="\n") as f:
            f.write("\n\n" + textwrap.dedent(text).lstrip("\n"))

    def check(self, **kwargs):
        from flowreview.changecheck import check
        from flowreview.chinese import add
        result = check(self.root, **kwargs)
        add(result)
        self.assertEqual([f["text"] for f in result["findings"] if not f.get("shown")], [], "without Chinese: flowreview/chinese.py")
        self.assertTrue(result.get("summaryShown"), result["summary"])
        return result

    def kinds(self, result, level=None):
        return sorted({f["kind"] for f in result["findings"] if level in (None, f["level"])})

    def one(self, result, kind):
        found = [f for f in result["findings"] if f["kind"] == kind]
        self.assertEqual(len(found), 1, (kind, [(f["kind"], f["text"]) for f in result["findings"]]))
        return found[0]


class NoEarlierVersion(ProjectCase):
    def run_git(self, *args):
        done = subprocess.run(["git", "-C", self.root, "-c", "user.name=t", "-c", "user.email=t@example.com",
                               "-c", "commit.gpgsign=false"] + list(args), capture_output=True)
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_a_folder_the_repository_around_it_does_not_hold(self):
        """A home folder kept in Git is a repository around every project that has none of its own."""
        from flowreview.changecheck import check
        self.write({"notes.txt": "mine", "project/app.py": "x = 1\n"})
        self.run_git("init", "-q")
        self.run_git("add", "notes.txt")
        self.run_git("commit", "-q", "-m", "notes")
        with self.assertRaises(FlowReviewError) as caught:
            check(os.path.join(self.root, "project"))
        self.assertEqual(caught.exception.code, "git-missing")
        self.assertIn("no earlier version", caught.exception.message)


class WhatChanged(ChangeCase):
    def test_nothing_changed(self):
        result = self.check()
        self.assertEqual(result["verdict"], "holds")
        self.assertEqual(result["files"], [])
        self.assertIn("Nothing changed", result["summary"])

    def test_words_and_layout_are_not_behaviour(self):
        self.edit("app/stats.py", ('"""The mean of the values."""', '"""The average.\n\n    Of values."""'),
                  ("    values = values[skip:]", "    # leave out the first ones\n    values = values[ skip : ]"))
        result = self.check()
        self.assertEqual([(f["key"], f["change"]) for f in result["functions"]], [("app/stats.py::mean", "text")])
        self.assertEqual(result["findings"], [])
        self.assertEqual(result["verdict"], "holds")
        self.assertIn("same program", result["summary"])

    def test_type_notes_are_not_behaviour(self):
        self.edit("app/stats.py", ("def mean(values, skip=0):", "def mean(values: list, skip: int = 0) -> float:"))
        self.assertEqual(self.check()["functions"][0]["change"], "text")

    def test_a_changed_step_is_told_with_before_and_after(self):
        self.edit("app/stats.py", ("return sum(values) / len(values)", "return sum(values) / (len(values) - 1)"))
        result = self.check()
        func = result["functions"][0]
        self.assertEqual((func["key"], func["change"]), ("app/stats.py::mean", "changed"))
        self.assertEqual([(d["before"], d["after"]) for d in func["steps"]],
                         [("return sum(values) / len(values)", "return sum(values) / (len(values) - 1)")])
        self.assertEqual(func["steps"][0]["line"], 12)
        self.assertEqual(result["verdict"], "unknown")

    def test_a_step_moved_into_a_condition(self):
        self.edit("app/main.py", ("    values = load(path)\n    return", "    if path:\n        values = load(path)\n    return"))
        steps = self.check()["functions"][0]["steps"]
        self.assertIn(("added", "if path:"), [(s["change"], s["after"]) for s in steps])
        moved = [s for s in steps if s["change"] == "moved"]
        self.assertEqual([s["after"] for s in moved], ["values = load(path)"])

    def test_added_removed_and_renamed_functions(self):
        self.edit("app/stats.py", ("def load(path):", "def read(path):"))
        self.edit("app/main.py", ("import load, mean", "import mean, read"), ("load(path)", "read(path)"))
        self.append("app/stats.py", "def spread(values):\n    return max(values) - min(values)\n")
        result = self.check()
        changes = {f["key"]: (f["change"], f.get("from")) for f in result["functions"]}
        self.assertEqual(changes["app/stats.py::read"], ("moved", "app/stats.py::load"))
        self.assertEqual(changes["app/stats.py::spread"], ("added", None))
        self.assertEqual(self.kinds(result, "wrong"), [])

    def rename(self, *more):
        self.edit("app/stats.py", ("def mean(values", "def average(values"))
        self.edit("app/main.py", ("import load, mean", "import average, load"), ("return mean(values", "return average(values"), *more)
        self.edit("tests/test_stats.py", ("import mean", "import average"), ("mean([1, 3])", "average([1, 3])"),
                  ("mean([5])", "average([5])"), ("mean([9, 1, 3]", "average([9, 1, 3]"))
        result = self.check()
        return result, {f["key"]: f["change"] for f in result["functions"]}

    def test_a_caller_that_follows_a_rename_does_what_it_did(self):
        result, changes = self.rename()
        self.assertEqual(changes, {"app/stats.py::average": "moved", "app/main.py::run": "renames",
                                   "tests/test_stats.py::test_mean": "renames", "tests/test_stats.py::test_skip": "renames"})
        self.assertEqual((result["verdict"], result["findings"]), ("holds", []))

    def test_a_caller_that_follows_a_rename_and_does_something_else_too(self):
        result, changes = self.rename(("skip=1", "skip=2"))
        self.assertEqual(changes["app/main.py::run"], "changed")
        self.assertEqual(result["verdict"], "unknown")

    def test_a_word_in_quotes_is_not_a_name(self):
        self.append("app/main.py", 'def label():\n    return "mean"\n')
        self.commit("label")
        result, changes = self.rename(('return "mean"', 'return "average"'))
        self.assertEqual((changes["app/main.py::run"], changes["app/main.py::label"]), ("renames", "changed"))

    def test_a_function_moved_to_another_file(self):
        self.edit("app/stats.py", ('\n\ndef load(path):\n    with open(path) as f:\n'
                                   '        return [float(row[0]) for row in csv.reader(f)]\n', ""))
        self.write({"app/reading.py": '''
            import csv


            def load(path):
                with open(path) as f:
                    return [float(row[0]) for row in csv.reader(f)]
            '''})
        self.edit("app/main.py", ("from app.stats import load, mean", "from app.reading import load\nfrom app.stats import mean"))
        result = self.check()
        changes = {f["key"]: f["change"] for f in result["functions"]}
        self.assertEqual(changes, {"app/reading.py::load": "moved", "app/main.py": "imports", "app/stats.py": "text"})
        self.assertEqual(self.kinds(result, "wrong"), [])

    def test_two_commits_without_the_working_tree(self):
        first = self.git("rev-parse", "HEAD")
        self.edit("app/stats.py", ("LIMIT = 10", "LIMIT = 20"))
        second = self.commit("limit")
        self.write({"app/stats.py": "this is not python"})
        result = self.check(since=first, until=second)
        self.assertEqual(self.one(result, "value")["after"], "LIMIT = 20")
        self.assertEqual(result["until"]["commit"], second)
        self.assertEqual(self.kinds(result, "wrong"), [])

    def test_a_project_in_a_folder_of_its_repository(self):
        from flowreview.changecheck import check
        self.edit("app/stats.py", ("LIMIT = 10", "LIMIT = 20"))
        self.write({"outside.py": "x = 1\n"})
        result = check(os.path.join(self.root, "app"))
        self.assertEqual([f["path"] for f in result["files"]], ["stats.py"])
        self.assertEqual(self.one(result, "value")["file"], "stats.py")

    def test_no_repository_and_no_such_commit(self):
        from flowreview.changecheck import check
        from flowreview.model import FlowReviewError
        bare = os.path.join(self._base, "bare")
        os.makedirs(bare)
        with self.assertRaises(FlowReviewError) as caught:
            check(bare)
        self.assertEqual(caught.exception.code, "git-missing")
        for ref in ("nowhere", "--output=x"):
            with self.assertRaises(FlowReviewError) as caught:
                self.check(since=ref)
            self.assertEqual(caught.exception.code, "commit-missing")

    def test_it_writes_nothing(self):
        def state():
            out = {}
            for folder, _, names in os.walk(self.root):
                for name in names:
                    path = os.path.join(folder, name)
                    with open(path, "rb") as f:
                        out[path] = f.read()
            return out
        self.edit("app/stats.py", ("LIMIT = 10", "LIMIT = 20"))
        self.append("app/main.py", "import os\nos.remove('nothing')\nraise SystemExit(3)\n")
        before = state()
        self.check()
        self.assertEqual(state(), before)


class Wrong(ChangeCase):
    def test_a_function_that_is_called_top(self):
        self.write({"app/top.py": TOP})
        found = [(f["line"], f["name"]) for f in self.check()["findings"] if f["level"] == "wrong"]
        self.assertEqual(found, [(13, "absent")])                # its parameters and its own names are its own

    def test_a_caller_left_behind(self):
        self.edit("app/stats.py", ("def mean(values, skip=0):", "def mean(values, offset=0):"),
                  ("values[skip:]", "values[offset:]"))
        result = self.check()
        found = [f for f in result["findings"] if f["kind"] == "call"]
        self.assertEqual([(f["file"], f["line"]) for f in found], [("app/main.py", 6), ("tests/test_stats.py", 10)])
        self.assertIn("skip", found[0]["text"])
        self.assertEqual(result["verdict"], "fails")

    def test_too_few_and_too_many_arguments(self):
        self.edit("app/main.py", ("load(path)", "load()"), ("mean(values, skip=1)", "mean(values, 1, 2)"))
        texts = [f["text"] for f in self.check()["findings"] if f["kind"] == "call"]
        self.assertEqual(len(texts), 2)
        self.assertIn("`path`", texts[0])
        self.assertIn("2", texts[1])

    def test_values_by_place_that_land_in_another_argument(self):
        self.edit("app/stats.py", ("def load(path):", "def load(folder, path='x'):"), ("open(path)", "open(folder + path)"))
        found = self.one(self.check(), "shift")
        self.assertEqual((found["file"], found["line"], found["level"]), ("app/main.py", 5, "look"))
        self.assertIn("`path` is taken as `folder`", found["text"])
        self.edit("app/main.py", ("load(path)", "load('', path)"))
        self.assertNotIn("shift", self.kinds(self.check()))

    def test_an_argument_under_another_name_shifts_nothing(self):
        self.edit("app/stats.py", ("def load(path):", "def load(name):"), ("open(path)", "open(name)"))
        self.assertNotIn("shift", self.kinds(self.check()))

    def test_what_a_newer_python_accepts_is_not_called_wrong(self):
        from flowreview.problems import newer
        self.assertTrue(newer("syntax error: f-string expression part cannot include a backslash", "x", (3, 11)))
        self.assertTrue(newer("syntax error: invalid syntax", "type Point = tuple[int, int]", (3, 11)))
        self.assertTrue(newer("syntax error: expected '('", "def first[T](items):", (3, 11)))
        self.assertFalse(newer("syntax error: expected '('", "def first[T](items):", (3, 12)))
        self.assertFalse(newer("syntax error: invalid syntax", "return jsonify({", (3, 11)))

    def test_a_name_that_is_gone(self):
        self.edit("app/stats.py", ("def load(path):", "def read(path):"))
        found = self.one(self.check(), "import")
        self.assertEqual((found["file"], found["line"], found["level"]), ("app/main.py", 1, "wrong"))
        self.assertIn("load", found["text"])

    def test_a_module_that_is_not_there(self):
        self.edit("app/main.py", ("from app.stats import load, mean", "from app.stats import load, mean\nfrom app.helpers import tidy"))
        self.assertIn("app.helpers", self.one(self.check(), "import")["text"])

    def test_a_name_nothing_defines(self):
        self.edit("app/stats.py", ("return sum(values) / len(values)", "return np.mean(values)"))
        found = self.one(self.check(), "name")
        self.assertEqual((found["file"], found["line"], found["function"]), ("app/stats.py", 12, "app/stats.py::mean"))
        self.assertIn("`np`", found["text"])

    def test_an_attribute_a_module_does_not_have(self):
        self.edit("app/main.py", ("from app.stats import load, mean", "from app import stats\nfrom app.stats import load"),
                  ("mean(values, skip=1)", "stats.meen(values)"))
        self.assertIn("meen", self.one(self.check(), "attribute")["text"])

    def test_a_file_that_does_not_parse(self):
        self.edit("app/stats.py", ("    return sum(values)", "    return sum(values"))
        result = self.check()
        found = self.one(result, "syntax")
        self.assertEqual((found["file"], found["level"]), ("app/stats.py", "wrong"))
        self.assertEqual(self.kinds(result, "wrong"), ["syntax"])

    def test_what_was_wrong_before_is_not_of_this_change(self):
        self.append("app/main.py", "def broken():\n    return nothing_defines_this(mean())\n")
        self.commit("broken before")
        self.edit("app/stats.py", ("LIMIT = 10", "LIMIT = 20"))
        self.assertEqual(self.kinds(self.check(), "wrong"), [])

    def test_what_reading_cannot_settle_is_not_called_wrong(self):
        self.write({
            "app/loose.py": '''
                from __future__ import annotations
                import functools
                from dataclasses import dataclass
                from typing import TYPE_CHECKING
                try:
                    from app.fast import quick
                except ImportError:
                    quick = None
                try:
                    unicode
                except NameError:
                    unicode = str
                if TYPE_CHECKING:
                    from app.nowhere import Thing
                from outside_library import *


                @dataclass
                class Point:
                    x: int
                    y: int = 0


                class Base(Unknown):
                    size = 3
                    sizes = [n for n in range(3)]


                class Child(Base):
                    def go(self):
                        return Child(1, 2, three=3), self.whatever(1)


                def decorate(func):
                    return functools.partial(func, 1)


                @decorate
                def two(a, b):
                    return a + b


                def use(load, *args, **kwargs):
                    global counter
                    counter = 1
                    from app.stats import mean as average
                    first = [a for a in args if (b := a)]
                    return (two(2), Point(1), Point(1, 2), load(1, 2, 3), average(*args), average(**kwargs),
                            counter, b, first, __file__, __name__, star_name, lambda q: q + counter)


                def note(x: Later) -> "Thing":
                    return x
                ''',
            "app/lazy.py": "def __getattr__(name):\n    return name\n",
            "app/uses.py": '''
                from app import lazy
                from app.lazy import anything
                from app import stats
                stats.extra = 1


                def go():
                    return lazy.whatever, anything, stats.extra
                ''',
        })
        self.assertEqual(self.kinds(self.check(), "wrong"), [])

    def test_setattr_on_an_object_hides_nothing_and_on_a_module_does(self):
        self.write({"app/a.py": "import json\n\n\ndef fill(x):\n    setattr(x, 'a', json.loads('1'))\n",
                    "app/b.py": "import sys\nimport json\nsetattr(sys.modules[__name__], 'made', 1)\n\n\ndef go():\n    return json, made\n"})
        self.commit("two files")
        self.edit("app/a.py", ("import json", "pass"))
        self.edit("app/b.py", ("import json", "pass"))
        self.assertEqual([(f["file"], f["kind"]) for f in self.check()["findings"] if f["level"] == "wrong"], [("app/a.py", "name")])

    def test_a_package_folder_that_is_itself_the_project(self):
        from flowreview.changecheck import check
        self.write({"app/two.py": "from . import stats\n\n\ndef go():\n    return stats.mean([1])\n"})
        self.commit("relative")
        self.edit("app/stats.py", ("def mean(values, skip=0):", "def average(values, skip=0):"))
        found = [f for f in check(os.path.join(self.root, "app"))["findings"] if f["level"] == "wrong"]
        self.assertIn(("two.py", "attribute"), [(f["file"], f["kind"]) for f in found])

    def test_the_name_of_a_star_import_of_the_project_is_known(self):
        self.write({"app/every.py": "from app.stats import *\n\n\ndef go(values):\n    return mean(values, 0, 1), median(values)\n"})
        result = self.check()
        self.assertEqual(self.kinds(result, "wrong"), ["call", "name"])


class ToLookAt(ChangeCase):
    def test_values_defaults_and_conditions(self):
        self.edit("app/stats.py", ("LIMIT = 10", "LIMIT = 20"), ("skip=0", "skip=1"),
                  ("if not values:", "if len(values) < 2:"))
        result = self.check()
        values = [(f["before"], f["after"]) for f in result["findings"] if f["kind"] == "value"]
        self.assertIn(("LIMIT = 10", "LIMIT = 20"), values)
        self.assertIn(("skip=0", "skip=1"), values)
        self.assertEqual(self.one(result, "condition")["after"], "if len(values) < 2:")
        self.assertEqual({f["level"] for f in result["findings"]} - {"unseen"}, {"look"})

    def test_a_guard_taken_away(self):
        self.edit("app/stats.py", ('    if not values:\n        raise ValueError("no values")\n', ""))
        self.assertIn("no values", self.one(self.check(), "guard")["before"])

    def test_errors_hidden(self):
        self.edit("app/main.py", ("    values = load(path)\n", "    try:\n        values = load(path)\n    except Exception:\n        values = []\n"))
        self.assertEqual(self.one(self.check(), "hidden-error")["file"], "app/main.py")

    def test_an_error_caught_and_raised_again_is_not_hidden(self):
        self.edit("app/main.py", ("    values = load(path)\n",
                                  "    try:\n        values = load(path)\n    except Exception as exc:\n"
                                  "        raise RuntimeError(path) from exc\n"))
        self.assertNotIn("hidden-error", self.kinds(self.check()))

    def test_tests_made_weaker(self):
        self.edit("tests/test_stats.py", ("== 2\n    assert mean([5]) == 5", "== 3"),
                  ("def test_skip():\n    assert mean([9, 1, 3], skip=1) == 2\n", ""))
        result = self.check()
        self.assertEqual(self.kinds(result), ["test-expectation", "test-fewer", "test-removed"])
        self.assertEqual(self.one(result, "test-expectation")["after"], "assert mean([1, 3]) == 3")

    def test_a_test_that_checks_by_a_program_that_must_end_well(self):
        self.append("tests/test_stats.py", """
            def test_nothing():
                subprocess.run(["true"])

            def test_ends_well():
                subprocess.run(["true"], check=True)

            def test_ends_well_too():
                subprocess.check_call(["true"])
            """)
        self.assertEqual([f["function"].partition("::")[2] for f in self.check()["findings"] if f["kind"] == "test-empty"], ["test_nothing"])

    def test_a_test_whose_errors_are_dropped(self):
        self.append("tests/test_stats.py", "def test_steps():\n    got = mean([1, 3])\n    assert got == 2\n")
        self.commit("steps")
        self.edit("tests/test_stats.py", ("    got = mean([1, 3])", "    got = 2\n    try:\n        got = mean([1, 3])\n    except Exception:\n        pass"))
        self.assertIn("without a word", self.one(self.check(), "test-hidden")["text"])

    def test_a_check_that_can_fail_without_a_word(self):
        self.edit("tests/test_stats.py", ("    assert mean([9, 1, 3], skip=1) == 2",
                                          "    try:\n        assert mean([9, 1, 3], skip=1) == 2\n    except Exception:\n        pass"))
        self.assertEqual(self.kinds(self.check(), "look"), ["test-hidden"])

    def test_a_function_emptied_down_to_a_constant(self):
        self.append("app/stats.py", "def report():\n    a = load('a.csv')\n    b = mean(a)\n    print(b)\n    return b\n")
        self.commit("report")
        self.edit("app/stats.py", ("    a = load('a.csv')\n    b = mean(a)\n    print(b)\n    return b\n", "    return 2.5\n"))
        self.assertIn("4 steps", self.one(self.check(), "stub")["text"])

    def test_a_test_that_is_skipped_now(self):
        self.edit("tests/test_stats.py", ("from app.stats", "import pytest\nfrom app.stats"),
                  ("def test_skip", "@pytest.mark.skip\ndef test_skip"))
        self.assertIn("test-skipped", self.kinds(self.check()))

    def test_code_that_stands_in_for_code(self):
        self.append("app/stats.py", '''
            def median(values, axis=None):
                # Placeholder until the real one is written; the scratch files are temporary
                return 0


            def quantile(values, q):
                """Quantile."""
                raise NotImplementedError
            ''')
        result = self.check()
        self.assertEqual({f["function"] for f in result["findings"] if f["kind"] == "stub"},
                         {"app/stats.py::median", "app/stats.py::quantile"})
        self.assertIn("until the real one", self.one(result, "placeholder")["text"])

    def test_made_up_numbers(self):
        self.edit("app/stats.py", ("import csv", "import csv\nimport random"),
                  ("return sum(values) / len(values)", "return sum(values) / len(values) + random.random()"))
        self.assertEqual(self.one(self.check(), "random")["line"], 13)

    def test_new_effects(self):
        self.append("app/main.py", '''
            import os
            import subprocess


            def tidy(folder, command):
                os.remove(folder)
                subprocess.run(command)
                with open(folder, "w") as f:
                    f.write("x")


            tidy("a", "b")
            ''')
        effects = [f["text"] for f in self.check()["findings"] if f["kind"] == "effect"]
        self.assertEqual(len(effects), 3, effects)

    def test_arguments_and_values_that_go_nowhere(self):
        self.edit("app/stats.py", ("def mean(values, skip=0):", "def mean(values, skip=0, weights=None):"),
                  ("    values = values[skip:]\n", "    values = values[skip:]\n    total = sum(values)\n"))
        result = self.check()
        self.assertIn("weights", self.one(result, "unused-argument")["text"])
        self.assertIn("total", self.one(result, "unused-value")["text"])

    def test_a_function_nobody_uses(self):
        self.append("app/stats.py", "def spread(values):\n    return max(values) - min(values)\n")
        self.assertEqual(self.one(self.check(), "unused-function")["function"], "app/stats.py::spread")

    def test_a_function_that_is_found_by_a_name_made_up_at_run_time(self):
        """Of ten functions told as unused in the history of real projects, eight were called like this."""
        new = "def read_csv(job):\n    return job\n"
        for how in ("globals()['read_' + kind](1)", "globals()[f'read_{kind}'](1)", "globals()['read_%s' % kind](1)", "globals().get('read_{}'.format(kind))(1)",
                    "globals()[kind](1)", "[f(1) for name, f in list(globals().items()) if name.startswith(kind)]", "getattr(sys.modules[__name__], kind)(1)"):
            with self.subTest(how=how):
                self.write({"app/jobs.py": "import sys\n\n\ndef start(kind):\n    return %s\n" % how})
                self.commit("jobs")
                self.append("app/jobs.py", new)
                self.assertNotIn("unused-function", self.kinds(self.check()))
        self.write({"app/jobs.py": "def start():\n    return 1\n", "app/main.py": "from app import jobs\n\n\ndef run(kind):\n    return getattr(jobs, 'read_' + kind)(1), getattr(jobs, kind)\n"})
        self.commit("from another file")
        self.append("app/jobs.py", new)
        self.assertNotIn("unused-function", self.kinds(self.check()))
        cls = "class Jobs:\n    def start(self, kind, other):\n        return %s\n"
        for how, main in (("getattr(self, kind)(1)", ""), ("1", "def run(jobs, kind):\n    do = getattr(jobs, kind, None)\n    return do(1)\n"),
                          ("1", "def run(jobs, kind):\n    name = 'read_' + kind\n    return getattr(jobs, name)\n")):
            with self.subTest(how=how, main=main):
                self.write({"app/jobs.py": cls % how, "app/main.py": main})
                self.commit("methods")
                self.write({"app/jobs.py": cls % how + "\n    def read_csv(self, job):\n        return job\n"})
                self.assertNotIn("unused-function", self.kinds(self.check()))
        self.write({"app/jobs.py": cls % "getattr(other, kind), self.__dict__['kind'], vars(self).update(kind=1)", "app/main.py": ""})
        self.commit("the values of another object")
        self.write({"app/jobs.py": cls % "getattr(other, kind), self.__dict__['kind'], vars(self).update(kind=1)" + "\n    def read_csv(self, job):\n        return job\n"})
        self.assertIn("unused-function", self.kinds(self.check()))

    def test_a_name_made_up_for_something_else(self):
        self.write({"app/jobs.py": "def start(kind, item):\n    return globals()['write_' + kind](1), globals()['start'], getattr(item, kind), getattr(item, 'size')\n"})
        self.commit("jobs")
        self.append("app/jobs.py", "def read_csv(job):\n    return job\n")
        self.assertEqual(self.one(self.check(), "unused-function")["function"], "app/jobs.py::read_csv")

    def test_code_after_a_return(self):
        self.edit("app/stats.py", ("    return sum(values) / len(values)", "    return 0\n    return sum(values) / len(values)"))
        self.assertIn("unreachable", self.kinds(self.check()))

    def test_a_library_that_was_not_used_before(self):
        self.write({"requirements.txt": "numpy>=1.20\n"})
        self.commit("requirements")
        self.edit("app/stats.py", ("import csv", "import csv\nimport numpy as np\nimport pandaz"))
        texts = [f["text"] for f in self.check()["findings"] if f["kind"] == "library"]
        self.assertEqual(len(texts), 2)
        self.assertIn("requirements.txt", [t for t in texts if "pandaz" in t][0])
        self.assertNotIn("not named", [t for t in texts if "numpy" in t][0])


class ExpectedToFail(ChangeCase):
    """A test that a wrong call is refused holds a wrong call. Found in the tests of a real library."""

    def test_the_error_is_what_the_test_waits_for(self):
        self.append("tests/test_stats.py", """
            import contextlib
            import unittest

            import pytest

            import app.stats
            from app import main


            def test_refused():
                with pytest.raises(TypeError):
                    mean([1], role=2)
                with pytest.raises((ValueError, TypeError), match="role") as told:
                    mean([1], role=3)
                with contextlib.suppress(KeyError, TypeError):
                    mean([1], role=4)
                with pytest.raises(AttributeError):
                    app.stats.median
                with pytest.raises(Exception):
                    mean()
                pytest.raises(TypeError, lambda: mean([1], role=5))


            class Refused(unittest.TestCase):
                def test_refused(self):
                    with self.assertRaises(TypeError):
                        mean([1], role=6)
                    with self.assertRaisesRegex(NameError, "nowhere"):
                        nowhere()
            """)
        self.assertEqual(self.kinds(self.check(), "wrong"), [])

    def test_another_error_is_not(self):
        self.append("tests/test_stats.py", "import pytest\n\n\ndef test_refused():\n    with pytest.raises(ValueError):\n        mean([1], role=2)\n")
        self.assertEqual(self.kinds(self.check(), "wrong"), ["call"])


class TakenNames(ChangeCase):
    """A definition whose name was in use already. It happened to the author of this rule: a second
    helper called `_alike`, 1300 lines below the first, and every rename stopped the check."""

    MATCH = "\n\ndef near(a, b):\n    return abs(a - b) < 1\n\n\ndef match(xs, ys):\n    return [x for x in xs for y in ys if near(x, y)]\n"

    def told(self, kind):
        found = [f for f in self.check()["findings"] if f["kind"] == kind]
        self.assertEqual(len(found), 1, found)
        return found[0]

    def clean(self):
        self.assertEqual([f["kind"] for f in self.check()["findings"] if f["kind"] in ("defined-twice", "test-replaced", "call")], [])

    def start(self, text):
        self.write({"app/pairs.py": text})
        self.commit("pairs")

    def test_the_callers_of_the_first_get_the_second(self):
        self.start(self.MATCH)
        self.append("app/pairs.py", "import re\n\nWORD = re.compile('near')\n\n\ndef near(result):\n    return result.get('near')\n")
        found = self.told("defined-twice")
        self.assertEqual((found["level"], found["file"]), ("look", "app/pairs.py"))
        self.assertRegex(found["text"], r"^the name `near` was taken: it is defined at line \d+ too, and this definition replaces that one$")
        call = self.told("call")
        self.assertEqual((call["level"], call["function"]), ("wrong", "app/pairs.py::match"))

    def test_what_fits_both_is_a_question(self):
        self.start(self.MATCH)
        self.append("app/pairs.py", "def near(p, q):\n    return p == q\n")
        self.assertEqual((self.told("defined-twice")["level"], self.kinds(self.check(), "wrong")), ("look", []))

    def test_a_call_that_ran_in_between_got_the_first(self):
        self.start(self.MATCH)
        self.append("app/pairs.py", "KNOWN = match([1], [2])\n\n\ndef near(result):\n    return result.get('near')\n")
        self.assertEqual((self.told("defined-twice")["level"], self.kinds(self.check(), "wrong")), ("look", []))

    def test_a_file_that_imports_it(self):
        self.start(self.MATCH)
        self.write({"app/use.py": "from app.pairs import near\n\n\ndef use():\n    return near(1, 2)\n"})
        self.commit("use")
        self.append("app/pairs.py", "def near(result):\n    return result.get('near')\n")
        self.assertEqual({f["function"] for f in self.check()["findings"] if f["kind"] == "call"}, {"app/pairs.py::match", "app/use.py::use"})

    def test_a_test_that_is_never_run_again(self):
        self.append("tests/test_stats.py", "def test_mean():\n    assert mean([2, 4]) == 3\n")
        found = self.told("test-replaced")
        self.assertEqual(found["level"], "look")
        self.assertRegex(found["text"], r"^a test called `test_mean` is defined at line \d+ too: only this one is run$")

    def test_a_method(self):
        self.start("class Box:\n    def size(self):\n        return 1\n\n    def name(self):\n        return 'a'\n")
        self.edit("app/pairs.py", ("        return 'a'\n", "        return 'a'\n\n    def size(self):\n        return 2\n"))
        self.assertIn("`size`", self.told("defined-twice")["text"])

    def test_what_is_meant_to_have_two(self):
        """Each of these binds a name again on purpose."""
        self.start("import functools\nimport typing\n\n\ndef old(x):\n    return x\n")
        self.append("app/pairs.py", """
            class Box:
                @property
                def size(self):
                    return self._size

                @size.setter
                def size(self, value):
                    self._size = value

                def area(self):
                    return 1

                area_before = area

                def area(self):
                    return self.area_before() + 1


            @typing.overload
            def one(x: int) -> int: ...
            @typing.overload
            def one(x: str) -> str: ...
            def one(x):
                return x


            @functools.singledispatch
            def show(x):
                return "?"


            @show.register(int)
            def _(x):
                return "int"


            @show.register(str)
            def _(x):
                return "str"


            def wrapped(x):
                return x


            wrapped = functools.lru_cache(wrapped)


            def kept(x):
                return x


            KEEP = [kept]


            def kept(x):
                return x + 1


            def told(x):
                return x


            def told(x):  # noqa: F811
                return x + 2


            try:
                from math import dist
            except ImportError:
                def dist(a, b):
                    return 0
            """)
        self.clean()

    def test_what_was_there_twice_before(self):
        self.start(self.MATCH + "\n\ndef near(p, q):\n    return p == q\n")
        self.edit("app/pairs.py", ("return p == q", "return p is q"))
        self.clean()


class NotSeen(ChangeCase):
    def test_files_that_are_not_python(self):
        self.write({"config.yaml": "limit: 3\n"})
        found = self.one(self.check(), "other-files")
        self.assertEqual(found["level"], "unseen")
        self.assertIn("config.yaml", found["text"])

    def test_calls_decided_when_the_program_runs(self):
        self.edit("app/main.py", ("mean(values, skip=1)", "eval('mean')(values)"))
        self.assertIn("dynamic", self.kinds(self.check(), "unseen"))

    def test_a_base_that_does_not_parse(self):
        self.write({"app/stats.py": "def broken(:\n"})
        self.commit("broken")
        self.write({"app/stats.py": BASE["app/stats.py"]})
        result = self.check()
        self.assertIn("base-unread", self.kinds(result, "unseen"))
        self.assertEqual(self.kinds(result, "wrong"), [])


class WhatItTouches(ChangeCase):
    def test_entries_and_tests_that_may_reach_it(self):
        self.edit("app/stats.py", ("sum(values) / len(values)", "sum(values) / (len(values) + 1)"))
        impact = self.check()["impact"]
        self.assertEqual([e["entry"] for e in impact["entries"]], ["app/main.py::run"])
        self.assertEqual(sorted(t["key"] for t in impact["tests"]),
                         ["tests/test_stats.py::test_mean", "tests/test_stats.py::test_skip"])

    def test_kept_checks_that_concern_it(self):
        from flowreview.store import Store
        self.write({"a.csv": "1\n2\n3\n"})
        store = os.path.join(self._base, "store")

        def cli(*args):
            done = subprocess.run([sys.executable, "-I", CLI, "--root", self.root, "--store", store] + list(args),
                                  capture_output=True)
            return json.loads(done.stdout)

        def record(*args):
            return subprocess.run([sys.executable, os.path.join(os.path.dirname(CLI), "flowreview_record.py"),
                                   "--root", self.root, "--store", store] + list(args), capture_output=True, cwd=self.root)
        cli("analyze", "--entry", "app/main.py::run")
        done = record("--entry", "app/main.py::run", "--call-json", json.dumps({"args": ["a.csv"], "kwargs": {}}), "--import")
        self.assertEqual(done.returncode, 0, done.stderr)
        run = cli("run", "list")["runs"][0]["runId"]
        kept = cli("scenario", "add", "--run", run, "--title", "Three rows", "--by", "t", "--human")
        self.assertTrue(kept["ok"], kept)
        self.edit("app/stats.py", ("sum(values) / len(values)", "sum(values) / (len(values) + 1)"))
        result = self.check(store=Store(self.root, store))
        items = result["impact"]["kept"]
        self.assertEqual([(k["kind"], k["title"], k["state"]) for k in items], [("scenario", "Three rows", "stale")])
        self.assertEqual(result["verdict"], "unknown")


class AtTheCommandLine(ChangeCase):
    def run_cli(self, *args, stdin=b""):
        return subprocess.run([sys.executable, "-I", CLI, "--root", self.root, "check-change"] + list(args),
                              input=stdin, capture_output=True)

    def test_json_text_and_exit_codes(self):
        self.edit("app/stats.py", ("def load(path):", "def read(path):"))
        done = self.run_cli()
        self.assertEqual(done.returncode, 0)
        self.assertEqual(json.loads(done.stdout)["verdict"], "fails")
        done = self.run_cli("--text", "--exit-code")
        self.assertEqual(done.returncode, 4)
        text = done.stdout.decode("utf-8")
        self.assertTrue(text.startswith("DOES NOT HOLD"), text)
        self.assertIn("app/main.py:1", text)
        self.assertFalse(os.path.exists(os.path.join(self.root, ".flowreview")))


if __name__ == "__main__":
    unittest.main()
