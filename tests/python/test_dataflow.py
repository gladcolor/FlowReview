"""The data flow of a change: what is told, and above all what is not."""

import ast
import os
import subprocess
import sys
import unittest

from helpers import CLI, ProjectCase  # sets the path up

from flowreview import account, dataflow
from flowreview.changecheck import units
from flowreview.versions import VersionProject
from test_changecheck import ChangeCase


def project(**files):
    texts = {name.replace("__", "/") + ".py": text.encode("utf-8") for name, text in files.items()}
    return VersionProject(os.getcwd(), list(texts), texts)


def change(before, after, name="f", more=None):
    sides = []
    for text in (before, after):
        found = units(project(m=text, **(more or {})).module("m.py")) if text is not None else {}
        sides.append(found.get("m.py::" + name if name else "m.py"))
    return dataflow.Change(*sides)


def ticks(before, after, name="f"):
    """What the page says was verified: how much of it, what is told as a finding, and what else is not so."""
    return {c["id"]: (c["count"], c["bad"], c.get("left", [])) for c in change(before, after, name).verify()[1]}


def told(before, after, name="f"):
    return [(f["level"], f["kind"], f["name"]) for f in change(before, after, name).verify()[0]]


class Verified(unittest.TestCase):
    """Nothing is said to hold that was not looked at, or that does not hold."""

    def test_all_of_it_holds(self):
        body = "def f(x, y=%d):\n    a = x + y\n    return a\n"
        self.assertEqual(ticks(body % 1, body % 2), {"set": (3, 0, []), "read": (1, 0, []), "parts": (2, 0, []), "back": (1, 0, [])})

    def test_what_was_so_before_is_no_finding_and_no_tick(self):
        body = "def f(x, loud=0):\n    spare = x * 2\n    if x:\n        y = %d\n    print(y)\n    return x\n"
        got = ticks(body % 1, body % 2)
        self.assertEqual(told(body % 1, body % 2), [])
        self.assertEqual((got["read"], got["parts"]), ((2, 0, ["spare"]), (2, 0, ["loud"])))
        self.assertEqual(got["set"][1:], (0, ["y"]))

    def test_a_new_function_with_a_value_nobody_reads(self):
        got = ticks(None, "def f(x):\n    spare = g(x)\n    return x\n")
        self.assertEqual(got["read"], (1, 0, ["spare"]))

    def test_a_function_that_gives_nothing_back_has_no_part_to_tell_of(self):
        got = ticks("def f(x):\n    print(x)\n", "def f(x):\n    print(x, 1)\n")
        self.assertEqual(sorted(got), ["read", "set"])

    def test_a_way_that_gives_nothing_back(self):
        body = "def f(x):\n    if x:\n        return %d\n"
        self.assertEqual(ticks(body % 1, body % 2)["back"], (1, 0, ["return"]))
        self.assertNotIn("back", ticks(None, "def f(x):\n    if x:\n        return 1\n    return None\n"))

    def test_what_another_scope_reads_is_not_counted(self):
        got = ticks(None, "def f(x):\n    a = 1\n    b = 2\n    return [g(lambda: a), b, x]\n")
        self.assertEqual(got["read"], (1, 0, []))

    def test_a_module_is_not_followed_for_this(self):
        self.assertEqual(ticks("A = 1\nB = 2\n", "A = 1\nB = 3\n", name=None), {})


