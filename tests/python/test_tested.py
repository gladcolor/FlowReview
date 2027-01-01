"""The project's own tests as evidence for a change: which passed, and what they executed."""

import json
import os
import subprocess
import sys
import unittest
import warnings
from unittest import mock

from helpers import CLI, REPO, ProjectCase
from flowreview import changecheck, given, tested, testrun
from flowreview.project import Project
from flowreview.store import Store
from test_changecheck import BASE, ChangeCase

RECORD = os.path.join(REPO, "python", "flowreview_record.py")

try:
    import pytest  # noqa: F401
    PYTEST = True
except ImportError:
    PYTEST = False

UNIT = {"tests/test_stats.py": '''
    import unittest

    from app.stats import mean


    class Mean(unittest.TestCase):
        def test_mean(self):
            self.assertEqual(mean([1, 3]), 2)

        def test_skip(self):
            self.assertEqual(mean([9, 1, 3], skip=1), 2)
    '''}


class TestedCase(ChangeCase):
    """Tests written for unittest, so that they run with or without pytest."""

    def setUp(self):
        super().setUp()
        quick = mock.patch.dict(os.environ, PYTEST_DISABLE_PLUGIN_AUTOLOAD="1")      # what else is installed here takes a second each time
        quick.start()
        self.addCleanup(quick.stop)
        self.write(UNIT)
        self.commit("tests for unittest")

    def changed(self, *args, expect=None):
        done = subprocess.run([sys.executable, RECORD, "--root", self.root, "--changed"] + list(args),
                              capture_output=True, text=True, encoding="utf-8", errors="replace",
                              env=dict(os.environ, PYTHONIOENCODING="utf-8"))
        if expect is not None:
            self.assertEqual(done.returncode, expect, done.stdout + done.stderr)
        return done.stdout + done.stderr

    def swap(self, rel, old, new):
        self.edit(rel, (old, new))

    def result(self, **more):
        return changecheck.check(self.root, "HEAD", store=Store(self.root), **more)

    def of(self, result, kind):
        return [f for f in result["findings"] if f["kind"] == kind]


