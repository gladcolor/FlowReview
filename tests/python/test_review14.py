"""Review 14. Only the deliberately written fixtures below are executed."""
import asyncio
import inspect
import json
import os
import sys
import textwrap
import unittest
from unittest.mock import patch

from test_dataflow import change, project, ticks
from test_changecheck import ChangeCase
from flowreview import account, asked, outcome, veil

# Compared to "return x". Each row lists exceptions to the four claims.
# U = read unset, D = dead result, I = independent of x, G = fall through.
# E = raises, N = explicit None. A lower case u is caught or path dependent.
# A dash means all applicable claims hold. Use both empty and nonempty data.
CASES = r"""
- return sum(range(x))
- total = x + 2; return total
- y = x; y += 1; return y
- y = [x]; y[0] *= 3; return y
- y = []; y.append(x); return y
- y = {}; y.update(n=x); return y
- y = []; y.extend(range(x)); return y
- y = [x]; y.sort(); return y
- y = [x]; y.reverse(); return y
- y = [x]; y += [1]; return y
D n = 0\nfor v in range(x): n += 1\nreturn x
D n = 0; n += 1; n += 2; return x
- n = 0\nfor v in range(x): n += 1\nreturn n
- y = [x]; z = y; z += [1]; return y
D n = 0; n += x; n = 5; return x + n
- data = [x]; alias = data; alias.append(7); return data
- y = []; alias = y; alias.append(x); return y
I y = [1]; y.count(x); return y
D y = abs(x); return x
D y = abs(x); y = x+1; return y
DI y = abs(x); return 3
I x = 5; return x
I return 42
I return x if False else 9
I if False: return x\nreturn 9
G if x: return 4
G if x: return x\nabs(x)
N if x: return x\nreturn
N if x: return x\nreturn None
E if not x: raise ValueError()\nreturn x
E if x: return 5\nraise ValueError()
- if x: y = 4\nelse: y = 5\nreturn y
- if x: y = x\nreturn y if x else 0
u if x: y = x\nreturn y
U total += x; return total
UD y = x+z; z = 2; return y
U y: int\nreturn x+y
U del x; return x
U y = x; del y; return y
U y, z = x, 2; del (y,z); return y
U y = x; del y; y += 3; return y
- y = x; del y; y = x + 3; return y
- y, *rest = [x,2,3]; return y+sum(rest)
D y, *rest = [x,2,3]; return y
- *head, end = [x,5]; return head+[end]
I y, z = x, 4; abs(y); return z
- y = z = x; return y+z
- y = [0]; i, y[i] = 0,x; return y
- y = [0,0,0,0]; i = y[i] = x; return y
- if (y := x): return y\nreturn y+1
- return (y := x) + y
- y = (z := x) + z; return y
- if (y := x) and y>1: return y\nreturn x
u x and (y := 3); return y
u y = (z := 3) if x else 0; return z+y
- while (y := x): break\nreturn y
- for i in (rows := [x]): pass\nreturn rows
- return [i*i for i in range(x)]
- return {i for i in range(x)}
- return {i:x for i in range(x)}
- return sum(i for i in range(x))
- y = [i for i in range(x)]; return y
u rows = [(y := i) for i in range(x)]; return y, rows
U rows = ((y := i) for i in range(x)); return y, rows
- return [y for i in range(x) if (y := i+1)]
- g = (i+y for i in range(x)); y = x; return list(g)
- return [v for row in [[x]] for v in row]
- total = 0\nfor v in range(x): total += v\nreturn total
- for v in [x]: y = v\nreturn y
- for v in range(x): return v\nelse: return 6
- for v in range(x):\n if v: break\nelse: return 8\nreturn v
- for v in range(x):\n y=v\n break\nelse: y=5\nreturn y
u for v in range(x): y=v\nreturn y
u for v in [*range(x)]: y=v\nreturn y
u for i in range(1):\n if i: raise ValueError()\n if x: y=x\nreturn y
u range = lambda n: []\nfor i in range(2): y=x\nreturn y
u enumerate = lambda rows: []\nfor i in enumerate([x]): y=x\nreturn y
- for i in range(10**5): return x\nreturn 2
- for i in range(100000000000000000000): return x
- while True:\n y=x+1\n break\nreturn y
- while True:\n if x: return x\n break\nreturn 3
G while True:\n if x: return 1\n break
- while x:\n x-=1\nelse: return x
- while False: return y\ny=x\nreturn y
- for i in []: return y\ny=x\nreturn y
- for i in range(0): return y\ny=x\nreturn y
- for i in range(x):\n if i: continue\nelse: return x
- try: return 8//x\nexcept ZeroDivisionError: return 2
- try: y=9//x\nexcept ZeroDivisionError: return 5\nelse: return y
- try: y=9//x\nexcept ZeroDivisionError: y=4\nfinally: abs(x)\nreturn y
G try: return 5//x\nexcept ZeroDivisionError: pass
u try: y=3//x\nexcept ZeroDivisionError: pass\nreturn y
- try: y=x\nfinally: return y
I try: return x\nfinally: return 2
- try: return 4\nfinally: return x
- try: y=1//x\nexcept ZeroDivisionError: y=x; return 3\nelse: return y\nfinally: return y
- try: y=1//x\nexcept ZeroDivisionError: y=x; return 3\nelse: return y\nfinally: abs(y)
- while True:\n try: break\n finally: y=x\nreturn y
U y=x\ntry: pass\nfinally: del y\nreturn y
- try: raise ValueError(x)\nexcept ValueError as e: return e.args
U try: raise ValueError(x)\nexcept ValueError as e: pass\nreturn e
uI try: return y\nexcept NameError: return 1\ny=x
- with nullcontext(x) as y: return y
- with nullcontext(x) as y, nullcontext(y) as z: return z
u with suppress(ZeroDivisionError): y=3//x\nreturn y
G with suppress(ZeroDivisionError): return 3//x
G with hidden(): return 3//x
- with open(__file__) as f: y=x\nreturn y
I rows = [[0]]\nfor row in rows: row.append(1)\nreturn rows
- rows = [[0]]\nfor row in rows: row.append(x)\nreturn rows
- rows = [[0]]; row = rows[0]; row[0] = x; return rows
- return any(i > x for i in range(5)), max(i*x for i in range(1, 3))
- y = x or 5; return y
- a, b = divmod(x, 2); return a+b
- def g(): return y\ny=x\nreturn g()
- y=x\ndef g():\n nonlocal y\n y+=1\ng()\nreturn y
- global score\nscore=x\nreturn score
- y = lambda: z\nz=x\nreturn y()
- def g(y=x): return y\nreturn g()
- @identity\ndef g(): return x\nreturn g()
- class Box:\n @property\n def rate(self): return x\nreturn Box().rate
- return Box(x).rate
- yield x+1
- yield from range(x)
- if x: yield x
- yield x\nreturn x+1
- return await ready(x)
- async for i in stream(x): return i\nreturn 4
- return await ready(x+1)
- sum = lambda a: a+1\nreturn sum(x)
G exit = lambda: None\nif x: return x\nexit()
G if x: return x\nquit = lambda: None\nquit()
- match x:\n case 0: return 1\n case _: return 2
G match x:\n case 3: return x
- match [x]:\n case [v] if v: return v\n case _: return x
- match (y := x):\n case _: return y
- match x:\n case y if False: pass\n case _: return y
- match {'a':x}:\n case {'a':v, **rest}: return v,rest\nreturn x
"""

