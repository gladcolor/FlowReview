"""What the second model found after the first review was repaired (Codex, GPT-6.3 Astra, 2027-01-01), in 177 small projects.

The same three rules as in ``test_review15.py``, whose way of running many cases at once is used here. What was worst: in
46 of the projects a report that says "the results stay the same" was called wrong, and was right. So there is a second
question now beside "does it answer otherwise": was that seen so plainly that it may speak against a report (``direct``)?
"""

import importlib.util
import os
import unittest

from helpers import REPO                         # noqa: F401  (puts the package on the path)
from flowreview import answers, versions
from test_answers import AnswersCase
from test_review15 import BOX, SEEN, Cases

#: an id of which two runs practically never have a first or a last letter in common. Two that have (in 7 of 1,000 pairs
#: of pairs of a uuid) are not compared, and a test must not hang on that
ID = "''.join(chr(0x4e00 + b) for b in os.urandom(9))"
SLOTS = "class A:\n    __slots__ = ('v',)\nclass B(A):\n    __slots__ = ('v',)\n"


def same(code, reads, test, said="alone", before="1", now="2"):
    """`f` reads something of what it is given, and is only written otherwise; what it is given is another thing now."""
    return code + "def f(x): return %s + @@" % reads, test, "0\nK = " + before, "(1 - 1)\nK = " + now, said


