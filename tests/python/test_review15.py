"""What a second model found in "the same inputs, before and now" (Codex, GPT-6.3 Astra, 2027-01-01), in 93 small projects.

Three rules were broken in 61 of them: no "different" that is not one, nothing said to be the same that was not seen, and
the tests run as they would without this. Most of its projects are here, as one module each of a project of their own, so
that one run of the tests covers them. ``@@`` in the code stands for what the change changes.
"""

import importlib.util
import json
import os
import sys
import textwrap
import unittest

from helpers import REPO                         # noqa: F401  (puts the package on the path)
from flowreview import answers, changecheck
from test_answers import AnswersCase

BOX = "class Box:\n    def __init__(self, v): self.v = v\n"
SEEN = "seen = []\n"

#: name: (code, what the test does, before, now, what is to be said of `f`)
VALUES = {
    # no "different" that is not one
    "mapping": ("def f(): return {i: i for i in @@}", "w.f()", "range(101)", "reversed(range(101))", "same"),
    "tuple_keys": ("def f(): return {(i, 'a'): i for i in @@}", "w.f()", "range(150)", "reversed(range(150))", "same"),
    "folder": ("import os\ndef f(): return os.path.basename(@@)", "w.f()", "os.getcwd()", "os.path.abspath('.')", "same"),
    "parity": ("K = @@\ndef f(x): return x % 2 + (K - K)", "w.f(1000000000 + w.K)", "0", "1", "alone"),
    "one_list_twice": ("def f(a, b):\n    a.append(1)\n    return @@", "x = []\nw.f(x, x if w.K == 1 else [])", "len(b)\nK = 1", "len(b) + 0\nK = 2", "unknown"),
    "order_of_input": ("def f(x): return next(iter(x)) + @@", "w.f(dict.fromkeys(w.K))", "0\nK = [1, 2]", "(1 - 1)\nK = [2, 1]", "unknown"),
    "order_of_no_matter": ("def f(x): return len(x) + @@", "w.f(dict.fromkeys(w.K))", "0\nK = [1, 2]", "(1 - 1)\nK = [2, 1]", "same"),
    "closure_given": ("def f(x): return x() + @@", "make = lambda v: lambda: v\nw.f(make(w.K))", "0\nK = 1", "(1 - 1)\nK = 2", "alone"),
    "method_given": (BOX + "    def get(self): return self.v\ndef f(x): return x() + @@", "w.f(w.Box(w.K).get)", "0\nK = 1", "(1 - 1)\nK = 2", "alone"),
    "private_slot_given": ("class Box:\n    __slots__ = ('__v',)\n    def __init__(self, v): self.__v = v\ndef f(x): return x._Box__v + @@", "w.f(w.Box(w.K))", "0\nK = 1", "(1 - 1)\nK = 2", "alone"),
    "fixed_id_given": ("def f(x): return int(x[-1]) + @@", "w.f('12345678-1234-4234-9234-12345678901' + w.K)", "0\nK = '1'", "(1 - 1)\nK = '2'", "alone"),
    "fraction_sign_given": ("import datetime\ndef f(x): return x[-7] + @@", "w.f(w.datetime.datetime.now().strftime('%Y-%m-%dT%H:%M:%S' + w.K + '%f'))", "''\nK = '.'", "str()\nK = ','", "alone"),
    "last_digits_in_the_tail": ("def f(): return [0] * 100 + [@@]", "w.f()", "1.0000000049", "1.0000000051", "same"),
    "one_and_one_point_nought": ("def f(): return [{@@}, {@@: 10}]", "w.f()", "1", "1.0", "same"),
    "called_once_only": ("import os\ndef f(x): return @@", "if not os.path.exists('marker_once'):\n    w.f(w.K)\n    open('marker_once', 'w').close()", "x % 2\nK = 1000000000", "x % 2 + 0\nK = 1000000001", "alone"),
    "chance": ("import random\ndef f(): return random.SystemRandom().random() + @@", "w.f()", "0", "0.0", "unsteady"),
    # nothing said to be the same that was not seen
    "iterator_given": ("def f(x): return @@", "w.f(iter([1]))", "1", "1 + 0", "unknown"),
    "iterator_inside": ("def f(): return [iter([@@])]", "w.f()", "1", "2", "unknown"),
    "iterator_in_the_tail": ("def f(): return [0] * 100 + [[iter([@@])]]", "w.f()", "1", "2", "unknown"),
    "too_wide": ("def f(): return [0] * 601000 + [@@]", "w.f()", "1", "2", "unknown"),
    "too_wide_given": ("def f(x): return @@", "w.f([0] * 601000)", "1", "1 + 0", "unknown"),
    "too_deep": ("class X: pass\ndef f():\n    x = @@\n    for _ in range(100):\n        y = X()\n        y.x = x\n        x = y\n    return x", "w.f()", "1", "2", "unknown"),
    "object_in_the_tail": (BOX + "def f(): return [0] * 100 + [Box(@@)]", "w.f()", "1", "2", "unknown"),
    "number_in_the_tail": ("def f(): return [0] * 200 + [1, @@]", "w.f()", "1", "2", "differs"),
    "point_in_the_tail": ("def f(): return [0] * 200 + [1, @@]", "w.f()", "1.5", "2.5", "differs"),
    "whole_number": ("def f(): return @@", "w.f()", "1000000000", "1000000001", "differs"),
    "huge_number": ("def f(): return (1 << 1500) + @@", "w.f()", "1", "2", "differs"),
    "fixed_id": ("def f(): return '12345678-1234-4234-9234-12345678901@@'", "w.f()", "1", "2", "differs"),
    "fraction_sign": ("import datetime\ndef f(): return datetime.datetime.now().strftime('%Y-%m-%dT%H:%M:%S@@%f')", "w.f()", ".", ",", "differs"),
    "short_address": ("def f(): return 'status at 0x@@'", "w.f()", "1", "2", "differs"),
    "closure": ("def f():\n    v = @@\n    def inner(): return v\n    return inner", "w.f()()", "1", "2", "differs"),
    "private_slot": ("class Box:\n    __slots__ = ('__v',)\n    def __init__(self, v): self.__v = v\ndef f(): return Box(@@)", "w.f()", "1", "2", "differs"),
    "attribute_set": ("class Box: pass\ndef f(x): x.@@ = 1", "w.f(w.Box())", "a", "b", "differs"),
    "renamed_and_changed": ("def f(@@", "w.f([])", "x): x.append(1)", "y): y.append(2)", "differs"),
    "error_with_a_table": ("def f(): raise ValueError({'x': @@})", "with self.assertRaises(ValueError): w.f()", "1", "2", "differs"),
    "error_with_a_number": ("class Gone(Exception):\n    def __init__(self, n):\n        super().__init__('gone')\n        self.code = n\ndef f(): raise Gone(@@)", "with self.assertRaises(w.Gone): w.f()", "404", "410", "differs"),
    "one_or_two": ("class X: pass\ndef f(): return {X() for i in range(@@)}", "w.f()", "1", "2", "differs"),
}

