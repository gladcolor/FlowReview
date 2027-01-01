"""The same inputs, given to both versions: what a changed function answers otherwise while every test passes."""

import json
import os
import subprocess
import sys
import unittest
from unittest import mock

from helpers import CLI, REPO
from flowreview import answers, asked, changecheck, chinese, tested
from flowreview.given import Describe, Given
from flowreview.store import Store
from test_changecheck import ChangeCase

QUIET = lambda *a: None


def project(app, test, more=None):
    """A project whose tests are written for unittest, so that they run with or without pytest."""
    return dict({"app/__init__.py": "", "app/work.py": app, "tests/test_work.py": "import unittest\n\nfrom app import work\n\n\nclass Work(unittest.TestCase):\n"
                 + "".join("    " + line + "\n" if line else "\n" for line in test.strip("\n").split("\n"))}, **(more or {}))


class AnswersCase(ChangeCase):
    def setUp(self):
        super().setUp()
        quick = mock.patch.dict(os.environ, PYTEST_DISABLE_PLUGIN_AUTOLOAD="1")      # what else is installed here takes a second each time
        quick.start()
        self.addCleanup(quick.stop)

    def start(self, app, test, more=None):
        self.write({"app/stats.py": "", "app/main.py": "", "tests/test_stats.py": ""})
        self.write(project(app, test, more))
        self.commit("the start")

    def swap(self, *pairs, file="app/work.py"):
        self.edit(file, *pairs)

    def ask(self, **more):
        out = tested.run(self.root, Store(self.root), say=QUIET, **more)
        self.assertFalse(out["tests"]["failing"], out["tests"])
        self.told = out["answers"]
        self.assertNotIn("why", self.told)
        return {f["key"].partition("::")[2]: f for f in self.told["functions"]}

    def one(self, f, n=0, part=0):
        d = f["examples"][n]["differences"][part]
        return d["at"], d["before"], d["now"]

    def check(self, **more):
        return changecheck.check(self.root, "HEAD", store=Store(self.root), **more)