VALUES = {
    # no other input is taken for the same
    "attribute_of_a_list": same("class X(list): pass\n", "x.tag", "x = w.X()\nx.tag = w.K\nw.f(x)"),
    "a_slot_twice": same(SLOTS, "x.v", "x = w.B()\nw.A.v.__set__(x, 0)\nx.v = w.K\nw.f(x)"),
    "slots_from_an_iterator": same("class A:\n    __slots__ = iter(['v'])\nclass B(A): pass\n", "x.v", "x = w.B()\nx.v = w.K\nw.f(x)"),
    "one_list_in_two_places": same("", "int(x[0] is x[1])", "a = []\nw.f([a, a if w.K == 1 else []])", "unknown"),
    "one_list_in_two_places_of_an_object": ("class X:\n    def __init__(self, a):\n        self.a, self.b = a, a@@\ndef f(x):\n    x.a.append(2)\n    return x.b + [K]", "w.f(w.X([1]))", "\nK = 1", "\n        self._c = [a]\nK = 2", "differs"),
    "a_way_back": same("", "int(x[0][0] is x)", "x = []\ny = []\nx.append(y)\ny.append(x if w.K == 1 else y)\nw.f(x)", "unknown"),
    "default_of_a_lambda": same("", "x()", "w.f(eval('lambda v=%d: v' % w.K))"),
    "a_lot_held_in_three_ways": ("class X:\n    def __init__(self, rows):\n        self.rows, self.by, self.words = rows, {r['id']: r for r in rows}, [[*r] for r in rows]\n"
                                 "def f(x, i): return x.by[i]['n'] + @@", "w.f(w.X([dict({'id': i, 'n': i}, **{'w%d' % j: j for j in range(30)}) for i in range(1700)]), 5)", "1", "2", "differs"),
    "made_in_a_loop": same("HELD = []\nfor i in (1, 2):\n    def held(v=i): return v\n    HELD.append(held)\n", "x()", "w.f(w.HELD[w.K - 1])"),
    "keys_that_look_alike": same("class X: pass\n", "next(iter(x.values()))", "a, b = w.X(), w.X()\nw.f({a: w.K, b: 3 - w.K})", "unknown"),
    "a_key_not_seen": same("", "next(next(iter(x)))", "w.f({iter([w.K]): 0})", "unknown"),
    "order_in_the_tail": same("", "next(iter(x[-1]))", "w.f([0] * 100 + [dict.fromkeys([w.K, 3 - w.K])])", "unknown"),
    "one_more_with_a_point": same("", "int(x) % 2", "w.f(1000000000 if w.K == 1 else 1000000001.0)"),
    "the_sign_of_nought": same("import math\n", "int(math.copysign(1, x) < 0)", "w.f(0.0 if w.K == 1 else -0.0)", "unknown"),
    "what_an_id_begins_with": ("def f(x): return x[0] + @@", "w.f(w.K + '-' + %s)" % ID, "''\nK = 'a'", "str()\nK = 'b'", "alone"),
    "bytes_or_bytearray": same("", "int(isinstance(x, bytes))", "w.f(b'a' if w.K == 1 else bytearray(b'a'))"),
    # no "different" that is not one
    "two_names_changed_over": ("def f(x, y): return @@", "a, b = ['common%d' % i for i in range(2)]\nw.f(*((a, b) if w.K == 1 else (b, a)))", "'x'\nK = 1", "'x' + ''\nK = 2", "alone"),
    "one_key_more": ("def f(): return {i: i for i in range(@@)}", "w.f()", "150", "151", "differs"),
    "point_in_a_tuple": ("def f(): return {(@@,), frozenset({@@})}", "w.f()", "1", "1.0", "same"),
    "point_in_the_tail": ("def f(): return list(range(100)) + [@@]", "w.f()", "101", "101.0", "same"),
    "many_keys_in_another_order": ("def f(): return {(i, str(i)): i for i in @@}", "w.f()", "range(1800)", "reversed(range(1800))", "same"),
    "another_call_before_one_with_an_id": ("S = []\ndef f(x): return len(S) + @@", "i = 'id-' + %s\nif w.K == 2: w.f([7])\nw.f(i)\nw.S.append(1)\nw.f(i)" % ID, "0\nK = 1", "(1 - 1)\nK = 2", "same"),
    "one_with_an_id_called_once_more": ("S = []\ndef f(x): return len(S) + @@", "i = 'id-' + %s\nif w.K == 2: w.f(i)\nw.f(i)\nw.S.append(1)\nw.f(i)" % ID, "0\nK = 1", "(1 - 1)\nK = 2", "same"),
    "called_once_more": ("N = []\ndef f():\n    N.append(1)\n    return len(N) - 1 + @@", "w.f()\nif w.K == 2: w.f()", "0\nK = 1", "(1 - 1)\nK = 2", "unknown"),
    "the_same_in_another_order": ("def f(x): return V.pop() + @@", "w.f(0)\nw.f(0)", "0\nV = [1, 2]", "(1 - 1)\nV = [2, 1]", "unknown"),
    "a_duration": ("import time\ndef f():\n    begun = time.perf_counter()\n    return {'elapsed': time.perf_counter() - begun, 'n': @@}", "w.f()", "1", "1 + 0", "same"),
    "a_limit_in_seconds": ("import time  # time.time\ndef f(): return {'max_seconds': @@}", "w.f()", "1", "2", "unknown"),
    # nothing said to be the same that was not seen
    "attribute_of_a_text": ("class X(str): pass\ndef f():\n    x = X('a')\n    x.code = @@\n    return x", "w.f()", "1", "2", "differs"),
    "slots_taken_back": ("class X:\n    __slots__ = ('a',)\nX.__slots__ = ()\ndef f():\n    x = X()\n    x.a = @@\n    return x", "w.f()", "1", "2", "differs"),
    "default_given_back": ("def f(): return lambda v=@@: v", "w.f()", "1", "2", "differs"),
    "code_given_back": ("def f(): return lambda v: v + @@", "w.f()", "1", "2", "unknown"),
    "behind_a_weak_reference": ("import weakref\nclass X: pass\nx = X()\ndef f():\n    x.n = @@\n    return weakref.ref(x)", "w.f()", "1", "2", "differs"),
    "number_of_an_error": ("def f(): raise OSError(@@, 'bad')", "with self.assertRaises(OSError): w.f()", "22", "33", "differs"),
    "one_text_or_two": ("def f(): raise ValueError(@@)", "with self.assertRaises(ValueError): w.f()", "'a, b'", "'a', 'b'", "differs"),
    "the_101st_word_of_an_error": ("def f(): raise ValueError(*[0] * 100, @@)", "with self.assertRaises(ValueError): w.f()", "1", "2", "differs"),
    "address_that_is_data": ("def f(): return 'block at 0x0000000@@'", "w.f()", "1", "2", "differs"),
    "fields_that_are_none": ("class X(tuple):\n    _fields = (object(),)\ndef f(): return X((@@,))", "w.f()", "1", "2", "differs"),
    "what_an_id_begins_with_stands_elsewhere": ("def f(x): return '@@'", "w.f('id-' + %s)" % ID, "id-one", "id-two", "differs"),
}

