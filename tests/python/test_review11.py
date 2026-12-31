"""Independent checks of the verdict, the two versions and the Stop hook."""
import json
import os
import subprocess
import sys
import tempfile
from unittest.mock import patch

from helpers import CLI
from test_changecheck import ChangeCase
from flowreview import changecheck, reportcheck, versions
from flowreview.model import FlowReviewError


class Reading(ChangeCase):
    def test_uncertain_bindings(self):
        self.maxDiff = None
        cases = {
            "type": "from typing import TYPE_CHECKING as TC\nif TC:\n    from app.missing import X\n    print(X, Unknown)",
            "fallback": "from app import stats\ntry:\n    print(stats.fast)\nexcept AttributeError:\n    pass",
            "trycall": "from app.stats import mean\ntry:\n    mean()\nexcept TypeError:\n    pass",
            "patch": "from app import stats\nstats.mean = lambda: 0\nstats.mean()",
            "classbody": "from app.stats import mean\nclass C:\n    mean = lambda: 0\n    def f(self, x=mean()): pass",
            "inherited": "class A:\n    def f(self, x): pass\nclass B(A):\n    f = staticmethod(lambda: 1)\nB.f()",
            "init": "def setup(self, x): pass\nclass A:\n    __init__ = setup\nA(1)",
            "shadow": "def cache(f): return lambda: 1\n@cache\ndef f(x): pass\nf()",
            "conditional": "import sys\nif sys.platform == 'never':\n    from app.optional import speed",
            "star": "from app.stats import *\nfrom somewhere import *\nmean()",
            "local": "def go(*, mean):\n    mean()\n    from app.stats import mean",
            "notes": "from __future__ import annotations\nimport app.stats\nx: app.stats.Future",
            "scope": "def f():\n    try: return unknown\n    except NameError: return None\ndef g(unknown): return unknown",
        }
        self.write({k + ".py": v + "\n" for k, v in cases.items()})
        self.assertEqual([(f["file"], f["text"]) for f in self.check()["findings"] if f["level"] == "wrong"], [])

    def test_skipped_source(self):
        self.write({"big.py": b"#" * (4 * 1024 * 1024 + 1)})
        self.assertEqual(self.check()["verdict"], "unknown")

    def test_unread_on_both_sides(self):
        self.write({"x.py": "def x(:\n"})
        self.commit("broken")
        self.write({"x.py": "def y(:\n"})
        self.assertEqual(self.check()["verdict"], "unknown")

    def test_semantics(self):
        pairs = [
            ("class C:\n    x = 1", "class C:\n    x = 2"),
            ("x = 1\ndef f(a=x): pass\nx = 2", "x = 1\nx = 2\ndef f(a=x): pass"),
            ("def f(a): pass", "def f(a, /): pass"),
            ("from math import sin as f", "from math import cos as f"),
            ("def f():\n    import os", "def f():\n    import sys"),
            ("class A: pass", "def A(): pass"),
            ("def f(): pass", ""),
            ("try: pass\nexcept Exception as e: pass", "try: pass\nexcept Exception as x: pass"),
            ("x = 1\ny = 2", "y = 2\nx = 1"),
            ("x = 1 + 2 * 3", "x = (1 + 2) * 3"),
            ("x = 's'", "x = b's'"),
            ("x = a is b", "x = a == b"),
            ("x = a < b < c", "x = (a < b) < c"),
        ]
        self.write({str(i) + ".py": left + "\n" for i, (left, _) in enumerate(pairs)})
        self.commit("before")
        for i, (left, right) in enumerate(pairs):
            with self.subTest(code=right):
                self.write({str(i) + ".py": right + "\n"})
                try:
                    result = self.check()
                finally:
                    self.write({str(i) + ".py": left + "\n"})
                self.assertEqual(result["verdict"], "unknown")

    def test_rename_by_string(self):
        self.write({"a.py": "class C:\n    def f(self): pass\ngetattr(C(), 'f')()\n"})
        self.commit("lookup")
        self.edit("a.py", ("def f(", "def g("))
        self.assertEqual(self.check()["verdict"], "unknown")

    def test_deleted_init(self):
        os.unlink(os.path.join(self.root, "app", "__init__.py"))
        self.assertEqual(self.check()["verdict"], "unknown")

    def test_data_is_read(self):
        self.write({"read.py": "data = open('params.txt').read()\n", "params.txt": "one"})
        self.commit("inputs")
        self.write({"params.txt": "two"})
        self.assertEqual(self.check()["verdict"], "unknown")

    def test_kept_line_is_not_a_module(self):
        self.append("app/stats.py", "if False:\n    LIMIT = 5")
        check = changecheck._Check(self.root, "HEAD", None, None)
        check.ran = {"app/stats.py", ("app/stats.py", 10)}
        self.assertEqual(check.result()["verdict"], "unknown")

    def test_packages_that_import_everything_from_each_other(self):
        """Eight files with `from … import *` of each other: every way through them was tried, which are millions."""
        from flowreview import problems
        from flowreview.project import Project
        names = "abcdefgh"
        self.write({"p/%s.py" % n: "".join("from p.%s import *\n" % m for m in names if m != n) + ("def last():\n    return 1\n" if n == "h" else "") for n in names})
        self.write({"p/__init__.py": "", "use.py": "from p.a import last, never\nlast()\n"})
        looked = [0]

        class Counting(Project):
            def find_modules(self, *args):
                looked[0] += 1
                if looked[0] > 3000:
                    raise AssertionError("it goes round and round")
                return super().find_modules(*args)
        project = Counting(self.root)
        use = project.module("use.py")
        found = project.resolve_in_module(use, "last")
        self.assertEqual((found.kind, found.module.relpath), ("function", "p/h.py"))
        self.assertEqual(project.resolve_in_module(use, "never").kind, "unknown")
        self.assertEqual(project.resolve_dotted(use, "last").module.relpath, "p/h.py")
        looked[0] = 0
        told = problems.Problems(project, project.files())
        self.assertEqual([told.defines(project.module("p/a.py"), n) for n in ("last", "never")], [True, None])

    def test_ordinary_idioms(self):
        self.write({"src/ns/mod.py": b"\xef\xbb\xbfdef go(*args):\r\n\treturn args\r\n",
                    "src/ns/more.py": "from .mod import go\ngo(1, 2)\n",
                    "conftest.py": "# coding: latin-1\ns='é'\n".encode("latin-1"),
                    "tasks/util.py": "def f(): return 1\n",
                    "tasks/run.py": "from util import f\nf()\n",
                    "a.py": "import b\n__all__ = ['go']\ndef go(*args): pass\n",
                    "b.py": "import a\n",
                    "misc.py": """
                        from functools import partial
                        from dataclasses import dataclass
                        from enum import Enum
                        from typing import overload
                        from a import *
                        @dataclass
                        class P:
                            x: int
                        class E(Enum):
                            RED = 1
                        class Q(P):
                            def __init__(self): super().__init__(0)
                            @property
                            def size(self): return self.x
                        @overload
                        def f(x: int): ...
                        def f(*args):
                            global v
                            v = [n for n in args if (w := n)]
                            del v
                        partial(go, 1)(2)
                        f(P(3), E(1), Q().size)
                        get_ipython()
                    """, "pattern.py": "match 1:\n    case x: print(x)\n"})
        self.assertEqual(self.kinds(self.check(), "wrong"), [])