class Unset(unittest.TestCase):
    def new(self, body, given="x"):
        return told("def f(%s):\n    return 1\n" % given, "def f(%s):\n%s" % (given, "".join("    %s\n" % line for line in body.split("\n"))))

    def test_a_name_nothing_sets_is_wrong(self):
        self.assertEqual(self.new("y = x + total\ntotal = 1\nreturn y"), [("wrong", "flow-unset", "total")])

    def test_a_name_set_under_a_condition_is_worth_a_look(self):
        self.assertEqual(self.new("if x:\n    y = 1\nreturn y"), [("look", "flow-unset", "y")])

    def test_a_loop_that_may_not_run(self):
        self.assertEqual(self.new("for a in x:\n    y = a\nreturn y"), [("look", "flow-unset", "y")])
        self.assertEqual(self.new("for a in range(3):\n    y = a\nreturn y"), [])
        self.assertEqual(self.new("for a in (1, 2):\n    y = a\nreturn y"), [])

    def test_a_try_that_fails_before_it_sets(self):
        self.assertEqual(self.new("try:\n    y = g(x)\nexcept ValueError:\n    print('no')\nreturn y"), [("look", "flow-unset", "y")])
        self.assertEqual(self.new("try:\n    y = g(x)\nexcept ValueError:\n    raise\nreturn y"), [])

    def test_both_ways_set_it(self):
        self.assertEqual(self.new("if x:\n    y = 1\nelse:\n    y = 2\nreturn y"), [])
        self.assertEqual(self.new("if x:\n    y = 1\nelse:\n    raise ValueError(x)\nreturn y"), [])

    def test_the_same_question_asked_twice_is_not_told(self):
        self.assertEqual(self.new("if x:\n    y = 1\nprint(x)\nif x:\n    print(y)\nreturn x"), [])

    def test_a_loop_that_gives_up_the_last_time(self):
        self.assertEqual(self.new("for n in range(3):\n    try:\n        y = g(x)\n        break\n    except OSError:\n        if n == 2:\n            raise\nreturn y"), [])
        self.assertEqual(self.new("for n in range(3):\n    try:\n        y = g(x)\n        break\n    except OSError:\n        print(n)\nreturn y"),
                         [("look", "flow-unset", "y")])

    #: a loop that looks for something, and what comes after is only reached when it was found
    FOUND = ("got = None\nfor y in x:\n    got = y or None\n    if got:\n        break\nif not got:\n    return 0\nreturn y",
             "got = None\nfor y in x:\n    if y:\n        got = y\n        break\nif got is None:\n    raise ValueError(x)\nz = [y for a in (1, 2)]\nreturn z",
             "got = None\nfor v in x:\n    y = v + 1\n    if y > 2:\n        got = y\n        break\nif got is None:\n    return 0\nreturn y",
             "n = 0\nfor y in x:\n    n += 1\nif n:\n    print(y)\nreturn n",
             "got = None\nfor y in x:\n    got = 1\nif got is not None and x:\n    print(y)\nreturn 1",
             "got = None\nwhile got is None:\n    y = len(x)\n    if y > 100:\n        continue\n    got = y\nreturn y",
             "got = None\nfor n, v in enumerate(x):\n    if got is None or v > got:\n        got = v\n        print(v)\n        y = n\nif got is None:\n    return 0\nreturn y, got",
             "got, n = -1, 0\nfor v in x:\n    if v > got:\n        got, y = v, n\n    n += 1\nif got < 0 or not x:\n    return 0\nreturn y",
             "found = False\nfor y in x:\n    if y > 2:\n        found = True\n        break\nif not found:\n    raise KeyError(x)\nreturn y",
             "n = 0\nfor v in x:\n    for y in range(v):\n        n += y\nif n == 0:\n    y = 5\nelse:\n    print(y)\nreturn y",
             "got = None\nfor got, y in enumerate(x):\n    print(got)\nassert got is not None\nreturn y")
    #: the same but for one thing, and an empty list or another value stops each of them
    NOT_FOUND = ("got = 1\nfor y in x:\n    got = y\nif not got:\n    return 0\nreturn y",
                 "got = None\nfor y in x:\n    got = y\nprint(got)\ngot = 1\nif not got:\n    return 0\nreturn y",
                 "got = None\nfor y in x:\n    got = y\nelse:\n    got = got or 1\nif not got:\n    return 0\nreturn y",
                 "got = None\nfor y in x:\n    got = y\nif not got:\n    print(got)\nreturn y",
                 "got = 0\nfor y in x:\n    got = y\nif got is None:\n    return 0\nreturn y",
                 "got = None\nfor v in x or [1]:\n    got = v\n    if v > 5:\n        y = v\nif not got:\n    return 0\nreturn y",
                 "got = None\nfor v in x or [1]:\n    got = v\n    if v < 5:\n        break\n    y = v\nif not got:\n    return 0\nreturn y",
                 "got = []\nfor y in x:\n    got = [y]\ngot.append(1)\nif not got:\n    return 0\nreturn y",
                 "got = None\nfor y in x:\n    got = y\nif not got and x:\n    return 0\nreturn y",
                 "got = -1\nfor y in x:\n    got = y\nif not got:\n    return 0\nreturn y",
                 "got = None\nfor v in x or [1]:\n    try:\n        got = v\n        y = v / 0\n    except ZeroDivisionError:\n        print(v)\nif got is None:\n    return 0\nreturn y",
                 "got = None\nfor v in x or [0]:\n    if v:\n        y = v\n    else:\n        y = got = 1\n        del y\nif got is None:\n    return 0\nreturn y")

    def test_what_was_looked_for_and_found_is_set(self):
        for body in self.FOUND:
            self.assertEqual(self.new(body), [], body)
            got = ticks(None, "def f(x):\n" + "".join("    %s\n" % line for line in body.split("\n")))
            self.assertEqual(got["set"][1:], (0, []), body)

    def test_what_only_looks_like_that_is_told_and_stops(self):
        for body in self.NOT_FOUND:
            self.assertEqual(self.new(body), [("look", "flow-unset", "y")], body)
            space = {}
            exec("def f(x):\n" + "".join("    %s\n" % line for line in body.split("\n")), space)
            with self.assertRaises(UnboundLocalError, msg=body):
                space["f"]([])

    def test_what_is_only_added_to_under_the_same_question(self):
        body = "if log:\n    seen = []\nfor v in x:\n    if log:\n        seen%s\nif log:\n    print(seen)\nreturn x"
        for how in (".append(v)", " += [v]", " = seen + [v]"):
            self.assertEqual(self.new(body % how, "x, log"), [], how)
            self.assertNotIn("set", ticks(None, "def f(x, log):\n" + "".join("    %s\n" % line for line in (body % how).split("\n"))), how)
        self.assertEqual(self.new("if log:\n    seen = []\nfor v in x:\n    seen.append(v)\nreturn x", "x, log"), [("look", "flow-unset", "seen")])
        self.assertEqual(self.new("for v in x:\n    if v:\n        seen = [v]\n    seen.append(v)\nreturn x"), [("look", "flow-unset", "seen")])

    def test_what_was_so_before_is_not_told(self):
        body = "def f(x):\n    if x:\n        y = 1\n%s    return y\n"
        self.assertEqual(told(body % "", body % "    print(x)\n"), [])

    def test_names_of_other_scopes(self):
        self.assertEqual(self.new("y = [a for a in x]\nreturn y"), [])
        self.assertEqual(self.new("def g():\n    return z\nz = 1\nreturn g()"), [])
        self.assertEqual(self.new("global y\nreturn y"), [])
        self.assertEqual(self.new("exec('y = 1')\nreturn locals()['y']"), [])

    def test_a_question_first(self):
        self.assertEqual(self.new("try:\n    y = 1\nexcept OSError:\n    pass\ntry:\n    return y\nexcept NameError:\n    return 0"), [])