ASKED = {
    "names_of_a_class": (SEEN + "class M(type):\n    @property\n    def __mro__(cls):\n        seen.append(1)\n        return type.__dict__['__mro__'].__get__(cls)\nclass X(metaclass=M): pass\ndef f(x): return @@", "w.f(w.X())\nself.assertEqual(w.seen, [])"),
    "a_class_that_ends_the_program": ("class M(type):\n    @property\n    def __module__(cls): raise SystemExit(7)\nclass X(metaclass=M): pass\ndef f(x): return @@", "w.f(w.X())"),
    "two_classes_compared": (SEEN + "class M(type):\n    def __eq__(cls, other):\n        seen.append(1)\n        return cls is other\n    __hash__ = type.__hash__\nclass X(metaclass=M): pass\ndef f(x, y): return @@", "x = w.X()\nw.f(x, x)\nself.assertEqual(w.seen, [])"),
    "a_module_that_answers": (SEEN + "import types\nclass Mod(types.ModuleType):\n    def __getattribute__(self, name):\n        seen.append(name)\n        return super().__getattribute__(name)\nmod = Mod('mod')\nseen.clear()\ndef f(x): return @@", "w.f(w.mod)\nself.assertEqual(w.seen, [])"),
    "a_zone_of_its_own": (SEEN + "import datetime\nclass Zone(datetime.tzinfo):\n    def utcoffset(self, at):\n        seen.append(1)\n        return datetime.timedelta(0)\nwhen = datetime.datetime(2020, 1, 1, tzinfo=Zone())\ndef f(x): return @@", "w.f(w.when)\nself.assertEqual(w.seen, [])"),
    "text_in_a_match": (SEEN + "import re\nclass T(str):\n    def __repr__(self):\n        seen.append(1)\n        return 'T'\nfound = re.match('a', T('a'))\ndef f(x): return @@", "w.f(w.found)\nself.assertEqual(w.seen, [])"),
    "whether_a_message_is_empty": (SEEN + "class T:\n    def __bool__(self):\n        seen.append(1)\n        return True\ndef f(): raise OSError(@@, T())", "with self.assertRaises(OSError): w.f()\nself.assertEqual(w.seen, [])"),
    "a_class_that_should_be_gone": ("def f(x): return @@", "import gc, weakref\nclass X: pass\nref = weakref.ref(X)\nw.f(X())\ndel X\ngc.collect()\nself.assertIsNone(ref())"),
    "a_function_that_should_be_gone": ("def f(): return @@", "import gc, weakref\nref = weakref.ref(w.f)\nw.f()\ndel w.f\ngc.collect()\nself.assertIsNone(ref())"),
    "json_and_weakref_replaced": ("def f(x): return @@", "import weakref\nfrom unittest.mock import patch\nwith patch('json.dumps') as a, patch('weakref.ref') as b, patch('os.path.abspath', side_effect=RuntimeError('asked')):\n    w.f([1])\nself.assertEqual((a.call_count, b.call_count), (0, 0))"),
}

ARRAYS = {
    "between_the_parts": ("import numpy as np\nT = np.dtype([('a', 'i1'), ('b', 'i8')], align=True)\ndef f():\n    x = np.frombuffer(bytes([0] + [@@] * 7 + [0] * 8) * 40, T)\n    return x", "w.f()", "1", "2", "same"),
    "one_nought": ("import numpy as np\ndef f(): return np.full(40, @@)", "w.f()", "0.0", "-0.0", "same"),
    "two_parts": ("import numpy as np\ndef f(): return np.full(40, @@)", "w.f()", "0.3 + 0j", "0.1 + 0.2 + 0j", "unknown"),
    "another_mask": ("import numpy as np\ndef f(): return np.ma.array([0, 0, 0], mask=[False, @@, not @@])", "w.f()", "False", "True", "differs"),
    "what_fills_it": ("import numpy as np\ndef f(): return np.ma.array([1, 2], mask=[False, True], fill_value=@@)", "w.f()", "1", "2", "differs"),
    "no_warning": ("import numpy as np\ndef f(): return @@", "import warnings\nwith warnings.catch_warnings():\n    warnings.simplefilter('error')\n    x = w.np.full(40, w.np.inf)\n    x[0] = -w.np.inf\n    w.f2 = w.f()", "1", "1 + 0", "same"),
}