class SameInput(AnswersCase):
    def test_another_value_while_the_tests_pass(self):
        self.start("def grade(x):\n    return {'label': 'good' if x > 3 else 'poor', 'x': x}\n",
                   "def test_it(self):\n    for x in (1, 4, 9):\n        self.assertEqual(work.grade(x)['x'], x)")
        self.swap(("x > 3", "x > 5"))
        f = self.ask()["grade"]
        self.assertEqual((f["calls"], f["same"], f["differs"]), (3, 2, 1))
        self.assertEqual(self.one(f), ("label", '"good"', '"poor"'))
        self.assertEqual(f["examples"][0]["given"], [["x", "4"]])
        self.assertEqual(f["examples"][0]["test"].replace("::", "."), "tests/test_work.py.Work.test_it")

    def test_a_default_that_changed_is_the_same_call(self):
        self.start("def keep(values, k=5):\n    return [v for v in values if v > k]\n",
                   "def test_it(self):\n    self.assertIn(9, work.keep([1, 6, 9]))\n    self.assertEqual(work.keep([1, 6], 5), [6])")
        self.swap(("k=5", "k=7"))
        f = self.ask()["keep"]
        self.assertEqual((f["differs"], f["same"]), (1, 1))          # a value that was given is the same value
        self.assertEqual(self.one(f), ("", "[6, 9]", "[9]"))
        self.assertEqual(f["examples"][0]["given"], [["values", "[1, 6, 9]"]])

    def test_a_value_of_the_module_read_by_a_function_nobody_edited(self):
        self.start("LIMIT = 10\n\n\ndef over(values):\n    return [v for v in values if v > LIMIT]\n\n\ndef other(x):\n    return x\n",
                   "def test_it(self):\n    self.assertIn(30, work.over([11, 30]))\n    self.assertEqual(work.other(1), 1)")
        self.swap(("LIMIT = 10", "LIMIT = 20"))
        found = self.ask()
        self.assertEqual(list(found), ["over"])
        self.assertEqual((found["over"]["differs"], found["over"]["reads"]), (1, "LIMIT"))

    def test_a_value_of_a_class(self):
        self.start("class Rule:\n    limit = 10\n\n    def over(self, v):\n        return v > self.limit\n",
                   "def test_it(self):\n    self.assertTrue(work.Rule().over(30))\n    work.Rule().over(15)")
        self.swap(("limit = 10", "limit = 20"))
        self.assertEqual(self.one(self.ask()["Rule.over"]), ("", "True", "False"))

    def test_what_is_changed_in_place(self):
        self.start("def fill(rows, at):\n    rows[at] = 0\n",
                   "def test_it(self):\n    rows = [1, 2, 3]\n    work.fill(rows, 1)\n    self.assertEqual(len(rows), 3)")
        self.swap(("= 0", "= -1"))
        f = self.ask()["fill"]
        self.assertEqual(self.one(f), ("rows[1]", "0", "-1"))
        self.assertTrue(f["examples"][0]["differences"][0]["changed"])
        self.assertEqual(f["examples"][0]["given"][0], ["rows", "[1, 2, 3]"])            # as it was given, not as it was left

    def test_an_argument_that_gets_another_value_inside(self):
        self.start("def last(rows):\n    rows = sorted(rows)\n    return rows[-1]\n",
                   "def test_it(self):\n    self.assertTrue(work.last([3, 1, 2]))")
        self.swap(("rows[-1]", "rows[-2]"))
        f = self.ask()["last"]
        self.assertEqual([d["at"] for d in f["examples"][0]["differences"]], [""])       # the caller's list is as it was

    def test_an_error_on_one_side(self):
        self.start("def half(x):\n    return x / 2\n",
                   "def test_it(self):\n    self.assertEqual(work.half(4), 2)\n    try:\n        work.half(-2)\n    except ValueError:\n        pass")
        self.swap(("    return x / 2", "    if x < 0:\n        raise ValueError('no: %d' % x)\n    return x / 2"))
        f = self.ask()["half"]
        self.assertEqual((f["same"], f["differs"]), (1, 1))
        self.assertEqual(self.one(f), ("", "-1.0", "ValueError: no: -2"))
        self.assertEqual(f["examples"][0]["error"], "now")

    def test_an_error_that_is_caught_inside_is_none(self):
        self.start("def read(x):\n    try:\n        return int(x)\n    except ValueError:\n        return None\n    finally:\n        x = 0\n",
                   "def test_it(self):\n    self.assertEqual(work.read('3'), 3)\n    work.read('a')")
        self.swap(("return None", "return 0"))
        self.assertEqual(self.one(self.ask()["read"]), ("", "None", "0"))

    def test_an_error_that_goes_through_finally(self):
        self.start("def read(x):\n    try:\n        return int(x)\n    finally:\n        x = 0\n",
                   "def test_it(self):\n    try:\n        work.read('a')\n    except ValueError:\n        pass")
        self.swap(("return int(x)", "return int(x or 0) + 0"))
        self.assertEqual(self.ask()["read"]["same"], 1)
        self.swap(("return int(x or 0) + 0", "return 5"))
        self.assertEqual(self.one(self.ask()["read"])[2], "5")

    def test_another_name_and_another_name_of_a_parameter(self):
        self.start("def old_name(a, b):\n    c = a - b\n    c = c * 2\n    return c\n\n\ndef use(a):\n    return old_name(a, 1)\n",
                   "def test_it(self):\n    self.assertTrue(work.use(5))")
        self.swap(("def old_name(a, b):\n    c = a - b\n    c = c * 2", "def new_name(a, b):\n    c = a - b\n    c = c * 3"), ("return old_name", "return new_name"))
        f = self.ask()["new_name"]
        self.assertEqual((f["was"], self.one(f)), ("app/work.py::old_name", ("", "8", "12")))
        self.write({"app/work.py": "def old_name(first, b):\n    c = first - b\n    c = c * 4\n    return c\n\n\ndef use(a):\n    return old_name(a, 1)\n"})
        self.assertEqual(self.one(self.ask()["old_name"]), ("", "8", "16"))

    def test_a_new_parameter(self):
        self.start("def add(a):\n    return a + 1\n\n\ndef use(a):\n    return add(a)\n\n\ndef use_more(a):\n    return add(a)\n",
                   "def test_it(self):\n    self.assertTrue(work.use(5))\n    self.assertTrue(work.use_more(5))")
        self.swap(("def add(a):\n    return a + 1", "def add(a, by=2):\n    return a + by"), ("def use_more(a):\n    return add(a)", "def use_more(a):\n    return add(a, 3)"))
        f = self.ask()["add"]
        self.assertEqual((f["differs"], f["alone"]), (1, 1))         # with a value the version before cannot be given: another input
        self.assertEqual(self.one(f), ("", "6", "7"))

    def test_an_object_that_gained_an_attribute(self):
        self.start("class Box:\n    def __init__(self, n):\n        self.n = n\n\n    def twice(self):\n        return self.n * 2\n",
                   "def test_it(self):\n    self.assertTrue(work.Box(3).twice())")
        self.swap(("self.n = n", "self.n = n\n        self.seen = []"), ("self.n * 2", "self.n * 3"))
        found = self.ask()
        self.assertEqual(self.one(found["Box.twice"]), ("", "6", "9"))
        made = found["Box.__init__"]             # that it leaves one more is told, and is never held against "the results stay the same"
        self.assertEqual((made["differs"], made["direct"], self.one(made)), (1, [], ("self.seen", "–", "[]")))

    def test_the_same_call_several_times(self):
        """What a function answers can depend on what came before: which call is which is told by the order."""
        self.start("SEEN = []\n\n\ndef count(x):\n    SEEN.append(x)\n    return len(SEEN)\n",
                   "def test_it(self):\n    del work.SEEN[:]\n    for _ in range(3):\n        self.assertTrue(work.count(1))")
        self.swap(("return len(SEEN)", "return len(SEEN) + 0"))
        self.assertEqual(self.ask()["count"]["same"], 3)
        self.swap(("return len(SEEN) + 0", "return len(SEEN) * 10"))
        f = self.ask()["count"]
        self.assertEqual((f["differs"], sorted(self.one(f, n)[1:] for n in range(3))), (3, [("1", "10"), ("2", "20"), ("3", "30")]))


    def test_the_moment_of_the_run_is_no_other_input(self):
        self.start("def due(record, days):\n    return {'id': record['id'], 'made': record['made'], 'late': days > 30}\n",
                   "def test_it(self):\n    import datetime, os, time\n    now = datetime.datetime.now(datetime.timezone.utc)\n"
                   "    made = {'id': ''.join(chr(0x4e00 + b) for b in os.urandom(9)), 'made': now.isoformat(), 'at': time.time(), 'when': now, 'name': now.strftime('run_%Y%m%d_%H%M%S')}\n"
                   "    self.assertEqual(work.due(made, 20)['id'], made['id'])")
        self.swap(("days > 30", "days > 14"))
        f = self.ask()["due"]
        self.assertEqual((f["differs"], self.one(f)), (1, ("late", "False", "True")))
        self.assertEqual(len(f["examples"][0]["differences"]), 1)

    OPEN = ("def open_box(s, n):\n    return {'who': 'box ' + s['sid'], 'big': n > 30, 'took': s['durationMs']}\n",
            "def test_it(self):\n    import secrets, time\n    began = time.perf_counter()\n    s = {'sid': secrets.token_hex(12), 'durationMs': time.perf_counter() - began + secrets.randbelow(1000) / 7}\n"
            "    for n in (1, 20, 40):\n        self.assertIn(s['sid'], work.open_box(s, n)['who'])")

    def test_an_id_and_a_duration_made_up_in_each_run_are_no_other_input(self):
        self.start(*self.OPEN)
        self.swap(("n > 30", "n > 14"))
        f = self.ask()["open_box"]
        self.assertEqual((f["calls"], f["same"], f["differs"]), (3, 2, 1))
        self.assertEqual(self.one(f), ("big", "False", "True"))
        self.assertEqual(f["examples"][0]["given"][0], ["s", '{sid: "<made up: s.sid>", durationMs: "<made up: s.durationMs>"}'])

    def test_what_is_written_around_such_an_id_counts(self):
        self.start(*self.OPEN)
        self.swap(("'box ' + s['sid']", "'a box ' + s['sid']"))
        f = self.ask()["open_box"]
        self.assertEqual((f["same"], f["differs"]), (0, 3))
        self.assertEqual(self.one(f), ("who", '"box <made up: s.sid>"', '"a box <made up: s.sid>"'))

    def test_a_large_value_is_held_against_the_other_to_its_end(self):
        deep = "value = 7\n    for i in range(12):\n        value = {'in': [value, i]}\n    wide = [{'a': i, 'b': [i, str(i)], 'c': {'d': i}} for i in range(900)]\n"
        self.start("def count(deep, wide, n):\n    return len(wide) + n\n\n\ndef give(deep, wide, n):\n    wide[-1]['c']['d'] = n\n    return [deep, wide]\n",
                   "def test_it(self):\n    " + deep + "    self.assertTrue(work.count(value, wide, 2))\n    self.assertEqual(len(work.give(value, wide, 3)), 2)")
        self.swap(("len(wide) + n", "len(wide) - n"), ("['d'] = n", "['d'] = n + 1"))
        found = self.ask()
        self.assertEqual(self.one(found["count"]), ("", "902", "898"))
        self.assertEqual(found["give"]["differs"], 1)                # far behind what is described part by part

    def test_another_input_deep_in_a_large_value(self):
        self.start("def make(n):\n    value = n\n    for i in range(12):\n        value = {'in': [value, i]}\n    return value\n\n\ndef read(value, k):\n    return k + 1\n",
                   "def test_it(self):\n    self.assertTrue(work.read(work.make(1), 2))")
        self.swap(("value = n\n", "value = n + 1\n"), ("k + 1", "k + 2"))
        found = self.ask()
        self.assertEqual((found["read"]["alone"], found["read"]["differs"], found["make"]["differs"]), (1, 0, 1))