class Unread(unittest.TestCase):
    def test_a_reader_that_went_elsewhere(self):
        a = "def f(x):\n    y = g(x)\n    z = h(y)\n    return z\n"
        self.assertEqual(told(a, a.replace("h(y)", "h(x)")), [("look", "flow-unread", "y")])

    def test_overwritten_before_it_is_read(self):
        a = "def f(x):\n    y = g(x)\n    return y\n"
        self.assertEqual(told(a, "def f(x):\n    y = g(x)\n    y = h(x)\n    return y\n"), [("look", "flow-unread", "y")])

    def test_a_first_value_is_not_told(self):
        a = "def f(x):\n    return g(x)\n"
        self.assertEqual(told(a, "def f(x):\n    y = None\n    y = g(x)\n    return y\n"), [])

    def test_a_module_can_be_read_from_elsewhere(self):
        self.assertEqual(told("LIMIT = 3 + 4\nprint(LIMIT)\n", "LIMIT = 3 + 4\n", None), [])


class Parts(unittest.TestCase):
    def test_an_argument_that_lost_its_part(self):
        found = change("def f(x, size):\n    y = x[:size]\n    return y\n", "def f(x, size):\n    y = x[:10]\n    return y\n").verify()[0]
        self.assertEqual([(f["kind"], f["name"]) for f in found], [("flow-input", "size")])
        self.assertIn("nothing reads it", found[0]["text"])

    def test_a_part_through_a_condition(self):
        a = "def f(x, size):\n    y = x[:size]\n    return y\n"
        self.assertEqual(told(a, "def f(x, size):\n    y = x\n    if size > 3:\n        y = x[:3]\n    return y\n"), [])
        self.assertEqual(told(a, "def f(x, size):\n    if size > 3:\n        raise ValueError(size)\n    return x\n"), [])

    def test_a_way_that_gives_nothing_back(self):
        found = told("def f(x):\n    if x:\n        return 1\n    return 2\n", "def f(x):\n    if x:\n        return 1\n    print(x)\n")
        self.assertEqual(found, [("look", "flow-gap", None)])
        self.assertEqual(told("def f(x):\n    if x:\n        return 1\n    return 2\n", "def f(x):\n    if x:\n        return 1\n    return None\n"), [])