PRELUDE = """
from contextlib import nullcontext, suppress
def hidden(): return suppress(ZeroDivisionError)
def identity(f): return f
class Box:
    def __init__(self, x): self.x=x
    @property
    def rate(self): return self.x
async def ready(x): return x
async def stream(x):
    for i in range(x): yield i
"""


class Corpus(unittest.TestCase):
    def test_functions(self):
        count = ticks = 0
        for row in CASES.strip().splitlines():
            flags, body = row.split(" ", 1)
            if "match " in body and sys.version_info < (3, 10):
                continue
            head = ("async " if "async " in body or "await " in body else "") + "def f(x):\n"
            source = head + textwrap.indent(body.replace("\\n", "\n"), "    ") + "\n"
            count += 1
            with self.subTest(body=body):
                env = {}
                exec(PRELUDE + source, env)
                results = []
                for x in (0, 3):
                    try:
                        val = env["f"](x)
                        if inspect.iscoroutine(val):
                            val = asyncio.run(val)
                        results.append(list(val) if inspect.isgenerator(val) else val)
                    except NameError:
                        results.append(NameError)
                    except ValueError:
                        results.append(ValueError)
                if "U" in flags:
                    self.assertIn(NameError, results)
                if "G" in flags:
                    self.assertIn(None, results)
                if "I" in flags:
                    self.assertEqual(*results)
                found, checks = change(head + "    return x\n", source).verify()
                for f in found:
                    allowed = {"flow-unset": "Uu", "flow-input": "IU", "flow-gap": "G", "flow-unread": "D"}
                    if f["level"] == "wrong":
                        self.assertEqual(f["kind"], "flow-unset")
                        self.assertIn("U", flags)
                    self.assertTrue(set(allowed[f["kind"]]) & set(flags), f)
                for c in checks:
                    self.assertLessEqual(c["bad"], c["count"])
                    if c["id"] == "parts" and "I" not in flags and not (c["bad"] or c["left"]) and "U" in flags:
                        continue
                    so = set(flags) & set({"set": "Uu", "read": "D", "parts": "IU", "back": "GN"}[c["id"]])
                    if c["count"] and not c["bad"] and not c["left"]:
                        ticks += 1
                        self.assertFalse(so, c)
                    elif c["count"]:            # what is named as not so has to be not so
                        self.assertTrue(so, c)
        self.assertGreaterEqual(count, 100)
        if sys.version_info >= (3, 10):
            self.assertGreaterEqual(ticks, 290, "saying nothing at all would pass the rest of this")

    def test_counts_and_old_problems(self):
        before = "def f(x):\n    return x\n"
        after = "def f(x):\n    del x\n    return x\n"
        self.assertEqual(ticks(before, after)["set"], (2, 1, []))
        self.assertEqual(ticks(after, after)["set"], (2, 0, ["x"]))
        self.assertEqual(ticks(before, "def f(x):\n    if x: return 3\n")["back"], (1, 1, []))
        self.assertEqual(ticks(before, "def f(x):\n    return 3\n")["parts"], (1, 1, []))
        self.assertEqual(ticks(before, "def f(x):\n    y = 7; z = x; return z\n")["read"], (2, 0, ["y"]))
        self.assertEqual(ticks(before, "def f(x):\n    y = sum(x)\n    return x\n")["read"], (1, 0, ["y"]))


