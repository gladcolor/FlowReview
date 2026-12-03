import unittest

from helpers import ProjectCase, by_label, data_edges, starts
from flowreview.model import FlowReviewError

PIPELINE = """
    import os
    import numpy as np
    from . import stats as st
    from .constants import THRESHOLD, WINDOW
    from .io_utils import load


    def run(path, passes=2, strict=True):
        \"\"\"Run the whole thing. Second sentence.\"\"\"
        rows = load(path)
        clean = [r for r in rows if r is not None]
        if strict:
            clean = st.clip(clean, THRESHOLD)
        else:
            print("lenient")
        total = 0
        for i in range(passes):
            total = total + st.summarize(clean, window=WINDOW)
            if total > 100:
                break
        try:
            np.save("out.npy", total)
        except OSError as exc:
            print(exc)
        finally:
            done = True
        with open(path + ".log", "w") as f:
            f.write(str(total))
        return total
"""

STATS = """
    def clip(values, limit):
        \"\"\"Clip values to a limit.\"\"\"
        out = []
        for v in values:
            if v > limit:
                continue
            out.append(v)
        return out


    def summarize(values, window=3):
        values.sort()
        return sum(values[:window])
"""


class ExtractionTests(ProjectCase):
    def setUp(self):
        super().setUp()
        self.write({
            "pkg/__init__.py": "from .pipeline import run\n",
            "pkg/pipeline.py": PIPELINE,
            "pkg/stats.py": STATS,
            "pkg/constants.py": "THRESHOLD = 0.5 * 4\nWINDOW = 3\n",
            "pkg/io_utils.py": "import json\n\ndef load(path):\n    with open(path) as f:\n        return json.load(f)\n",
        })
        self.snap = self.analyze("pkg/pipeline.py::run")
        self.nodes = {n["id"]: n for n in self.snap["nodes"]}

    def test_structure_kinds(self):
        entry = self.nodes[self.snap["entry"]["root"]]
        self.assertEqual(entry["kind"], "entry")
        self.assertEqual(entry["title"], "Run the whole thing.")
        kinds = [self.nodes[c]["kind"] for c in entry["children"]]
        self.assertEqual(kinds, ["step", "step", "branch", "step", "loop", "try", "with", "return"])
        branch = self.nodes[entry["children"][2]]
        self.assertEqual([self.nodes[c]["label"] for c in branch["children"]], ["then", "else"])
        tr = self.nodes[entry["children"][5]]
        self.assertEqual([self.nodes[c]["label"] for c in tr["children"]],
                         ["try", "except OSError as exc", "finally"])

    def test_project_calls_resolved_through_alias_and_reexport(self):
        node = by_label(self.snap, "load")
        call = node["calls"][0]
        self.assertEqual((call["resolution"], call["target"]), ("project", "pkg/io_utils.py::load"))
        clip = by_label(self.snap, "clip")
        self.assertEqual(clip["calls"][0]["target"], "pkg/stats.py::clip")
        self.assertEqual(clip["title"], "Clip values to a limit.")
        self.assertEqual(clip["calls"][0]["args"], {"values": "clean", "limit": "THRESHOLD"})
        keys = {f["key"] for f in self.snap["flows"]}
        self.assertEqual(keys, {"pkg/pipeline.py::run", "pkg/io_utils.py::load",
                                "pkg/stats.py::clip", "pkg/stats.py::summarize"})

    def test_external_builtin_and_io(self):
        save = starts(self.snap, "np.save(")
        self.assertEqual(save["calls"][0]["resolution"], "external")
        self.assertEqual(save["calls"][0]["target"], "numpy.save")
        self.assertEqual(save["io"], [{"mode": "write", "api": "numpy.save", "certainty": "static",
                                       "target": "out.npy", "targetKind": "literal"}])
        w = starts(self.snap, "with open(", flow=self.snap["entry"]["flow"])
        self.assertEqual(w["io"][0]["mode"], "write")
        self.assertEqual(w["writes"], ["f"])
        lenient = starts(self.snap, 'print("lenient")')
        self.assertEqual(lenient["calls"][0]["resolution"], "builtin")

    def test_constants_become_effective_parameters(self):
        clip = by_label(self.snap, "clip")
        consts = {p["name"]: p for p in clip["params"] if p["origin"] == "constant"}
        self.assertEqual(consts["THRESHOLD"]["value"], 2.0)
        self.assertEqual(consts["THRESHOLD"]["source"]["file"], "pkg/constants.py")
        entry = self.nodes[self.snap["entry"]["root"]]
        self.assertEqual({p["name"]: p["value"] for p in entry["params"]},
                         {"passes": 2, "strict": True})

    def test_data_flow_def_use(self):
        ret = starts(self.snap, "return total")
        sources = data_edges(self.snap, ret["id"])
        self.assertIn(("total = 0", "total"), sources)
        self.assertIn(("total = total + st.summarize(clean, window=WINDOW)", "total"), sources)
        # loop-carried: the assignment inside the loop reads its own previous value
        acc = starts(self.snap, "total = total + st.summarize")
        self.assertIn("total", acc["loopCarried"])
        # both branch arms' definitions of `clean` reach the loop body
        self.assertEqual({s for s in data_edges(self.snap, acc["id"]) if s[1] == "clean"},
                         {("clip", "clean"), ("clean = [r for r in rows if r is not None]", "clean")})

    def test_in_place_mutation_through_callee(self):
        flows = {f["key"]: f for f in self.snap["flows"]}
        self.assertEqual(flows["pkg/stats.py::summarize"]["mutatesParams"], ["values"])
        acc = starts(self.snap, "total = total + st.summarize")
        self.assertEqual(acc["mutates"], ["clean"])
        self.assertEqual(acc["mutatesVia"], {"clean": "summarize"})

    def test_guard_and_edges(self):
        flows = {f["key"]: f for f in self.snap["flows"]}
        guards = flows["pkg/stats.py::clip"]["guards"]
        self.assertEqual(len(guards), 1)
        self.assertEqual(self.nodes[guards[0]]["label"], "if v > limit")
        kinds = {e["kind"] for e in self.snap["edges"]}
        self.assertEqual(kinds, {"control", "data", "call"})
        brk = by_label(self.snap, "break")
        self.assertFalse([e for e in self.snap["edges"]
                          if e["kind"] == "control" and e["from"] == brk["id"]])

    def test_deterministic(self):
        again = self.analyze("pkg/pipeline.py::run")
        self.assertEqual(again["graphVersion"], self.snap["graphVersion"])
        self.assertEqual([n["id"] for n in again["nodes"]], [n["id"] for n in self.snap["nodes"]])
        self.assertEqual(self.snap["codeVersion"]["kind"], "content")