class Picture(unittest.TestCase):
    def setUp(self):
        self.it = change("LIMIT = 3\ndef f(x, size=2):\n    y = x * size\n    return y\n",
                         "LIMIT = 3\ndef f(x, size=5):\n    y = x * size\n    z = y + LIMIT\n    return z\n")

    def test_links_are_marked(self):
        picture = self.it.picture()
        self.assertEqual([(s["change"], s["text"]) for s in picture["steps"]],
                         [(None, "y = x * size"), ("added", "z = y + LIMIT"), ("changed", "return z")])
        self.assertIn({"from": 0, "to": 1, "name": "y", "change": "added"}, picture["links"])
        self.assertIn({"from": 0, "to": 2, "name": "y", "change": "removed"}, picture["links"])
        self.assertIn({"from": "mod:LIMIT", "to": 1, "name": "LIMIT", "change": "added"}, picture["links"])
        self.assertTrue(all(i["reaches"] for i in picture["inputs"]))

    def test_every_link_has_both_ends(self):
        picture = self.it.picture()
        ends = {s["id"] for s in picture["steps"]} | {i["id"] for i in picture["inputs"]}
        self.assertTrue(all(k["from"] in ends and k["to"] in ends for k in picture["links"]))

    def test_new_and_gone_functions(self):
        text = "def f(x):\n    return x\n"
        self.assertEqual({k["change"] for k in change(None, text).picture()["links"]}, {"added"})
        self.assertEqual({k["change"] for k in change(text, None).picture()["links"]}, {"removed"})


class Parameters(unittest.TestCase):
    def of(self, before, after, name="f", more=None):
        return [(p["kind"], p.get("of"), p["name"], p["before"], p["after"], p["change"]) for p in account.parameters(change(before, after, name, more))]

    def test_defaults_constants_and_numbers_in_steps(self):
        a = "LIMIT = 3\ndef f(x, size=2):\n    y = blur(x, sigma=1.5)\n    if size > 7:\n        y = y * 0.5\n    return y + LIMIT\n"
        b = a.replace("LIMIT = 3", "LIMIT = 4").replace("sigma=1.5", "sigma=2.5").replace("> 7", "> 9").replace("size=2", "size=6")
        self.assertEqual(self.of(a, b), [
            ("default", None, "size", "2", "6", "changed"), ("constant", None, "LIMIT", "3", "4", "changed"),
            ("limit", None, "size >", "7", "9", "changed"), ("setting", "blur", "sigma", "1.5", "2.5", "changed"),
            ("factor", None, "y *", "0.5", "0.5", None)])

    def test_a_constant_of_another_file(self):
        more = {"settings": "SIZE = 2 * 8\n"}
        a = "from settings import SIZE\ndef f(x):\n    return x[:SIZE]\n"
        found = account.parameters(change(a, a.replace("x[", "x[0:"[:2]), "f", more))
        self.assertEqual([(p["name"], p["after"], p.get("afterIs"), p["file"]) for p in found], [("SIZE", "2 * 8", "16", "settings.py")])

    def test_a_number_that_became_a_name(self):
        found = account.parameters(change("def f(x):\n    return cut(x, size=8)\n", "SIZE = 8\ndef f(x):\n    return cut(x, size=SIZE)\n"))
        self.assertIn(("size", "8", "SIZE", "8"), [(p["name"], p["before"], p["after"], p.get("afterIs")) for p in found])

    def test_what_is_not_a_setting(self):
        self.assertEqual(self.of("def f(x):\n    return x\n", "def f(x):\n    n = 0\n    for a in x:\n        n += 1\n    print('found', n, end='')\n    return n\n"), [])

    def test_a_key_is_not_shown(self):
        found = account.parameters(change("def f(x):\n    return x\n", "def f(x, api_key='sk-1234567890'):\n    return ask(x, api_key)\n"))
        self.assertEqual([(p["name"], p["after"]) for p in found], [("api_key", "•••")])
        self.assertNotIn("1234567890", str(found))