class WhatRan(TestedCase):
    def test_a_test_that_starts_a_program(self):
        self.write({"app/tool.py": "import sys\n\n\ndef run(x):\n    return x + 1\n\n\nif __name__ == '__main__':\n    print(run(int(sys.argv[1])))\n",
                    "tests/test_tool.py": """
                        import os
                        import subprocess
                        import sys
                        import unittest

                        import app.tool

                        TOOL = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app", "tool.py")


                        class Tool(unittest.TestCase):
                            def test_it(self):
                                for _ in range(2):
                                    self.assertEqual(int(subprocess.check_output([sys.executable, "-I", TOOL, "3"])) % 1, 0)

                            def test_another_program(self):
                                subprocess.call(["git", "--version"])
                                self.assertTrue(app.tool.run)
                        """})
        self.commit("a tool")
        self.swap("app/tool.py", "return x + 1", "return x + 2")
        self.changed(expect=5)
        result = self.result()
        self.assertEqual([f["text"] for f in self.of(result, "tests-cut")],
                         ["1 test started Python programs, which are not followed: what is said not to have run may have run there"])
        self.assertEqual(len(self.of(result, "not-run")), 1)

    def test_a_change_that_its_tests_execute_holds(self):
        self.swap("app/stats.py", "return sum(values) / len(values)", "total = sum(values)\n    return total / len(values)")
        self.assertEqual(self.result()["verdict"], "unknown")
        said = self.changed(expect=0)
        self.assertIn("HOLDS", said)
        self.assertIn("2 passed, 0 failed", said)

    def test_the_step_no_test_executed_is_named(self):
        self.swap("app/stats.py", 'raise ValueError("no values")', "return 0.0")
        self.changed(expect=5)
        found = self.of(self.result(), "not-run")
        self.assertEqual(len(found), 1)
        self.assertIn("return 0.0", found[0]["text"])
        self.assertEqual((found[0]["file"], found[0]["line"]), ("app/stats.py", 11))

    def test_a_function_no_test_calls(self):
        with open(os.path.join(self.root, "app", "stats.py"), "a", encoding="utf-8") as f:
            f.write("\n\ndef spread(values):\n    return max(values) - min(values)\n")
        self.changed("--tests", "all", expect=5)
        found = self.of(self.result(), "not-run")
        self.assertEqual([f["function"] for f in found], ["app/stats.py::spread"])
        self.assertIn("no test and no kept run executed it", found[0]["text"])

    def test_a_test_that_fails_is_wrong(self):
        self.swap("app/stats.py", "/ len(values)", "/ (len(values) + 1)")
        said = self.changed(expect=4)
        self.assertIn("DOES NOT HOLD", said)
        found = self.of(self.result(), "tests-fail")
        self.assertEqual(len(found), 1)
        self.assertIn("2 tests of 2 fail on this code", found[0]["text"])

    def test_what_failed_before_is_told_apart_from_what_the_change_broke(self):
        self.write({"tests/test_old.py": """
            import os
            import unittest

            from app.stats import load, mean


            class Old(unittest.TestCase):
                def test_wrong_for_long(self):
                    self.assertEqual(mean([2, 4]), 5)

                def test_missing_file(self):
                    self.assertEqual(load(os.path.join(os.path.dirname(os.path.abspath(__file__)), "gone.csv")), [])
            """})
        self.commit("tests that fail")
        self.swap("app/stats.py", "return sum(values) / len(values)", "total = sum(values)\n    return total / len(values)")
        self.changed()
        result = self.result(report="One test still fails; this failure is pre-existing.")
        self.assertFalse(self.of(result, "tests-fail"))
        self.assertFalse(self.of(result, "report-tests"))
        found = self.of(result, "tests-failed-before")
        self.assertIn("test_wrong_for_long", found[0]["text"])
        self.assertNotEqual(result["verdict"], "fails")
        self.swap("app/stats.py", "total / len(values)", "total / 7")
        self.changed(expect=4)
        result = self.result(report="Two tests fail, but these failures are pre-existing.")
        self.assertIn("passed before the change", self.of(result, "tests-fail")[0]["text"])
        self.assertIn("passed on the version before it", self.of(result, "report-tests")[0]["text"])
        # nothing of the copy is left, and nothing was written into the project
        self.assertEqual([p for p in self.git("status", "--porcelain").splitlines() if ".flowreview" not in p], ["M app/stats.py"])

    def test_a_failure_that_names_a_folder_made_for_the_run_is_the_same_failure(self):
        self.write({"tests/test_old.py": """
            import os
            import tempfile
            import unittest

            from app.stats import LIMIT


            class Old(unittest.TestCase):
                def setUp(self):
                    self.folder = tempfile.mkdtemp()
                    self.addCleanup(os.rmdir, self.folder)

                def test_gone(self):
                    self.assertTrue(LIMIT)
                    open(os.path.join(self.folder, "gone.csv"))

                def test_far_into_what_is_said(self):
                    raise ValueError("no " * 90 + os.path.join(self.folder, "x" * 30) + " of %d" % (LIMIT > 0))
            """})
        self.commit("tests that fail")
        self.swap("app/stats.py", "LIMIT = 10", "LIMIT = 11")
        self.changed("--tests", "all", expect=0)
        result = self.result()
        self.assertEqual(self.of(result, "tests-fail") + self.of(result, "tests-fail-anew"), [])
        found = self.of(result, "tests-failed-before")
        self.assertEqual(len(found), 1)
        self.assertIn("2 tests of 4 fail on this code, and failed in the same way before the change", found[0]["text"])

    @unittest.skipUnless(PYTEST, "pytest is not installed")
    def test_the_folder_pytest_numbers_for_each_run(self):
        self.write({"tests/test_old.py": """
            from app.stats import LIMIT


            def test_there(tmp_path):
                assert LIMIT
                assert (tmp_path / "gone.csv").exists()
            """})
        self.commit("a test that fails")
        self.swap("app/stats.py", "LIMIT = 10", "LIMIT = 11")
        self.changed("--tests", "all", expect=0)
        result = self.result()
        self.assertEqual(self.of(result, "tests-fail") + self.of(result, "tests-fail-anew"), [])
        self.assertIn("in the same way", self.of(result, "tests-failed-before")[0]["text"])

    def test_a_long_path_that_pytest_leaves_the_middle_out_of(self):
        words = []
        for run in "0", "1":
            out = testrun.Outcomes(self.root, given.Describe(self.root).clean)
            out.failed("tests/test_old.py::test_there", "E   AssertionError: assert False\nE    +  where False = exists()\n"
                       "E    +    where exists = WindowsPath('C:/Users/me/a long way/...-of-me/pytest-%s/test_there0/kept pytest-7.txt').exists" % run)
            words.append(out.why["tests/test_old.py::test_there"])
        self.assertEqual(words[0], words[1])
        self.assertIn("kept pytest-7.txt", words[0])

    def test_what_failed_before_in_another_way_is_no_fault_of_the_change(self):
        self.write({"tests/test_old.py": """
            import unittest

            from app.stats import LIMIT


            class Old(unittest.TestCase):
                def test_limit(self):
                    self.assertEqual(LIMIT, 12)
            """})
        self.commit("a test that fails")
        self.swap("app/stats.py", "LIMIT = 10", "LIMIT = 11")
        self.changed("--tests", "all", expect=5)
        result = self.result()
        self.assertEqual(self.of(result, "tests-fail"), [])
        found = self.of(result, "tests-fail-anew")
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]["level"], "look")
        self.assertIn("test_limit", found[0]["text"])
        self.assertIn("in another way", found[0]["text"])
        self.assertIn("10 != 12", found[0]["before"])
        self.assertIn("11 != 12", found[0]["after"])
        self.assertEqual(result["verdict"], "unknown")
        self.assertTrue(result["summary"].startswith(
            "2 tests pass on this code. 1 other failed before the change and fails in another way now: what that shows of it is for a person to say."), result["summary"])
        # one that the change broke is still held against it, and is told apart from it
        self.swap("app/stats.py", "/ len(values)", "/ 7")
        self.changed("--tests", "all", expect=4)
        result = self.result()
        found = self.of(result, "tests-fail")
        self.assertIn("2 tests of 3 fail on this code and passed before the change", found[0]["text"])
        self.assertNotIn("test_limit", found[0]["text"])
        self.assertEqual(len(self.of(result, "tests-fail-anew")), 1)

    def test_many_that_failed_before_in_another_way_are_not_each_told(self):
        self.write({"tests/test_old.py": "import unittest\n\nfrom app.stats import LIMIT\n\n\nclass Old(unittest.TestCase):\n"
                    + "".join("    def test_%d(self):\n        self.assertEqual(LIMIT, %d)\n\n" % (n, 20 + n) for n in range(6))})
        self.commit("tests that fail")
        self.swap("app/stats.py", "LIMIT = 10", "LIMIT = 11")
        self.changed("--tests", "all", expect=5)
        found = self.of(self.result(), "tests-fail-anew")
        self.assertEqual(len(found), 4)
        self.assertIn("3 more tests", found[-1]["text"])
        self.assertNotIn("before", found[-1])

    def unsteady(self, first, then):
        self.write({"tests/test_a.py": first, "tests/test_b.py": then})
        self.commit("two that do not go together")
        self.swap("app/stats.py", "return sum(values) / len(values)", "total = sum(values)\n    return total / len(values)")
        self.changed("--tests", "all", expect=5)
        result = self.result(report="All tests pass.")
        self.assertEqual(self.of(result, "tests-fail"), [])
        self.assertEqual([f["level"] for f in self.of(result, "report-tests")], ["look"])
        self.assertEqual(result["verdict"], "unknown")
        found = self.of(result, "tests-unsteady")
        self.assertEqual([f["level"] for f in found], ["look"])
        self.assertIn("failed in one run on this code and passed when only the files with a failure were run again", found[0]["text"])
        self.assertIn("test_b", found[0]["text"])
        self.assertIn("in one run on this code and passed in another: that settles nothing.", result["summary"])
        # what the change did break is still held against it
        self.swap("app/stats.py", "total / len(values)", "total / 7")
        self.changed("--tests", "all", expect=4)
        result = self.result(report="All tests pass.")
        self.assertNotIn("test_b", self.of(result, "tests-fail")[0]["text"])
        self.assertEqual([f["level"] for f in self.of(result, "report-tests")], ["wrong"])
        self.assertEqual(len(self.of(result, "tests-unsteady")), 1)

    def test_a_test_that_fails_only_after_another_one(self):
        self.unsteady("""
            import os
            import unittest


            class First(unittest.TestCase):
                def test_it(self):
                    os.environ["LEFT_BEHIND"] = "1"
            """, """
            import os
            import unittest


            class Second(unittest.TestCase):
                def test_it(self):
                    self.assertNotIn("LEFT_BEHIND", os.environ)
            """)

    @unittest.skipUnless(PYTEST, "pytest is not installed")
    def test_a_file_that_does_not_load_after_another_one(self):
        self.unsteady("""
            import sys
            import types

            sys.modules["json.tool"] = types.ModuleType("json.tool")


            def test_it():
                pass
            """, """
            from json.tool import main


            def test_it():
                assert main
            """)

    def test_a_test_that_noting_its_calls_disturbs(self):
        self.write({"tests/test_old.py": """
            import os
            import unittest

            from app.stats import mean


            class Old(unittest.TestCase):
                def test_order_of_a_set(self):
                    self.assertEqual(mean([2]), 2)
                    self.assertNotEqual(os.environ.get("PYTHONHASHSEED"), "0")      # it is fixed where the calls are noted
            """})
        self.commit("a test that the order of a set decides")
        self.swap("app/stats.py", "return sum(values) / len(values)", "total = sum(values)\n    return total / len(values)")
        self.changed("--tests", "all", expect=5)
        result = self.result()
        self.assertEqual(self.of(result, "tests-fail"), [])
        self.assertEqual(len(self.of(result, "tests-unsteady")), 1)

    def test_a_project_that_is_installed_in_place_answers_for_no_copy(self):
        self.swap("app/stats.py", "/ len(values)", "/ (len(values) + 1)")
        self.write({"tests/test_stats.py": UNIT["tests/test_stats.py"].replace("import unittest\n", "import sys\n    import unittest\n    sys.path.insert(0, %r)\n" % self.root, 1)})
        self.commit("tests that look for the project in one place")
        self.swap("app/stats.py", "LIMIT = 10", "LIMIT = 11")
        self.changed("--tests", "all", expect=4)
        found = self.of(self.result(), "tests-fail")
        self.assertNotIn("before the change", found[0]["text"])

    def test_an_edit_makes_the_result_an_old_one(self):
        self.swap("app/stats.py", "/ len(values)", "/ (len(values) + 1)")
        self.changed(expect=4)
        self.swap("app/stats.py", "/ (len(values) + 1)", "/ (0 + len(values))")
        result = self.result()
        self.assertEqual(result["tested"]["state"], "stale")
        self.assertFalse(self.of(result, "tests-fail"))
        self.assertEqual(result["verdict"], "unknown")
        self.assertIn("last run on earlier code", changecheck.text(result))

    def test_what_runs_only_as_a_program_was_not_seen(self):
        self.swap("app/main.py", 'print(run("a.csv"))', 'print(run("b.csv"))')
        self.changed("--tests", "all", expect=5)
        self.assertTrue(self.of(self.result(), "not-run"))

    def test_nothing_is_left_in_the_project_but_the_store(self):
        self.swap("app/stats.py", "LIMIT = 10", "LIMIT = 11")
        self.changed("--tests", "all")
        left = [line.split()[-1] for line in self.git("status", "--porcelain", "--ignored").splitlines()]
        self.assertEqual([p for p in left if not p.startswith(".flowreview")], ["app/stats.py"])
        self.assertEqual(self.of(self.result(), "other-files"), [])

    def test_a_value_of_the_module_is_followed_to_the_functions_that_read_it(self):
        self.swap("app/stats.py", "/ len(values)", "/ len(values) + LIMIT")
        self.commit("uses the limit")
        self.swap("app/stats.py", "LIMIT = 10", "LIMIT = 0")
        self.assertEqual([t["key"].rpartition(".")[2] for t in self.result()["impact"]["tests"]], ["test_mean", "test_skip"])
        self.changed(expect=0)

    def test_none_of_the_tests(self):
        self.swap("app/stats.py", "LIMIT = 10", "LIMIT = 11")
        self.changed("--tests", "none", expect=5)
        self.assertIsNone(tested.read(Store(self.root), Project(self.root)))


