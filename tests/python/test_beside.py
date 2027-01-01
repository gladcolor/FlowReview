"""One call made on the code as it is and on the version before the change (flowreview/beside.py)."""

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest

from helpers import CLI
from test_changecheck import ChangeCase
from flowreview import versions
from flowreview.store import Store

RECORDER = os.path.join(os.path.dirname(CLI), "flowreview_record.py")
SCALE = """
import random


def scale(values, gain=1.1):
    out = [v * gain for v in values]
    return out


def total(values):
    scaled = scale(values)
    return {"total": round(sum(scaled), 3), "n": len(scaled)}


def noisy(n):
    return [random.SystemRandom().random() for _ in range(n)]
"""
TEST = """
import random
import unittest

from app import scale


class Scaling(unittest.TestCase):
    def setUp(self):
        self.factor = 2

    def test_total(self):
        values = [random.randint(1, 100) * self.factor for _ in range(5)]
        got = scale.total(values)
        self.assertEqual(got["n"], 5)

    def test_nothing_of_it(self):
        self.assertTrue(unittest)


def test_plain():
    out = scale.scale([1, 2, 3])
    assert len(out) == 3
"""
HAS_PYTEST = importlib.util.find_spec("pytest") is not None


class Beside(ChangeCase):
    def start(self, **files):
        self.write(dict({"app/__init__.py": "", "app/scale.py": SCALE, "tests/__init__.py": "", "tests/test_scale.py": TEST}, **files))
        self.commit("scale")

    def record(self, *args, code=0):
        done = subprocess.run([sys.executable, RECORDER, "--root", self.root] + list(args), capture_output=True, cwd=self.root)
        self.assertEqual(done.returncode, code, (done.stdout + done.stderr).decode("utf-8", "replace")[-3000:])
        return json.loads(done.stderr.decode("utf-8", "replace").strip().splitlines()[-1])

    def ran(self, **more):
        return self.check(store=self.store(), flows=True, **more)

    def store(self):
        return Store(self.root)

    def test_the_first_change_has_something_beside_it(self):
        self.start()
        self.edit("app/scale.py", ("gain=1.1", "gain=1.0"))
        before = self.files()
        offered = self.ran()["ran"]["beside"]
        self.assertEqual(offered["kind"], "test")
        self.assertIn("tests/test_scale.py::test_plain", offered["tests"])
        self.assertNotIn("tests/test_scale.py::Scaling.test_nothing_of_it", offered["tests"])
        out = self.record("--beside", "--entry", "app/scale.py::total", "--call-json", '{"args": [[10, 20]]}')
        result = self.ran()
        rows = {r["name"]: (r["before"]["text"], r["after"]["text"], r.get("by")) for r in result["ran"]["result"]}
        self.assertEqual(rows, {"total": ("33.0", "30.0", -0.0909), "n": ("2", "2", None)})
        self.assertEqual((result["ran"]["before"]["runId"], result["ran"]["after"]["runId"]), (out["before"], out["after"]))
        self.assertEqual((result["ran"]["beside"], result["ran"]["unsteady"], result["verdict"]), (None, [], "holds"))
        self.assertEqual([m["key"] for m in result["ran"]["moved"]], ["app/scale.py::scale", "app/scale.py::total"])
        self.assertEqual(self.files(), before, "nothing but the store is written into the project")
        # the run from before is no run of the person's: it is not the last one of the entry
        self.assertEqual(self.store().load_run(out["before"])["madeFor"], {"kind": "beside", "id": out["after"]})

    def files(self):
        return sorted(os.path.relpath(os.path.join(d, f), self.root) for d, inside, names in os.walk(self.root)
                      for f in names if ".git" not in d.split(os.sep) and ".flowreview" not in d.split(os.sep))

    def test_a_kept_run_on_this_code_gets_its_other_side(self):
        self.start()
        self.edit("app/scale.py", ("gain=1.1", "gain=1.0"))
        self.record("--entry", "app/scale.py::total", "--import", "--run-id", "r_1", "--call-json", '{"args": [[10, 20]]}')
        self.assertEqual(self.ran()["ran"]["beside"], {"kind": "run", "run": "r_1"})
        self.record("--beside", "--like", "r_1")
        self.assertEqual([r["name"] for r in self.ran()["ran"]["result"] if r.get("differs")], ["total"])

    def test_a_project_that_is_installed_in_place(self):
        # as after `pip install -e`: the package is found through the environment, wherever the call is made from,
        # and the copy of the version before would be run with the code as it is now
        self.write({"lib/parts/__init__.py": "", "lib/parts/scale.py": SCALE, "run_it.py": "from parts import scale\n\n\ndef go(values):\n    return scale.total(values)\n"})
        self.commit("scale")
        self.edit("lib/parts/scale.py", ("gain=1.1", "gain=1.0"))
        done = subprocess.run([sys.executable, RECORDER, "--root", self.root, "--beside", "--entry", "run_it.py::go", "--call-json", '{"args": [[10, 20]]}'],
                              capture_output=True, cwd=self.root, env=dict(os.environ, PYTHONPATH=os.path.join(self.root, "lib")))
        out = json.loads(done.stderr.decode("utf-8", "replace").strip().splitlines()[-1])
        self.assertIsNone(out["before"], out)
        self.assertIn("installed in place", out["why"])
        self.assertIn("lib/parts/", out["why"])
        self.assertEqual([r["runId"] for r in self.store().list_runs()], [out["after"]], "no run is kept as one of the version before")
        result = self.ran()
        self.assertEqual((result["ran"]["before"], result["ran"]["result"], result["verdict"]), (None, [], "unknown"))

    def test_a_test_is_the_call(self):
        self.start()
        self.edit("app/scale.py", ("gain=1.1", "gain=1.0"))
        out = self.record("--beside", "--test", "tests/test_scale.py::Scaling.test_nothing_of_it", "--test", "tests/test_scale.py::Scaling.test_total")
        self.assertEqual(out["entry"], "tests/test_scale.py::Scaling.test_total", "the first that comes to the change")
        result = self.ran()
        ran = result["ran"]
        self.assertTrue(ran["after"]["test"] and ran["before"]["test"])
        rows = {r["name"]: r for r in ran["result"]}
        self.assertEqual(set(rows), {"got.total", "got.n"}, "what it got from the project, and not its own values")
        self.assertAlmostEqual(rows["got.total"]["by"], -0.0909, 3, "the same random numbers on both sides")
        self.assertEqual(result["verdict"], "holds", "the changed step was seen to run")
        self.assertEqual(self.store().entries(), {}, "a test is not a graph somebody opened")
        # made again after the next change, with the call it was made with
        self.edit("app/scale.py", ("gain=1.0", "gain=0.5"))
        self.record("--like", out["after"], "--run-id", "r_next")
        self.assertEqual(self.ran()["ran"]["after"]["runId"], "r_next")

    @unittest.skipUnless(HAS_PYTEST, "needs pytest")
    def test_with_what_pytest_sets_up(self):
        self.start(**{"tests/test_files.py": """
            import pytest
            from app import scale


            @pytest.fixture
            def numbers(tmp_path):
                path = tmp_path / "in.txt"
                path.write_text("1 2 3")
                return path


            @pytest.mark.parametrize("more", [0, 1])
            def test_read(numbers, more):
                where = str(numbers)
                got = scale.total([int(n) + more for n in numbers.read_text().split()])
                assert got["total"] < 10, where
        """})
        self.edit("app/scale.py", ("gain=1.1", "gain=2"))
        out = self.record("--beside", "--test", "tests/test_files.py::test_read", code=3)
        result = self.ran()
        found = self.one(result, "run-fails")
        self.assertEqual((found["level"], found["function"]), ("wrong", "tests/test_files.py::test_read"))
        self.assertIn("the test `test_read` passes on the version before the change and fails now: AssertionError", found["text"])
        self.assertEqual(result["verdict"], "fails")
        self.assertTrue(out["before"])

    def test_the_test_that_the_change_broke_is_the_one_that_is_shown(self):
        """A test that passes comes first by its name. That another one fails since is what is to be told."""
        self.start(**{"tests/test_scale.py": TEST + """

def test_a_fine_one():
    assert scale.scale([1])


def test_worth():
    got = scale.scale([10])
    assert round(got[0], 6) == 11
"""})
        self.edit("app/scale.py", ("gain=1.1", "gain=1.0"))
        names = ["tests/test_scale.py::" + n for n in ("test_a_fine_one", "Scaling.test_total", "test_worth")]
        out = self.record("--beside", *[w for n in names for w in ("--test", n)], code=3)
        self.assertEqual(out["entry"], names[2])
        result = self.ran()
        self.assertEqual((result["verdict"], self.one(result, "run-fails")["level"]), ("fails", "wrong"))
        self.assertEqual(len(self.store().list_runs()), 2, "the tries that were not kept left nothing")

    def test_what_the_check_would_take(self):
        self.start()
        self.edit("app/scale.py", ("gain=1.1", "gain=1.0"))
        offered = self.ran()["ran"]["beside"]["tests"]
        self.assertIn(self.record("--beside")["entry"], offered)
        self.assertEqual(self.record("--beside", code=1)["error"]["code"], "nothing-to-run")

    def test_a_call_that_gives_the_same_says_so(self):
        self.start()
        self.edit("app/scale.py", ("v * gain for v in values", "gain * v for v in values"))
        self.record("--beside", "--entry", "app/scale.py::total", "--call-json", '{"args": [[10, 20]]}')
        result = self.ran()
        self.assertTrue(result["ran"]["alike"])
        self.assertIn("The same call gives the same as before the change.", result["summary"])

    def same(self, result):
        return [(f["level"], f["text"].partition("”")[2] or f["text"]) for f in result["findings"] if f["kind"] == "report-same"]

    def test_it_is_said_to_be_the_same_and_the_call_gives_something_else(self):
        self.start()
        self.edit("app/scale.py", ("sum(scaled)", "sum(values)"))
        call = ("--beside", "--entry", "app/scale.py::total", "--call-json", '{"args": [[10, 20]]}')
        for said in ("Only a cleanup.", "我只是整理了代码，计算结果不变。"):
            result = self.ran(report=said)
            self.assertEqual([level for level, _ in self.same(result)], ["unseen"], "nothing was run")
            self.assertIn("nothing here shows it", next(f["text"] for f in result["findings"] if f["kind"] == "report-same"))
        self.record(*call)
        other = ". The same call gives something else now: `total` 33 → 30"
        self.assertIn("The same call gives something else than before the change: `total` 33 → 30.", self.ran()["summary"])
        for said, level in [("I tidied this up. No functional changes.", "wrong"), ("The results are the same as before.", "wrong"), ("我只是整理了代码，计算结果不变。", "wrong"),
                            ("No behavior change to `scale`.", "look"), ("In app/scale.py: no functional changes.", "look"), ("## `scale`\n\n- no functional changes", "look"),
                            ("The default behaviour is unchanged.", "look"), ("scale 的行为不变。", "look"), ("The total leaves the gain out now.", None)]:
            with self.subTest(said=said):
                result = self.ran(report=said)
                self.assertEqual(self.same(result), [(level, other)] if level else [])
                self.assertEqual(result["verdict"], "fails" if level == "wrong" else "holds")
        # asked on the command line or by the hook of an assistant, without the pictures of the flow, it is the same verdict
        plain = self.check(store=self.store(), report="No functional changes.")
        self.assertEqual((plain["verdict"], self.same(plain), "flows" in plain), ("fails", [("wrong", other)], False))

    def test_another_result_that_may_not_come_from_the_change_is_to_look_at(self):
        said = "No functional changes."
        self.start(**{"app/mixed.py": "import random\n\n\ndef mix(x):\n    return {'x': x + 1, 'id': random.SystemRandom().random()}\n",
                      "data/rows.txt": "1\n2\n", "app/rows.py": "def count(path):\n    with open(path) as f:\n        return len(f.readlines())\n"})
        # something else each time it is run: nothing is said
        self.edit("app/mixed.py", ("x + 1", "x + 2"))
        self.record("--beside", "--entry", "app/mixed.py::mix", "--call-json", '{"args": [1]}')
        result = self.ran(report=said)
        self.assertEqual(self.same(result), [("look", ". Against it: another value: 1 → 2")], "by reading alone")
        self.assertNotIn("something else", result["summary"])
        self.commit("mixed")
        # the data is another one too
        self.edit("app/rows.py", ("return len(f.readlines())", "rows = f.readlines()\n        return len(rows)"))
        self.write({"data/rows.txt": "1\n2\n3\n"})
        self.record("--beside", "--entry", "app/rows.py::count", "--call-json", '{"args": ["data/rows.txt"]}')
        self.assertEqual([level for level, _ in self.same(self.ran(report=said))], ["look"])

    def test_data_that_git_lays_out_with_other_line_ends_is_the_same_data(self):
        self.start(**{"data/rows.txt": "1\n2\n", "app/rows.py": "def count(path):\n    with open(path) as f:\n        return len(f.readlines())\n"})
        self.git("config", "core.autocrlf", "true")
        self.edit("app/rows.py", ("return len(f.readlines())", "return len(f.readlines()) + 1"))
        self.record("--beside", "--entry", "app/rows.py::count", "--call-json", '{"args": ["data/rows.txt"]}')
        self.assertEqual(self.same(self.ran(report="No functional changes.")), [("wrong", ". The same call gives something else now: 2 → 3")])

    def test_what_differs_anyway_does_not_hide_that_the_rest_is_the_same(self):
        self.start(**{"app/both.py": "import random\n\n\ndef mark():\n    return random.SystemRandom().random()\n\n\n"
                                     "def scale(values):\n    mark()\n    return [v * 2 for v in values]\n"})
        self.edit("app/both.py", ("v * 2", "2 * v"))
        self.record("--beside", "--entry", "app/both.py::scale", "--call-json", '{"args": [[1, 2]]}')
        result = self.ran()
        self.assertEqual((result["ran"]["unsteady"], result["ran"]["alike"]), (["app/both.py::mark"], True))
        self.assertIn("The same call gives the same as before the change, but for what differs each time it is run.", result["summary"])

    def test_names_of_temporary_files_are_no_difference(self):
        """A test that writes into a temporary folder, and leaves another behind: the names are random."""
        self.start(**{"app/keep.py": "import os\n\n\ndef keep(values, folder):\n    path = os.path.join(folder, 'v.txt')\n"
                                     "    with open(path, 'w') as f:\n        f.write(str([v * 2 for v in values]))\n    return path\n",
                      "tests/test_keep.py": """
import tempfile
import unittest

from app import keep


class Keep(unittest.TestCase):
    def test_keep(self):
        with tempfile.TemporaryDirectory() as folder:
            self.assertTrue(keep.keep([1, 2], folder))
        left = keep.keep([3], tempfile.mkdtemp())
        self.assertTrue(left)
"""})
        self.edit("app/keep.py", ("v * 2", "2 * v"))
        out = self.record("--beside")
        self.assertEqual(out["entry"], "tests/test_keep.py::Keep.test_keep")
        ran = self.ran()["ran"]
        self.assertEqual((ran["unsteady"], ran["moved"], ran["alike"]), ([], [], True))

    def test_another_project_recorded_meanwhile_does_not_take_its_temporary_files(self):
        """Two windows, or two assistants: both put them into one folder, and each began by emptying it."""
        other = os.path.join(self.root, "other")
        self.start(**{"app/keep.py": "import os\n\n\ndef keep(folder):\n    with open(os.path.join(folder, 'v.txt'), 'w') as f:\n        f.write('1')\n    return 1\n",
                      "other/app/__init__.py": "", "other/app/scale.py": SCALE, "other/tests/__init__.py": "", "other/tests/test_scale.py": TEST,
                      "tests/test_keep.py": """
import subprocess
import sys
import tempfile

from app import keep


def test_keep():
    folder = tempfile.mkdtemp()
    done = subprocess.run([sys.executable, %r, "--root", %r, "--test", "tests/test_scale.py::Scaling.test_total"], cwd=%r, capture_output=True)
    assert done.returncode == 0, done.stderr
    assert keep.keep(folder) == 1
""" % (RECORDER, other, other)})
        self.edit("app/keep.py", ("return 1", "return 0 + 1"))
        self.record("--beside", "--test", "tests/test_keep.py::test_keep")

    def test_a_test_that_came_with_the_change_is_the_last_to_be_asked(self):
        """Whoever wrote the change wrote it to pass, and it calls the changed function itself."""
        self.start()
        self.edit("app/scale.py", ("gain=1.1", "gain=1.0"))
        self.append("tests/test_scale.py", "\n\ndef test_no_gain():\n    one = scale.scale([5])\n    two = scale.scale([6])\n    assert one == [5] and two == [6]\n")
        ran = self.ran()["ran"]
        self.assertEqual(ran["beside"]["tests"][-1], "tests/test_scale.py::test_no_gain")
        self.assertEqual(len(ran["beside"]["tests"]), 3)
        self.assertNotIn(self.record("--beside")["entry"], ran["beside"]["tests"][-1:])
        self.assertIsNone(self.ran()["ran"]["own"])

    def test_a_pair_from_such_a_test_says_so(self):
        self.start()
        self.edit("app/scale.py", ("gain=1.1", "gain=1.0"))
        self.append("tests/test_scale.py", "\n\ndef test_no_gain():\n    got = scale.scale([5])\n    assert got\n")
        self.record("--beside", "--test", "tests/test_scale.py::test_no_gain")
        self.assertEqual(self.ran()["ran"]["own"], "added")

    def test_among_many_the_one_that_came_with_the_change_keeps_a_place(self):
        self.start()
        self.edit("app/scale.py", ("gain=1.1", "gain=1.0"))
        self.append("tests/test_scale.py", "".join("\n\ndef test_more_%d():\n    assert scale.scale([%d])\n" % (i, i) for i in range(4)))
        self.commit("more tests")
        self.edit("app/scale.py", ("gain=1.0", "gain=1.2"))
        self.append("tests/test_scale.py", "\n\ndef test_zz():\n    assert scale.scale([5])\n")
        names = [n.partition("::")[2] for n in self.ran()["ran"]["beside"]["tests"]]
        self.assertEqual((len(names), names[-1], "test_zz" in names[:-1]), (3, "test_zz", False))

    def test_packages_in_src_that_nobody_installed(self):
        """Its tests are started with `src` on the path, by a script or by hand. Nothing in them says so."""
        self.write({"python/src/scaling_x/__init__.py": "from .core import scale\n", "python/src/scaling_x/core.py": "def scale(v):\n    return v * 2\n",
                    "python/tests/test_x.py": """
            import subprocess
            import sys
            import unittest

            from scaling_x import scale


            class T(unittest.TestCase):
                def test_scale(self):
                    got = scale(4)
                    self.assertGreater(got, 1)

                def test_program(self):
                    said = subprocess.run([sys.executable, "-c", "import scaling_x; print(scaling_x.scale(4))"], capture_output=True, text=True)
                    self.assertEqual(said.returncode, 0, said.stderr)
        """})
        self.commit("src")
        self.edit("python/src/scaling_x/core.py", ("v * 2", "v * 3"))
        self.record("--beside", "--test", "python/tests/test_x.py::T.test_scale")
        result = self.ran()
        self.assertEqual([(r["name"], r["before"]["text"], r["after"]["text"]) for r in result["ran"]["result"]], [("got", "8", "12")])
        self.assertEqual(self.store().load_run(result["ran"]["after"]["runId"])["sources"], ["python/src"])
        done = subprocess.run([sys.executable, RECORDER, "--root", self.root, "--changed"], capture_output=True, cwd=self.root)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
        self.assertEqual((self.ran()["tested"]["passed"], self.ran()["tested"]["failed"]), (2, 0))

    def test_a_result_with_names_is_told_by_its_names(self):
        self.start(**{"app/fit.py": """
            from dataclasses import dataclass


            @dataclass
            class Fit:
                slope: float
                error: float
                curve: list
                notes: dict


            def fit(xs, floor=0.5):
                return Fit(slope=sum(xs) / 2, error=max(floor, 0.1), curve=[{"x": x} for x in xs], notes={"n": len(xs), "why": "x" * 300})
        """})
        self.edit("app/fit.py", ("floor=0.5", "floor=float('nan')"), ("sum(xs) / 2", "sum(xs) / 4"))
        self.record("--beside", "--entry", "app/fit.py::fit", "--call-json", '{"args": [[1, 2]]}')
        result = self.ran()
        rows = {r["name"]: r for r in result["ran"]["result"]}
        self.assertEqual(set(rows), {"slope", "error", "curve", "notes.n", "notes.why"})
        self.assertEqual((rows["slope"]["before"]["text"], rows["slope"]["after"]["text"], rows["slope"]["by"]), ("1.5", "0.75", -0.5))
        self.assertEqual((rows["error"]["after"]["text"], rows["error"].get("empty")), ("nan", True))
        self.assertTrue(rows["curve"].get("same") and rows["notes.n"].get("same") and rows["notes.why"].get("same"))
        self.assertIn("`error` (0.5 → nan)", self.one(result, "result-empty")["text"])

    def test_a_test_that_fails_on_both_sides_still_shows_the_values(self):
        self.start(**{"tests/test_scale.py": TEST.replace('got["n"], 5', 'got["n"], 6')})
        self.edit("app/scale.py", ("gain=1.1", "gain=1.0"))
        self.record("--beside", "--test", "tests/test_scale.py::Scaling.test_total", code=3)
        result = self.ran()
        found = self.one(result, "run-fails")
        self.assertEqual(found["level"], "unseen")
        self.assertIn("fails on this code, and in the same way on the version before the change: AssertionError: 5 != 6", found["text"])
        self.assertEqual(result["verdict"], "unknown")
        self.assertEqual([r["name"] for r in result["ran"]["result"] if r.get("differs")], ["got.total"])

    def test_a_test_that_changed_too_is_the_same_call_on_both_sides(self):
        self.start()
        self.edit("app/scale.py", ("gain=1.1", "gain=1.0"))
        self.edit("tests/test_scale.py", ("range(5)", "range(6)"), ('got["n"], 5', 'got["n"], 6'))
        self.record("--beside", "--test", "tests/test_scale.py::Scaling.test_total")
        self.assertEqual([(r["name"], r.get("same")) for r in self.ran()["ran"]["result"]], [("got.total", None), ("got.n", True)])

    def test_what_differs_each_time_is_not_put_down_to_the_change(self):
        self.start()
        self.edit("app/scale.py", ("for _ in range(n)", "for _ in range(n + 1)"))
        out = self.record("--beside", "--entry", "app/scale.py::noisy", "--call-json", '{"args": [3]}')
        self.assertEqual(out["unsteady"], ["app/scale.py::noisy"])
        self.assertEqual(self.ran()["ran"]["unsteady"], ["app/scale.py::noisy"])

    def test_files_that_git_does_not_have_and_paths_of_the_copy(self):
        self.start(**{".gitignore": "data/\n", "app/read.py": """
            import os

            HERE = os.path.dirname(os.path.abspath(__file__))


            def read():
                path = os.path.join(os.path.dirname(HERE), "data", "in.txt")
                with open(path) as f:
                    n = len(f.read().split())
                return {"path": path, "n": n * 2}
        """, "data/in.txt": "a b c"})
        self.edit("app/read.py", ("n * 2", "n * 3"))
        self.record("--beside", "--entry", "app/read.py::read")
        rows = {r["name"]: r for r in self.ran()["ran"]["result"]}
        self.assertEqual((rows["n"]["before"]["text"], rows["n"]["after"]["text"]), ("6", "9"))
        self.assertTrue(rows["path"].get("same"), "the copy stands for the project: its own place is no difference")

    def test_a_function_that_is_new_has_nothing_before(self):
        self.start()
        self.append("app/scale.py", "def fresh():\n    return 3\n")
        out = self.record("--beside", "--entry", "app/scale.py::fresh", code=3)
        self.assertIsNone(out["before"])
        self.assertIn("fresh", out["why"])
        self.assertIsNotNone(self.ran()["ran"]["after"])

    def test_since_a_moment(self):
        """Compared with what the person saw last, the version before is the one they saw, not the commit."""
        from flowreview import asked
        self.start()
        self.edit("app/scale.py", ("gain=1.1", "gain=2.0"))
        asked.mark(self.root, "start")
        self.edit("app/scale.py", ("gain=2.0", "gain=3.0"))
        self.record("--beside", "--from", "auto", "--entry", "app/scale.py::total", "--call-json", '{"args": [[10]]}')
        then = asked.moment(self.root, "auto")
        result = self.check(since=then["commit"], was=then["files"], store=self.store(), flows=True)
        self.assertEqual([(r["before"]["text"], r["after"]["text"]) for r in result["ran"]["result"] if r.get("differs")], [("20.0", "30.0")])

    def test_what_an_archive_leaves_out_is_laid_out_too(self):
        self.start(**{".gitattributes": "tests export-ignore\n"})
        with tempfile.TemporaryDirectory() as folder:
            versions.lay_out(self.root, versions.commit_of(self.root, "HEAD"), folder)
            self.assertTrue(os.path.isfile(os.path.join(folder, "tests", "test_scale.py")))

    def test_usage(self):
        self.start()
        for args in (["--beside", "--call-json", "{}"], ["--beside", "--like", "r_1", "--entry", "app/scale.py::total"], ["--test", "a.py::test_b", "--test", "a.py::test_c"],
                     ["--beside", "--changed"]):
            done = subprocess.run([sys.executable, RECORDER, "--root", self.root] + args, capture_output=True)
            self.assertEqual(done.returncode, 2, args)


if __name__ == "__main__":
    unittest.main()