TABLES = {
    "a_kind_nobody_has": ("import pandas as pd\ndef f(): return pd.Series(pd.Categorical(['a'], categories=['a', '@@']))", "w.f()", "b", "c", "differs"),
    "another_zone": same("import pandas as pd\n", "int(x.index[0].hour)", "w.f(w.pd.Series([1], index=w.pd.DatetimeIndex(['2020-01-01'], tz='UTC').tz_convert(w.K)))", before="'UTC'", now="'Asia/Tokyo'"),
    "name_of_the_index": ("import pandas as pd\ndef f(): return pd.Series([1], index=pd.Index([0], name='@@'))", "w.f()", "a", "b", "differs"),
    "columns_changed_over": same("import pandas as pd\n", "int(x.iloc[0, 0])", "w.f(w.pd.DataFrame({'a': [1], 'b': [2]})[w.K])", "unknown", "['a', 'b']", "['b', 'a']"),
    "columns_given_back": ("import pandas as pd\ndef f(): return pd.DataFrame({'a': [1], 'b': [2]})[@@]", "w.f()", "['a', 'b']", "['b', 'a']", "differs"),
    "point_in_the_index": ("import pandas as pd\ndef f(): return pd.Series([1, 2], index=[0.5, @@])", "w.f()", "1.5", "2.5", "differs"),
    "one_nought_in_the_index": ("import pandas as pd\ndef f(): return pd.Series([1], index=[@@])", "w.f()", "0.0", "-0.0", "same"),
}


class Found(Cases):
    def test_what_is_said_of_values(self):
        found = self.hold(VALUES)
        first = lambda name: found[name]["examples"][0]["differences"][0]
        self.assertEqual(first("one_key_more")["at"], "[…]")
        self.assertEqual(first("number_of_an_error"), {"at": "args[0]", "before": "22", "now": "33"})
        self.assertEqual([[found[n][k] for k in ("same", "differs")] for n in ("another_call_before_one_with_an_id", "one_with_an_id_called_once_more")], [[2, 0], [2, 0]])
        self.assertEqual([found[n]["direct"] for n in ("one_key_more", "the_101st_word_of_an_error")], [[], []])       # seen by a digest: to look at
        self.assertTrue(all(found[n]["direct"] for n in ("attribute_of_a_text", "default_given_back", "number_of_an_error")))

    def test_the_tests_run_as_they_would_without_this(self):
        found, _ = self.cases({name: (code, test, "1", "2") for name, (code, test) in ASKED.items()})
        self.assertEqual(set(found), set(ASKED))

    @unittest.skipUnless(importlib.util.find_spec("numpy"), "needs NumPy")
    def test_arrays(self):
        self.hold(ARRAYS)

    @unittest.skipUnless(importlib.util.find_spec("pandas"), "needs pandas")
    def test_tables(self):
        self.hold(TABLES)


class HowMuchIsNoted(AnswersCase):
    def test_one_that_is_given_very_much_does_not_take_the_others_theirs(self):
        """Seen on a real project: a search over 3 MB of records took the 90 seconds of all functions, and the one that answers otherwise was called the same."""
        self.start("def big(rows):\n    return len(rows) + 1\n\n\ndef small(x):\n    return x + 1\n",
                   "def test_it(self):\n    import gc\n    for space in gc.get_objects():\n        if type(space) is dict and 'PER_TEST' in space and 'SHARE' in space: space['SHARE'] = 0.03\n"
                   "    rows = [{'id': i, 'name': str(i)} for i in range(20000)]\n    for i in range(9): work.big(rows)\n    for i in range(3): work.small(i)")
        self.swap(("x + 1", "x + 2"), ("+ 1\n\n", "+ 1 + 0\n\n"))
        rows = self.ask()
        self.assertEqual({n: (rows[n]["calls"], rows[n]["many"], answers.state(rows[n])) for n in rows}, {"big": (1, 9, "same"), "small": (3, 3, "differs")})

    def test_a_call_that_came_later_before_the_change(self):
        self.start("V = 1\n\n\ndef f(x):\n    return x + 1\n", "def test_it(self):\n    for i in range(12) if work.V == 1 else [11]: work.f(i)")
        self.swap(("V = 1", "V = 2"), ("x + 1", "x + 2"))
        row = self.ask()["f"]
        self.assertEqual((answers.state(row), row["calls"]), ("differs", 1))

    def test_both_versions_note_the_same_calls(self):
        """Each stopped where its time was over, and then the one had noted other tests than the other: nothing had a counterpart."""
        less = "    import gc\n    for space in gc.get_objects():\n        if type(space) is dict and 'PER_TEST' in space and 'SHARE' in space: space['SHARE'] = 0.03\n    rows = [{'id': i, 'name': str(i)} for i in range(20000)]\n"
        self.start("V = 1\n\n\ndef big(rows):\n    return len(rows) + 1\n",
                   "def test_a(self):\n" + less + "    for i in range(9 if work.V == 1 else 0): work.big(rows)\n\ndef test_b(self):\n" + less + "    work.big(rows)")
        self.swap(("V = 1", "V = 2"), ("+ 1", "+ 2"))
        row = self.ask()["big"]
        self.assertEqual((answers.state(row), row["calls"]), ("differs", 1))