class Words(unittest.TestCase):
    A = "def f(x):\n    return x\n"
    B = ('def g(x):\n    """Take the first half."""\n    return x\n\ndef f(x):\n    """Two steps."""\n    # make it small\n    y = small(x)\n'
         "    # y = old(x)\n    z = g(y)\n    # w = 3\n    w = z * 0.25\n    return w\n")

    def test_the_source_first(self):
        about, words = account.words(change(self.A, self.B), {})
        self.assertEqual(about, {"text": "Two steps.", "by": "docstring"})
        self.assertEqual(words, {0: {"text": "make it small", "by": "comment"}, 1: {"text": "Take the first half.", "by": "docstring", "of": "g"}})

    def test_only_steps_that_say_nothing_wait(self):
        waiting = account.to_say(change(self.A, self.B), {})
        self.assertEqual([s["code"] for s in waiting["steps"]], ["w = z * 0.25", "return w"])
        self.assertNotIn("about", waiting)

    def test_a_sentence_is_held_against_the_code(self):
        self.assertEqual(account.doubts("Takes a quarter: `z` times 0.25.", "w = z * 0.25"), [])
        self.assertEqual(account.doubts("Keeps 25 percent of z.", "w = z * 0.25"), [])
        self.assertEqual(account.doubts("Multiplies by 0.5 and `scale`.", "w = z * 0.25"), ["scale", "0.5"])


class Sentences(ProjectCase):
    def test_kept_refused_and_gone_with_the_code(self):
        self.write({"m.py": Words.B})
        store = self.store()
        it = change(Words.A, Words.B)
        waiting = account.to_say(it, {})
        ids = {s["code"]: s["id"] for s in waiting["steps"]}
        done = account.say(store, [waiting], [
            {"id": ids["w = z * 0.25"], "text": "Takes a quarter of it."}, {"id": ids["return w"], "text": "Gives 17 back."},
            {"id": "nope", "text": "x"}], "ai:claude")
        self.assertEqual(done["written"], [ids["w = z * 0.25"]])
        self.assertEqual([r["id"] for r in done["refused"]], [ids["return w"], "nope"])
        words = account.words(it, account.load(store))[1]
        self.assertEqual(words[2], {"text": "Takes a quarter of it.", "by": "ai", "author": "ai:claude"})
        other = change(Words.A, Words.B.replace("0.25", "0.5"))
        self.assertNotIn(2, account.words(other, account.load(store))[1])

    def test_a_person_is_not_spoken_for(self):
        from flowreview.model import FlowReviewError
        with self.assertRaises(FlowReviewError):
            account.say(None, [], [{"id": "a", "text": "b"}], "human:someone")


class Gives(unittest.TestCase):
    def test_how_many(self):
        for text, count in (("return 1, 2", 2), ("return x", None), ("print(1)", 0), ("return (1, *x)", None), ("yield 1", None),
                            ("raise ValueError(x)", None), ("pass", None)):
            self.assertEqual(dataflow.gives(ast.parse("def f(x):\n    %s\n" % text).body[0]), count, text)