class StabilityTests(ProjectCase):
    BASE = "def f(a):\n    b = a + 1\n    c = b * 2\n    return c\n"

    def test_ids_stable_under_line_shift(self):
        self.write({"m.py": self.BASE})
        one = self.analyze("m.py::f")
        self.write({"m.py": "# header\n\n\n" + self.BASE.replace("    c = b * 2", "\n    # note\n    c = b*2")})
        two = self.analyze("m.py::f")
        self.assertEqual(one["graphVersion"], two["graphVersion"])
        # the new comment adds a group (interpretation layer) but no statement changes identity
        self.assertEqual([n["id"] for n in one["nodes"]],
                         [n["id"] for n in two["nodes"] if n["kind"] != "group"])
        self.assertEqual({e["id"] for e in one["edges"]}, {e["id"] for e in two["edges"]})
        self.assertNotEqual(starts(one, "c = b")["source"][0]["line"],
                            starts(two, "c = b")["source"][0]["line"])

    def test_real_edit_changes_only_that_node(self):
        self.write({"m.py": self.BASE})
        one = self.analyze("m.py::f")
        self.write({"m.py": self.BASE.replace("b * 2", "b * 3")})
        two = self.analyze("m.py::f")
        self.assertNotEqual(one["graphVersion"], two["graphVersion"])
        a = {n["id"]: n["digest"]["code"] for n in one["nodes"]}
        b = {n["id"]: n["digest"]["code"] for n in two["nodes"]}
        self.assertEqual(set(a), set(b))
        changed = [nid for nid in a if a[nid] != b[nid]]
        self.assertEqual(changed, [starts(one, "c = b")["id"]])

    def test_crlf_and_bom_do_not_change_the_graph(self):
        self.write({"m.py": self.BASE})
        one = self.analyze("m.py::f")
        self.write({"m.py": b"\xef\xbb\xbf" + self.BASE.replace("\n", "\r\n").encode("utf-8")})
        two = self.analyze("m.py::f")
        self.assertEqual(one["graphVersion"], two["graphVersion"])
        self.assertEqual(starts(two, "b = a")["code"], "b = a + 1")

    def test_docstring_edit_is_not_an_implementation_change(self):
        self.write({"m.py": 'def f(a):\n    """one"""\n    return a\n'})
        one = self.analyze("m.py::f")
        self.write({"m.py": 'def f(a):\n    """two - different words"""\n    return a\n'})
        self.assertEqual(one["graphVersion"], self.analyze("m.py::f")["graphVersion"])