class WhatKeptThemFromRunning(TestedCase):
    """None of it is evidence against the change."""

    def test_a_module_this_python_does_not_have(self):
        self.swap("app/stats.py", "LIMIT = 10", "LIMIT = 11")
        self.swap("tests/test_stats.py", "import unittest\n", "import unittest\nimport not_installed_here\n")
        self.changed(expect=5)
        result = self.result()
        self.assertFalse(self.of(result, "tests-fail"))
        self.assertIn("has no module `not_installed_here`", self.of(result, "tests-cut")[0]["text"])

    def test_a_module_of_the_project_that_is_gone_is_a_failure(self):
        self.swap("app/stats.py", "import csv", "import csv\nimport app.gone")
        self.changed("--tests", "all", expect=4)
        self.assertTrue(self.of(self.result(), "tests-fail"))

    def test_a_test_that_ends_the_program(self):
        self.swap("app/stats.py", "LIMIT = 10", "LIMIT = 11")
        self.swap("tests/test_stats.py", "    def test_mean(self):\n", "    def test_mean(self):\n        import os\n        os._exit(3)\n")
        said = self.changed(expect=1)
        self.assertIn("nothing is known of them", said)

    @unittest.skipUnless(PYTEST, "pytest is not installed")
    def test_settings_pytest_does_not_take(self):
        self.swap("app/stats.py", "LIMIT = 10", "LIMIT = 11")
        self.write({"pytest.ini": "[pytest]\naddopts = --no-such-option\n"})
        self.changed("--tests", "all", expect=5)
        result = self.result()
        self.assertFalse(self.of(result, "tests-fail"))
        self.assertIn("pytest ended with 4", self.of(result, "tests-cut")[0]["text"])


    def test_a_test_with_a_trace_function_of_its_own(self):
        self.write({"tests/test_a.py": """
            import sys
            import unittest


            class A(unittest.TestCase):
                def test_a(self):
                    sys.settrace(None)
                    self.assertTrue(sys)
            """})
        self.commit("a test that ends the noting")
        self.swap("app/stats.py", "return sum(values) / len(values)", "total = sum(values)\n    return total / len(values)")
        self.changed("--tests", "all", expect=0)
        kept = tested.read(Store(self.root), Project(self.root))
        self.assertEqual(kept["lost"], 0 if sys.version_info >= (3, 12) else 1)
        self.assertEqual(len(self.of(self.result(), "tests-cut")), kept["lost"])