class WhatMaySpeakAgainstAReport(AnswersCase):
    """`wrong` is said of a report only where nothing had to be worked out."""

    def claim(self, code, test, *changes, report="`f`: the results stay the same."):
        self.start(code, test)
        self.swap(*changes)
        row = self.ask()["f"]
        return answers.state(row), [f["level"] for f in self.check(report=report)["findings"] if f["kind"] == "report-same"]

    def test_the_plain_case(self):
        self.assertEqual(self.claim("def f(x):\n    return x + 1\n", "def test_it(self):\n    self.assertTrue(work.f(1))", ("x + 1", "x + 2")), ("differs", ["wrong"]))

    def test_an_input_that_had_to_be_recognised(self):
        self.assertEqual(self.claim("def f(x):\n    return [x['id'], 1]\n", "def test_it(self):\n    import os\n    self.assertTrue(work.f({'id': %s}))" % ID, (", 1]", ", 2]")), ("differs", ["look"]))

    def test_one_that_answers_otherwise_each_time(self):
        self.assertEqual(self.claim("N = []\n\n\ndef f():\n    N.append(1)\n    return len(N)\n", "def test_it(self):\n    del work.N[:]\n    self.assertTrue(work.f() and work.f())",
                                    ("return len(N)", "return len(N) * 10")), ("differs", ["look"]))

    def test_another_thread(self):
        self.assertEqual(self.claim("def f(x):\n    return x + 1\n", "def test_it(self):\n    import threading\n    t = threading.Thread(target=work.f, args=(1,))\n    t.start()\n    t.join()",
                                    ("x + 1", "x + 2")), ("differs", ["look"]))

    def test_the_method_of_a_class_is_not_the_function_of_the_module(self):
        code = "def f(x):\n    return x\n\n\nclass B:\n    def f(self, x):\n        return x + 1\n"
        self.start(code, "def test_it(self):\n    self.assertTrue(work.f(1) and work.B().f(1))")
        self.swap(("x + 1", "x + 2"))
        self.ask()
        said = lambda text: [f["level"] for f in self.check(report=text)["findings"] if f["kind"] == "report-same"]
        self.assertEqual((said("`work.f`: the results stay the same."), said("`B.f`: the results stay the same.")), (["look"], ["wrong"]))


class WhereItRuns(AnswersCase):
    def test_what_lies_beside_the_version_before(self):
        """Some code finds its folder by `.git`, and asks whether a file is there that Git does not have."""
        self.start("import os\n\nHERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))\n\n\ndef f():\n    return [os.path.isdir(os.path.join(HERE, '.git')), os.path.exists(os.path.join(HERE, 'seed.dat'))]\n",
                   "def test_it(self):\n    self.assertTrue(work.f()[0])")
        seed = os.path.join(self.root, "seed.dat")
        self.write({"seed.dat": "1"})
        os.utime(seed, (1000000000, 1000000000))
        self.swap(("    return [os", "    return [] + [os"))
        self.assertEqual(self.ask()["f"]["same"], 1)

    def test_a_file_the_tests_wrote_is_not_carried_over(self):
        self.start("import os\n\n\ndef f(path):\n    there = os.path.exists(path)\n    open(path, 'a').close()\n    return [open(path).read(), there, 1]\n",
                   "def test_it(self):\n    self.assertTrue(work.f('marker.txt'))")
        self.swap((", 1]", ", 2]"))
        row = self.ask()["f"]
        self.assertNotIn("there", str(row.get("examples")))
        self.assertEqual(row["same"], 0)

    def test_git_in_the_copy_finds_no_other_repository(self):
        """The temporary folder can lie in a repository: a home folder that is one."""
        above = versions.apart(os.path.join(self.root, "copy"))["GIT_CEILING_DIRECTORIES"].split(os.pathsep)
        self.assertEqual(os.path.normcase(above[0]), os.path.normcase(os.path.realpath(self.root)))
        self.start("import subprocess\n\n\ndef f():\n    return subprocess.run(['git', 'rev-parse', '--show-toplevel'], capture_output=True).stdout.strip() != b''\n",
                   "def test_it(self):\n    self.assertIn(work.f(), (True, False))")
        self.swap(("!= b''", "> b''"))
        self.assertEqual(self.ask()["f"]["examples"][0]["differences"][0], {"at": "", "before": "False", "now": "True"})


if __name__ == "__main__":
    unittest.main()