class UnknownsTests(ProjectCase):
    def test_dynamic_calls_are_reported_not_hidden(self):
        self.write({"d.py": """
            import importlib

            def a(x):
                return x

            def b(x):
                return -x

            HANDLERS = {"a": a, "b": b}

            def run(kind, fn, obj, name):
                r1 = HANDLERS[kind](1)
                r2 = fn(2)
                r3 = getattr(obj, name)(3)
                mod = importlib.import_module("plugins." + kind)
                r4 = eval("1 + 1")
                return r1, r2, r3, mod, r4
        """})
        snap = self.analyze("d.py::run")
        dyn = {}
        for n in snap["nodes"]:
            for c in n["calls"]:
                if c["resolution"] == "dynamic":
                    dyn[c["expr"]] = (n, c)
        self.assertEqual(set(dyn), {"HANDLERS[kind]", "fn", "getattr(obj, name)",
                                    "importlib.import_module", "eval"})
        node, call = dyn["HANDLERS[kind]"]
        self.assertEqual(call["candidates"], ["d.py::a", "d.py::b"])
        self.assertEqual(node["certainty"], "unknown")
        self.assertIn("dynamic", node["flags"])
        self.assertIn("parameter `fn`", dyn["fn"][1]["note"])
        self.assertEqual(snap["stats"]["dynamicCalls"], 5)
        # candidate targets are reachable, through edges marked as uncertain
        cand = [e for e in snap["edges"] if e["kind"] == "call" and e["from"] == node["id"]]
        self.assertEqual({e["certainty"] for e in cand}, {"unknown"})
        self.assertEqual(len(cand), 2)

    def test_callbacks_and_opaque_methods(self):
        self.write({"c.py": """
            from multiprocessing import Pool

            def work(x):
                return x * 2

            def run(items, helper):
                with Pool(4) as pool:
                    out = pool.map(work, items)
                helper.prepare(out)
                return sorted(out, key=work)
        """})
        snap = self.analyze("c.py::run")
        node = starts(snap, "out = pool.map")
        cb = [c for c in node["calls"] if c.get("via") == "callback"]
        self.assertEqual(len(cb), 1)
        self.assertEqual((cb[0]["target"], cb[0]["certainty"], cb[0]["passedTo"]),
                         ("c.py::work", "inferred", "pool.map"))
        prep = starts(snap, "helper.prepare")
        self.assertEqual(prep["calls"][0]["resolution"], "method")
        self.assertEqual(prep["certainty"], "static")  # opaque value methods are not alarms
        self.assertEqual(snap["stats"]["dynamicCalls"], 0)

    def test_env_knob_with_assembled_name(self):
        self.write({"e.py": """
            import os

            def run():
                a = float(os.environ.get(chr(80) + chr(76), 94.0))
                b = os.environ["HOME_DIR"]
                c = os.getenv("MODE", "fast")
                return a, b, c
        """})
        snap = self.analyze("e.py::run")
        a = starts(snap, "a = float")
        env = [p for p in a["params"] if p["origin"] == "env"]
        self.assertEqual((env[0]["name"], env[0]["default"]), ("env:PL", 94.0))
        self.assertIn("obscured-name", a["flags"])
        self.assertIn("env", a["flags"])
        self.assertEqual([p["name"] for p in starts(snap, "b = os.environ")["params"]
                          if p["origin"] == "env"], ["env:HOME_DIR"])
        self.assertEqual([(p["name"], p["default"]) for p in starts(snap, "c = os.getenv")["params"]
                          if p["origin"] == "env"], [("env:MODE", "fast")])

    def test_parse_error_is_scoped(self):
        self.write({
            "main.py": "from broken import helper\nfrom good import ok\n\n"
                       "def run(x):\n    y = helper(x)\n    return ok(y)\n",
            "broken.py": "def helper(x):\n    return (x +\n",
            "good.py": "def ok(v):\n    return v\n",
        })
        snap = self.analyze("main.py::run")
        errors = [d for d in snap["diagnostics"] if d["code"] == "parse-error"]
        self.assertEqual([d["file"] for d in errors], ["broken.py"])
        self.assertEqual(errors[0]["level"], "error")
        files = {f["path"]: f["status"] for f in snap["files"]}
        self.assertEqual(files["broken.py"], "parse_error")
        self.assertEqual(starts(snap, "y = helper")["calls"][0]["resolution"], "unresolved")
        self.assertEqual(starts(snap, "return ok")["calls"][0]["resolution"], "project")

    def test_entry_file_with_syntax_error_fails_with_location(self):
        self.write({"bad.py": "def run(:\n    pass\n"})
        with self.assertRaises(FlowReviewError) as ctx:
            self.analyze("bad.py::run")
        self.assertEqual(ctx.exception.code, "parse-error")
        self.assertEqual(ctx.exception.extra["line"], 1)
        with self.assertRaises(FlowReviewError) as ctx:
            self.analyze("nope.py")
        self.assertEqual(ctx.exception.code, "entry-not-found")

    def test_recursion_terminates(self):
        self.write({"r.py": """
            def even(n):
                return True if n == 0 else odd(n - 1)

            def odd(n):
                return False if n == 0 else even(n - 1)

            def fact(n):
                return 1 if n < 2 else n * fact(n - 1)

            def run(n):
                return even(n), fact(n), fact(n + 1)
        """})
        snap = self.analyze("r.py::run")
        self.assertEqual(sorted(f["qualname"] for f in snap["flows"]),
                         ["even", "fact", "odd", "run"])
        self.assertTrue(all(n["digest"]["impl"] for n in snap["nodes"]))

    def test_depth_limit_is_reported(self):
        self.write({"deep.py": "def a():\n    return b()\n\ndef b():\n    return c()\n\ndef c():\n    return 1\n"})
        snap = self.analyze("deep.py::a", {"maxDepth": 1})
        self.assertEqual(sorted(f["qualname"] for f in snap["flows"]), ["a", "b"])
        call = starts(snap, "return c")["calls"][0]
        self.assertIsNone(call["flow"])
        self.assertEqual(call["expand"], "limit")
        self.assertTrue([d for d in snap["diagnostics"] if d["code"] == "limit"])


