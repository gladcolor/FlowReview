"""A large project: nothing is worked out twice or for nothing, and nothing is fetched from the cloud."""

import ast
import contextlib
import os
import random
import tracemalloc
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from helpers import REPO, ProjectCase
from test_changecheck import ChangeCase
from flowreview import asked, changecheck, chinese, files, project, scan, tested, versions
from flowreview.project import Project, every

RATE = "def rate(x):\n    return x * 2\n"
USE = "from money import rate\n\n\ndef total(xs):\n    return sum(rate(x) for x in xs)\n"


@contextlib.contextmanager
def only_in_the_cloud(root, *names):
    """These files are as OneDrive leaves them when it frees the disk: opening one is a failure of the test."""
    there = {os.path.normcase(os.path.join(os.path.realpath(root), n)) for n in names}
    real = {"stat": os.stat, "lstat": os.lstat}
    opened = open

    def ours(path):
        return isinstance(path, (str, os.PathLike)) and os.path.normcase(os.path.realpath(os.fspath(path))) in there

    def look(which):
        def ask(path, *args, **kwargs):
            st = real[which](path, *args, **kwargs)
            if isinstance(path, int) or os.path.normcase(os.path.join(os.path.realpath(os.path.dirname(path)), os.path.basename(path))) not in there:
                return st
            return SimpleNamespace(st_file_attributes=0x400000, **{k: getattr(st, k) for k in ("st_mode", "st_size", "st_mtime_ns", "st_mtime", "st_dev", "st_ino", "st_nlink")})
        return ask

    def refuse(path, *args, **kwargs):
        if ours(path):
            raise AssertionError("fetched: %s" % path)
        return opened(path, *args, **kwargs)
    quiet = [look("stat"), look("lstat")]
    with patch.object(project.os, "stat", quiet[0]), patch.object(project.os, "lstat", quiet[1]), patch("builtins.open", refuse):
        yield


class Cloud(ChangeCase):
    def start(self, **more):
        self.write(dict({"money.py": RATE, "use.py": USE}, **more))
        self.commit("money")

    def away(self, result):
        chinese.add(result)
        for f in result["findings"]:
            if f["kind"] == "away":
                self.assertRegex(f.get("shown") or "", "云端")
        return [(f["level"], f["files"], f["text"]) for f in result["findings"] if f["kind"] == "away"]

    def test_a_file_that_was_not_committed_is_left_there_and_that_is_said(self):
        self.start()
        self.write({"far.py": "from money import rate\nprint(rate(1))\n", "money.py": RATE.replace("(x)", "(x, y)")})
        with only_in_the_cloud(self.root, "far.py"):
            result = changecheck.check(self.root)
        self.assertEqual(self.away(result), [("unseen", ["far.py"], "1 Python file changed and could not be read, since a check does not fetch what is only in the cloud: far.py")])
        self.assertEqual([(f["file"], f["line"]) for f in result["findings"] if f["level"] == "wrong"], [("use.py", 5)])
        self.assertFalse([f for f in result["findings"] if f["file"] == "far.py"])

    def test_since_a_moment_it_is_a_file_that_may_use_what_changed(self):
        self.start()
        self.write({"far.py": "from money import rate\nprint(rate(1))\n"})
        with only_in_the_cloud(self.root, "far.py"):
            asked.mark(self.root, "start")
            self.addCleanup(lambda: os.unlink(asked.place(self.root, "start")))
            was = asked.moment(self.root)
            check = lambda: changecheck.check(self.root, was["commit"], was=was["files"])
            self.assertEqual((check()["files"], check()["findings"]), ([], []))
            self.write({"money.py": RATE.replace("* 2", "* 3")})                       # inside a function: nobody else can break
            self.assertEqual(self.away(check()), [])
            self.write({"money.py": RATE.replace("(x)", "(x, y)")})
            result = check()
        self.assertEqual(self.away(result), [("unseen", ["far.py"], "1 other Python file could use what changed and was not read, since a check does not fetch what is only in the cloud: far.py")])
        self.assertEqual(result["verdict"], "fails")

    def test_what_git_has_is_read_from_git(self):
        self.start()
        self.write({"money.py": RATE.replace("(x)", "(x, y)")})
        with only_in_the_cloud(self.root, "use.py"):
            result = changecheck.check(self.root)
        self.assertEqual([(f["file"], f["line"]) for f in result["findings"] if f["level"] == "wrong"], [("use.py", 5)])
        self.assertEqual(self.away(result), [])

    def test_sent_away_since_the_moment(self):
        self.start()
        self.write({"far.py": "N = 1\n"})
        first = self.git("rev-parse", "HEAD")
        was = versions.standing(self.root, first)
        with only_in_the_cloud(self.root, "far.py"):
            self.assertEqual(versions.pair(self.root, first, was=was)[2], [])
        self.write({"far.py": "N = 100\n"})
        with only_in_the_cloud(self.root, "far.py"):
            self.assertEqual([f["path"] for f in versions.pair(self.root, first, was=was)[2]], ["far.py"])

    def test_the_overview_and_the_note_of_the_files_leave_it_too(self):
        self.start(**{"far.py": "def far():\n    return 1\n"})
        with only_in_the_cloud(self.root, "far.py"):
            found = scan.scan(self.root)["project"]
            note = files.take(self.root)["files"]
        self.assertEqual((found["files"], found["away"], found["parseErrors"]), (6, 1, []))
        self.assertIsNone(note["far.py"][2])
        self.assertTrue(note["use.py"][2])

    def test_a_file_that_a_test_fetched_is_not_another_one(self):
        self.start(**{"far.py": "N = 1\n"})
        with only_in_the_cloud(self.root, "far.py"):
            before = tested.code_of(Project(self.root)), tested._stood(Project(self.root))
            self.assertEqual(tested.code_of(versions.Folder(self.root)), before[0])
        after = tested.code_of(Project(self.root)), tested._stood(Project(self.root))
        self.assertNotEqual(after[0], before[0])
        self.assertEqual(after[1], before[1])