class WhatLeavesNoStep(TestedCase):
    """Files and functions that are gone, and imports: no line of them can be seen to run."""

    def texts(self, result, kind="not-run"):
        return [f["text"] for f in self.of(result, kind)]

    def test_a_file_that_is_gone(self):
        self.write({"app/old.py": "def unused():\n    return 1\n\n\ndef other():\n    return 2\n"})
        self.commit("a file to be removed")
        os.remove(os.path.join(self.root, "app", "old.py"))
        found = self.texts(self.result())
        self.assertEqual(len(found), 1, found)
        self.assertIn("1 file is gone", found[0])
        self.changed(expect=5)
        self.changed("--tests", "all", expect=0)

    def test_a_file_that_is_gone_and_is_still_imported_where_no_test_comes(self):
        self.write({"app/old.py": "def unused():\n    return 1\n", "app/rare.py": "from app.old import unused\n", "tool.py": "import helper\n", "helper.py": "N = 1\n"})
        self.commit("files to be removed")
        os.remove(os.path.join(self.root, "helper.py"))
        self.changed("--tests", "all", expect=5)              # every test passes, and it is no "holds"
        result = self.result()
        self.assertEqual((result["verdict"], [f["file"] for f in self.of(result, "import-gone")]), ("unknown", ["tool.py"]))
        self.assertNotIn("nothing speaks against it", result["summary"])
        os.remove(os.path.join(self.root, "app", "old.py"))   # out of a package of the project: that is sure
        self.assertEqual([(f["level"], f["file"]) for f in self.of(self.result(), "import")], [("wrong", "app/rare.py")])

    def test_an_import_that_changed_needs_the_file_to_be_loaded(self):
        self.swap("app/stats.py", "import csv", "import csv\nimport math")
        found = self.texts(self.result())
        self.assertEqual(len(found), 1, found)
        self.assertIn("app/stats.py", found[0])
        self.changed("--tests", "all", expect=0)

    def test_a_function_that_is_new_is_told_once(self):
        self.append("app/stats.py", "def spread(values):\n    return max(values) - min(values)")
        found = self.texts(self.result())
        self.assertEqual(found, ["no kept run shows it on this code: spread"])