RECORDER = os.path.join(os.path.dirname(CLI), "flowreview_record.py")
SPLIT = """
def halves(values):
    middle = len(values) // 2
    return values[:middle], values[middle:]


def report(path):
    rows = {}
    rows["first"], rows["second"] = 1, 2
    a, b = halves([1, 2, 3])
    return {"low": a, "high": b}


def show(path):
    found = report(path)
    print(found["low"], found["high"])
"""


class AcrossTheProject(ChangeCase):
    def start(self):
        self.write({"app/split.py": SPLIT})
        self.commit("split")

    def edit(self, old, new, path="app/split.py"):
        full = os.path.join(self.root, *path.split("/"))
        with open(full, encoding="utf-8") as f:
            text = f.read()
        self.assertEqual(text.count(old), 1)
        with open(full, "w", encoding="utf-8", newline="\n") as f:
            f.write(text.replace(old, new))

    def found(self, *kinds):
        out = self.cli("check-change")
        return [(f["level"], f["kind"], f["line"]) for f in out["findings"] if f["kind"] in kinds]

    def test_a_caller_that_takes_as_many_as_before(self):
        self.start()
        self.edit("return values[:middle], values[middle:]", "return values[:middle], values[middle:], middle")
        self.assertEqual(self.found("unpack"), [("wrong", "unpack", 9)])

    def test_a_key_that_nothing_writes_any_more(self):
        self.start()
        self.edit('"low": a', '"small": a')
        self.assertEqual(self.found("flow-key"), [("look", "flow-key", 15)])

    def test_a_result_that_is_gone_and_used(self):
        self.edit("return sum(values) / len(values)", "print(sum(values) / len(values))", "app/stats.py")
        self.assertEqual([k for _, k, _ in self.found("flow-back")], ["flow-back"])

    def test_flows_only_when_asked(self):
        self.edit("skip=0", "skip=1", "app/stats.py")
        self.assertNotIn("flows", self.cli("check-change"))
        out = self.cli("check-change", "--flows")
        flow = out["flows"][0]
        self.assertEqual((flow["key"], flow["change"]), ("app/stats.py::mean", "changed"))
        self.assertEqual([(p["name"], p["before"], p["after"]) for p in flow["parameters"][:1]], [("skip", "0", "1")])
        self.assertEqual({c["id"]: c["bad"] for c in flow["checks"]}, {"set": 0, "read": 0, "parts": 0, "back": 0})
        self.assertEqual(out["ran"]["after"], None)

    def test_a_value_told_of_by_another_rule_is_not_ticked_off(self):
        self.edit("return sum(values) / len(values)", "spare = sorted(values)\n    return sum(values) / len(values)", "app/stats.py")
        out = self.cli("check-change", "--flows")
        self.assertIn("unused-value", [f["kind"] for f in out["findings"]])
        read = next(c for c in out["flows"][0]["checks"] if c["id"] == "read")
        self.assertEqual((read["bad"], read["left"]), (1, []))

    def test_a_name_nothing_defines_is_not_ticked_off(self):
        self.edit("return sum(values) / len(values)", "return sum(values) / size(values)", "app/stats.py")
        out = self.cli("check-change", "--flows")
        self.assertIn("name", [f["kind"] for f in out["findings"]])
        self.assertEqual(next(c["bad"] for c in out["flows"][0]["checks"] if c["id"] == "set"), 1)

    def test_a_function_that_is_gone_is_said_to_be_gone(self):
        self.write({"app/old.py": "def one(x):\n    return x + 1\n\n\ndef two(x):\n    print(x)\n    return [x] * 2\n"})
        self.commit("old")
        self.edit("def one(x):\n    return x + 1\n\n\n", "", "app/old.py")
        texts = [f["text"] for f in self.cli("check-change")["findings"] if f["kind"] == "not-run"]
        self.assertIn("1 function is gone; that nothing needs it any more is shown only when all tests are run: one", texts)
        self.assertFalse([t for t in texts if "shows it" in t], texts)

    def record(self, *args):
        done = subprocess.run([sys.executable, RECORDER, "--root", self.root] + list(args), capture_output=True, cwd=self.root)
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_what_runs_showed_on_both_sides(self):
        entry = "app/stats.py::mean"
        self.cli("analyze", "--entry", entry)
        self.record("--entry", entry, "--import", "--run-id", "r_1", "--call-json", '{"args": [[1, 2, 6]]}')
        before = self.cli("check-change", "--flows")
        self.assertEqual(before["flows"], [])
        self.edit("skip=0", "skip=1", "app/stats.py")
        out = self.cli("check-change", "--flows")
        self.assertEqual((out["ran"]["before"]["runId"], out["ran"]["after"]), ("r_1", None))
        self.assertNotIn("after", out["flows"][0]["steps"][0]["gave"])
        self.cli("analyze", "--entry", entry)
        self.record("--like", "r_1", "--run-id", "r_2")
        out = self.cli("check-change", "--flows")
        ran, flow = out["ran"], out["flows"][0]
        self.assertEqual((ran["before"]["runId"], ran["after"]["runId"]), ("r_1", "r_2"))
        self.assertEqual([(r["before"]["text"], r["after"]["text"], r["by"]) for r in ran["result"]], [("3.0", "4.0", 0.3333)])
        first = flow["steps"][0]["gave"]
        self.assertEqual([(v["name"], v["before"]["text"], v["after"]["text"], v["differs"]) for v in first["values"]],
                         [("values", "[1, 2, 6]", "[2, 6]", True)])
        self.assertEqual(flow["steps"][2]["gave"], {"before": {"times": 0}, "after": {"times": 0}, "values": []})
        # a commit between them does not hide which code a run saw
        self.git("add", "app")
        self.git("commit", "-q", "-m", "skip one")
        one = self.cli("check-change", "--flows", "--since", "HEAD~1", "--until", "HEAD")
        self.assertEqual((one["ran"]["before"]["runId"], one["ran"]["after"]["runId"]), ("r_1", "r_2"))
        # other code: neither run speaks for it
        self.edit("skip=1", "skip=2", "app/stats.py")
        self.assertEqual(self.cli("check-change", "--flows")["ran"]["after"], None)

    def test_a_constant_alone_is_seen_where_it_is_read(self):
        self.write({"app/rate.py": "from app.levels import RATE\n\n\ndef scaled(x):\n    return x * RATE\n", "app/levels.py": "RATE = 2\nNAME = 'a'\n"})
        self.commit("rate")
        entry = "app/rate.py::scaled"
        self.cli("analyze", "--entry", entry)
        self.record("--entry", entry, "--import", "--run-id", "r_1", "--call-json", '{"args": [4]}')
        self.edit("RATE = 2", "RATE = 3", "app/levels.py")
        out = self.cli("check-change", "--flows")
        self.assertEqual([f["key"] for f in out["flows"]], ["app/levels.py"])
        self.assertEqual((out["ran"]["before"] or {}).get("runId"), "r_1")
        self.assertEqual([r["key"] for r in out["flows"][0]["parameters"][0]["readers"]], [entry])
        self.cli("analyze", "--entry", entry)
        self.record("--like", "r_1", "--run-id", "r_2")
        ran = self.cli("check-change", "--flows")["ran"]
        self.assertEqual([(r["before"]["text"], r["after"]["text"], r["by"]) for r in ran["result"]], [("8", "12", 0.5)])

    def test_sentences_over_the_command_line(self):
        self.edit("return sum(values) / len(values)", "total = sum(values)\n    return total / len(values)", "app/stats.py")
        waiting = self.cli("explain", "list")["functions"]
        self.assertEqual([f["function"] for f in waiting], ["app/stats.py::mean"])
        step = next(s for s in waiting[0]["steps"] if s["code"] == "total = sum(values)")
        done = self.cli("--stdin", "explain", "set", stdin={"sentences": [{"id": step["id"], "text": "Adds them up."}], "author": "ai:codex"})
        self.assertEqual((done["written"], done["refused"]), ([step["id"]], []))
        steps = self.cli("check-change", "--flows")["flows"][0]["steps"]
        self.assertEqual([s["says"] for s in steps if s["text"] == step["code"]], [{"text": "Adds them up.", "by": "ai", "author": "ai:codex"}])
        self.assertNotIn(step["id"], [s["id"] for f in self.cli("explain", "list")["functions"] for s in f["steps"]])


if __name__ == "__main__":
    unittest.main()