class NotADifference(AnswersCase):
    def quiet(self, f, **counts):
        self.assertEqual(f["differs"], 0, f)
        self.assertEqual({k: f[k] for k in counts}, counts)

    def test_the_same(self):
        self.start("def add(a, b):\n    return a + b\n", "def test_it(self):\n    self.assertEqual(work.add(1, 2), 3)")
        self.swap(("return a + b", "total = a + b\n    return total"))
        self.quiet(self.ask()["add"], same=1)

    def test_chance_and_the_clock(self):
        self.start("import random\nimport time\n\n\ndef draw(n):\n    return [n, random.random()]\n\n\ndef stamp(n):\n    begun = time.perf_counter()\n    return {'n': n, 'elapsed_s': round(time.perf_counter() - begun, 1)}\n",
                   "def test_it(self):\n    self.assertTrue(work.draw(3))\n    self.assertTrue(work.stamp(3))")
        self.swap(("return [n, random", "return [n + 0, random"), ("return {'n': n, 'elapsed_s': round(time.perf_counter() - begun, 1)}", "return {'n': n, 'elapsed_s': round(time.perf_counter() - begun, 1) + 0.5}"))
        found = self.ask()
        self.quiet(found["draw"], unsteady=1)
        self.quiet(found["stamp"], unknown=1)                         # a duration is no other answer, though it gave the same twice: whether it is one, is not known
        self.swap(("n + 0", "n + 1"))
        self.assertEqual(self.one(self.ask()["draw"]), ("[0]", "3", "4"))                # what is steady beside it is told

    def test_what_cannot_be_seen_to_the_end(self):
        self.start("def size(db):\n    return db.execute('select count(*) from t').fetchone()[0]\n\n\ndef make(db, n):\n    db.execute('create table t (a)')\n    for i in range(n):\n        db.execute('insert into t values (1)')\n",
                   "def test_it(self):\n    import sqlite3\n    db = sqlite3.connect(':memory:')\n    work.make(db, 2)\n    self.assertTrue(work.size(db))\n    db.close()")
        self.swap(("range(n)", "range(n + 1)"), ("    return db.execute", "    return 0 + db.execute"))
        self.quiet(self.ask()["size"], unknown=1)                      # given a database: what is in it was not looked at

    def test_the_last_digits(self):
        self.start("def total(a, b, c):\n    return (a + b) + c\n", "def test_it(self):\n    self.assertAlmostEqual(work.total(0.1, 0.2, 0.3), 0.6)")
        self.swap(("(a + b) + c", "a + (b + c)"))
        self.quiet(self.ask()["total"], same=1)

    def test_the_last_digits_far_inside(self):
        self.start("def sums(rows):\n    return [[{'s': (a + b) + c} for a, b, c in rows]]\n",
                   "def test_it(self):\n    self.assertEqual(len(work.sums([(0.1, 0.2, 0.3 * i) for i in range(2500)])), 1)")
        self.swap(("(a + b) + c", "a + (b + c)"))
        f = self.ask()["sums"]
        self.assertEqual((f["differs"], f["same"]), (0, 1))

    def test_an_object_far_inside_that_gained_an_attribute(self):
        box = "class Box:\n    def __init__(self, n):\n        self.n = n\n"
        nest = "def nest(v):\n    for _ in range(9):\n        v = [v]\n    return v\n"
        self.start(box + "\n\n" + nest + "\n\ndef read(v, k):\n    return k\n", "def test_it(self):\n    self.assertEqual(work.read(work.nest(work.Box(1)), 2), 2)")
        self.swap(("self.n = n\n", "self.n = n\n        self._seen = 0\n"), ("    return k\n", "    k = k + 0\n    return k\n"))
        found = self.ask()
        self.assertEqual((found["read"]["differs"], found["read"]["same"], found["read"]["unknown"]), (0, 0, 1))

    def test_a_number_drawn_in_each_run_is_another_input(self):
        self.start("def high(x):\n    return x > 0.5\n",
                   "def test_it(self):\n    import random\n    self.assertIn(work.high(random.SystemRandom().random()), (True, False))")
        self.swap(("x > 0.5", "x > 0.1"))
        f = self.ask()["high"]
        self.assertEqual((f["differs"], f["alone"]), (0, 1))

    def test_another_text_given_by_the_change_is_another_input(self):
        self.start("def name(n):\n    return 'the name %d' % n\n\n\ndef read(text, k):\n    return [text, k]\n",
                   "def test_it(self):\n    self.assertEqual(len(work.read(work.name(1), 2)), 2)")
        self.swap(("'the name %d'", "'another name %d'"), ("[text, k]", "[text, k + 1]"))
        found = self.ask()
        self.assertEqual((found["read"]["differs"], found["read"]["alone"], found["name"]["differs"]), (0, 1, 1))

    def test_when_it_was_made_is_the_same_and_how_it_is_written_is_not(self):
        self.start("import datetime\n\n\ndef stamp(x):\n    return {'x': x, 'at': datetime.datetime.now().isoformat(timespec='seconds')}\n",
                   "def test_it(self):\n    self.assertEqual(work.stamp(3)['x'], 3)")
        self.swap(("'x': x,", "'x': x + 0,"))
        self.assertEqual(self.ask()["stamp"]["same"], 1)
        self.swap(("timespec='seconds'", "timespec='seconds', sep=' '"))
        self.assertEqual(self.one(self.ask()["stamp"]), ("at", '"<now: YYYY-MM-DDThh:mm:ss>"', '"<now: YYYY-MM-DD hh:mm:ss>"'))

    def test_a_path_in_a_temporary_folder(self):
        self.start("import os\n\n\ndef put(folder, n):\n    path = os.path.join(folder, 'a.txt')\n    with open(path, 'w') as f:\n        f.write(str(n))\n    return path\n",
                   "def test_it(self):\n    import tempfile\n    with tempfile.TemporaryDirectory() as folder:\n        self.assertTrue(work.put(folder, 3))")
        self.swap(("str(n)", "str(n + 0)"))
        self.quiet(self.ask()["put"], same=1)

    def test_a_generator_and_a_function_no_test_comes_to(self):
        self.start("def rows(n):\n    for i in range(n):\n        yield i\n\n\ndef alone(n):\n    return n\n", "def test_it(self):\n    self.assertEqual(len(list(work.rows(2))), 2)")
        self.swap(("yield i", "yield i + 1"), ("return n", "return n + 1"))
        found = self.ask()
        self.assertEqual(found["rows"]["kind"], "generator")
        self.assertEqual((found["alone"]["many"], found["alone"]["calls"]), (0, 0))

    def test_a_file_git_does_not_have(self):
        """The version before is laid out from Git: what the tests read beside it is carried there."""
        self.start("def first(path):\n    with open(path) as f:\n        return f.read().split()[0]\n",
                   "def test_it(self):\n    import os\n    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))\n    self.assertTrue(work.first(os.path.join(here, 'local', 'a.txt')))",
                   {".gitignore": "local/\n.flowreview/\n"})
        self.write({"local/a.txt": "one two"})
        self.swap(("split()[0]", "split()[0] + ''"))
        self.quiet(self.ask()["first"], same=1)
        self.swap(("split()[0] + ''", "split()[1]"))
        self.assertEqual(self.one(self.ask()["first"]), ("", '"one"', '"two"'))

    def test_a_mock_is_not_asked(self):
        self.start("def send(box, n):\n    box.put(n)\n    return box.last\n",
                   "def test_it(self):\n    from unittest import mock\n    box = mock.Mock()\n    work.send(box, 2)\n    box.put.assert_called_once_with(2)\n    self.assertEqual(len(box.method_calls), 1)")
        self.swap(("box.put(n)", "box.put(n + 0)"))
        self.quiet(self.ask()["send"])