class WhatTheyShow(TestedCase):
    def test_a_class_constant_needs_a_run_as_well(self):
        self.write({"app/box.py": "class Box:\n    SIZE = 3\n\n    def size(self):\n        return self.SIZE\n",
                    "tests/test_box.py": "import unittest\n\nfrom app.box import Box\n\n\nclass T(unittest.TestCase):\n"
                                         "    def test_size(self):\n        self.assertGreater(Box().size(), 1)\n"})
        self.commit("a box")
        self.swap("app/box.py", "SIZE = 3", "SIZE = 4")
        self.assertEqual(self.result()["verdict"], "unknown")
        self.changed("--tests", "all", expect=0)

    def test_tests_that_were_made_weaker_do_not_settle_it(self):
        self.swap("app/stats.py", "/ len(values)", "/ (len(values) + 1)")
        self.swap("tests/test_stats.py", "self.assertEqual(mean([1, 3]), 2)", "mean([1, 3])")
        self.swap("tests/test_stats.py", "self.assertEqual(mean([9, 1, 3], skip=1), 2)", "self.assertTrue(mean([9, 1, 3], skip=1))")
        self.changed(expect=5)
        result = self.result()
        self.assertEqual(result["tested"]["passed"], 2)
        self.assertIn("not the tests they were", self.of(result, "tests-changed")[0]["text"])

    def test_how_many_of_them_came_with_the_change(self):
        """Whoever wrote the change wrote these too. That they pass is a weaker word for it."""
        self.swap("app/stats.py", "return sum(values) / len(values)", "total = sum(values)\n    return total / len(values)")
        self.changed()
        result = self.result()
        self.assertEqual((result["tested"]["own"], "with the change" in result["summary"]), (0, False))
        self.swap("tests/test_stats.py", "self.assertEqual(mean([1, 3]), 2)", "self.assertEqual(mean([1, 5]), 3)")
        self.append("tests/test_stats.py", "\nclass More(unittest.TestCase):\n    def test_four(self):\n        self.assertEqual(mean([4]), 4)\n")
        self.assertIn("3 passed, 0 failed", self.changed(expect=5), "one of them expects something else now: not settled by it")
        result = self.result()
        self.assertEqual(result["tested"]["own"], 2)
        self.assertIn("2 of the tests that passed were written or edited with the change.", result["summary"])
        self.assertNotIn("passing", result["tested"], "the names stay in the store")
        self.assertIn("通过的测试中有 2 个是随这次改动写的或改的。", self.check(store=Store(self.root))["summaryShown"])

    def test_the_name_a_runner_gives_a_test(self):
        key = "tests/unit/test_a.py::Case.test_b"
        for name in ("tests/unit/test_a.py::Case::test_b", "unit/test_a.py::Case::test_b", "tests.unit.test_a.Case.test_b", "test_a.Case.test_b"):
            self.assertTrue(tested.names(name, key), name)
        for name in ("tests/unit/test_c.py::Case::test_b", "tests/unit/test_a.py::test_b", "tests.unit.test_c.Case.test_b", "tests.unit.test_a.MyCase.test_b"):
            self.assertFalse(tested.names(name, key), name)

    def test_a_report_is_held_against_the_run(self):
        self.swap("app/stats.py", "return sum(values) / len(values)", "total = sum(values)\n    return total / len(values)")
        told = lambda text: [(f["level"], f["text"]) for f in self.result(report=text)["findings"] if f["kind"] == "report-tests"]
        self.assertEqual(told("All tests pass.")[0][0], "unseen")
        self.changed()
        self.assertEqual(told("All tests pass.")[0][0], "look")
        self.changed("--tests", "all")
        self.assertEqual(told("All tests pass."), [])
        self.assertEqual(told("All 2 tests pass."), [])
        self.assertIn("40 tests pass; when all were run here, 2 did", told("All 40 tests pass.")[0][1])
        self.swap("app/stats.py", "total / len(values)", "total / 7")
        self.assertEqual(told("All tests pass.")[0][0], "unseen")
        self.changed()
        self.assertEqual(told("All tests pass.")[0][0], "wrong")

    @unittest.skipUnless(PYTEST, "pytest is not installed")
    def test_tests_written_for_pytest(self):
        self.write({"tests/test_stats.py": BASE["tests/test_stats.py"]})
        self.commit("tests for pytest")
        self.swap("app/stats.py", "return sum(values) / len(values)", "total = sum(values)\n    return total / len(values)")
        self.append("tests/test_stats.py", "import pytest\n\n\n@pytest.mark.parametrize('n', [1, 2])\ndef test_one(n):\n    assert mean([n]) == n\n")
        self.assertIn("4 passed", self.changed(expect=0))
        self.assertEqual(self.result()["tested"]["own"], 2)
        self.assertEqual(tested.read(Store(self.root), Project(self.root))["runner"], "pytest")


class OtherPythons(ProjectCase):
    def test_no_source_of_ours_warns_when_it_is_compiled(self):
        for top in ("python", "tools", os.path.join("tests", "python")):
            for folder, inside, files in os.walk(os.path.join(REPO, top)):
                inside[:] = [d for d in inside if d not in ("__pycache__", "preview-data")]
                for name in files:
                    if name.endswith(".py"):
                        with open(os.path.join(folder, name), encoding="utf-8") as f, warnings.catch_warnings(record=True) as told:
                            warnings.simplefilter("always")
                            compile(f.read(), name, "exec")
                        self.assertEqual([str(w.message) for w in told], [], name)


if __name__ == "__main__":
    unittest.main()