class Evidence(unittest.TestCase):
    def test_sentences(self):
        source = "score = scale(rows, weight=-.25, label='fake_name 99')"
        for text in ["0", "1", "2", "25", "25%", "0.25", "9e400", ".75", "另加7倍", "fake_name",
                     "99", "Use np.mean", "Drop NaN", "Use LIMIT", "use extraValue", "call clip()", "use v3"]:
            self.assertTrue(account.doubts(text, source), text)
        self.assertFalse(account.doubts("Scale by -25 percent.", source))
        self.assertTrue(account.doubts("9007199254740993", "x = 9007199254740992"))
        self.assertTrue(account.doubts("Use 25", "x = .25"))

    def test_constant_uses_its_own_module_and_local_shadows_constant(self):
        a = "from settings import SIZE\nBASE=10\ndef f(x): return x[:SIZE]\n"
        b = a.replace("f(x)", "f(x, SIZE)")
        items = account.parameters(change(a, b, more={"settings": "BASE=3\nSIZE=BASE*2\n"}))
        item = next(i for i in items if i["kind"] == "constant")
        self.assertEqual((item["beforeIs"], item["after"]), ("6", None))
        a = "SIZE=88\ndef f(x, SIZE): return cut(x, width=4)\n"
        item = account.parameters(change(a, a.replace("width=4", "width=SIZE")))[0]
        self.assertNotIn("afterIs", item)

    def test_default_does_not_take_a_later_binding(self):
        a = "SIZE=3\ndef f(x=SIZE): return x\nSIZE=99\n"
        item = account.parameters(change(a, a.replace("return x", "return x+1")))[0]
        self.assertNotIn("afterIs", item)
        self.assertNotIn("beforeIs", item)

    def test_repeated_setting_cannot_be_paired_by_position(self):
        a = "def f(x): return blur(x, size=3) + blur(x, size=5)\n"
        b = "def f(x): return blur(x, size=5)\n"
        self.assertFalse([p for p in account.parameters(change(a, b)) if p["change"] == "changed"])
        both = "def f(x): return blur(x, size=3) + blur(x, size=%d)\n"
        self.assertEqual([(p["before"], p["after"], p["change"]) for p in account.parameters(change(both % 5, both % 7)) if p["change"]], [("5", "7", "changed")])
        self.assertEqual([(p["before"], p["after"], p["change"]) for p in account.parameters(change(b, both % 5)) if p["change"]], [(None, "3", "added")])

    def test_hidden(self):
        for name, val in [("token", "'q8Zk2vLw0TbnY5rXc7Hd'"), ("pwd", "829"), ("api_key", "b'abc'"),
                          ("password", "('abc', 'xyz')"), ("access_token", "'a'+'b'")]:
            a = "def f(x): return x\n"
            b = "def f(x, %s=%s): return x\n" % (name, val)
            self.assertEqual(account.parameters(change(a, b))[0]["after"], "•••")
        obs = {"outputs": {"self.api_key": {"repr": "'canary'", "preview": {"key": "pic"}}}}
        self.assertEqual(outcome._step(None, obs)["values"][0]["after"], {"text": "•••"})
        self.assertNotIn("canary", str(outcome.about(({"runId": "r", "call": {"kwargs": {"password": "canary"}}}, {}))))
        self.assertNotIn("canary", str(outcome.result(None, ({"result": {"repr": "{'api_token': 'canary'}"}}, {}))))

    def test_only_the_value_is_taken_out_and_only_of_a_secret(self):
        for text in ["rows = sorted(rows, key=lambda r: r['key'])", "for key, value in table.items():", "token_count = len(tokens)",
                     "sort_key = 'group'", "key='response'", "MAX_TOKENS = 512", "api_key = os.environ['OPENAI_API_KEY']",
                     "def ask(text, api_key=None):", "password = ''", "token = 'the'", "x['key'] = 'a rather long word with 2 spaces'"]:
            self.assertEqual(veil.veil(text), text)
        for text, left in [("API_KEY = 'abc123'", "API_KEY = '•••'"), ("login(user, password=\"hunter2\")", 'login(user, password="•••")'),
                           ("d = {'secret': 'canary', 'n': 2}", "d = {'secret': '•••', 'n': 2}"), ("os.environ['API_KEY'] = 'abc'", "os.environ['API_KEY'] = '•••'"),
                           ("api_key: str = 'abc'", "api_key: str = '•••'"), ("if password == 'abc':", "if password == '•••':"),
                           ("ask('sk-abcdefghijklmnop1234')", "ask('•••')")]:
            self.assertEqual(veil.veil(text), left)
        a, b = "def f(x, key='mean', token_count=5): return x\n", "def f(x, key='median', token_count=6): return x\n"
        self.assertEqual([p["after"] for p in account.parameters(change(a, b))], ["'median'", "6"])
        self.assertEqual(outcome.about(({"runId": "r", "call": {"args": ["ann", "canary", 3]}}, {}), ["user", "password", "n"])["call"], "ann, •••, 3")
        argv = {"runId": "r", "call": {"argv": ["--password", "canary", "--api-key=canary", "--n=3"]}}
        self.assertEqual(outcome.about((argv, {}))["call"], "--password, •••, --api-key=•••, --n=3")

    def test_a_text_that_was_cut_off_within_a_value(self):
        text = "'X' found in environ({'A': 'b', 'MY_API_KEY': 'canary and more', 'N': 'it is', \"DB_PASSWORD\": \"canary\"})"
        for n in range(len(text) + 1):
            self.assertNotRegex(veil.veil(text[:n]), "[ck]?cana|'c", text[:n])
        for cut in ["'X' found in environ({'A': 'b', 'N': 'it", "password = '", "it's the key: 'a", "the user's password"]:
            self.assertEqual(veil.veil(cut), cut)

    def test_what_the_step_does_have_can_be_said(self):
        source = "table = read_csv(path, nrows=3)"
        for text in ["Reads the CSV file, e.g. a table of 3 rows.", "Makes a 2D table.", "Reads `path`."]:
            self.assertFalse(account.doubts(text, source), text)

    def test_percent(self):
        def one(v):
            return ({"result": {"repr": repr(v), "type": type(v).__name__}}, {})
        for a, b, fraction in [(0, 3, None), (1, 0, -1), (-4, -3, .25), (-3, -6, -1),
                               (True, 2, None), (5, False, None), ("3", "4", None), (1, 1.000001, None),
                               (float("inf"), 4, None), (1, float("nan"), None), (1, 10**500, None),
                               (1e308, -1e308, -2), (10**500, 2*10**500, 1), (5e-324, 1e308, None)]:
            row, = outcome.result(one(a), one(b))
            self.assertEqual(row.get("by"), fraction, (a, b))
            json.dumps(row, allow_nan=False)
        self.assertNotIn("by", outcome.result(one(1), ({"result": {"type": "str", "repr": "2"}}, {}))[0])
        json.dumps(outcome._summary({"stats": {"mean": float("nan")}}), allow_nan=False)

    def test_pairing(self):
        from flowreview.model import sha_bytes
        from unittest.mock import Mock
        before, after = project(m="x=1\n"), project(m="x=2\n")
        entry = {"key": "m.py::f"}
        def snap(n):
            return {"entry": entry, "files": [{"path": "m.py", "sha256": sha_bytes(("x=%s\r\n" % n).encode())}],
                    "flows": [dict(entry, root="root")]}
        def run(n):
            return dict(origin="recorder", runId=str(n), entry=entry, link={"graphVersion": n},
                        observations=[{"node": "root"}], call={"kwargs": {"a": 1, "b": 2}})
        store = Mock()
        store.load_snapshot.side_effect = snap
        def pair(left, right, second=after):
            store.list_runs.return_value = [left, right]
            return tuple(r[0]["runId"] if r else None for r in outcome.choose(store, before, second, {entry["key"]}))
        self.assertEqual(pair(run(1), run(2)), ("1", "2"))
        self.assertEqual(pair(run(1), run(2), before), (None, None))
        for edit in [dict(cwd="elsewhere"), dict(call={"kwargs": {"b": 2, "a": 1}}), dict(call={"args": [1]}),
                     dict(call={"unrepeatable": True}), dict(call=None), dict(sourceMoved=True), dict(observations=[]),
                     dict(files={"moreCode": 1}), dict(files={"code": {"extra.py": [3, 0, None]}}), dict(codeVersion={"contentDigest": "other"})]:
            self.assertEqual(pair(dict(run(1), **edit), run(2)), (None, "2"), edit)


