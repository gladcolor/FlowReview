"""What must not pass in silence: ways a wrong change can arrive in which the check once said
that nothing had changed, or did not name the line that fails."""

import json
import os
import subprocess
import sys
import unittest
from unittest.mock import patch

from helpers import CLI
from test_asked import Turn
from test_changecheck import ChangeCase
from flowreview import chinese, versions
from flowreview.model import FlowReviewError

RATE = "def rate(x):\n    return x * 2\n"
USE = "from money import rate\n\n\ndef total(xs):\n    return sum(rate(x) for x in xs)\n"


class Gone(ChangeCase):
    """A file that others import is taken away or gets another name."""

    def start(self, **files):
        self.write(dict({"money.py": RATE, "use.py": USE}, **{k.replace("__", "/") + ".py": v for k, v in files.items()}))
        self.commit("money")

    def lost(self, **more):
        return [(f["level"], f["file"], f["line"]) for f in self.check(**more)["findings"] if f["kind"] in ("import-gone", "import")]

    def test_a_module_that_is_deleted_and_still_imported(self):
        self.start()
        os.unlink(self.path("money.py"))
        result = self.check()
        found = next(f for f in result["findings"] if f["kind"] == "import-gone")
        self.assertEqual((found["level"], found["file"], found["line"]), ("look", "use.py", 1))
        self.assertEqual(found["text"], "`money` is imported from money.py, and that file is gone: this fails, unless an installed library has the same name")
        self.assertIn("money.py", chinese.add(result)["findings"][result["findings"].index(found)]["shown"])

    def test_a_module_that_has_another_name_now(self):
        self.start()
        self.git("mv", "money.py", "cash.py")
        self.assertEqual(self.lost(), [("look", "use.py", 1)])
        self.assertIn("that file is called cash.py now", next(f for f in self.check()["findings"] if f["kind"] == "import-gone")["text"])
        self.edit("use.py", ("from money", "from cash"))
        self.assertEqual(self.lost(), [])

    def test_between_two_commits(self):
        self.start()
        self.git("mv", "money.py", "cash.py")
        self.commit("another name")
        self.assertEqual(self.lost(since="HEAD~1", until="HEAD"), [("look", "use.py", 1)])

    def test_folders_without_an_init(self):
        self.start(lib__money=RATE, lib__other="N = 1\n", one="from lib import money, other\n", two="import lib.money as m\n", lib__three="from . import money\n",
                   four="from lib.money import rate\n")
        os.unlink(self.path("lib/money.py"))
        # from a folder of the project itself, by a dot: no library can be meant
        self.assertEqual(sorted(self.lost()), [("look", "four.py", 1), ("look", "one.py", 1), ("look", "two.py", 1), ("wrong", "lib/three.py", 1)])

    def test_what_is_no_loss(self):
        self.start(maybe="try:\n    import money\nexcept ImportError:\n    money = None\n", json2="import json\n", other="import numpy\n")
        self.write({"money/__init__.py": RATE})                              # a package in its place
        os.unlink(self.path("money.py"))
        self.assertEqual(self.lost(), [])
        self.write({"money/rate.py": RATE})                                  # a folder in its place, and what is imported is in it
        os.unlink(self.path("money/__init__.py"))
        self.assertNotIn(("look", "use.py", 1), self.lost())
        os.unlink(self.path("money/rate.py"))
        os.rmdir(self.path("money"))
        self.assertEqual(self.lost(), [("look", "use.py", 1)], "the import that may fail is not told")

    def test_a_library_that_was_never_a_file_here(self):
        self.start(app2="import numpy\nfrom numpy import array\n", numpy_like="N = 1\n")
        os.unlink(self.path("numpy_like.py"))
        self.assertEqual(self.lost(), [])


class Silent(Turn):
    def ask(self, *args):
        done = subprocess.run([sys.executable, "-I", CLI, "--root", self.root, "check-change"] + list(args), capture_output=True, timeout=60)
        return json.loads(done.stdout)

    def test_another_branch_is_never_a_tick(self):
        self.git("checkout", "-q", "-b", "work")
        self.write({"app/extra.py": "N = 1\n"})
        self.commit("on the branch")
        self.ask("--mark", "seen")
        self.git("checkout", "-q", "-b", "fix", "HEAD~1")
        self.edit("app/stats.py", ("values = values[skip:]", "values = values[skip + 1:]"))
        self.commit("changed by the assistant, on a branch of its own")
        out = self.ask("--from", "auto", "--lang", "zh")
        self.assertEqual((out["files"], out["verdict"]), ([], "unknown"))
        self.assertEqual(out["summary"], "Nothing is changed that is not committed. What is committed already was not looked at.")
        self.assertTrue(chinese.add(dict(out)).get("summaryShown"))
        self.assertEqual(self.ask()["verdict"], "holds")                    # asked against the commit, it is one

    def child(self):
        self.write({"kid/money.py": RATE, "kid/use.py": USE})
        kid = self.path("kid")
        for args in (["init", "-q"], ["add", "."], ["-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false", "commit", "-qm", "kid"]):
            subprocess.run(["git", "-C", kid] + args, check=True, capture_output=True)

    def test_a_repository_inside_this_one(self):
        self.child()
        self.ask("--mark", "seen")
        self.assertEqual(self.ask("--from", "seen")["files"], [])
        self.write({"kid/notes.txt": "not Python\n"})
        self.assertEqual(self.ask("--from", "seen")["files"], [])
        self.write({"kid/money.py": RATE.replace("x)", "x, factor)")})      # not committed there
        out = self.ask("--from", "seen")
        self.assertEqual((out["verdict"], [f["path"] for f in out["files"]]), ("unknown", ["kid/"]))
        said = next(f["text"] for f in out["findings"] if f["kind"] == "other-files")
        self.assertEqual(said, "a repository inside this folder changed and is not read: kid/. Open it by itself to have it checked")
        self.assertTrue(chinese.chinese(said))


class NoGit(Turn):
    def test_the_hook_says_that_nobody_checked(self):
        self.edit("app/stats.py", ("LIMIT = 10", "LIMIT = 20"))
        with open(self.path(".git/HEAD"), "w") as f:
            f.write("ref: refs/heads/nothing-here\n")                          # nothing is committed on it
        self.assertIn("NOT CHECKED", self.stop())
        self.assertEqual(self.stop(), "", "once")

    def test_why_git_gives_nothing(self):
        def failing(said):
            def git(root, *args, why=None, **kwargs):
                if why is not None:
                    why.append(said)
            return git
        with patch.object(versions, "git", failing("fatal: detected dubious ownership in repository at 'X'")), self.assertRaises(FlowReviewError) as caught:
            versions.commit_of(self.root, "HEAD")
        self.assertEqual(caught.exception.code, "git-failed")
        self.assertIn("dubious ownership", caught.exception.message)
        with patch.object(versions, "git", failing("fatal: not a git repository (or any of the parent directories): .git")), self.assertRaises(FlowReviewError) as caught:
            versions.commit_of(self.root, "HEAD")
        self.assertEqual(caught.exception.code, "git-missing")
        with patch.object(versions, "_program", lambda: None), self.assertRaises(FlowReviewError) as caught:
            versions.commit_of(self.root, "HEAD")
        self.assertEqual(caught.exception.code, "git-failed")
        self.assertIn("Git was not found", caught.exception.message)

    def test_the_words_that_say_why(self):
        why = []
        self.assertIsNone(versions.git(self.root, "rev-parse", "--verify", "no-such-thing", why=why))
        self.assertTrue(why[0].startswith("fatal:"), why)


if __name__ == "__main__":
    unittest.main()
