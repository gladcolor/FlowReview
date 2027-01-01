"""Notebooks that call what a change took away. They are no files of the project; what breaks them is told all the same."""

import json
import unittest
import unittest.mock

from test_changecheck import ChangeCase
from test_large import only_in_the_cloud
from flowreview import notebooks

RATE = "def rate(x):\n    return x * 2\n\n\ndef pair(x):\n    return x, x\n"


def book(*cells, **about):
    """A notebook with these cells; ``("text", …)`` is one of prose."""
    made = [{"cell_type": "markdown", "metadata": {}, "source": c[1]} if isinstance(c, tuple) else
            {"cell_type": "code", "metadata": {}, "execution_count": 1, "source": c.splitlines(True),
             "outputs": [{"output_type": "display_data", "data": {"image/png": "iVBOR" * 50}, "metadata": {}}]} for c in cells]
    return json.dumps({"cells": made, "metadata": about, "nbformat": 4, "nbformat_minor": 5}, indent=1)


def python(*cells, **about):
    read = notebooks.code(book(*cells, **about).encode("utf-8"))
    return read and read[0]


class Reading(unittest.TestCase):
    def test_the_cells_one_after_the_other_with_their_places(self):
        source, places = notebooks.code(book("a = 1\nb = 2", ("text", "# Prose"), "c = 3").encode("utf-8"))
        self.assertEqual(source, "a = 1\nb = 2\nc = 3")
        self.assertEqual(places, [(1, 1), (1, 2), (3, 1)])

    def test_commands_of_the_notebook(self):
        for cell, want in [
            ("%matplotlib inline\nx = 1", "pass\nx = 1"),
            ("!pip install numpy\nx = 1", "pass\nx = 1"),
            ("for f in fs:\n    !cat {f}", "for f in fs:\n    pass"),
            ("files = !ls\nx = 1", "files = None\nx = 1"),
            ("rate?\nx = 1", "pass\nx = 1"),
            ("%time y = rate(3)", "y = rate(3)"),
            ("%timeit -n 10 -r3 rate(3)", "rate(3)"),
            ("%%time\ny = rate(3)", "\ny = rate(3)"),
            ("%run other.py\nx = 1", "from __notebook__ import *\nx = 1"),
            ("x = a % b  # what is left?", "x = a % b  # what is left?"),
            ("s = \"\"\"\n%d items\n\"\"\" % 3", "s = \"\"\"\n%d items\n\"\"\" % 3"),
        ]:
            with self.subTest(cell=cell):
                self.assertEqual(python(cell), want)

    def test_what_is_not_python_is_left_out(self):
        self.assertEqual(python("%%bash\nls -l", "x = 1"), "x = 1")
        self.assertEqual(python("print 'old'", "x = 1"), "x = 1")
        self.assertEqual(python("return 3 +", "x = 1"), "x = 1")
        self.assertIsNone(python("x <- 1", kernelspec={"language": "R", "name": "ir"}))
        self.assertIsNone(notebooks.code(b"not a notebook"))
        self.assertIsNone(notebooks.code(b"[1, 2]"))
        self.assertIsNone(notebooks.code(b'{"cells": [3]}'))
        self.assertIsNone(python(("text", "only prose")))

    def test_an_import_that_is_repeated(self):
        self.assertEqual(python("from money import rate", "from money import rate\nrate(1)"), "from money import rate\n\nrate(1)")
        self.assertEqual(python("import a; import b", "import a; x = 1"), "import a; import b\nimport a; x = 1")

    def test_a_notebook_as_they_were_written_before_2015(self):
        old = {"metadata": {"name": ""}, "nbformat": 3, "worksheets": [{"cells": [{"cell_type": "code", "language": "python", "input": ["x = 1\n", "y = 2"]}]}]}
        self.assertEqual(notebooks.code(json.dumps(old).encode())[0], "x = 1\ny = 2")


