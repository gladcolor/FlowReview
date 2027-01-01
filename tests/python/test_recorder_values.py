"""What a record says about a value and about the call must be what was the case.

Two limits a second assistant found while building rules on the recorder
(2026-12-12): two different values with one digest, and a call written down
after the function had changed its arguments.
"""

import sys
import unittest

from helpers import ProjectCase

from flowreview import recorder, runs
from flowreview.recorder import summarize


class Digests(unittest.TestCase):
    def test_text_that_looks_like_two_items_is_not_two_items(self):
        pairs = [(["a;s:b"], ["a", "b"]), ([b"a;b:b"], [b"a", b"b"]), ({"a;s:b": 1}, {"a": "b", 1: 1}),
                 (("x", ""), ("x;s:",)), ({"k": "v;s:w"}, {"k": "v", "w": None})]
        for left, right in pairs:
            self.assertNotEqual(summarize(left)["digest"], summarize(right)["digest"], (left, right))

    def test_the_same_value_keeps_one_digest(self):
        for value in (["a", "b"], {"k": [1, 2.5, None, True]}, ("x", b"y"), {"s", "t"}, "text", 7):
            self.assertEqual(summarize(value)["digest"], summarize(value)["digest"])
            self.assertTrue(summarize(value)["digest"].startswith(recorder.DIGEST))

    def test_an_array_of_objects_is_what_is_in_it_and_not_where_that_lies(self):
        try:
            import numpy
        except ImportError:
            self.skipTest("no NumPy here")
        words = lambda last: numpy.array(["".join(["a", str(n)]) for n in range(1000, 1003)] + [last, None, 2.5], dtype=object)
        rows = lambda last: numpy.array([(1, "".join(["b", str(last)]))], dtype=[("n", "i4"), ("name", object)])
        for make in (words, rows):
            one, same, other = make("x"), make("x"), make("y")
            self.assertEqual(summarize(one)["digest"], summarize(same)["digest"])
            self.assertTrue(summarize(one)["digest"])
            self.assertNotEqual(summarize(one)["digest"], summarize(other)["digest"])
        self.assertIsNone(summarize(numpy.array([object()], dtype=object))["digest"])      # what is in it cannot be told

    def test_digests_of_another_format_are_not_set_against_each_other(self):
        new = summarize(["a", "b"])
        old = dict(new, digest="sha256:" + "0" * 32)       # as a record made before the format changed
        for a, b in ((old, new), (new, old)):
            cmp = runs.compare_observations({"count": 1, "outputs": {"x": a}}, {"count": 1, "outputs": {"x": b}})
            self.assertEqual(cmp["state"], "not-comparable", cmp)
            self.assertIn("another digest format", cmp["reason"])
        same = runs.compare_observations({"count": 1, "outputs": {"x": new}}, {"count": 1, "outputs": {"x": dict(new)}})
        self.assertEqual(same["state"], "same")


class Parts(unittest.TestCase):
    def test_a_result_with_names_is_comparable_and_told_by_them(self):
        import collections
        import dataclasses

        @dataclasses.dataclass
        class Fit:
            slope: float
            inner: dict

        Point = collections.namedtuple("Point", "x y")
        one, two = summarize(Fit(1.5, {"n": 3, "p": Point(1, 2)})), summarize(Fit(1.5, {"n": 4, "p": Point(1, 2)}))
        self.assertTrue(one["digest"])
        self.assertNotEqual(one["digest"], two["digest"])
        self.assertEqual({f["name"]: f["repr"] for f in one["fields"]}, {"slope": "1.5", "inner.n": "3", "inner.p.x": "1", "inner.p.y": "2"})
        carries = Fit(1.5, {})
        carries.more = 1                       # its fields do not say all of it
        self.assertIsNone(summarize(carries)["digest"])
        self.assertNotIn("fields", summarize({"n": 3}), "its text says it all")
        self.assertEqual(len(summarize({"k%d" % i: "x" * 30 for i in range(99)})["fields"]), recorder.PARTS)

    def test_looking_at_a_stand_in_does_not_call_it(self):
        from unittest import mock
        for kind in (mock.Mock, mock.MagicMock):
            value = kind()
            summarize(value)
            summarize({"a": value, "b": [value]})
            self.assertEqual(value.mock_calls, [])


class Call(ProjectCase):
    def test_the_call_is_written_down_as_it_was_made(self):
        self.write({"case.py": "def run(xs, more=None):\n    xs.append(2)\n    more['k'] = 1\n    return len(xs)\n"})
        sys.modules.pop("case", None)
        rec, _graph = recorder.record(self.root, "case.py::run", call_args=[[1]], call_kwargs={"more": {}})
        self.assertEqual(rec["call"], {"args": [[1]], "kwargs": {"more": {}}})
        self.assertEqual(rec["result"]["repr"], "2")


if __name__ == "__main__":
    unittest.main()