#: what the test would notice: each fails when a value is asked anything
ASKED = {
    "getattr": (SEEN + "class X:\n    __slots__ = ()\n    def __getattr__(self, k):\n        seen.append(k)\n        raise AttributeError\n    def __eq__(self, other): raise AssertionError\n    def __repr__(self): raise AssertionError\ndef f(x): return @@",
                "w.f(w.X())\nself.assertEqual(w.seen, [])"),
    "property": (SEEN + "class X:\n    @property\n    def __dict__(self):\n        seen.append(1)\n        return {}\ndef f(x): return @@", "w.f(w.X())\nself.assertEqual(w.seen, [])"),
    "its_class": (SEEN + "class X:\n    @property\n    def __class__(self):\n        seen.append(1)\n        return dict\ndef f(x): return @@", "w.f(w.X())\nself.assertEqual(w.seen, [])"),
    "metaclass": ("class M(type):\n    def __hash__(cls): raise RuntimeError('hash')\n    def __eq__(cls, other): raise RuntimeError('eq')\nclass X(metaclass=M): pass\ndef f(x): return @@", "w.f(w.X())"),
    "ordering": (SEEN + "class X:\n    def __lt__(self, y):\n        seen.append(1)\n        return False\ndef f(x): return @@", "w.f({w.X(), w.X()})\nself.assertEqual(w.seen, [])"),
    "hashing": (SEEN + "class X:\n    def __hash__(self):\n        seen.append(1)\n        return 1\n    def __eq__(self, other):\n        seen.append(2)\n        return False\ndef f(x): return @@",
                "d = {w.X(): 1, w.X(): 2}\nw.seen.clear()\nw.f([0] * 100 + [d])\nself.assertEqual(w.seen, [])"),
    "way_through": ("class X(list):\n    def __iter__(self):\n        self.clear()\n        return super().__iter__()\ndef f(x): return len(x) + @@", "x = w.X([1])\nw.f(x)\nself.assertEqual(list.__len__(x), 1)"),
    "let_go": ("import weakref\nclass X: pass\ndef f(x):\n    r = weakref.ref(x)\n    del x\n    assert r() is None\n    return @@", "w.f(w.X())"),
    "another_clock": ("import datetime\ndef f(): return datetime.datetime.now().strftime('%Y-%m-%dT%H:%M:%S') + str(@@)",
                      "from unittest.mock import patch\nwith patch('time.perf_counter', side_effect=RuntimeError('clock')), patch('time.mktime', side_effect=RuntimeError('mktime')), patch('time.time', side_effect=RuntimeError('time')): w.f()"),
    "like_an_array": (SEEN + "class X:\n    @property\n    def shape(self):\n        seen.append(1)\n        return ()\n    dtype = None\n    def tobytes(self): pass\ndef f(x): return @@", "w.f(w.X())\nself.assertEqual(w.seen, [])"),
    "a_very_large_number": ("class N(int): pass\ndef f(): return N(10 ** 5000 + @@)", "w.f()"),
    "error_over_an_object": (SEEN + "class X:\n    def __repr__(self):\n        seen.append(1)\n        return 'x'\ndef f(): raise OSError(@@, 'bad', X())", "with self.assertRaises(OSError): w.f()\nself.assertEqual(w.seen, [])"),
    "a_decorator_that_is_an_object": (SEEN + "class Wrap:\n    def __init__(self, fn): self.fn = fn\n    def __getattr__(self, k):\n        seen.append(k)\n        raise AttributeError\n    def __call__(self): return self.fn()\n@Wrap\ndef f(): return @@",
                                      "w.f()\nself.assertEqual(w.seen, [])"),
    "a_tracer_that_cannot_be_compared": ("def f(): return @@", "class Hook:\n    def __call__(self, *args): return None\n    def __eq__(self, other): raise RuntimeError('compared')\nw.f()\nimport sys\nold = sys.gettrace()\nself.addCleanup(sys.settrace, old)\nsys.settrace(Hook())"),
}