class Broken(ChangeCase):
    USE = ("from money import rate, pair", ("text", "Then"), "%matplotlib inline\ntotal = sum(rate(x) for x in range(3))")

    def start(self, *cells, at="notes/look.ipynb", commit=True):
        self.write({"money.py": RATE})
        if commit:
            self.write({at: book(*(cells or self.USE))})
        self.commit("money")
        if not commit:
            self.write({at: book(*(cells or self.USE))})

    def told(self, **kwargs):
        result = self.check(**kwargs)
        return [(f["level"], f["kind"], f["file"], f.get("cell"), f["text"]) for f in result["findings"] if (f["file"] or "").endswith(".ipynb")]

    def another_argument(self):
        self.edit("money.py", ("def rate(x):\n    return x * 2", "def rate(x, factor):\n    return x * factor"))

    def test_a_function_takes_another_argument(self):
        self.start()
        self.another_argument()
        self.assertEqual(self.told(), [("wrong", "call", "notes/look.ipynb", 3,
                                        "in cell 3, line 2: `rate(x)` does not fit money.py:1: nothing is given for `factor`. It takes (x, factor)")])
        result = self.check()
        self.assertEqual(result["verdict"], "fails")
        self.assertIn("第 3 个单元格第 2 行：`rate(x)`", next(f["shown"] for f in result["findings"] if f["file"] == "notes/look.ipynb"))

    def test_the_same_between_two_commits_and_for_a_notebook_that_git_does_not_know(self):
        self.start(commit=False)
        self.another_argument()
        self.assertEqual([t[:4] for t in self.told()], [("wrong", "call", "notes/look.ipynb", 3)])
        self.commit("more")
        self.assertEqual(self.told(), [])
        self.assertEqual([t[:4] for t in self.told(since="HEAD~1", until="HEAD")], [("wrong", "call", "notes/look.ipynb", 3)])

    def test_a_function_that_is_gone(self):
        self.start()
        self.edit("money.py", ("def rate(x):", "def fee(x):"))
        self.assertEqual([t[:4] for t in self.told()], [("wrong", "import", "notes/look.ipynb", 1)])

    def test_one_value_less_comes_back(self):
        self.start("import money", "a, b = money.pair(1)")
        self.edit("money.py", ("    return x, x", "    return x, x, x"))
        self.assertEqual([t[:4] for t in self.told()], [("wrong", "unpack", "notes/look.ipynb", 2)])

    def test_nothing_comes_back(self):
        self.start("import money", "y = money.rate(1)")
        self.edit("money.py", ("    return x * 2", "    print(x * 2)"))
        back = [f["text"] for f in self.check()["findings"] if f["kind"] == "flow-back"]
        self.assertEqual(back, ["`rate` gives nothing back now, and notes/look.ipynb uses what it gives"])

    def test_silence_where_it_did_not_fit_before_or_cannot_be_told(self):
        for cells in [("from money import rate", "rate(1, 2, 3)"),                                  # as wrong as before
                      ("from money import rate", "def rate(x):\n    return x", "rate(1)"),           # its own
                      ("from money import rate", "%run setup.py", "rate(1)"),                        # which may bring another one
                      ("from money import rate", "try:\n    rate(1)\nexcept TypeError:\n    pass"),
                      ("from money import rate", "rate = make()", "rate(1)"),
                      ("import money", "money.rate = lambda x: x", "money.rate(1)"),
                      ("import money", "money.pair(1)")]:
            with self.subTest(cells=cells):
                self.start(*cells)
                self.another_argument()
                self.assertEqual(self.told(), [])
                self.commit("next")

    def test_a_change_that_takes_nothing_away_reads_no_notebook(self):
        self.start()
        self.edit("money.py", ("return x * 2", "return x * 3"))
        with unittest.mock.patch.object(notebooks, "Notebooks", side_effect=AssertionError("read")):
            self.assertEqual(self.told(), [])

    def test_a_new_function_that_only_a_notebook_uses(self):
        self.start("import money", "money.fresh(1)")
        self.append("money.py", "def fresh(x):\n    return x + 1\n\n\ndef idle(x):\n    return x + 2")
        self.assertEqual([f["text"] for f in self.check()["findings"] if f["kind"] == "unused-function"], ["`idle` is new and nothing in the project uses it"])

    def test_a_notebook_that_is_not_read_is_named(self):
        self.start()
        self.another_argument()
        with only_in_the_cloud(self.root, "notes/look.ipynb"):
            result = self.check()
        self.assertEqual([(f["level"], f["files"], f["text"]) for f in result["findings"] if f["kind"] == "away"], [
            ("unseen", ["notes/look.ipynb"], "1 notebook could use what changed and was not read, being too large or only in the cloud: notes/look.ipynb")])
        with unittest.mock.patch.object(notebooks, "LARGEST", 100):
            self.assertIn("away", [f["kind"] for f in self.check()["findings"]])
        self.edit("money.py", ("def rate(x, factor):\n    return x * factor", "def rate(x):\n    return x * 4"))
        with only_in_the_cloud(self.root, "notes/look.ipynb"):
            self.assertNotIn("away", [f["kind"] for f in self.check()["findings"]])


if __name__ == "__main__":
    unittest.main()