class TheMoment(unittest.TestCase):
    def test_what_is_the_moment_of_the_run_and_what_is_not(self):
        import datetime
        import time
        import uuid
        describe = Describe(REPO)
        now, utc = datetime.datetime.now(), datetime.datetime.now(datetime.timezone.utc)
        there = utc.astimezone(datetime.timezone(datetime.timedelta(hours=8)))
        for value, said in ((utc.isoformat(), "<now: YYYY-MM-DDThh:mm:ss.f+00:00>"), (there.isoformat(timespec="seconds"), "<now: YYYY-MM-DDThh:mm:ss+08:00>"),
                            (now.strftime("run_%Y%m%d_%H%M%S_ab"), "run_<now: YYYYMMDD_hhmmss>_ab"), (now.strftime("%Y-%m-%d %H:%M"), "<now: YYYY-MM-DD hh:mm>")):
            self.assertEqual(describe.of(value), said)
        for value in (time.time(), int(time.time()), int(time.time() * 1000)):
            self.assertEqual(describe.of(value)["v"], "<now>")
        for value in ((now - datetime.timedelta(minutes=5)).isoformat(), "2027-13-45T99:99:99", now.strftime("%Y-%m-%d"), "9" * 64, str(uuid.uuid4()),             # a random id is seen to move, or it is an id like any other
                      time.time() - 600, 1e300, -5.5, True, None, 12):
            self.assertEqual(describe.of(value), value)