ARRAYS = {
    "scalar": ("import numpy as np\ndef f(): return np.int64(@@)", "w.f()", "1", "2", "differs"),
    "many": ("import numpy as np\ndef f(): return np.arange(100) + @@", "w.f()", "1", "2", "differs"),
    "mask": ("import numpy as np\ndef f(): return np.ma.array([1, 2], mask=[False, @@])", "w.f()", "False", "True", "differs"),
    "objects": ("import numpy as np\ndef f(): return np.array([0] * 100 + [{'v': @@}], dtype=object)", "w.f()", "1", "2", "differs"),
    "array_in_the_tail": ("import numpy as np\ndef f(): return [0] * 100 + [np.array([@@.0])]", "w.f()", "1", "2", "unknown"),
    "iterator_in_an_array": ("import numpy as np\ndef f(): return [0] * 100 + [np.array([None] * 100 + [iter([@@])], dtype=object)]", "w.f()", "1", "2", "unknown"),
    "class_of_its_own": ("import numpy as np\nclass Mine(np.ndarray):\n    @property\n    def shape(self): raise RuntimeError('asked')\ndef f(): return np.arange(40).view(Mine) + @@", "w.f()", "1", "2", "differs"),
}

TABLES = {
    "table": ("import pandas as pd\ndef f(): return pd.DataFrame({'x': [1, @@]})", "w.f()", "1", "2", "differs"),
    "two_columns_of_one_name": ("import pandas as pd\ndef f(): return pd.DataFrame([[@@, 0]], columns=['x', 'x'])", "w.f()", "1", "2", "differs"),
    "column_61": ("import pandas as pd\ndef f(): return pd.DataFrame([[0] * 60 + [@@]])", "w.f()", "1", "2", "differs"),
    "column_201": ("import pandas as pd\ndef f(): return pd.DataFrame([[0] * 200 + [@@]])", "w.f()", "1", "2", "unknown"),
    "paths": ("import os\nimport pandas as pd\ndef f(): return pd.DataFrame({'path': [@@]})", "w.f()", "os.getcwd()", "os.path.abspath('.')", "same"),
    "gap_filled": ("import pandas as pd\ndef f(): return pd.DataFrame({'a': [1, @@]})", "w.f()", "float('nan')", "2.0", "differs"),
    "index": ("import pandas as pd\ndef f(): return pd.DataFrame({'a': [1, 2]}, index=['p', '@@'])", "w.f()", "q", "r", "differs"),
}