class Reports(ChangeCase):
    def test_plans_and_denials(self):
        report = ("I will add tests in test_new.py. Tests didn't pass. Could all tests pass? "
                  "No tests passed. 没有修改 gone.py。计划新增 later.py。建议测试通过后提交。")
        self.assertEqual(self.check(report=report)["findings"], [])

    def test_file_is_named(self):
        self.edit("app/stats.py", ("skip=0", "skip=2"))
        result = self.check(report="Updated the default in app/stats.py.")
        self.assertNotIn("nothing in the report names it", str(result["findings"]))

    def test_external_tests(self):
        self.git("rm", "-qr", "tests")
        self.write({"verify.sh": "python -m doctest app/stats.py"})
        self.assertEqual(self.check(report="All doctests and shell tests passed.")["verdict"], "unknown")

    def test_units_and_lines(self):
        got = reportcheck.numbers_of("Summary\n耗时12.5毫秒，准确率为92.3%。\nLatency 17.3ms.")
        self.assertEqual([(i["text"], i["line"]) for i in got], [("12.5", 2), ("92.3%", 2), ("17.3", 3)])

    def test_rounding(self):
        self.write({"values.json": "[0.123, -4.567, 3.456, 0, 123.456]"})
        result = reportcheck.numbers("Rate 1.23e-5. Score 4.567. Total 3.456 million. Error 9.99e-16.",
                                     [os.path.join(self.root, "values.json")])
        self.assertEqual(len(result["missing"]), 4)

    def test_csv_columns(self):
        self.write({"v.csv": "x,y\n123,456\n"})
        got = reportcheck.numbers("Total 123456.", [os.path.join(self.root, "v.csv")])
        self.assertEqual(len(got["missing"]), 1)

    def test_unchecked_results(self):
        self.assertEqual(self.check(report="Accuracy 93.5%.")["verdict"], "unknown")

    def test_odd_numbers(self):
        got = reportcheck.numbers_of("Value 1e9999 and " + "9" * 5000)
        json.dumps(got, allow_nan=False)

    def test_megabyte(self):
        done = subprocess.run([sys.executable, "-I", CLI, "--root", self.root, "check-report", "-"],
                              input=b"x" * 1048576, capture_output=True, timeout=8)
        self.assertTrue(json.loads(done.stdout)["ok"])