class ShapesTests(ProjectCase):
    def test_script_entry_with_main_guard(self):
        self.write({
            "tool/__init__.py": "",
            "tool/core.py": "def go(n):\n    return n + 1\n",
            "scripts/run.py": """
                import sys
                from tool.core import go

                LIMIT = 3

                def helper():
                    return 1

                if __name__ == "__main__":
                    n = int(sys.argv[1])
                    print(go(n), LIMIT)
            """,
        })
        snap = self.analyze("scripts/run.py")
        self.assertEqual(snap["entry"]["kind"], "script")
        flows = {f["key"]: f for f in snap["flows"]}
        self.assertEqual(set(flows), {"scripts/run.py", "tool/core.py::go"})
        self.assertEqual(flows["scripts/run.py"]["skipped"], {"imports": 2, "defs": 1})
        guard = by_label(snap, "if run as a script")
        self.assertIn("main-guard", guard["flags"])
        self.assertEqual(starts(snap, "print(go(n)")["reads"], ["n", "LIMIT"])

    def test_methods_and_constructor_types(self):
        self.write({"o.py": """
            class Model:
                def __init__(self, k):
                    self.k = k

                def fit(self, xs):
                    self.mean = self._mean(xs)
                    return self

                def _mean(self, xs):
                    return sum(xs) / len(xs) * self.k

            def run(xs):
                m = Model(2)
                m.fit(xs)
                return m.mean
        """})
        snap = self.analyze("o.py::run")
        keys = {f["key"] for f in snap["flows"]}
        self.assertEqual(keys, {"o.py::run", "o.py::Model.__init__", "o.py::Model.fit",
                                "o.py::Model._mean"})
        ctor = by_label(snap, "Model")
        self.assertEqual(ctor["calls"][0]["args"], {"k": "2"})
        fit = by_label(snap, "Model.fit")
        self.assertEqual((fit["calls"][0]["resolution"], fit["calls"][0]["certainty"]),
                         ("project", "inferred"))
        self.assertEqual(fit["calls"][0]["args"], {"xs": "xs"})
        inner = by_label(snap, "Model._mean")
        self.assertEqual(inner["writes"], ["self.mean"])
        self.assertIn("self.k", starts(snap, "return sum(xs)")["reads"])

    def test_comment_paragraphs_become_groups(self):
        self.write({"g.py": """
            def run(path):
                # Load the data
                raw = open(path).read()
                rows = raw.split()

                # Clean it
                rows = [r for r in rows if r]
                rows = sorted(rows)

                return rows
        """})
        snap = self.analyze("g.py::run")
        groups = [n for n in snap["nodes"] if n["kind"] == "group"]
        self.assertEqual([g["label"] for g in groups], ["Load the data", "Clean it"])
        self.assertEqual([len(g["children"]) for g in groups], [2, 2])
        self.assertIn("interpretation", groups[0]["flags"])
        self.assertEqual(groups[0]["basis"], "comment-paragraph")
        plain = self.analyze("g.py::run", {"groupByComments": False})
        self.assertFalse([n for n in plain["nodes"] if n["kind"] == "group"])
        # statement ids do not depend on grouping
        self.assertEqual({n["id"] for n in plain["nodes"]},
                         {n["id"] for n in snap["nodes"] if n["kind"] != "group"})

    def test_nested_function_and_lambda(self):
        self.write({"n.py": """
            def run(items):
                def score(x):
                    return x * weight

                weight = 2
                ranked = sorted(items, key=lambda s: s.strip())
                return [score(i) for i in ranked]
        """})
        snap = self.analyze("n.py::run")
        self.assertEqual(sorted(f["qualname"] for f in snap["flows"]), ["run", "run.<locals>.score"])
        self.assertEqual(by_label(snap, "def score")["kind"], "def")
        ranked = starts(snap, "ranked = sorted")
        self.assertEqual([c["resolution"] for c in ranked["calls"]], ["builtin", "method"])
        self.assertTrue(ranked["calls"][1]["deferred"])
        ret = starts(snap, "return [score(i)")
        self.assertTrue(ret["calls"][0]["repeated"])
        self.assertEqual(ret["calls"][0]["target"], "n.py::run.<locals>.score")


if __name__ == "__main__":
    unittest.main()