class Cases(AnswersCase):
    def cases(self, cases):
        """Every case as a module and a test file of one project; ``{name: what is said of its f}``."""
        files = {}
        for name, (code, test, before, now) in cases.items():
            files["m_%s.py" % name] = code.replace("@@", before) + "\n"
            files["tests/test_%s.py" % name] = "import os\nimport unittest\n\nimport m_%s as w\n\n\nclass Check(unittest.TestCase):\n    def test_it(self):\n%s\n" % (name, textwrap.indent(test, " " * 8))
        self.write(files)
        self.commit("the start")
        self.write({"m_%s.py" % name: code.replace("@@", now) + "\n" for name, (code, _, _, now) in cases.items()})
        rows = self.ask()
        return {f["key"].partition("::")[0][2:-3]: f for key, f in ((f["key"], f) for f in self.told["functions"]) if key.endswith("::f")}, rows

    def hold(self, cases):
        found, _ = self.cases({name: case[:4] for name, case in cases.items()})
        self.assertEqual({name: answers.state(found[name]) if name in found else "not watched" for name in cases}, {name: case[4] for name, case in cases.items()})
        return found


class Found(Cases):
    def test_what_is_said_of_values(self):
        found = self.hold(VALUES)
        at = lambda name: [d["at"] for d in found[name]["examples"][0]["differences"]]
        self.assertEqual(at("renamed_and_changed"), ["y[0]"])
        self.assertEqual(found["error_with_a_table"]["examples"][0]["differences"][0], {"at": "args[0].x", "before": "1", "now": "2"})
        self.assertEqual(found["error_with_a_number"]["examples"][0]["differences"][0], {"at": "code", "before": "404", "now": "410"})
        json.dumps(found)

    def test_the_tests_run_as_they_would_without_this(self):
        asked = {name: (code, test, "1", "2") for name, (code, test) in ASKED.items()}
        if sys.version_info < (3, 12):           # there, what was read of a frame stays with it: an argument lives as long as the call
            del asked["let_go"]
        found, _ = self.cases(asked)             # `ask` holds that no test fails
        self.assertEqual(set(found), set(asked))

    def test_the_same_lines_in_two_files(self):
        found, _ = self.cases({name: ("def f(x): return @@", "w.f(%d)" % n, "1", "2") for n, name in enumerate(("one", "two", "three"))})
        self.assertEqual({name: f["examples"][0]["given"] for name, f in found.items()}, {"one": [["x", "0"]], "two": [["x", "1"]], "three": [["x", "2"]]})

    @unittest.skipUnless(importlib.util.find_spec("numpy"), "needs NumPy")
    def test_arrays(self):
        self.hold(ARRAYS)

    @unittest.skipUnless(importlib.util.find_spec("pandas"), "needs pandas")
    def test_tables(self):
        self.hold(TABLES)

    def test_which_error_left_the_function(self):
        """Before Python 3.12 the last one caught in `finally` was taken for the one that went on."""
        code = "def f():\n    try:\n        raise ValueError('outside')\n    finally:\n        try:\n            raise TypeError(@@)\n        except TypeError:\n            pass"
        plain = "def f(x):\n    try:\n        return int(x)\n    except ValueError as e:\n        raise KeyError(@@)"
        found, _ = self.cases({"caught": (code, "with self.assertRaises(ValueError): w.f()", "1", "2"), "turned": (plain, "with self.assertRaises(KeyError): w.f('a')", "1", "2")})
        self.assertEqual(answers.state(found["caught"]), "same" if sys.version_info >= (3, 12) else "unknown")
        self.assertEqual(answers.state(found["turned"]), "differs" if sys.version_info >= (3, 11) else "unknown")

    def test_what_was_not_compared_is_told(self):
        files = {"limit": ("def f(x): return x if x < 20 else @@", "for i in range(21): w.f(i)", "1", "2"), "mixed": ("def f(x): return @@ if x else 0", "w.f(0)\nw.f(1)", "iter([1])", "iter([2])")}
        found, _ = self.cases(files)
        self.assertEqual([(found[n]["same"], answers.left(found[n])) for n in ("limit", "mixed")], [(20, 1), (1, 1)])
        check = self.check(report="`m_mixed.f`: the results stay the same.")
        text = changecheck.text(check)
        self.assertIn("f: 20 calls given the same, all answered as before; 1 call not compared", text)
        self.assertIn("2 more could not be compared.", check["summary"])

    def test_the_grade_of_another_class(self):
        code = "class A:\n    def grade(self): return @@\n"
        self.cases({"two": (code, "w.A().grade()\nw.B().grade()", "1\nclass B:\n    def grade(self): return 1", "1 + 0\nclass B:\n    def grade(self): return 2")})
        said = lambda text: [f["level"] for f in self.check(report=text)["findings"] if f["kind"] == "report-same"]
        self.assertEqual((said("`A.grade`: the results stay the same."), said("`B.grade`: the results stay the same."), said("`grade`: the results stay the same.")), ([], ["wrong"], ["look"]))


if __name__ == "__main__":
    unittest.main()