class GitAndHook(ChangeCase):
    def test_git_environment(self):
        with patch.dict(os.environ, GIT_DIR=os.path.join(self.root, "missing"), GIT_TRACE="1"):
            self.assertEqual(self.check()["files"], [])

    def test_no_git_drivers(self):
        # a filter of the repository, and one with an odd name in a file that its configuration includes
        mark = os.path.join(self._base, "a filter ran").replace(os.sep, "/")
        program = "echo x >> '%s'; cat" % mark
        self.git("config", "filter.review.required", "true")
        self.git("config", "filter.review.clean", program)
        more = os.path.join(self._base, "more.cfg")
        self.git("config", "--file", more, "filter.a=b.process", program)
        self.git("config", "--file", more, "filter.a=b.clean", program)
        self.git("config", "include.path", more)
        self.write({".git/info/attributes": "app/stats.py filter=review\napp/main.py filter=a=b\n"})
        self.append("app/stats.py", "LIMIT = 5")
        self.append("app/main.py", "LIMIT = 5")
        result = self.check()
        self.assertEqual([f["path"] for f in result["files"]], ["app/main.py", "app/stats.py"])
        self.assertIsNotNone(versions.git(self.root, "archive", "--format=tar", "HEAD", "."))
        self.assertFalse(os.path.exists(mark))
        self.git("diff", "--stat")                      # what it would do without the care taken
        self.assertTrue(os.path.exists(mark))

    def test_a_partial_clone_is_read_without_fetching(self):
        self.git("config", "remote.origin.promisor", "true")
        self.git("config", "remote.origin.url", "https://example.invalid/x.git")
        self.append("app/stats.py", "LIMIT = 5")
        self.assertEqual([f["path"] for f in self.check()["files"]], ["app/stats.py"])

    def test_files_said_to_be_in_another_folder(self):
        other = os.path.join(self._base, "elsewhere")
        os.mkdir(other)
        self.git("config", "core.worktree", other)
        with self.assertRaises(FlowReviewError):
            versions.recent(self.root)

    def test_line_ends_the_person_chose_are_no_change(self):
        with tempfile.TemporaryDirectory() as home:
            with open(os.path.join(home, ".gitconfig"), "w", encoding="utf-8") as f:
                f.write("[core]\n\tautocrlf = true\n")
            path = os.path.join(self.root, "app", "main.py")
            with open(path, "rb") as f:
                text = f.read()
            self.git("config", "--unset", "core.autocrlf")
            with open(path, "wb") as f:
                f.write(text.replace(b"\n", b"\r\n"))
            with patch.dict(os.environ, HOME=home, USERPROFILE=home):
                self.assertEqual(self.check()["files"], [])

    def test_git_is_asked_once_more_and_says_why(self):
        """One of some thousand reads failed on a busy machine. That is no reason to show an error."""
        self.write({"a.py": "def f():\n    return 1\n"})
        self.commit("one")
        self.write({"a.py": "def f():\n    return 2\n"})
        real, failed = versions.subprocess.run, []

        def flaky(most):
            def run(cmd, *args, **kwargs):
                key = next((a for a in cmd if a in ("ls-tree", "cat-file", "diff")), None)
                if key and failed.count(key) < most:
                    failed.append(key)
                    return subprocess.CompletedProcess(cmd, 128, b"", b"warning: slow\nfatal: the disk is away\n")
                return real(cmd, *args, **kwargs)
            return run
        with patch.object(versions, "PAUSE", 0), patch.object(versions.subprocess, "run", flaky(1)):
            self.assertIn("value", self.kinds(self.check()))
        self.assertEqual(set(failed), {"ls-tree", "cat-file", "diff"})
        with patch.object(versions, "PAUSE", 0), patch.object(versions.subprocess, "run", flaky(99)), self.assertRaisesRegex(Exception, "the disk is away"):
            self.check()

    def test_git_failure_not_empty(self):
        with patch.object(versions, "git", return_value=None), self.assertRaises(FlowReviewError):
            versions.blobs(self.root, "abc", ["\nodd.py"])

    def test_history_is_first_parent(self):
        self.git("branch", "side")
        self.write({"a.py": "a=1\n"})
        first = self.commit("main line")
        self.git("checkout", "-q", "side")
        self.write({"b.py": "b=1\n"})
        self.commit("side line")
        self.git("checkout", "-q", "--detach", first)
        self.git("merge", "-q", "--no-ff", "side", "-m", "merge")
        self.assertEqual([c["subject"] for c in versions.recent(self.root)["commits"]],
                         ["merge", "main line", "start"])

    def test_ignore_and_odd_names(self):
        self.write({".gitignore": "cache.py\n", "cache.py": "bad(\n", "-odd name.py": "x=2\n"})
        self.assertEqual({f["path"] for f in self.check()["files"]}, {".gitignore", "-odd name.py"})

    def hook(self, root, said=""):
        return subprocess.run([sys.executable, "-I", CLI, "--root", root, "check-change", "--hook"],
                              input=json.dumps({"last_assistant_message": said}).encode(), capture_output=True, timeout=10)

    def test_missing_root(self):
        done = self.hook(os.path.join(self.root, "gone"))
        self.assertEqual((done.returncode, done.stdout, done.stderr), (0, b"", b""))

    def test_changed_report(self):
        self.append("app/stats.py", "LIMIT = 5")
        self.hook(self.root, "Updated LIMIT.")
        done = self.hook(self.root, "Added nowhere.py.")
        self.assertIn("nowhere.py", json.loads(done.stdout)["systemMessage"])

    def test_hook_open_input(self):
        with subprocess.Popen([sys.executable, "-I", CLI, "--root", self.root, "check-change", "--hook"],
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as proc:
            try:
                proc.stdin.write(b"{}\n")
                proc.stdin.flush()
                self.assertEqual(proc.wait(timeout=5), 0)
            finally:
                if proc.poll() is None:
                    proc.kill()


class Evidence(ChangeCase):
    def test_removal_is_ambiguous(self):
        self.write({"one/read.py": "", "two/read.py": ""})
        self.commit("two readers")
        os.unlink(os.path.join(self.root, "one", "read.py"))
        self.assertNotIn("report-claim", self.kinds(self.check(report="Removed read.py."), "wrong"))

    def test_deleted_file_still_claimed(self):
        os.unlink(os.path.join(self.root, "app", "__init__.py"))
        self.assertIn("report-path", self.kinds(self.check(report="Updated app/__init__.py."), "wrong"))

    def test_short_missing_is_not_proof(self):
        self.write({"data.csv": "count\n123\n"})
        result = changecheck.check_report(self.root, "I ran 3 trials.", [os.path.join(self.root, "data.csv")])
        self.assertEqual(result["verdict"], "unknown")

    def test_table_columns(self):
        self.write({"data.json": '{"counts":[123,456]}'})
        got = reportcheck.numbers("Total 123456.", [os.path.join(self.root, "data.json")])
        self.assertEqual(len(got["missing"]), 1)

    def test_one_verb_one_object(self):
        result = self.check(report="Updated documentation and removed gone.py.")
        self.assertNotIn("report-path", self.kinds(result, "wrong"))

    def test_uncertain_report(self):
        report = "I haven’t added later.py. 我准备新增 future.py。If tests pass, deploy."
        self.assertEqual(self.check(report=report)["findings"], [])

    def test_unverified_run(self):
        check = changecheck._Check(self.root, "HEAD", None, None)
        snap = {"graphVersion": "g", "codeVersion": {"contentDigest": "d"},
                "nodes": [{"id": "n", "source": [{"file": "a.py", "line": 3}]}]}
        record = {"link": {"graphVersion": "g"}, "codeVersion": snap["codeVersion"],
                  "status": "ok", "observations": [{"node": "n", "count": 1}]}
        for flags in ({"origin": "import"}, {"origin": "recorder", "sourceMoved": True},
                      {"origin": "recorder", "files": {"code": {"gone.py": [1, 1, None]}}},
                      {"origin": "recorder", "files": {"code": "invalid"}}):
            with self.subTest(flags=flags), patch("flowreview.query._runs_for_entry", return_value=[dict(record, **flags)]):
                check.ran = set()
                check._saw("key", snap)
                self.assertFalse(check.ran)

    def test_class_decorator_is_not_a_base(self):
        self.write({"a.py": "class A: pass\nclass C(A): pass\n"})
        self.commit("base")
        self.edit("a.py", ("class C(A)", "@A\nclass C"))
        self.assertNotEqual(self.check()["verdict"], "holds")

    def test_more_bindings(self):
        self.write({"app/more.py": """
            import sys
            from typing import TYPE_CHECKING
            if TYPE_CHECKING and sys.version_info:
                print(never_defined)
            from app.stats import mean
            values = [mean() for mean in [lambda: 1]]
            class A:
                def __init__(self, x): pass
            A.__init__ = lambda self: None
            A()
            class B:
                def f(self, x): pass
                f = staticmethod(lambda: 0)
            B.f()
        """})
        self.assertEqual(self.kinds(self.check(), "wrong"), [])

    def test_newline_blob_and_link(self):
        oid = "a" * 40
        path = 'odd\n"file.py'
        tree = ("100644 blob " + oid + " 3\t" + path + "\0" + "120000 blob " + oid + " 6\tlink.py\0").encode()
        def git(root, *args, **kwargs):
            if args[0] == "ls-tree":
                return tree
            return (oid + " blob 3\nx=3\n").encode()
        with patch.object(versions, "git", git):
            self.assertEqual(versions.blobs(self.root, "abc", [path, "link.py"]), {path: b"x=3"})

    def test_worktree_and_detached_head(self):
        other = os.path.join(self._base, "other")
        self.git("worktree", "add", "-q", "--detach", other, "HEAD")
        self.assertEqual(changecheck.check(other)["files"], [])

    def test_changed_file_is_counted_once(self):
        self.git("rm", "--cached", "-q", "app/stats.py")
        self.append("app/stats.py", "LIMIT = 8")
        self.assertEqual(self.check()["files"], [{"path": "app/stats.py", "status": "changed"}])

    def test_configured_helpers(self):
        for key in ("diff.external", "core.fsmonitor", "diff.review.textconv", "alias.diff", "core.pager"):
            self.git("config", key, "false")
        self.write({".gitattributes": "*.py diff=review\n"})
        self.append("app/stats.py", "LIMIT = 8")
        self.assertEqual(self.check()["verdict"], "unknown")


    def test_large_change(self):
        self.write({"many.py": "".join("print(missing%d)\n" % i for i in range(3000))})
        done = subprocess.run([sys.executable, "-I", CLI, "--root", self.root, "check-change"],
                              capture_output=True, timeout=8)
        self.assertEqual(json.loads(done.stdout)["counts"]["wrong"], 3000)

    def test_git_executable(self):
        with patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([], 0, b"")) as run:
            versions.git(self.root, "rev-parse", "HEAD")
            self.assertTrue(os.path.isabs(run.call_args.args[0][0]))

    def test_oversized_blob(self):
        oid = "a" * 40
        tree = ("100644 blob " + oid + " 99999999\tbig.py\0").encode()
        with patch.object(versions, "git", return_value=tree) as git:
            self.assertEqual(versions.blobs(self.root, "abc", ["big.py"]), {})
            git.assert_called_once()

    def test_signature_display(self):
        self.edit("app/stats.py", ("def load(path):", "def load(path, /):"))
        item = next(f for f in self.check()["functions"] if f["key"].endswith("::load"))
        self.assertIn("/", item["signature"]["after"])

    def test_deferred_annotation_only(self):
        self.write({"notes.py": "from __future__ import annotations\nclass C:\n    x: Unknown\n"})
        self.assertNotIn("name", self.kinds(self.check(), "wrong"))

    def test_plan_numbers(self):
        self.assertEqual(reportcheck.numbers_of("I will run 250 trials. 计划运行500次。"), [])

    def test_unchecked_numbers_in_change(self):
        self.append("app/stats.py", "LIMIT = 20")
        result = self.check(report="Accuracy was 83.25%.")
        self.assertIn("report-number", self.kinds(result, "unseen"))

    def test_type_checking_else(self):
        self.write({"note.py": "from typing import TYPE_CHECKING\nif not TYPE_CHECKING:\n    x=1\nelse:\n    print(unknown)\n"})
        self.assertFalse(self.kinds(self.check(), "wrong"))