class Once(ChangeCase):
    def test_where_nothing_changed_the_project_is_not_read(self):
        with patch.object(changecheck, "_Scan", side_effect=AssertionError("scanned")):
            result = changecheck.check(self.root, flows=True)
        self.assertEqual((result["verdict"], result["summary"]), ("holds", "Nothing changed."))

    def test_what_is_the_same_before_and_after_is_parsed_once(self):
        self.edit("app/main.py", ("skip=1", "skip=2"))
        before, after, _, _ = versions.pair(self.root)
        self.assertIs(before.module("app/stats.py").tree, after.module("app/stats.py").tree)
        self.assertIsNot(before.module("app/main.py").tree, after.module("app/main.py").tree)
        self.assertIs(before.module("app/stats.py").functions["mean"].module.project, before)

    def test_no_room_is_made_for_what_is_not_there(self):
        folder = Project(self.root)
        tracemalloc.start()
        try:
            self.assertIn(b"def run(path)", folder.read("app/main.py", 1 << 26))
            self.assertLess(tracemalloc.get_traced_memory()[1], 1 << 20)
        finally:
            tracemalloc.stop()

    def test_the_nodes_of_a_file_are_those_of_ast_walk(self):
        for name in ("changecheck.py", "project.py"):
            with open(os.path.join(REPO, "python", "flowreview", name), encoding="utf-8") as f:
                tree = ast.parse(f.read())
            self.assertEqual([id(n) for n in every(tree)], [id(n) for n in ast.walk(tree) if not isinstance(n, ast.expr_context)])


    def test_a_document_that_the_code_names(self):
        self.write({"app/notes.py": "A = 'plan.md'\nB = 'old report 2.md'\nC = 'x/myfigure-1.png'\nD = '.gitkeep'\n"})
        source = "".join(Path(self.path(n)).read_text(encoding="utf-8") + "\n" for n in ("app/notes.py", "app/main.py", "app/stats.py", "tests/test_stats.py"))
        check = changecheck._Check(self.root, "HEAD", None, None)
        for name in ("plan.md", "lan.md", "plan.mdx", "report 2.md", "old report 2.md", "old report 3.md", "figure-1.png", "figure-2.png", "igure-1.pn", ".gitkeep", ".gitignore", "", "a.csv", "plan"):
            self.assertEqual(check._in_the_code(name), name in source, name)

    def test_a_document_changes_the_verdict_only_where_the_code_names_it(self):
        self.append("app/main.py", "NOTES = 'plan.md'\n")
        self.commit("notes")
        self.write({"other.md": "x\n"})
        self.assertEqual(self.check()["verdict"], "holds")
        self.write({"plan.md": "x\n"})
        self.assertEqual([f["files"] for f in self.check()["findings"] if f["kind"] == "other-files"], [["plan.md"]])


class Reach(ProjectCase):
    def test_what_is_come_to_is_what_following_every_call_finds(self):
        pick = random.Random(7)
        for size in (1, 5, 30, 60):
            names = ["f%d" % i for i in range(size)]
            body = "".join("def %s():\n    return %s\n\n" % (n, " + ".join(["1"] + ["%s()" % pick.choice(names) for _ in range(pick.choice((0, 0, 1, 2)))])) for n in names)
            twice = "class Both:\n    def __init__(self):\n        f0()\n\n    def f0(self):\n        return Both()\n"      # one name, two functions; a class is its first method
            self.write({"m.py": body, "n.py": twice})
            s = scan._Scan(self.root)

            def follow(keys):
                seen, queue = set(keys), list(keys)
                while queue:
                    fresh = set(s.targets(s.uses[queue.pop()])) - seen
                    seen |= fresh
                    queue.extend(fresh)
                return len(seen), sum(s.size[k] for k in seen)
            for key in s.funcs:
                self.assertEqual(s.reach((), key), follow([key]), key)
            self.assertEqual(s.reach(["f0", "Both", "nobody"]), follow(s.targets(["f0", "Both", "nobody"])))
            self.assertEqual(s.reach(()), (0, 0))


if __name__ == "__main__":
    unittest.main()