class TheTests(AnswersCase):
    def test_tests_that_came_with_the_change(self):
        """Today's tests are asked on both sides; where they do not load on the version before, the ones it had."""
        self.start("def grade(x):\n    return x > 3\n", "def test_it(self):\n    work.grade(4)", {"tests/test_other.py": "import unittest\n\nfrom app import work\n\n\nclass Other(unittest.TestCase):\n    def test_it(self):\n        work.grade(5)\n        work.grade(9)\n"})
        self.swap(("x > 3", "x > 5"), ("def grade", "def fresh():\n    return 1\n\n\ndef grade"))
        self.edit("tests/test_work.py", ("from app import work\n", "from app import work\nfrom app.work import fresh\n"))
        f = self.ask()["grade"]
        self.assertEqual(self.one(f), ("", "True", "False"))
        # and one file that does not load there is no reason to ask none of the others
        self.assertEqual((f["same"], f["differs"], f["alone"]), (1, 2, 0))

    def test_a_test_that_was_edited_gives_its_input_to_both(self):
        self.start("def grade(x):\n    return x > 3\n", "def test_it(self):\n    work.grade(1)")
        self.swap(("x > 3", "x > 5"))
        self.edit("tests/test_work.py", ("work.grade(1)", "work.grade(5)"))
        self.assertEqual(self.one(self.ask()["grade"]), ("", "True", "False"))

    def test_nothing_is_left_behind(self):
        self.start("def grade(x):\n    return x > 3\n", "def test_it(self):\n    work.grade(4)")
        self.swap(("x > 3", "x > 5"))
        before = self.state()
        self.ask()
        self.assertEqual(self.state(), before)

    def state(self):
        return sorted(os.path.join(d, f) for d, dirs, names in os.walk(self.root) for f in names if ".flowreview" not in d and os.sep + ".git" not in d)

    def test_functions_that_differ_through_another(self):
        self.start("def inner(x):\n    return x + 1\n\n\ndef outer(x):\n    y = inner(x)\n    return y\n", "def test_it(self):\n    self.assertTrue(work.outer(1))")
        self.swap(("x + 1", "x + 2"), ("    y = inner(x)\n    return y", "    z = inner(x)\n    return z + 0"))
        found = self.ask()
        self.assertEqual(found["outer"]["through"], ["app/work.py::inner"])
        self.assertNotIn("through", found["inner"])
        self.assertEqual(found["outer"]["direct"], ["tests/test_work.py"])
        self.assertEqual(found["inner"]["direct"], [])