class GitReview(ChangeCase):
    def setUp(self):
        super().setUp()
        for kind in ("start", "seen"):
            self.addCleanup(self.remove_note, asked.place(self.root, kind))

    @staticmethod
    def remove_note(path):
        if os.path.isfile(path):
            os.unlink(path)

    def test_same_file_is_insufficient_evidence_of_reading_a_constant(self):
        body = "RATE=%d\ndef read(x): return x * RATE\ndef unrelated(RATE): return RATE\n"
        self.write({"demo.py": body % 2})
        self.commit("rate")
        self.write({"demo.py": body % 3})
        self.save("demo.py::unrelated")
        with patch.object(outcome, "choose", return_value=(None, None)) as choose:
            self.check(store=self.store(), flows=True)
        self.assertIn("demo.py::read", choose.call_args.args[-1])
        self.assertNotIn("demo.py::unrelated", choose.call_args.args[-1])
        # what else runs when the file is loaded can matter to every function in it
        self.write({"demo.py": "import random\nrandom.seed(4)\n" + body % 2})
        with patch.object(outcome, "choose", return_value=(None, None)) as choose:
            self.check(store=self.store(), flows=True)
        self.assertIn("demo.py::unrelated", choose.call_args.args[-1])

    def test_unnamed_return_and_positional_arguments_of_secret_function(self):
        self.write({"demo.py": "def f(api_key): return api_key\n"})
        self.commit("identity")
        self.write({"demo.py": "def f(api_key):\n    print(1)\n    return api_key\n"})
        rec = {"runId": "r", "entry": {"key": "demo.py::f"}, "call": {"args": ["canary"]},
               "result": {"repr": "'canary'"}}
        self.save("demo.py::f")
        with patch.object(outcome, "choose", return_value=(None, (rec, {}))):
            out = self.check(store=self.store(), flows=True)
        self.assertNotIn("canary", str(out))
        self.assertEqual(out["ran"]["after"]["call"], "•••")

    def test_queued_repeat_rechecks_the_actual_loaded_record(self):
        from types import SimpleNamespace
        from flowreview import recorder
        from flowreview.model import FlowReviewError
        snap = self.save("app/stats.py::mean")
        record = {"entry": snap["entry"], "call": {"args": [[1, 2]]}, "runId": "r",
                  "link": {"graphVersion": snap["graphVersion"]}}
        args = SimpleNamespace(call_json=None, steady=False, script_args=[], input=None, cwd=None, root=self.root, store=None,
                               like="r", run_id=None, entry=None, label=None)
        store = self.store()
        store.save_run(record)
        expected = outcome.about((store.load_run("r"), snap))["stamp"]
        with patch.dict(os.environ, FLOWREVIEW_EXPECT_RUN=expected):
            self.assertEqual(recorder._like(args)["call"], record["call"])
        store.write_json(store.run_path("r"), dict(record, call={"args": [[3]]}))
        with patch.dict(os.environ, FLOWREVIEW_EXPECT_RUN=expected), self.assertRaisesRegex(FlowReviewError, "changed"):
            recorder._like(args)

    def test_moment_never_silently_ignores_until(self):
        self.cli("check-change", "--mark", "start")
        result = self.cli("check-change", "--from", "start", "--until", "HEAD", expect_ok=False)
        self.assertEqual(result["error"]["code"], "usage")

    def test_seen_cannot_claim_a_later_write(self):
        from flowreview import cli, changecheck
        args = cli.build_parser().parse_args(["--root", self.root, "check-change", "--flows"])
        original = changecheck.check

        def during(*a, **kw):
            result = original(*a, **kw)
            self.write({"late.py": "value = 4\n"})
            return result
        with patch.object(changecheck, "check", during):
            self.assertIsNone(cli.cmd_check_change(args)["stands"])

    def test_switch_and_rewritten_history(self):
        self.git("checkout", "-qb", "side")
        self.write({"new.py": "n=2\n"})
        self.commit("side")
        self.cli("check-change", "--mark", "start")
        digest = self.cli("check-change", "--from", "auto", "--flows")["stands"]
        self.git("commit", "--amend", "-qm", "rewrite")
        self.assertEqual(self.cli("check-change", "--mark", "start", "--expect", digest, expect_ok=False)["error"]["code"], "moved-on")
        self.assertEqual(self.cli("check-change", "--from", "auto")["since"]["moment"], "start")     # the same branch: written again, not left
        self.cli("check-change", "--mark", "start")
        self.git("checkout", "-q", "--detach", "HEAD~1")
        self.assertEqual(self.cli("check-change", "--from", "start", expect_ok=False)["error"]["code"], "moment-missing")
        self.write({"another.py": "n=3\n"})
        self.assertEqual(self.cli("check-change", "--from", "auto")["files"][0]["path"], "another.py")

    def test_unchanged_undefined_name_prevents_tick_and_augmented_assignment_reads(self):
        self.write({"work.py": "def f(x): return x + missing\n"})
        self.commit("missing")
        # a counter nobody looks at is told; what may be somebody's list, and grows in place, is not
        self.write({"work.py": "def f(x):\n    n = 0\n    for v in x:\n        n += 1\n    return x\n"})
        self.assertIn("unused-value", self.kinds(self.check()))
        self.write({"work.py": "def f(x):\n    seen = x\n    seen += [1]\n    return x\n"})
        self.assertNotIn("unused-value", self.kinds(self.check()))
        self.write({"work.py": "def f(x):\n    total=x\n    total+=1\n    return x + missing\n"})
        result = self.check(flows=True)
        self.assertNotIn("unused-value", self.kinds(result))
        sets = next(c for c in result["flows"][0]["checks"] if c["id"] == "set")
        self.assertEqual((sets["bad"], sets["left"]), (0, ["missing"]))

    def test_no_commit(self):
        self.git("checkout", "--orphan", "empty")
        for args in [("--mark", "start"), ("--from", "auto", "--flows")]:
            self.assertEqual(self.cli("check-change", *args, expect_ok=False)["error"]["code"], "git-missing")

    def test_hidden_in_steps_signatures_and_findings(self):
        body = "def f(x, password='%s'):\n    api_key = '%s'\n    return fetch(x, auth_token='%s')\n"
        self.write({"demo.py": body % ("abcd", "abcd", "abcd")})
        self.commit("defaults")
        self.write({"demo.py": body % ("wxyz", "wxyz", "wxyz")})
        result = self.cli("check-change", "--flows", "--lang", "zh")
        params = {p["name"]: p["after"] for p in result["flows"][0]["parameters"]}
        self.assertEqual(params, dict(password="•••", api_key="•••", auth_token="•••"))
        for word in ("abcd", "wxyz"):
            self.assertNotIn(word, str(result))
        self.assertTrue(all("shown" in f for f in result["findings"]), result["findings"])
        self.assertIn("api_key = '•••'", [s["text"] for s in result["flows"][0]["steps"]])
        asked = self.cli("explain", "list")["functions"]
        self.assertTrue(asked)
        self.assertNotIn("wxyz", str(asked))