class TheCheck(AnswersCase):
    """What the quick check makes of it."""

    GRADE = "def grade(x):\n    return {'label': 'good' if x > 3 else 'poor', 'x': x}\n"
    TEST = "def test_it(self):\n    for x in (1, 4, 9):\n        self.assertEqual(work.grade(x)['x'], x)"

    def level(self, result, kind):
        found = [f for f in result["findings"] if f["kind"] == kind]
        self.assertEqual(len(found), 1, result["findings"])
        return found[0]["level"], found[0]["text"]

    def test_another_answer_is_to_look_at_and_a_claim_against_it_is_wrong(self):
        self.start(self.GRADE, self.TEST)
        self.swap(("x > 3", "x > 5"))
        self.ask()
        out = self.check()
        self.assertEqual(self.level(out, "other-answer"), ("look", "given the same, it answers otherwise than before the change in 1 of 3 calls of the tests: `x` = 4: `label` \"good\" → \"poor\""))
        self.assertEqual(out["verdict"], "holds")                   # it is no fault: what a change is for is another answer
        self.assertIn("Given the same, 1 of 1 compared function answers otherwise than before the change: grade.", out["summary"])
        self.assertEqual((out["answers"]["compared"], out["answers"]["functions"][0]["state"], out["answers"]["functions"][0]["sure"]), (1, "differs", True))
        # said of everything
        out = self.check(report="Tidied the code. Behaviour is unchanged.")
        level, text = self.level(out, "report-same")
        self.assertEqual((level, out["verdict"]), ("wrong", "fails"))
        self.assertTrue(text.endswith("Given the same, `grade` answers otherwise now: `x` = 4: `label` \"good\" → \"poor\""), text)
        # said of a part, or of something else
        for said, level in (("The behaviour is unchanged for existing callers.", "look"), ("`app/stats.py`: the results stay the same.", "look"), ("`grade`: the results stay the same.", "wrong")):
            self.assertEqual(self.level(self.check(report=said), "report-same")[0], level, said)
        self.assertEqual(self.level(self.check(asked="Simplify `grade` without changing its results."), "asked-same")[0], "wrong")
        self.assertEqual(self.level(self.check(asked="Simplify the code without changing its results."), "asked-same")[0], "look")
        # in Chinese nothing of it stays English
        for more in ({}, {"report": "Behaviour is unchanged."}, {"asked": "Simplify `grade` without changing its results."}):
            out = chinese.add(self.check(**more))
            self.assertIn("summaryShown", out)
            for f in out["findings"]:
                self.assertIn("shown", f, f["text"])
        text = changecheck.text(self.check(), lang="zh")
        self.assertIn("同样的输入，改动前和现在（比较了 1 个函数，共 1 个）", text)
        self.assertIn("  grade: 3 次调用输入相同，1 次结果不同", text)
        self.assertIn("  grade: 3 calls given the same, 1 answered otherwise", changecheck.text(self.check()))
        # held against another version, or of code that is not there any more
        self.assertEqual(changecheck.check(self.root, "HEAD", store=Store(self.root), was={"app/work.py": None})["answers"], {"other": True})
        self.swap(("x > 5", "x > 6"))
        self.assertNotIn("answers", self.check())

    def test_what_makes_it_less_than_sure(self):
        """A test that was edited with the change was told of the new answer; and more than before is not otherwise."""
        self.start(self.GRADE + "\n\ndef more(x):\n    return {'x': x}\n", self.TEST + "\n\ndef test_more(self):\n    self.assertEqual(work.more(2)['x'], 2)")
        self.swap(("'x': x}\n\n", "'x': x, 'by': 'rule'}\n\n"), ("return {'x': x}", "y = {'x': x, 'n': 1}\n    return y"))
        self.ask()
        claim = "Behaviour is unchanged."
        rows = {row["key"][-5:]: row for row in self.check()["answers"]["functions"]}
        self.assertEqual([rows[k]["direct"] for k in ("grade", ":more")], [[], []])
        self.assertEqual(self.level(self.check(report=claim), "report-same")[0], "look")
        self.swap(("'good' if x > 3", "'good' if x > 5"))
        self.edit("tests/test_work.py", ("(1, 4, 9)", "(1, 4, 9, 10)"))
        self.ask()
        self.assertEqual(self.level(self.check(report=claim), "report-same")[0], "look")

    def test_all_the_same_is_said_with_how_much_was_asked(self):
        self.start("class Old:\n    def __init__(self, x):\n        self.x = x\n\n\nclass Plain:\n    kind = 'a'\n\n\ndef plain():\n    y = Plain()\n    return y\n\n\ndef make(x):\n    y = Old(x)\n    return y\n\n\ndef steps(n):\n    for i in range(n):\n        yield i\n\n\ndef unused():\n    return 1\n",
                   "def test_it(self):\n    self.assertEqual(work.make(3).x, 3)\n    self.assertEqual(list(work.steps(2)), [0, 1])\n    self.assertEqual(work.plain().kind, 'a')")
        # a class under another name is the same class
        self.swap(("class Old", "class Fresh"), ("    y = Old(x)\n    return y", "    return Fresh(x)"), ("class Plain", "class Simple"), ("    y = Plain()\n    return y", "    return Simple()"), ("yield i", "yield i + 0"), ("return 1", "return 2"))
        found = self.ask()
        self.assertEqual([(found[k]["same"], found[k]["differs"]) for k in ("make", "plain")], [(1, 0), (1, 0)])
        out = self.check()
        self.assertEqual([f for f in out["findings"] if f["kind"] == "other-answer"], [])
        self.assertIn(" given the same, all answered as before", changecheck.text(out))
        self.assertEqual([f for f in self.check(report="`make`: the results stay the same.")["findings"] if f["kind"] == "report-same"], [])
        self.assertIn("  steps: not compared: it gives its results one by one", changecheck.text(out))
        self.assertIn("  unused: no test calls it", changecheck.text(out))
        self.assertRegex(out["summary"], r"Given the same in \d+ calls? of the tests, \d changed functions? answers? as before the change\.")
        self.assertIn("summaryShown", chinese.add(out))

    def test_one_that_only_calls_another_is_told_after_it(self):
        self.start("LIMIT = 3\n\n\ndef inner(x):\n    return x + LIMIT\n\n\ndef outer(x):\n    y = inner(x)\n    return y\n", "def test_it(self):\n    self.assertTrue(work.outer(1))")
        self.swap(("LIMIT = 3", "LIMIT = 4"), ("    y = inner(x)\n    return y", "    z = inner(x)\n    return z + 0"))
        self.ask()
        out = self.check()
        told = [f["text"] for f in out["findings"] if f["kind"] == "other-answer"]
        self.assertEqual(told, ["given the same, one more function answers otherwise too: outer. It calls what is named above",
                                "it reads `LIMIT`, which is another value now; given the same, it answers otherwise than before the change in 1 of 1 calls of the tests: `x` = 1: 4 → 5"][::-1])
        self.assertEqual([row["key"].partition("::")[2] for row in out["answers"]["functions"][:2]], ["inner", "outer"])
        # the one the test asked is the one a claim is held against
        self.assertIn("Given the same, `outer` answers otherwise now", self.level(self.check(report="Behaviour is unchanged."), "report-same")[1])
        for f in chinese.add(out)["findings"]:
            self.assertIn("shown", f, f["text"])

    def test_from_a_moment_that_was_kept(self):
        self.start(self.GRADE, self.TEST)
        self.swap(("x > 3", "x > 4"))
        asked.mark(self.root, "start")
        self.swap(("x > 4", "x > 8"))
        record = os.path.join(REPO, "python", "flowreview_record.py")
        done = subprocess.run([sys.executable, record, "--root", self.root, "--changed", "--from", "start"], capture_output=True, encoding="utf-8", errors="replace", env=dict(os.environ, PYTHONIOENCODING="utf-8"))
        said = done.stdout + done.stderr
        self.assertIn("3 calls given the same, all answered as before", said)          # 1, 4 and 9: 4 was poor at that moment already
        self.assertIn("when watching began -> the folder as it is", said)
        then = asked.moment(self.root, "start")
        self.assertEqual(changecheck.check(self.root, then["commit"], store=Store(self.root), was=then["files"])["answers"]["compared"], 1)
        self.assertEqual(self.check()["answers"], {"other": True})
        self.assertIn("run them again to see what the same inputs give", changecheck.text(self.check()))


if __name__ == "__main__":
    unittest.main()
